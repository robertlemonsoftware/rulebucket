"""/auth/login, /auth/callback, /auth/logout (APP_ONBOARDING step 5).

Every failure shows the same generic page; the reason goes to the log only. Token
values, codes and secrets are never logged. A silent sign-in (`?silent=1`, started by
`@public(silent=True)`) never shows the failure page: any failure goes quietly back
to `next` and is not tried again in this browser session (P:D-009).
"""

import logging

import requests
from flask import Blueprint, current_app, redirect, render_template, request, session
from flask.typing import ResponseReturnValue

from app.auth.client import PortalError, is_entitled, portal
from app.auth.guards import public
from app.auth.session import end_session, safe_next, start_user_session

log = logging.getLogger(__name__)

bp = Blueprint("auth", __name__, url_prefix="/auth")

_PENDING = "sso_pending"
_NEXT = "next"
_SILENT = "sso_silent"


@bp.get("/login")
@public
def login() -> ResponseReturnValue:
    next_url = safe_next(request.args.get("next"))
    silent = request.args.get("silent") == "1"
    url, pending = portal().start_login(current_app.config["SSO_REDIRECT_URI"], silent=silent)
    session.clear()  # drop anything from before sign-in
    session[_PENDING] = pending
    session[_NEXT] = next_url
    if silent:
        session[_SILENT] = True
    return redirect(url)


@bp.get("/callback")
@public
def callback() -> ResponseReturnValue:
    pending = session.pop(_PENDING, None)
    next_url = safe_next(session.pop(_NEXT, None))
    silent = session.pop(_SILENT, None) is True
    end_session()  # whatever happens next, the old session is gone
    try:
        claims = portal().finish_login(request.args, pending or {})
    except PortalError as exc:
        return _failed(f"portal: {str(exc)[:120]!r}", silent=silent, next_url=next_url)
    except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
        # The vendored client lets network and malformed-response errors through.
        return _failed(f"{type(exc).__name__}", silent=silent, next_url=next_url)
    if not is_entitled(claims, "access"):
        # The portal should never get here for a user without access; refuse anyway.
        return _failed("access entitlement not true", status=403, silent=silent, next_url=next_url)
    start_user_session(claims)
    return redirect(next_url)


@bp.post("/logout")
@public
def logout() -> ResponseReturnValue:
    # Ends this app's session only; portal sign-out stays the portal's (D-002), so a
    # silent sign-in must not undo it.
    # CSRF-checked by app/security.py; the header's sign-out form sends the token.
    end_session(block_silent=True)
    return redirect("/")


def _failed(
    reason: str, status: int = 400, *, silent: bool = False, next_url: str = "/"
) -> ResponseReturnValue:
    if silent:
        log.info("silent sign-in did not complete: %s", reason)
        end_session(block_silent=True)
        return redirect(next_url)
    log.warning("sign-in failed: %s", reason)
    return render_template("auth/failed.html", no_access=status == 403), status
