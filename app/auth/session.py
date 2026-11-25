"""The app's own session for a signed-in user (D-025, P:D-029).

The session is Flask's signed cookie. Sign-in time is stored as `auth_at` and the
session ends 8 hours after it no matter how active the user is (absolute, not
sliding). `current_session_user()` enforces that on the server; the cookie expiry
is only a backstop. `checked_at` is the last good entitlement re-check
(`app/auth/guards.py`, P:D-025); sign-in counts as one.
"""

import time
from collections.abc import Mapping
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from flask import Flask, session

from app.meta import APP_META

SESSION_LIFETIME = timedelta(hours=8)  # D-025: absolute, no sliding
USER_KEY = "user"
SILENT_TRIED_KEY = "silent_tried"  # P:D-009: silent sign-in at most once per browser session


def clock() -> float:
    """Current time in seconds. Tests replace this module attribute."""
    return time.time()


def configure_session(app: Flask) -> None:
    app.permanent_session_lifetime = SESSION_LIFETIME
    # P:D-031: host-only (no Domain), HttpOnly, SameSite=Lax; Secure unless APP_ENV=dev.
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = app.config["APP_ENV"] != "dev"
    app.config["SESSION_COOKIE_DOMAIN"] = None
    # P:D-032: browsers share cookies across ports, so on localhost the portal and every
    # app would overwrite one shared `session` cookie. One name per app avoids that.
    app.config["SESSION_COOKIE_NAME"] = f"{APP_META.slug}_session"
    # Flask re-issues a permanent session cookie on every request by default,
    # which would make the lifetime sliding.
    app.config["SESSION_REFRESH_EACH_REQUEST"] = False


def start_user_session(claims: Mapping[str, Any], *, now: float | None = None) -> None:
    """Replace the whole session with the user from verified ID token claims."""
    session.clear()  # new session after sign-in (no fixation)
    session[USER_KEY] = {
        "sub": claims["sub"],
        "sid": claims["sid"],
        "name": claims.get("name") or "",
        "email": claims.get("email"),
        "entitlements": dict(claims.get("entitlements") or {}),
        "auth_at": int(clock() if now is None else now),
    }
    session[USER_KEY]["checked_at"] = session[USER_KEY]["auth_at"]  # ID token is fresh
    session.permanent = True


def current_session_user(*, now: float | None = None) -> dict[str, Any] | None:
    """The signed-in user, or None. Ends the session once it is 8 hours old."""
    user = session.get(USER_KEY)
    if not isinstance(user, dict):
        return None
    auth_at = user.get("auth_at")
    current = clock() if now is None else now
    if not isinstance(auth_at, int) or current - auth_at >= SESSION_LIFETIME.total_seconds():
        end_session()
        return None
    return user


def end_session(*, block_silent: bool = False) -> None:
    """Clear the session. `block_silent` stops @public(silent=True) from signing the
    user straight back in (after sign-out or revocation)."""
    session.clear()
    if block_silent:
        session[SILENT_TRIED_KEY] = True


def safe_next(value: object, default: str = "/") -> str:
    """`value` if it is a path on this site, else `default` (no open redirects).

    Accepts only "/..." paths. Refuses "//host", any backslash (browsers treat it as
    "/"), and control characters (browsers strip tabs/newlines, turning "/\\t/x"
    into "//x").
    """
    if not isinstance(value, str) or not value.startswith("/") or value.startswith("//"):
        return default
    if "\\" in value or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return default
    parts = urlsplit(value)
    if parts.scheme or parts.netloc:
        return default
    return value
