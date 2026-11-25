"""Authorization helpers (T-3): route rules, current_user, entitlement(), re-checks.

P:D-009: every route declares exactly one of @public, @login_required, @entitled(key).
P:D-025: re-check every 5 minutes; refusal ends the session; outage grace 15 minutes.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask, abort, jsonify, render_template_string
from flask.testing import FlaskClient
from flask.typing import ResponseReturnValue

import app.auth.session as auth_session
from app import create_app
from app.auth.guards import (
    OUTAGE_GRACE,
    RECHECK_INTERVAL,
    current_user,
    entitled,
    entitlement,
    login_required,
    public,
    recheck,
)
from tests.fake_portal import FakePortal, sign_in

MIN = 60.0


@dataclass
class Clock:
    t: float

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock(auth_session.clock())
    monkeypatch.setattr(auth_session, "clock", fake)
    return fake


@pytest.fixture
def gapp(valid_env: dict[str, str]) -> Iterator[Flask]:
    """The template app plus one example route per rule."""
    app = create_app({**valid_env, "TESTING": True, "WTF_CSRF_ENABLED": False})

    @app.get("/pub")
    @public
    def pub() -> ResponseReturnValue:
        user = current_user()
        return jsonify(sub=user.sub if user else None)

    @app.get("/pub-silent")
    @public(silent=True)
    def pub_silent() -> ResponseReturnValue:
        user = current_user()
        return jsonify(sub=user.sub if user else None)

    @app.route("/members", methods=["GET", "POST"])
    @login_required
    def members() -> ResponseReturnValue:
        return "members"

    @app.get("/editor")
    @entitled("edit_all_songs")
    def editor() -> ResponseReturnValue:
        return "editor"

    @app.get("/limits")
    @public
    def limits() -> ResponseReturnValue:
        return jsonify(
            streams=entitlement("streams", default=0),
            edit=entitlement("edit_all_songs", default=False),
            plan=entitlement("plan", default="free"),
        )

    @app.post("/sensitive")
    @login_required
    def sensitive() -> ResponseReturnValue:
        if recheck(force=True) is None:
            abort(401)
        return "done"

    @app.get("/undeclared")
    def undeclared() -> ResponseReturnValue:
        return "should never be served"

    yield app


@pytest.fixture
def gclient(gapp: Flask) -> FlaskClient:
    return gapp.test_client()


def _signed_in(client: FlaskClient, portal: FakePortal, **overrides: Any) -> None:
    assert sign_in(client, portal, **overrides).status_code == 302


def _user(client: FlaskClient) -> Any:
    with client.session_transaction() as sess:
        return sess.get("user")


# --- the route contract (D-009) ----------------------------------------------------


def test_every_route_declares_an_access_rule(app: Flask) -> None:
    """Fails when an app adds a route without @public, @login_required or @entitled."""
    missing = [
        endpoint
        for endpoint, view in app.view_functions.items()
        if endpoint != "static"
        and not endpoint.endswith(".static")
        and getattr(view, "_access_rule", None) is None
    ]
    assert missing == []


@pytest.mark.parametrize("second", [public, login_required, entitled("x"), public(silent=True)])
@pytest.mark.parametrize("first", [public, login_required, entitled("y"), public(silent=True)])
def test_two_rules_on_one_route_is_an_error(first: Any, second: Any) -> None:
    def view() -> str:
        return ""

    with pytest.raises(TypeError, match="exactly one"):
        second(first(view))


def test_entitled_needs_a_key() -> None:
    with pytest.raises(ValueError, match="key"):
        entitled("")


def test_undeclared_route_is_refused_at_runtime(
    gclient: FlaskClient, portal: FakePortal, caplog: pytest.LogCaptureFixture
) -> None:
    assert gclient.get("/undeclared").status_code == 403
    _signed_in(gclient, portal)
    assert gclient.get("/undeclared").status_code == 403
    assert "undeclared" in caplog.text


def test_unknown_url_is_still_404(gclient: FlaskClient) -> None:
    assert gclient.get("/nope").status_code == 404
    assert gclient.post("/healthz").status_code == 405


def test_template_routes_are_public(client: FlaskClient, portal: FakePortal) -> None:
    assert client.get("/healthz").status_code == 200
    assert client.get("/auth/login").status_code == 302


# --- @public ---------------------------------------------------------------------


def test_public_signed_out(gclient: FlaskClient) -> None:
    resp = gclient.get("/pub")
    assert resp.status_code == 200
    assert resp.get_json() == {"sub": None}


def test_public_signed_in_sees_user(gclient: FlaskClient, portal: FakePortal) -> None:
    _signed_in(gclient, portal)
    assert gclient.get("/pub").get_json() == {"sub": "usr_test1"}


# --- @public(silent=True) ------------------------------------------------------------


def test_public_silent_tries_once_per_browser_session(
    gclient: FlaskClient, portal: FakePortal
) -> None:
    resp = gclient.get("/pub-silent?x=1")
    assert resp.status_code == 302
    login = urlsplit(resp.headers["Location"])
    assert login.path == "/auth/login"
    assert parse_qs(login.query) == {"next": ["/pub-silent?x=1"], "silent": ["1"]}
    portal_url = gclient.get(resp.headers["Location"]).headers["Location"]
    assert parse_qs(urlsplit(portal_url).query)["prompt"] == ["none"]
    # Portal says "not signed in": back to the page quietly, no failure page.
    args = portal.authorize(portal_url)
    args = {"error": "login_required", "state": args["state"], "iss": portal.url}
    back = gclient.get("/auth/callback", query_string=args)
    assert back.status_code == 302
    assert back.headers["Location"] == "/pub-silent?x=1"
    # Not attempted again in this browser session.
    resp = gclient.get("/pub-silent?x=1")
    assert resp.status_code == 200
    assert resp.get_json() == {"sub": None}


def test_public_silent_signs_in_when_portal_session_exists(
    gclient: FlaskClient, portal: FakePortal
) -> None:
    login_url = gclient.get("/pub-silent").headers["Location"]
    portal_url = gclient.get(login_url).headers["Location"]
    back = gclient.get("/auth/callback", query_string=portal.authorize(portal_url))
    assert back.headers["Location"] == "/pub-silent"
    assert gclient.get("/pub-silent").get_json() == {"sub": "usr_test1"}


def test_silent_failure_of_any_kind_is_quiet(gclient: FlaskClient, portal: FakePortal) -> None:
    login_url = gclient.get("/pub-silent").headers["Location"]
    portal_url = gclient.get(login_url).headers["Location"]
    args = portal.authorize(portal_url, entitlements={"access": False})
    back = gclient.get("/auth/callback", query_string=args)
    assert back.status_code == 302
    assert back.headers["Location"] == "/pub-silent"
    assert _user(gclient) is None
    assert gclient.get("/pub-silent").status_code == 200


def test_no_silent_attempt_after_app_sign_out(gclient: FlaskClient, portal: FakePortal) -> None:
    """App-only sign-out (P:D-029) must not be undone by a silent sign-in."""
    _signed_in(gclient, portal)
    gclient.post("/auth/logout")
    assert gclient.get("/pub-silent").status_code == 200


def test_plain_public_never_redirects(gclient: FlaskClient) -> None:
    assert gclient.get("/pub").status_code == 200


def test_silent_only_on_get(gapp: Flask) -> None:
    @public(silent=True)
    def view() -> str:
        return "ok"

    gapp.add_url_rule("/silent-post", view_func=view, methods=["POST"])
    assert gapp.test_client().post("/silent-post").status_code == 200


def test_interactive_failure_still_shows_failure_page(
    gclient: FlaskClient, portal: FakePortal
) -> None:
    resp = sign_in(gclient, portal, aud="otherapp")
    assert resp.status_code == 400
    assert b"Sign-in failed" in resp.data


# --- @login_required -------------------------------------------------------------------


def test_login_required_get_redirects_to_sign_in(gclient: FlaskClient) -> None:
    resp = gclient.get("/members?tab=2")
    assert resp.status_code == 302
    loc = urlsplit(resp.headers["Location"])
    assert loc.path == "/auth/login"
    assert parse_qs(loc.query) == {"next": ["/members?tab=2"]}


def test_login_required_non_get_is_401(gclient: FlaskClient) -> None:
    assert gclient.post("/members").status_code == 401


def test_login_required_signed_in(gclient: FlaskClient, portal: FakePortal) -> None:
    _signed_in(gclient, portal)
    assert gclient.get("/members").status_code == 200
    assert gclient.post("/members").status_code == 200


def test_login_required_after_eight_hours(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    clock.advance(8 * 3600)
    assert gclient.get("/members").status_code == 302


# --- @entitled(key) ---------------------------------------------------------------------


def test_entitled_signed_out_redirects(gclient: FlaskClient) -> None:
    assert gclient.get("/editor").status_code == 302


@pytest.mark.parametrize("value", [None, False, "yes", 1, "true"])
def test_entitled_refuses_anything_but_true(
    gclient: FlaskClient, portal: FakePortal, value: Any
) -> None:
    ents: dict[str, Any] = {"access": True}
    if value is not None:
        ents["edit_all_songs"] = value
    _signed_in(gclient, portal, entitlements=ents)
    assert gclient.get("/editor").status_code == 403


def test_entitled_true(gclient: FlaskClient, portal: FakePortal) -> None:
    _signed_in(gclient, portal, entitlements={"access": True, "edit_all_songs": True})
    assert gclient.get("/editor").status_code == 200


# --- entitlement(key, default) ------------------------------------------------------------


def test_entitlement_signed_out_is_default(gclient: FlaskClient) -> None:
    assert gclient.get("/limits").get_json() == {"streams": 0, "edit": False, "plan": "free"}


def test_entitlement_missing_key_is_default(gclient: FlaskClient, portal: FakePortal) -> None:
    _signed_in(gclient, portal, entitlements={"access": True})
    assert gclient.get("/limits").get_json() == {"streams": 0, "edit": False, "plan": "free"}


def test_entitlement_present(gclient: FlaskClient, portal: FakePortal) -> None:
    ents = {"access": True, "streams": 5, "edit_all_songs": True, "plan": "pro"}
    _signed_in(gclient, portal, entitlements=ents)
    assert gclient.get("/limits").get_json() == {"streams": 5, "edit": True, "plan": "pro"}


@pytest.mark.parametrize(
    "ents",
    [
        {"streams": True, "edit_all_songs": 1, "plan": 3},
        {"streams": "5", "edit_all_songs": "true", "plan": None},
        {"streams": 5.0, "edit_all_songs": None, "plan": ["pro"]},
    ],
)
def test_entitlement_wrong_type_is_default(
    gclient: FlaskClient, portal: FakePortal, ents: dict[str, Any]
) -> None:
    _signed_in(gclient, portal, entitlements={"access": True, **ents})
    assert gclient.get("/limits").get_json() == {"streams": 0, "edit": False, "plan": "free"}


def test_entitlement_requires_a_default() -> None:
    with pytest.raises(TypeError):
        entitlement("streams")  # type: ignore[call-arg]


# --- current_user ------------------------------------------------------------------------


def test_current_user_fields(gapp: Flask, portal: FakePortal) -> None:
    client = gapp.test_client()
    _signed_in(client, portal)
    with gapp.test_request_context():
        assert current_user() is None  # fresh request: no cookie
    with client:
        client.get("/pub")
        user = current_user()
        assert user is not None
        assert (user.sub, user.sid, user.name, user.email) == (
            "usr_test1",
            "sid_test1",
            "Test User",
            "test@example.com",
        )
        assert dict(user.entitlements) == {"access": True, "streams": 3}
        with pytest.raises((TypeError, AttributeError)):
            user.entitlements["streams"] = 99  # type: ignore[index]


def test_current_user_in_templates(gapp: Flask, portal: FakePortal) -> None:
    client = gapp.test_client()
    with client:
        client.get("/pub")
        assert render_template_string("{{ current_user() is none }}") == "True"
        _signed_in(client, portal)
        client.get("/pub")
        assert render_template_string("{{ current_user().name }}") == "Test User"


# --- re-check (D-025) ---------------------------------------------------------------------


def test_no_recheck_before_five_minutes(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    assert RECHECK_INTERVAL.total_seconds() == 5 * MIN
    _signed_in(gclient, portal)
    clock.advance(5 * MIN - 1)
    gclient.get("/members")
    assert portal.api_calls == []


def test_recheck_after_five_minutes_with_sid(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    clock.advance(5 * MIN)
    assert gclient.get("/members").status_code == 200
    assert portal.api_calls == [{"sub": "usr_test1", "sid": "sid_test1"}]
    gclient.get("/members")
    assert len(portal.api_calls) == 1  # next check is 5 minutes after this one
    clock.advance(5 * MIN)
    gclient.get("/members")
    assert len(portal.api_calls) == 2


def test_recheck_on_public_pages_too(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    portal.has_access = False
    clock.advance(5 * MIN)
    assert gclient.get("/pub").get_json() == {"sub": None}


def test_recheck_updates_entitlements(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal, entitlements={"access": True, "edit_all_songs": True})
    assert gclient.get("/editor").status_code == 200
    portal.entitlements = {"access": True, "streams": 7}  # edit_all_songs revoked/retired
    clock.advance(5 * MIN)
    assert gclient.get("/editor").status_code == 403
    assert gclient.get("/limits").get_json()["streams"] == 7
    assert _user(gclient)["entitlements"] == {"access": True, "streams": 7}


def test_revocation_on_recheck_ends_session(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    portal.has_access = False
    clock.advance(5 * MIN)
    assert gclient.get("/members").status_code == 302
    assert _user(gclient) is None


def test_portal_sign_out_ends_session(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    portal.session_active = False
    clock.advance(5 * MIN)
    assert gclient.get("/members").status_code == 302
    assert _user(gclient) is None


@pytest.mark.parametrize(
    "body",
    [
        {"has_access": True, "entitlements": {"access": True}},  # no session_active
        {"has_access": "yes", "session_active": True, "entitlements": {"access": True}},
        {"session_active": True, "entitlements": {"access": True}},  # no has_access
    ],
)
def test_unclear_answer_is_a_refusal(
    gclient: FlaskClient, portal: FakePortal, clock: Clock, body: dict[str, Any]
) -> None:
    _signed_in(gclient, portal)
    portal.api_body = body
    clock.advance(5 * MIN)
    assert gclient.get("/members").status_code == 302
    assert _user(gclient) is None


def test_unknown_user_ends_session(gclient: FlaskClient, portal: FakePortal, clock: Clock) -> None:
    _signed_in(gclient, portal)
    portal.api_status = 404
    clock.advance(5 * MIN)
    assert gclient.get("/members").status_code == 302


def test_no_silent_attempt_after_revocation(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    portal.has_access = False
    clock.advance(5 * MIN)
    assert gclient.get("/pub-silent").status_code == 200


@pytest.mark.parametrize("failure", ["unreachable", "server_error", "malformed"])
def test_outage_keeps_session_within_grace(
    gclient: FlaskClient, portal: FakePortal, clock: Clock, failure: str
) -> None:
    assert OUTAGE_GRACE.total_seconds() == 15 * MIN
    _signed_in(gclient, portal)
    if failure == "unreachable":
        portal.unreachable = True
    elif failure == "server_error":
        portal.api_status = 500
    else:
        portal.api_body = {"has_access": True, "session_active": True, "entitlements": "x"}
    clock.advance(15 * MIN - 1)
    assert gclient.get("/members").status_code == 200
    assert len(portal.api_calls) == 1
    clock.advance(1)
    assert gclient.get("/members").status_code == 302
    assert _user(gclient) is None


def test_outage_retries_at_most_once_a_minute(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    portal.unreachable = True
    clock.advance(5 * MIN)
    gclient.get("/members")
    gclient.get("/members")
    assert len(portal.api_calls) == 1
    clock.advance(MIN)
    gclient.get("/members")
    assert len(portal.api_calls) == 2


def test_recovery_resets_grace(gclient: FlaskClient, portal: FakePortal, clock: Clock) -> None:
    _signed_in(gclient, portal)
    portal.unreachable = True
    clock.advance(10 * MIN)
    assert gclient.get("/members").status_code == 200
    portal.unreachable = False
    clock.advance(MIN)
    assert gclient.get("/members").status_code == 200  # good check at 11 min
    portal.unreachable = True
    clock.advance(14 * MIN)  # 25 min since sign-in, 14 since last good check
    assert gclient.get("/members").status_code == 200
    clock.advance(MIN)
    assert gclient.get("/members").status_code == 302


def test_forced_recheck_before_sensitive_action(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    clock.advance(MIN)
    assert gclient.post("/sensitive").status_code == 200
    assert len(portal.api_calls) == 1
    portal.has_access = False
    assert gclient.post("/sensitive").status_code == 401
    assert _user(gclient) is None


def test_forced_recheck_fails_closed_during_outage(
    gclient: FlaskClient, portal: FakePortal, clock: Clock
) -> None:
    _signed_in(gclient, portal)
    portal.unreachable = True
    assert gclient.post("/sensitive").status_code == 401
    assert _user(gclient) is not None  # outage ends the action, not the session


def test_recheck_never_logs_secrets(
    gclient: FlaskClient, portal: FakePortal, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    _signed_in(gclient, portal)
    portal.unreachable = True
    clock.advance(16 * MIN)
    gclient.get("/members")
    assert "test-client-secret-value" not in caplog.text
    assert "sid_test1" not in caplog.text
