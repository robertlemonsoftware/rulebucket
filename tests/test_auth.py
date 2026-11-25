"""SSO sign-in (T-2): login, callback, logout, session lifetime, `next` handling."""

import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from flask import Flask
from flask.testing import FlaskClient

from app.auth.session import (
    SESSION_LIFETIME,
    current_session_user,
    safe_next,
    start_user_session,
)
from tests.fake_portal import DROP, FakePortal, sign_in, start_login

FAILED_TEXT = b"Sign-in failed"


def _user(client: FlaskClient) -> Any:
    with client.session_transaction() as sess:
        return sess.get("user")


def _assert_failed(resp: Any, status: int = 400) -> None:
    assert resp.status_code == status
    assert FAILED_TEXT in resp.data


# --- login --------------------------------------------------------------------


def test_login_redirects_to_portal_with_pkce(client: FlaskClient, portal: FakePortal) -> None:
    parts = urlsplit(start_login(client))
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "http://portal.test/sso/authorize"
    assert q["response_type"] == "code"
    assert q["client_id"] == "testapp"
    assert q["redirect_uri"] == "http://app.test/auth/callback"
    assert q["code_challenge_method"] == "S256"
    assert q["state"] and q["nonce"] and q["code_challenge"]
    with client.session_transaction() as sess:
        pending = sess["sso_pending"]
    assert pending["state"] == q["state"]
    assert pending["nonce"] == q["nonce"]


def test_login_starts_a_fresh_session(client: FlaskClient, portal: FakePortal) -> None:
    with client.session_transaction() as sess:
        sess["user"] = {"sub": "usr_planted"}
        sess["other"] = "x"
    start_login(client)
    with client.session_transaction() as sess:
        assert "user" not in sess
        assert "other" not in sess


# --- callback: success --------------------------------------------------------


def test_sign_in_creates_session_and_redirects(client: FlaskClient, portal: FakePortal) -> None:
    resp = sign_in(client, portal, next_url="/songs?page=2")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/songs?page=2"
    user = _user(client)
    assert user["sub"] == "usr_test1"
    assert user["sid"] == "sid_test1"
    assert user["name"] == "Test User"
    assert user["email"] == "test@example.com"
    assert user["entitlements"] == {"access": True, "streams": 3}
    assert abs(user["auth_at"] - time.time()) < 5
    with client.session_transaction() as sess:
        assert "sso_pending" not in sess
        assert "next" not in sess


def test_default_next_is_root(client: FlaskClient, portal: FakePortal) -> None:
    assert sign_in(client, portal).headers["Location"] == "/"


# --- callback: required failures ---------------------------------------------


def test_tampered_state(client: FlaskClient, portal: FakePortal) -> None:
    args = portal.authorize(start_login(client))
    args["state"] = args["state"][:-1] + ("A" if args["state"][-1] != "A" else "B")
    _assert_failed(client.get("/auth/callback", query_string=args))
    assert _user(client) is None


def test_callback_without_login(client: FlaskClient, portal: FakePortal) -> None:
    _assert_failed(client.get("/auth/callback", query_string={"code": "x", "state": "y"}))


def test_replayed_callback_same_browser(client: FlaskClient, portal: FakePortal) -> None:
    args = portal.authorize(start_login(client))
    assert client.get("/auth/callback", query_string=args).status_code == 302
    client.post("/auth/logout")
    _assert_failed(client.get("/auth/callback", query_string=args))
    assert _user(client) is None


def test_replayed_code_with_fresh_login(client: FlaskClient, portal: FakePortal) -> None:
    first = portal.authorize(start_login(client))
    assert client.get("/auth/callback", query_string=first).status_code == 302
    client.post("/auth/logout")
    second = portal.authorize(start_login(client))
    replay = {**second, "code": first["code"]}  # valid state, used code
    _assert_failed(client.get("/auth/callback", query_string=replay))
    assert _user(client) is None


def test_wrong_audience(client: FlaskClient, portal: FakePortal) -> None:
    _assert_failed(sign_in(client, portal, aud="otherapp"))
    assert _user(client) is None


def test_wrong_issuer_in_token(client: FlaskClient, portal: FakePortal) -> None:
    _assert_failed(sign_in(client, portal, iss="http://evil.test"))
    assert _user(client) is None


def test_wrong_issuer_in_callback(client: FlaskClient, portal: FakePortal) -> None:
    args = portal.authorize(start_login(client))
    args["iss"] = "http://evil.test"
    _assert_failed(client.get("/auth/callback", query_string=args))
    assert _user(client) is None


def test_expired_token(client: FlaskClient, portal: FakePortal) -> None:
    now = int(time.time())
    _assert_failed(sign_in(client, portal, iat=now - 400, exp=now - 100))
    assert _user(client) is None


@pytest.mark.parametrize(
    "entitlements",
    [{"access": False}, {}, {"streams": 3}, {"access": "yes"}, {"access": 1}],
)
def test_access_not_exactly_true_is_refused(
    client: FlaskClient, portal: FakePortal, entitlements: dict[str, Any]
) -> None:
    _assert_failed(sign_in(client, portal, entitlements=entitlements), status=403)
    assert _user(client) is None


