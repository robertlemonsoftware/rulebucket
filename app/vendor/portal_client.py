"""Reference client for connected apps (docs/APP_ONBOARDING.md).

Copy this into an app until the shared ``roblemon-auth-client`` package exists
(R-012). It runs on the app's SERVER only: the client secret must never reach a
browser. Dependencies: ``requests`` and ``PyJWT[crypto]``.

    portal = PortalClient.from_env()               # PORTAL_URL, SSO_CLIENT_ID, ...

    # /auth/login
    url, pending = portal.start_login(redirect_uri)
    session["sso_pending"] = pending                # app's own server-side session
    return redirect(url)

    # /auth/callback
    claims = portal.finish_login(request.args, session.pop("sso_pending"))
    session["user"] = {"sub": claims["sub"], "sid": claims["sid"], "name": claims["name"],
                       "entitlements": claims["entitlements"]}

    # authorization: read entitlements by key, with a safe default
    if not is_entitled(session["user"], "edit_all_songs"): abort(403)
    if count_streams(user) >= entitlement(session["user"], "streams", 0): refuse

    # every few minutes, or before sensitive actions
    status = portal.check_entitlements(session["user"]["sub"], sid=session["user"]["sid"])
    if not status["has_access"] or status["session_active"] is False: sign the user out
    session["user"]["entitlements"] = status["entitlements"]
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

import jwt
import requests

TIMEOUT = 5  # seconds for every call to the portal


class PortalError(Exception):
    """Sign-in failed or the portal rejected a request. Show a generic error page."""


class PortalClient:
    def __init__(self, portal_url: str, client_id: str, client_secret: str) -> None:
        self.portal_url = portal_url.rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self._jwks = jwt.PyJWKClient(f"{self.portal_url}/sso/jwks.json", lifespan=300)

    @classmethod
    def from_env(cls) -> PortalClient:
        return cls(
            os.environ["PORTAL_URL"], os.environ["SSO_CLIENT_ID"], os.environ["SSO_CLIENT_SECRET"]
        )

    # --- sign-in ------------------------------------------------------------------

    def start_login(self, redirect_uri: str, *, silent: bool = False) -> tuple[str, dict[str, str]]:
        """Return the portal authorize URL and the values to keep in the app's session."""
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        pending = {
            "state": secrets.token_urlsafe(32),
            "nonce": secrets.token_urlsafe(32),
            "verifier": verifier,
            "redirect_uri": redirect_uri,
        }
        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "scope": "openid email profile",
            "state": pending["state"],
            "nonce": pending["nonce"],
            "code_challenge": challenge.rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        if silent:  # no sign-in screen; returns error=login_required if signed out
            params["prompt"] = "none"
        return f"{self.portal_url}/sso/authorize?{urlencode(params)}", pending

    def finish_login(self, args: Mapping[str, str], pending: Mapping[str, str]) -> dict[str, Any]:
        """Validate the callback, exchange the code and return verified ID token claims."""
        if not pending or not secrets.compare_digest(args.get("state", ""), pending["state"]):
            raise PortalError("state mismatch")
        if args.get("iss") != self.portal_url:
            raise PortalError("unexpected issuer")
        if "error" in args:
            raise PortalError(args["error"])  # e.g. access_denied, login_required
        response = requests.post(
            f"{self.portal_url}/sso/token",
            data={
                "grant_type": "authorization_code",
                "code": args.get("code", ""),
                "redirect_uri": pending["redirect_uri"],
                "code_verifier": pending["verifier"],
            },
            auth=(self.client_id, self.client_secret),
            timeout=TIMEOUT,
        )
        if response.status_code != 200:
            raise PortalError(f"token exchange failed: {response.status_code}")
        id_token = response.json()["id_token"]
        try:
            key = self._jwks.get_signing_key_from_jwt(id_token).key
            claims: dict[str, Any] = jwt.decode(
                id_token,
                key,
                algorithms=["EdDSA"],
                audience=self.client_id,
                issuer=self.portal_url,
                options={"require": ["exp", "iat", "sub", "nonce", "sid"]},
            )
        except jwt.PyJWTError as exc:
            raise PortalError(f"invalid id_token: {exc}") from exc
        if not secrets.compare_digest(claims["nonce"], pending["nonce"]):
            raise PortalError("nonce mismatch")
        return claims

    # --- entitlements API -----------------------------------------------------------

    def check_entitlements(self, sub: str, *, sid: str | None = None) -> dict[str, Any]:
        """Current entitlements for this app. Pass ``sid`` to learn whether the portal
        session ended."""
        params = {"sub": sub, **({"sid": sid} if sid else {})}
        response = requests.get(
            f"{self.portal_url}/api/v1/entitlements",
            params=params,
            auth=(self.client_id, self.client_secret),
            timeout=TIMEOUT,
        )
        if response.status_code == 404:
            return {
                "sub": sub,
                "user_active": False,
                "has_access": False,
                "entitlements": {},
                "session_active": False,
            }
        if response.status_code != 200:
            raise PortalError(f"entitlement check failed: {response.status_code}")
        result: dict[str, Any] = response.json()
        return result


def entitlement(user: Mapping[str, Any], key: str, default: Any = None) -> Any:
    """Value of entitlement ``key`` from ``user["entitlements"]`` (the ID token claim or
    check_entitlements). Returns ``default`` when the portal didn't send it, for example
    a retired entitlement: pass the safe, least-privileged value."""
    values = user.get("entitlements") or {}
    return values.get(key, default)


def is_entitled(user: Mapping[str, Any], key: str) -> bool:
    """True only if boolean entitlement ``key`` is exactly True."""
    return entitlement(user, key, False) is True
