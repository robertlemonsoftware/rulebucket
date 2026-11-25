"""A fake roblemon.net portal for tests: test Ed25519 key, mocked JWKS and token endpoint.

`install()` patches `requests.post`/`requests.get` and `PyJWKClient.fetch_data`, so no
test can reach the network. Codes are single-use and bound to the PKCE challenge,
nonce and redirect URI of the authorize request, like the real portal.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
import requests
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from flask.testing import FlaskClient
from jwt.algorithms import OKPAlgorithm
from werkzeug.test import TestResponse

KID = "test-key-1"
DROP = object()  # claim override value meaning "leave this claim out"


@dataclass
class _Grant:
    challenge: str
    nonce: str
    redirect_uri: str
    overrides: dict[str, Any]
    sign_with: Ed25519PrivateKey | None


@dataclass
class FakePortal:
    url: str
    client_id: str
    client_secret: str
    key: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)
    unreachable: bool = False
    token_status: int = 200
    token_body: dict[str, Any] | None = None  # replaces the normal token response
    grants: dict[str, _Grant] = field(default_factory=dict)
    used_codes: set[str] = field(default_factory=set)
    # GET /api/v1/entitlements (T-3 re-checks)
    entitlements: dict[str, Any] = field(default_factory=lambda: {"access": True, "streams": 3})
    has_access: bool = True
    session_active: bool = True
    api_status: int = 200
    api_body: dict[str, Any] | None = None  # replaces the normal API response
    api_calls: list[dict[str, str]] = field(default_factory=list)

    # --- patching ---------------------------------------------------------------

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(requests, "post", self._post)
        monkeypatch.setattr(requests, "get", self._get)
        monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda _self: self.jwks())

    def jwks(self) -> dict[str, Any]:
        jwk = json.loads(OKPAlgorithm.to_jwk(self.key.public_key()))
        jwk.update(kid=KID, use="sig", alg="EdDSA")
        return {"keys": [jwk]}

    # --- the user's browser at /sso/authorize -------------------------------------

    def authorize(
        self,
        authorize_url: str,
        *,
        sign_with: Ed25519PrivateKey | None = None,
        **overrides: Any,
    ) -> dict[str, str]:
        """Approve the request and return the query args the portal redirects back with."""
        parts = urlsplit(authorize_url)
        assert f"{parts.scheme}://{parts.netloc}" == self.url
        assert parts.path == "/sso/authorize"
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        assert q["client_id"] == self.client_id
        assert q["code_challenge_method"] == "S256"
        code = secrets.token_urlsafe(16)
        self.grants[code] = _Grant(
            challenge=q["code_challenge"],
            nonce=q["nonce"],
            redirect_uri=q["redirect_uri"],
            overrides=overrides,
            sign_with=sign_with,
        )
        return {"code": code, "state": q["state"], "iss": self.url}

    # --- server-to-server ---------------------------------------------------------

    def _get(
        self,
        url: str,
        params: Mapping[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        **kwargs: Any,
    ) -> requests.Response:
        assert url == f"{self.url}/api/v1/entitlements", "unexpected HTTP call in tests"
        assert kwargs.get("timeout"), "every portal call needs a timeout"
        self.api_calls.append(dict(params or {}))
        if self.unreachable:
            raise requests.ConnectionError("portal unreachable (fake)")
        if auth != (self.client_id, self.client_secret):
            return _response(401, {"error": "invalid_client"})
        if self.api_status != 200 or self.api_body is not None:
            return _response(self.api_status, self.api_body or {})
        params = params or {}
        body: dict[str, Any] = {
            "sub": params.get("sub"),
            "app": self.client_id,
            "user_active": True,
            "has_access": self.has_access,
            "entitlements": dict(self.entitlements),
            "checked_at": "2026-11-17T22:00:00Z",
        }
        if "sid" in params:
            body["session_active"] = self.session_active
        return _response(200, body)

    def _post(
        self,
        url: str,
        data: Mapping[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        **kwargs: Any,
    ) -> requests.Response:
        if self.unreachable:
            raise requests.ConnectionError("portal unreachable (fake)")
        assert url == f"{self.url}/sso/token"
        assert kwargs.get("timeout"), "every portal call needs a timeout"
        if auth != (self.client_id, self.client_secret):
            return _response(401, {"error": "invalid_client"})
        data = data or {}
        code = data.get("code", "")
        grant = self.grants.get(code)
        if grant is None or code in self.used_codes:
            return _response(400, {"error": "invalid_grant"})
        self.used_codes.add(code)  # single use, even if the rest fails
        verifier = data.get("code_verifier", "")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        if (
            data.get("grant_type") != "authorization_code"
            or data.get("redirect_uri") != grant.redirect_uri
            or challenge.rstrip(b"=").decode() != grant.challenge
        ):
            return _response(400, {"error": "invalid_grant"})
        if self.token_status != 200 or self.token_body is not None:
            return _response(self.token_status, self.token_body or {})
        return _response(200, {"id_token": self.id_token(grant), "token_type": "Bearer"})

    def id_token(self, grant: _Grant) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": self.url,
            "aud": self.client_id,
            "sub": "usr_test1",
            "sid": "sid_test1",
            "name": "Test User",
            "email": "test@example.com",
            "iat": now,
            "exp": now + 300,
            "nonce": grant.nonce,
            "entitlements": {"access": True, "streams": 3},
        }
        for name, value in grant.overrides.items():
            if value is DROP:
                claims.pop(name, None)
            else:
                claims[name] = value
        key = grant.sign_with or self.key
        return jwt.encode(claims, key, algorithm="EdDSA", headers={"kid": KID})


def _response(status: int, body: dict[str, Any]) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status
    resp._content = json.dumps(body).encode()
    resp.headers["Content-Type"] = "application/json"
    return resp


def start_login(client: FlaskClient, next_url: str | None = None) -> str:
    """GET /auth/login and return the portal authorize URL it redirects to."""
    query = {} if next_url is None else {"next": next_url}
    resp = client.get("/auth/login", query_string=query)
    assert resp.status_code == 302
    return resp.headers["Location"]


def sign_in(
    client: FlaskClient,
    portal: FakePortal,
    next_url: str | None = None,
    **overrides: Any,
) -> TestResponse:
    """Full browser round trip; returns the callback response."""
    args = portal.authorize(start_login(client, next_url), **overrides)
    return client.get("/auth/callback", query_string=args)
