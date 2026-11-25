"""UI shell (T-4): base layout, header, error pages, design-system rules."""

import re
from pathlib import Path

import pytest
from flask import Flask, abort
from flask.testing import FlaskClient
from flask.typing import ResponseReturnValue

from app import create_app
from app.auth.guards import public
from tests.fake_portal import FakePortal, sign_in

ROOT = Path(__file__).resolve().parent.parent


def _html(client: FlaskClient, path: str) -> str:
    return client.get(path).get_data(as_text=True)


def test_home_uses_design_system(client: FlaskClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
    assert "/static/ui/tokens.css" in html
    assert "/static/ui/components.css" in html
    assert "/static/css/app.css" in html
    assert 'class="topbar"' in html


def test_static_design_system_is_served(client: FlaskClient) -> None:
    for name in ("ui/tokens.css", "ui/components.css", "ui/theme.js", "css/app.css"):
        assert client.get(f"/static/{name}").status_code == 200, name


def test_header_signed_out(client: FlaskClient, valid_env: dict[str, str]) -> None:
    html = _html(client, "/")
    assert 'href="/auth/login?next=/"' in html
    assert f'href="{valid_env["PORTAL_URL"]}"' in html
    assert "Sign out" not in html


def test_header_signed_in(client: FlaskClient, portal: FakePortal) -> None:
    sign_in(client, portal, name="Ada Lovelace")
    html = _html(client, "/")
    assert "Ada Lovelace" in html
    assert 'action="/auth/logout"' in html
    assert 'name="csrf_token"' in html
    assert "Sign out" in html
    assert "/auth/login" not in html


@pytest.fixture
def eapp(valid_env: dict[str, str]) -> Flask:
    app = create_app({**valid_env, "WTF_CSRF_ENABLED": False})  # not TESTING: 500 page renders

    @app.get("/boom")
    @public
    def boom() -> ResponseReturnValue:
        raise RuntimeError("boom")

    @app.get("/forbidden")
    @public
    def forbidden() -> ResponseReturnValue:
        abort(403)

    return app


@pytest.mark.parametrize(("path", "code"), [("/forbidden", 403), ("/nope", 404), ("/boom", 500)])
def test_error_pages(eapp: Flask, path: str, code: int) -> None:
    resp = eapp.test_client().get(path)
    assert resp.status_code == code
    html = resp.get_data(as_text=True)
    assert f'<span class="code">{code}</span>' in html
    assert 'class="topbar"' in html
    assert "/static/ui/components.css" in html
    assert "RuntimeError" not in html  # no exception details


def test_sign_in_failed_page_uses_layout(client: FlaskClient, portal: FakePortal) -> None:
    resp = sign_in(client, portal, aud="otherapp")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 400
    assert "Sign-in failed" in html
    assert "/static/ui/components.css" in html


HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def test_no_raw_hex_or_fonts_in_app_files() -> None:
    """Design-system rule: app CSS and templates use tokens only (vendored ui/ excluded)."""
    files = [*(ROOT / "app" / "static" / "css").rglob("*.css")]
    files += [
        p
        for p in (ROOT / "app" / "templates").rglob("*.html")
        if "ui" not in p.relative_to(ROOT / "app" / "templates").parts[:1]
    ]
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert not HEX.search(re.sub(r'href="#[^"]*"', "", text)), path
        assert "font-family" not in text, path
