"""Shared fixtures. Tests never read the developer's real environment or .env."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app, db
from app.config import OPTIONAL_VARS, REQUIRED_VARS
from tests.fake_portal import FakePortal


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove config vars so a developer's shell can't make a test pass by accident."""
    for name in (*REQUIRED_VARS, *OPTIONAL_VARS):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def valid_env(tmp_path: Path) -> dict[str, str]:
    return {
        "PORTAL_URL": "http://portal.test",
        "SSO_CLIENT_ID": "testapp",
        "SSO_CLIENT_SECRET": "test-client-secret-value",
        "SSO_REDIRECT_URI": "http://app.test/auth/callback",
        "SECRET_KEY": "test-secret-key-0123456789abcdef0123456789",
        "DATABASE_PATH": str(tmp_path / "test.db"),
    }


@pytest.fixture
def app(valid_env: dict[str, str]) -> Iterator[Flask]:
    # Pages read the buckets tables, so every test app gets a migrated database.
    db.upgrade(valid_env["DATABASE_PATH"], quiet=True)
    # CSRF is tested on its own (tests/test_security.py) so other tests needn't fetch tokens.
    yield create_app({**valid_env, "TESTING": True, "WTF_CSRF_ENABLED": False})


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    return app.test_client()


@pytest.fixture
def portal(valid_env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> FakePortal:
    """Fake portal matching `valid_env`; patches out all network calls."""
    fake = FakePortal(
        url=valid_env["PORTAL_URL"],
        client_id=valid_env["SSO_CLIENT_ID"],
        client_secret=valid_env["SSO_CLIENT_SECRET"],
    )
    fake.install(monkeypatch)
    return fake
