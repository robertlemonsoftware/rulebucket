"""Example feature (T-5): a yes/no-gated page and a number limit enforced by counting.

Delete this file together with `app/example.py` (see README "Delete the example").
"""

import re
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import func, select

from app import create_app, db
from app.db import get_db
from app.models import items
from tests.fake_portal import FakePortal, sign_in

FEATURE = "example_feature"
LIMIT = "example_max_items"


@pytest.fixture(autouse=True)
def _migrated(valid_env: dict[str, str]) -> None:
    db.upgrade(valid_env["DATABASE_PATH"], quiet=True)


def _sign_in(
    client: FlaskClient, portal: FakePortal, ents: dict[str, Any], sub: str = "usr_test1"
) -> None:
    """Sign in with `ents` both in the token and on the portal's re-check API."""
    ents = {"access": True, **ents}
    portal.entitlements = dict(ents)
    assert sign_in(client, portal, sub=sub, entitlements=ents).status_code == 302


def _count(app: Flask, sub: str = "usr_test1") -> int:
    with app.app_context():
        n = get_db().scalar(select(func.count()).select_from(items).where(items.c.sub == sub))
    return int(n or 0)


def _add(client: FlaskClient, title: str = "First") -> Any:
    return client.post("/items", data={"title": title})


# --- the yes/no gate ---------------------------------------------------------------


def test_signed_out_get_goes_to_sign_in(client: FlaskClient) -> None:
    resp = client.get("/items")
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("/auth/login")


def test_signed_out_post_is_401(client: FlaskClient) -> None:
    assert _add(client).status_code == 401


@pytest.mark.parametrize("value", [None, False, 1, "yes"])
def test_without_feature_is_403(
    app: Flask, client: FlaskClient, portal: FakePortal, value: object
) -> None:
    ents = {} if value is None else {FEATURE: value}
    _sign_in(client, portal, {**ents, LIMIT: 5})
    assert client.get("/items").status_code == 403
    assert _add(client).status_code == 403
    assert _count(app) == 0


def test_page_renders_form_and_limit(client: FlaskClient, portal: FakePortal) -> None:
    _sign_in(client, portal, {FEATURE: True, LIMIT: 2})
    resp = client.get("/items")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'name="csrf_token"' in html
    assert 'name="title"' in html
    assert "0 of 2" in html


def test_home_links_to_example_only_when_entitled(client: FlaskClient, portal: FakePortal) -> None:
    assert 'href="/items"' not in client.get("/").get_data(as_text=True)
    _sign_in(client, portal, {FEATURE: True})
    assert 'href="/items"' in client.get("/").get_data(as_text=True)


# --- the number limit, counted in the app ----------------------------------------------


def test_adds_up_to_the_limit_then_refuses(
    app: Flask, client: FlaskClient, portal: FakePortal
) -> None:
    _sign_in(client, portal, {FEATURE: True, LIMIT: 2})
    for title in ("One", "Two"):
        resp = _add(client, title)
        assert resp.status_code == 303
        assert resp.headers["Location"] == "/items"
    assert _count(app) == 2

    resp = _add(client, "Three")
    assert resp.status_code == 303
    assert _count(app) == 2
    html = client.get("/items").get_data(as_text=True)
    assert "limit of 2" in html
    assert "One" in html and "Two" in html and "Three" not in html
    assert 'name="title"' not in html  # form hidden at the limit


@pytest.mark.parametrize("ents", [{}, {LIMIT: True}, {LIMIT: "5"}, {LIMIT: -3}])
def test_missing_or_bad_limit_means_zero(
    app: Flask, client: FlaskClient, portal: FakePortal, ents: dict[str, Any]
) -> None:
    _sign_in(client, portal, {FEATURE: True, **ents})
    assert _add(client).status_code == 303
    assert _count(app) == 0


def test_lowered_limit_is_enforced_on_next_add(
    app: Flask, client: FlaskClient, portal: FakePortal
) -> None:
    _sign_in(client, portal, {FEATURE: True, LIMIT: 3})
    _add(client, "One")
    portal.entitlements[LIMIT] = 1  # changed on the portal; the forced re-check sees it
    _add(client, "Two")
    assert _count(app) == 1


@pytest.mark.parametrize("title", ["", "   ", "x" * 101])
def test_invalid_title_is_refused(
    app: Flask, client: FlaskClient, portal: FakePortal, title: str
) -> None:
    _sign_in(client, portal, {FEATURE: True, LIMIT: 5})
    assert _add(client, title).status_code == 303
    assert _count(app) == 0


def test_users_only_see_their_own_items(app: Flask, portal: FakePortal) -> None:
    alice, bob = app.test_client(), app.test_client()
    _sign_in(alice, portal, {FEATURE: True, LIMIT: 1}, sub="usr_alice")
    _add(alice, "Alice's item")
    _sign_in(bob, portal, {FEATURE: True, LIMIT: 1}, sub="usr_bob")
    assert _add(bob, "Bob's item").status_code == 303  # Alice's row doesn't count for Bob
    assert "Alice&#39;s item" not in bob.get("/items").get_data(as_text=True)
    assert _count(app, "usr_alice") == 1
    assert _count(app, "usr_bob") == 1


# --- re-check before the add (P:D-025) ------------------------------------------------


def test_feature_revoked_on_portal_refuses_add(
    app: Flask, client: FlaskClient, portal: FakePortal
) -> None:
    _sign_in(client, portal, {FEATURE: True, LIMIT: 5})
    portal.entitlements[FEATURE] = False
    assert _add(client).status_code == 403
    assert _count(app) == 0


def test_portal_down_refuses_add(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    _sign_in(client, portal, {FEATURE: True, LIMIT: 5})
    portal.unreachable = True
    assert _add(client).status_code == 303
    assert _count(app) == 0
    assert "try again" in client.get("/items").get_data(as_text=True)


# --- CSRF -------------------------------------------------------------------------------


def test_add_needs_csrf_token(valid_env: dict[str, str], portal: FakePortal) -> None:
    app = create_app({**valid_env, "TESTING": True})
    client = app.test_client()
    _sign_in(client, portal, {FEATURE: True, LIMIT: 5})
    assert _add(client).status_code == 400
    assert _count(app) == 0
    page = client.get("/items").get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match
    resp = client.post("/items", data={"title": "Ok", "csrf_token": match.group(1)})
    assert resp.status_code == 303
    assert _count(app) == 1
