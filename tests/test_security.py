"""Security baseline (T-4, P:R-010, P:D-031): headers, CSP nonce, cookie flags, CSRF."""

import re

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app, db
from app.security import allow_image_origins, content_security_policy
from tests.fake_portal import FakePortal, sign_in

BASE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@pytest.mark.parametrize("path", ["/", "/healthz", "/no-such-page"])
def test_headers_on_every_response(client: FlaskClient, path: str) -> None:
    resp = client.get(path)
    for name, value in BASE_HEADERS.items():
        assert resp.headers.get(name) == value, name
    csp = resp.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert "base-uri 'none'" in csp
    assert "form-action 'self'" in csp
    assert "'unsafe-inline'" not in csp
    assert "'unsafe-eval'" not in csp


def test_nonce_differs_per_request(client: FlaskClient) -> None:
    pattern = re.compile(r"'nonce-([A-Za-z0-9_-]{16,})'")
    first = pattern.search(client.get("/").headers["Content-Security-Policy"])
    second = pattern.search(client.get("/").headers["Content-Security-Policy"])
    assert first and second and first.group(1) != second.group(1)


def test_style_hash_matches_vendored_sprite() -> None:
    """The only allowed inline style is the sprite's in ui/base.html (P:D-031)."""
    import base64
    import hashlib

    digest = base64.b64encode(hashlib.sha256(b"position:absolute").digest()).decode()
    assert f"'sha256-{digest}'" in content_security_policy("n")


def _img_src(csp: str) -> list[str]:
    [directive] = [d.strip() for d in csp.split(";") if d.strip().startswith("img-src ")]
    return directive.split()[1:]


def test_images_from_this_site_by_default() -> None:
    assert _img_src(content_security_policy("n")) == ["'self'", "data:"]


def test_app_can_allow_an_image_origin(valid_env: dict[str, str]) -> None:
    app = create_app({**valid_env, "TESTING": True})
    allow_image_origins(app, "https://img.example.com")
    allow_image_origins(app, "https://img.example.com")  # repeat: listed once
    csp = app.test_client().get("/healthz").headers["Content-Security-Policy"]
    sources = _img_src(csp)
    assert sources[:2] == ["'self'", "data:"]
    assert sources.count("https://img.example.com") == 1


@pytest.mark.parametrize(
    "origin",
    [
        "http://img.example.com",  # not https
        "https://img.example.com/",  # path
        "https://img.example.com:8443",  # port
        "https://*.example.com",  # wildcard
        "https://IMG.example.com",  # not lower case
        "https://localhost",  # no dot
        "https://a.com; script-src *",  # directive injection
        "https://a.com 'unsafe-inline'",
        "*",
        "",
    ],
)
def test_only_exact_https_origins(valid_env: dict[str, str], origin: str) -> None:
    app = create_app({**valid_env, "TESTING": True})
    with pytest.raises(ValueError, match="https origin"):
        allow_image_origins(app, origin)


def test_hsts_only_in_prod(valid_env: dict[str, str]) -> None:
    prod = create_app({**valid_env, "APP_ENV": "prod"}).test_client().get("/healthz")
    assert prod.headers["Strict-Transport-Security"] == "max-age=31536000"
    dev = create_app({**valid_env, "APP_ENV": "dev"}).test_client().get("/healthz")
    assert "Strict-Transport-Security" not in dev.headers


def test_prod_is_the_default(valid_env: dict[str, str]) -> None:
    app = create_app(valid_env)
    assert app.config["APP_ENV"] == "prod"
    assert app.config["SESSION_COOKIE_SECURE"] is True


def _session_cookie_header(app: Flask, portal: FakePortal) -> str:
    client = app.test_client()
    resp = sign_in(client, portal)
    name = app.config["SESSION_COOKIE_NAME"]  # per-app name (P:D-032)
    cookies = [v for v in resp.headers.getlist("Set-Cookie") if v.startswith(f"{name}=")]
    assert cookies
    return cookies[-1]


@pytest.mark.parametrize(("env", "secure"), [("prod", True), ("dev", False)])
def test_session_cookie_flags(
    valid_env: dict[str, str], portal: FakePortal, env: str, secure: bool
) -> None:
    app = create_app({**valid_env, "APP_ENV": env, "WTF_CSRF_ENABLED": False})
    header = _session_cookie_header(app, portal)
    assert "HttpOnly" in header
    assert "SameSite=Lax" in header
    assert "Domain=" not in header  # host-only
    assert ("Secure" in header) is secure


def test_unknown_app_env_is_refused(valid_env: dict[str, str]) -> None:
    from app.config import ConfigError

    with pytest.raises(ConfigError, match="APP_ENV"):
        create_app({**valid_env, "APP_ENV": "staging"})


# --- CSRF ------------------------------------------------------------------------------


@pytest.fixture
def csrf_client(valid_env: dict[str, str]) -> FlaskClient:
    db.upgrade(valid_env["DATABASE_PATH"], quiet=True)  # the home page lists buckets
    return create_app({**valid_env, "TESTING": True, "APP_ENV": "dev"}).test_client()


def _user(client: FlaskClient) -> object:
    with client.session_transaction() as sess:
        return sess.get("user")


def test_logout_without_token_is_refused(csrf_client: FlaskClient, portal: FakePortal) -> None:
    sign_in(csrf_client, portal)
    assert csrf_client.post("/auth/logout").status_code == 400
    assert _user(csrf_client) is not None


def test_logout_with_token_from_header_form(csrf_client: FlaskClient, portal: FakePortal) -> None:
    sign_in(csrf_client, portal)
    page = csrf_client.get("/").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    resp = csrf_client.post("/auth/logout", data={"csrf_token": match.group(1)})
    assert resp.status_code == 302
    assert _user(csrf_client) is None
