"""Authorization helpers (template-owned; change in the template).

Every route declares exactly one rule (P:D-009). Stack it under the route decorator:

    @bp.get("/songs")
    @public                     # anyone; current_user() may be None
    @public(silent=True)        # same, but first tries a silent portal sign-in once
    @login_required             # signed in (the portal said `access` is true)
    @entitled("edit_all_songs") # signed in and that boolean entitlement is exactly True

A route without a rule is refused with 403 at runtime and fails
`tests/test_guards.py::test_every_route_declares_an_access_rule`.

Read limits with `entitlement(key, default=...)`: the default must be the
least-privileged value, and it is also returned when the portal sends a value of the
wrong type. Signed in and signed out are handled the same way.

Re-checks (P:D-025): on any request with a signed-in user, the portal entitlements
API is asked again once the last good check is 5 minutes old. A refusal ends the
session at once. If the portal cannot be reached (or answers badly), the session
survives until 15 minutes after the last good check, retrying at most once a
minute. Call `recheck(force=True)` before sensitive actions; it returns None unless
the portal confirmed the user just now.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from typing import Any, Literal, overload

import requests
from flask import Flask, abort, current_app, g, redirect, request, session, url_for
from flask.typing import ResponseReturnValue

from app.auth import session as auth_session
from app.auth.client import PortalError, portal

log = logging.getLogger(__name__)

RECHECK_INTERVAL = timedelta(minutes=5)
OUTAGE_GRACE = timedelta(minutes=15)
OUTAGE_RETRY = timedelta(minutes=1)  # ASSUMPTION(P:D-030): retry at most once a minute

RULE_ATTR = "_access_rule"
_G_USER = "auth_user"


@dataclass(frozen=True)
class AccessRule:
    kind: Literal["public", "login", "entitled"]
    key: str | None = None
    silent: bool = False


@dataclass(frozen=True)
class User:
    """The signed-in user for this request. Read-only."""

    sub: str
    sid: str
    name: str
    email: str | None
    entitlements: Mapping[str, Any]

    @classmethod
    def from_session(cls, data: Mapping[str, Any]) -> User:
        return cls(
            sub=data["sub"],
            sid=data["sid"],
            name=data.get("name") or "",
            email=data.get("email"),
            entitlements=MappingProxyType(dict(data.get("entitlements") or {})),
        )


# --- route rules ---------------------------------------------------------------------


def _tag[F: Callable[..., Any]](view: F, rule: AccessRule) -> F:
    if getattr(view, RULE_ATTR, None) is not None:
        raise TypeError(
            f"{view.__name__}: declare exactly one of @public, @login_required, @entitled"
        )
    setattr(view, RULE_ATTR, rule)
    return view


@overload
def public[F: Callable[..., Any]](view: F, /) -> F: ...
@overload
def public[F: Callable[..., Any]](*, silent: bool = False) -> Callable[[F], F]: ...
def public[F: Callable[..., Any]](
    view: F | None = None, /, *, silent: bool = False
) -> F | Callable[[F], F]:
    """Open to everyone. `silent=True`: on a signed-out GET, try a portal sign-in
    without a sign-in screen, at most once per browser session."""
    rule = AccessRule("public", silent=silent)
    if view is not None:
        return _tag(view, rule)
    return lambda v: _tag(v, rule)


def login_required[F: Callable[..., Any]](view: F) -> F:
    """Signed-in users only. Signed out: GET goes to sign-in, anything else gets 401."""
    return _tag(view, AccessRule("login"))


def entitled[F: Callable[..., Any]](key: str) -> Callable[[F], F]:
    """Signed in and boolean entitlement `key` is exactly True, else 403."""
    if not key:
        raise ValueError("entitled() needs an entitlement key")
    rule = AccessRule("entitled", key=key)
    return lambda v: _tag(v, rule)


# --- reading the user ------------------------------------------------------------------


def current_user() -> User | None:
    """The signed-in user, or None. Re-checked with the portal before each request."""
    if _G_USER in g:
        user: User | None = g.get(_G_USER)
        return user
    data = auth_session.current_session_user()
    return None if data is None else User.from_session(data)


def entitlement[V: (bool, int, str)](key: str, *, default: V) -> V:
    """Entitlement `key` for the current user, or `default` (pass the least-privileged
    value) when signed out, not sent, or not the same type as `default`."""
    user = current_user()
    if user is None:
        return default
    value = user.entitlements.get(key)
    if type(value) is not type(default):  # bool is not int here, and vice versa
        return default
    result: V = value
    return result


# --- re-check (P:D-025) ------------------------------------------------------------------


def recheck(*, force: bool = False) -> User | None:
    """Re-check the session user with the portal when due (or now, with `force`).

    Returns the user, or None if signed out or refused. With `force`, also returns
    None when the portal could not confirm the user (the session itself survives
    within the outage grace)."""
    data = auth_session.current_session_user()
    if data is None:
        return _set_user(None)
    now = auth_session.clock()
    checked_at = _int(data.get("checked_at"), default=0)
    since_good = now - checked_at
    past_grace = since_good >= OUTAGE_GRACE.total_seconds()
    due = since_good >= RECHECK_INTERVAL.total_seconds() and now >= _int(
        data.get("retry_at"), default=0
    )
    if not (force or due or past_grace):
        return _set_user(User.from_session(data))

    try:
        status = portal().check_entitlements(data["sub"], sid=data["sid"])
        entitlements = status.get("entitlements")
        if not isinstance(entitlements, dict):
            raise ValueError("entitlements is not an object")
    except (PortalError, requests.RequestException, ValueError, TypeError, AttributeError) as exc:
        # ASSUMPTION(P:D-030): a 401 (app disabled, secret wrong) counts as an outage.
        if past_grace:
            log.warning("entitlement re-check failed past the grace; signing out: %s", _why(exc))
            return _end()
        log.warning("entitlement re-check failed; will retry: %s", _why(exc))
        data["retry_at"] = int(now + OUTAGE_RETRY.total_seconds())
        session[auth_session.USER_KEY] = data
        # ASSUMPTION(P:D-030): a forced check the portal can't confirm refuses the action.
        return _set_user(None if force else User.from_session(data))

    if status.get("has_access") is not True or status.get("session_active") is not True:
        log.info("entitlement re-check refused access; signing out")
        return _end()
    data["entitlements"] = dict(entitlements)
    data["checked_at"] = int(now)
    data.pop("retry_at", None)
    session[auth_session.USER_KEY] = data
    return _set_user(User.from_session(data))


def _end() -> User | None:
    auth_session.end_session(block_silent=True)
    return _set_user(None)


def _set_user(user: User | None) -> User | None:
    g.auth_user = user
    return user


def _int(value: object, *, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _why(exc: Exception) -> str:
    # Exception text from requests can include the URL with ?sub=&sid=; log the type
    # and, for PortalError (our own messages), the text.
    return f"{type(exc).__name__}: {exc}" if isinstance(exc, PortalError) else type(exc).__name__


# --- enforcement --------------------------------------------------------------------------


def init_guards(app: Flask) -> None:
    app.before_request(_enforce)
    app.context_processor(lambda: {"current_user": current_user})


def _enforce() -> ResponseReturnValue | None:
    user = recheck()
    endpoint = request.endpoint
    if endpoint is None:  # 404/405: let Flask answer
        return None
    view = current_app.view_functions.get(endpoint)
    rule: AccessRule | None = getattr(view, RULE_ATTR, None)
    if rule is None:
        if endpoint == "static" or endpoint.endswith(".static"):
            return None
        log.error("route %r declares no access rule (P:D-009); refused", endpoint)
        abort(403)
    if rule.kind == "public":
        if (
            rule.silent
            and user is None
            and request.method == "GET"
            and not session.get(auth_session.SILENT_TRIED_KEY)
        ):
            return redirect(url_for("auth.login", next=_here(), silent="1"))
        return None
    if user is None:
        if request.method == "GET":
            return redirect(url_for("auth.login", next=_here()))
        abort(401)
    if rule.kind == "entitled" and user.entitlements.get(rule.key or "") is not True:
        abort(403)
    return None


def _here() -> str:
    query = request.query_string.decode("utf-8", "replace")
    return request.path + (f"?{query}" if query else "")