def test_missing_entitlements_claim_is_refused(client: FlaskClient, portal: FakePortal) -> None:
    _assert_failed(sign_in(client, portal, entitlements=DROP), status=403)
    assert _user(client) is None


@pytest.mark.parametrize(
    "bad",
    [
        "//evil.com",
        "///evil.com",
        "https://evil.com",
        "http:/evil.com",
        "/\\evil.com",
        "\\\\evil.com",
        "/\t/evil.com",
        "/\n/evil.com",
        "javascript:alert(1)",
        "evil.com",
        "",
    ],
)
def test_open_redirect_next_falls_back_to_root(
    client: FlaskClient, portal: FakePortal, bad: str
) -> None:
    resp = sign_in(client, portal, next_url=bad)
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/"


# --- callback: other failures -------------------------------------------------


def test_nonce_mismatch(client: FlaskClient, portal: FakePortal) -> None:
    _assert_failed(sign_in(client, portal, nonce="not-the-nonce"))


def test_token_signed_by_other_key(client: FlaskClient, portal: FakePortal) -> None:
    _assert_failed(sign_in(client, portal, sign_with=Ed25519PrivateKey.generate()))
    assert _user(client) is None


def test_missing_sid_is_refused(client: FlaskClient, portal: FakePortal) -> None:
    _assert_failed(sign_in(client, portal, sid=DROP))


def test_portal_error_param(client: FlaskClient, portal: FakePortal) -> None:
    start_login(client)
    with client.session_transaction() as sess:
        state = sess["sso_pending"]["state"]
    args = {"error": "access_denied", "state": state, "iss": portal.url}
    _assert_failed(client.get("/auth/callback", query_string=args))


def test_portal_unreachable(client: FlaskClient, portal: FakePortal) -> None:
    portal.unreachable = True
    _assert_failed(sign_in(client, portal))


def test_token_endpoint_error(client: FlaskClient, portal: FakePortal) -> None:
    portal.token_status = 500
    _assert_failed(sign_in(client, portal))


def test_malformed_token_response(client: FlaskClient, portal: FakePortal) -> None:
    portal.token_body = {"token_type": "Bearer"}  # no id_token
    _assert_failed(sign_in(client, portal))


def test_failure_page_reveals_no_detail(client: FlaskClient, portal: FakePortal) -> None:
    resp = sign_in(client, portal, aud="otherapp")
    body = resp.data.lower()
    for word in (b"audience", b"invalid", b"id_token", b"traceback", b"testapp"):
        assert word not in body


def test_failure_clears_pending_login(client: FlaskClient, portal: FakePortal) -> None:
    sign_in(client, portal, aud="otherapp")
    with client.session_transaction() as sess:
        assert dict(sess) == {}


# --- logout -------------------------------------------------------------------


def test_logout_clears_session(client: FlaskClient, portal: FakePortal) -> None:
    sign_in(client, portal)
    resp = client.post("/auth/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/"
    with client.session_transaction() as sess:
        # Only the flag that stops a silent sign-in from undoing it (T-3, P:D-009).
        assert dict(sess) == {"silent_tried": True}


def test_logout_is_post_only(client: FlaskClient, portal: FakePortal) -> None:
    sign_in(client, portal)
    assert client.get("/auth/logout").status_code == 405
    assert _user(client) is not None


# --- session lifetime (D-025: 8 h absolute) ------------------------------------


def test_session_lifetime_is_eight_hours_absolute(app: Flask) -> None:
    assert SESSION_LIFETIME.total_seconds() == 8 * 3600
    assert app.permanent_session_lifetime == SESSION_LIFETIME
    assert app.config["SESSION_REFRESH_EACH_REQUEST"] is False


def test_cookie_not_refreshed_on_plain_requests(client: FlaskClient, portal: FakePortal) -> None:
    resp = sign_in(client, portal)
    assert "Expires=" in resp.headers["Set-Cookie"]
    assert "Set-Cookie" not in client.get("/healthz").headers


def test_session_user_expires_after_eight_hours(app: Flask) -> None:
    claims = {"sub": "usr_1", "sid": "sid_1", "name": "N", "entitlements": {"access": True}}
    t0 = 1_000_000.0
    limit = SESSION_LIFETIME.total_seconds()
    with app.test_request_context():
        start_user_session(claims, now=t0)
        user = current_session_user(now=t0 + limit - 1)
        assert user is not None
        assert user["sub"] == "usr_1"
        assert current_session_user(now=t0 + limit) is None
        assert current_session_user(now=t0) is None  # session was ended, not just hidden


def test_session_user_rejects_malformed_session(app: Flask) -> None:
    with app.test_request_context() as ctx:
        ctx.session["user"] = {"sub": "usr_1"}  # no auth_at
        assert current_session_user() is None
        ctx.session["user"] = "not-a-dict"
        assert current_session_user() is None


# --- safe_next unit ---------------------------------------------------------------


@pytest.mark.parametrize("good", ["/", "/songs", "/songs?q=a%20b#top", "/a/b/c"])
def test_safe_next_keeps_local_paths(good: str) -> None:
    assert safe_next(good) == good


@pytest.mark.parametrize("bad", [None, 42, "//x", "/\\x", "https://x", "x", "/\x00x", "/\x7fx"])
def test_safe_next_rejects(bad: object) -> None:
    assert safe_next(bad) == "/"
