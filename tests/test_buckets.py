"""Rule Bucket: the service rules and the host and player routes."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import Connection

from app import create_app, db
from app.buckets import players as seats
from app.buckets import service as svc
from tests.fake_portal import FakePortal, sign_in

T0 = datetime(2026, 11, 24, 20, 0, tzinfo=UTC)


class Clock:
    """svc.now(), moving 3 s per call so the submit cooldown never trips by accident."""

    def __init__(self) -> None:
        self.t = T0
        self.step = timedelta(seconds=3)

    def __call__(self) -> datetime:
        self.t += self.step
        return self.t


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr(svc, "now", c)
    return c


@pytest.fixture
def conn(valid_env: dict[str, str]) -> Iterator[Connection]:
    db.upgrade(valid_env["DATABASE_PATH"], quiet=True)
    with db.connect(valid_env["DATABASE_PATH"]) as c:
        yield c


def _bucket(conn: Connection, sub: str = "usr_host") -> svc.Bucket:
    b = svc.create_bucket(conn, sub, "Game night")
    assert b is not None
    return b


def _fresh(conn: Connection, b: svc.Bucket) -> svc.Bucket:
    got = svc.get_bucket_by_id(conn, b.id)
    assert got is not None
    return got


def _player(conn: Connection, b: svc.Bucket, name: str = "Alex") -> Any:
    pid = svc.add_player(conn, b, name, None)
    assert pid is not None
    return svc.get_player(conn, b, pid)


def _slip(conn: Connection, b: svc.Bucket, player: Any, body: str, kind: str = "rule") -> int:
    result, slip_id = svc.add_slip(conn, _fresh(conn, b), player, kind, body)
    assert result is svc.AddResult.OK
    assert slip_id is not None
    return slip_id


# --- cleaning ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("abcde", "ABCDE"),
        (" ab cde ", "ABCDE"),
        ("AB-CDE", "ABCDE"),
        ("ABCD", None),
        ("ABCD0", None),
    ],
)
def test_normalize_code(raw: str, code: str | None) -> None:
    assert svc.normalize_code(raw) == code


def test_clean_body_collapses_whitespace_and_drops_controls() -> None:
    assert svc.clean_body("  drink\n\ttwice\x00 ") == "drink twice"
    assert svc.clean_body("   ") is None
    assert svc.clean_body("x" * (svc.BODY_MAX + 1)) is None
    assert svc.clean_body(None) is None


def test_clean_title_defaults_when_blank() -> None:
    assert svc.clean_title("") == svc.DEFAULT_TITLE
    assert svc.clean_title("x" * (svc.TITLE_MAX + 1)) is None


def test_clean_kind_is_an_allow_list() -> None:
    assert svc.clean_kind("dare") == "dare"
    assert svc.clean_kind("DROP TABLE") is None


# --- service ---------------------------------------------------------------------------


def test_new_bucket_is_live_with_a_readable_code(conn: Connection) -> None:
    b = _bucket(conn)
    assert len(b.code) == svc.CODE_LEN and set(b.code) <= set(svc.CODE_ALPHABET)
    assert b.is_live and b.is_open
    assert svc.get_bucket(conn, b.code.lower()) == b


def test_bucket_expires_after_a_day(conn: Connection, clock: Clock) -> None:
    b = _bucket(conn)
    clock.t += svc.BUCKET_TTL
    assert not b.is_live


def test_live_bucket_limit_per_host(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "MAX_LIVE_BUCKETS", 2)
    first = _bucket(conn)
    _bucket(conn)
    assert svc.create_bucket(conn, "usr_host", "x") is None
    assert svc.create_bucket(conn, "usr_other", "x") is not None
    svc.end_bucket(conn, first)
    assert svc.create_bucket(conn, "usr_host", "x") is not None


def test_add_slip_refused_when_paused_or_ended(conn: Connection) -> None:
    b = _bucket(conn)
    p = _player(conn, b)
    svc.set_accepting(conn, b, False)
    assert svc.add_slip(conn, b, p, "rule", "x")[0] is svc.AddResult.CLOSED
    svc.set_accepting(conn, b, True)
    svc.end_bucket(conn, b)
    assert svc.add_slip(conn, b, p, "rule", "x")[0] is svc.AddResult.CLOSED


def test_add_slip_cooldown(conn: Connection, clock: Clock) -> None:
    b = _bucket(conn)
    p = _player(conn, b)
    clock.step = timedelta(0)
    assert svc.add_slip(conn, b, p, "rule", "one")[0] is svc.AddResult.OK
    assert svc.add_slip(conn, b, p, "rule", "two")[0] is svc.AddResult.TOO_FAST
    clock.t += svc.SUBMIT_COOLDOWN
    assert svc.add_slip(conn, b, p, "rule", "two")[0] is svc.AddResult.OK


def test_slip_limits(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "MAX_SLIPS_PER_PLAYER", 1)
    monkeypatch.setattr(svc, "MAX_SLIPS", 2)
    b = _bucket(conn)
    alex, sam, kim = _player(conn, b), _player(conn, b, "Sam"), _player(conn, b, "Kim")
    _slip(conn, b, alex, "a")
    assert svc.add_slip(conn, b, alex, "rule", "b")[0] is svc.AddResult.PLAYER_FULL
    _slip(conn, b, sam, "c")
    assert svc.add_slip(conn, b, kim, "rule", "d")[0] is svc.AddResult.BUCKET_FULL


def test_player_limit(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "MAX_PLAYERS", 1)
    b = _bucket(conn)
    _player(conn, b)
    assert svc.add_player(conn, b, "Sam", None) is None


def test_draw_without_replacement_empties_the_bucket(conn: Connection) -> None:
    b = _bucket(conn)
    p = _player(conn, b)
    bodies = {_slip(conn, b, p, f"slip {i}"): f"slip {i}" for i in range(3)}
    seen = []
    for number in (1, 2, 3):
        d = svc.draw(conn, _fresh(conn, b))
        assert d is not None and d["number"] == number and not d["in_bucket"]
        assert d["body"] == bodies[d["slip_id"]]
        seen.append(d["slip_id"])
    assert sorted(seen) == sorted(bodies)
    assert svc.draw(conn, _fresh(conn, b)) is None
    assert svc.counts(conn, b)["in"] == 0


def test_draw_with_replacement_keeps_the_slip(conn: Connection) -> None:
    b = _bucket(conn)
    svc.update_settings(
        conn, b, title=b.title, accepting=True, replace_draws=True, show_authors=True
    )
    _slip(conn, b, _player(conn, b), "only one")
    for _ in range(3):
        d = svc.draw(conn, _fresh(conn, b))
        assert d is not None and d["body"] == "only one" and d["in_bucket"]


def test_draw_by_kind(conn: Connection) -> None:
    b = _bucket(conn)
    p = _player(conn, b)
    _slip(conn, b, p, "a rule")
    _slip(conn, b, p, "a dare", "dare")
    d = svc.draw(conn, _fresh(conn, b), "dare")
    assert d is not None and d["body"] == "a dare"
    assert svc.draw(conn, _fresh(conn, b), "dare") is None
    assert svc.draw(conn, _fresh(conn, b), "question") is None


def test_slips_are_anonymous_by_default(conn: Connection) -> None:
    b = _bucket(conn)
    assert b.show_authors is False
    _slip(conn, b, _player(conn, b), "secret")
    assert svc.stage_state(conn, _fresh(conn, b), 0)["arrivals"][0]["author"] is None
    d = svc.draw(conn, _fresh(conn, b))
    assert d is not None and d["author"] is None
    assert svc.list_draws(conn, _fresh(conn, b))[0]["author"] == "Alex"  # the host still sees


def test_host_can_show_authors(conn: Connection) -> None:
    b = _bucket(conn)
    svc.update_settings(
        conn, b, title=b.title, accepting=True, replace_draws=False, show_authors=True
    )
    _slip(conn, b, _player(conn, b), "signed")
    assert svc.stage_state(conn, _fresh(conn, b), 0)["arrivals"][0]["author"] == "Alex"
    d = svc.draw(conn, _fresh(conn, b))
    assert d is not None and d["author"] == "Alex"


def test_put_back_refill_dismiss(conn: Connection) -> None:
    b = _bucket(conn)
    p = _player(conn, b)
    _slip(conn, b, p, "a")
    _slip(conn, b, p, "b")
    d = svc.draw(conn, _fresh(conn, b))
    assert d is not None
    assert svc.put_back(conn, _fresh(conn, b), d["slip_id"])
    assert _fresh(conn, b).current_draw_id is None  # the reveal closes
    assert svc.counts(conn, b)["in"] == 2
    svc.draw(conn, _fresh(conn, b))
    svc.draw(conn, _fresh(conn, b))
    svc.dismiss(conn, _fresh(conn, b))
    assert svc.current_draw(conn, _fresh(conn, b)) is None
    assert svc.refill(conn, _fresh(conn, b)) == 2
    assert svc.counts(conn, b)["in"] == 2


def test_deleting_the_drawn_slip_clears_the_reveal(conn: Connection) -> None:
    b = _bucket(conn)
    _slip(conn, b, _player(conn, b), "a")
    d = svc.draw(conn, _fresh(conn, b))
    assert d is not None
    assert svc.delete_slip(conn, _fresh(conn, b), d["slip_id"])
    assert _fresh(conn, b).current_draw_id is None


def test_remove_player_takes_their_undrawn_slips(conn: Connection) -> None:
    b = _bucket(conn)
    troll, alex = _player(conn, b, "Troll"), _player(conn, b)
    _slip(conn, b, troll, "spam")
    _slip(conn, b, alex, "fine")
    assert svc.remove_player(conn, b, troll.id)
    assert svc.get_player(conn, b, troll.id) is None
    assert [s.body for s in svc.list_slips(conn, b)] == ["fine"]
    assert not svc.remove_player(conn, b, troll.id)


def test_every_change_bumps_rev(conn: Connection) -> None:
    b = _bucket(conn)
    revs = [b.rev]
    p = _player(conn, b)
    revs.append(_fresh(conn, b).rev)
    _slip(conn, b, p, "a")
    revs.append(_fresh(conn, b).rev)
    svc.draw(conn, _fresh(conn, b))
    revs.append(_fresh(conn, b).rev)
    assert revs == sorted(set(revs))


def test_stage_state_never_sends_undrawn_text(conn: Connection) -> None:
    b = _bucket(conn)
    p = _player(conn, b)
    _slip(conn, b, p, "TOP SECRET")
    state = svc.stage_state(conn, _fresh(conn, b), 0)
    assert "TOP SECRET" not in repr(state)
    assert state["arrivals"][0]["author"] is None  # anonymous by default
    assert state["counts"]["by_kind"]["rule"] == 1
    assert svc.stage_state(conn, _fresh(conn, b), state["last_slip_id"])["arrivals"] == []


# --- player session ---------------------------------------------------------------------


def test_seat_expires_after_12_hours(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(seats, "clock", lambda: 1000.0)
    with app.test_request_context():
        seats.remember("ABCDE", 7)
        assert seats.player_id("ABCDE") == 7
        monkeypatch.setattr(seats, "clock", lambda: 1000.0 + seats.ENTRY_LIFETIME)
        assert seats.player_id("ABCDE") is None


def test_seat_keeps_only_the_newest_buckets(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    with app.test_request_context():
        for i in range(seats.MAX_ENTRIES + 2):
            monkeypatch.setattr(seats, "clock", lambda i=i: 1000.0 + i)
            seats.remember(f"C{i}", i)
        assert seats.player_id("C0") is None
        assert seats.player_id(f"C{seats.MAX_ENTRIES + 1}") == seats.MAX_ENTRIES + 1


# --- routes -----------------------------------------------------------------------------

JSON = {"Accept": "application/json"}


def _host(client: FlaskClient, portal: FakePortal, sub: str = "usr_test1") -> str:
    """Sign in, start a bucket, return its code."""
    assert sign_in(client, portal, sub=sub).status_code == 302
    resp = client.post("/buckets", data={"title": "Party"})
    assert resp.status_code == 303
    return str(resp.headers["Location"]).rsplit("/", 1)[-1]


def _join(app: Flask, code: str, name: str = "Alex") -> FlaskClient:
    guest = app.test_client()
    resp = guest.post(f"/j/{code}", data={"nickname": name})
    assert resp.status_code == 303 and resp.headers["Location"] == f"/p/{code}"
    return guest


def test_hosting_needs_sign_in(client: FlaskClient) -> None:
    assert client.post("/buckets", data={"title": "x"}).status_code == 401
    assert client.get("/buckets/ABCDE").headers["Location"].startswith("/auth/login")


def test_host_stage_shows_code_and_qr(client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    html = client.get(f"/buckets/{code}").get_data(as_text=True)
    assert code in html and 'class="qr"' in html
    assert f"/j/{code}" in html


def test_join_base_url_is_used_for_the_qr(valid_env: dict[str, str], portal: FakePortal) -> None:
    db.upgrade(valid_env["DATABASE_PATH"], quiet=True)
    app = create_app(
        {
            **valid_env,
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "JOIN_BASE_URL": "http://192.168.1.20:5003",
        }
    )
    client = app.test_client()
    code = _host(client, portal)
    assert f"http://192.168.1.20:5003/j/{code}" in client.get(f"/buckets/{code}").get_data(
        as_text=True
    )


@pytest.mark.parametrize(("hops", "scheme"), [("1", "https"), ("0", "http")])
def test_join_link_scheme_behind_nginx(
    valid_env: dict[str, str], portal: FakePortal, hops: str, scheme: str
) -> None:
    # D-011: nginx terminates TLS and sends X-Forwarded-Proto; with PROXY_FIX_HOPS=1 the
    # QR code says https. Without it the header is ignored (a client can't pick the scheme).
    db.upgrade(valid_env["DATABASE_PATH"], quiet=True)
    app = create_app(
        {**valid_env, "TESTING": True, "WTF_CSRF_ENABLED": False, "PROXY_FIX_HOPS": hops}
    )
    client = app.test_client()
    code = _host(client, portal)
    html = client.get(
        f"/buckets/{code}",
        headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.9"},
    ).get_data(as_text=True)
    assert f'href="{scheme}://localhost/j/{code}"' in html


def test_other_users_cannot_see_a_bucket(
    app: Flask, client: FlaskClient, portal: FakePortal
) -> None:
    code = _host(client, portal)
    other = app.test_client()
    sign_in(other, portal, sub="usr_other")
    for url in (f"/buckets/{code}", f"/buckets/{code}/manage", f"/buckets/{code}/state"):
        assert other.get(url).status_code == 404
    assert other.post(f"/buckets/{code}/draw").status_code == 404


def test_full_round(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    guest = _join(app, code)
    assert "Drop it in the bucket" in guest.get(f"/p/{code}").get_data(as_text=True)

    resp = guest.post(f"/p/{code}/slips", data={"kind": "dare", "body": "Sing"}, headers=JSON)
    assert resp.status_code == 200 and resp.get_json()["feed"]["in_count"] == 1

    state = client.get(f"/buckets/{code}/state?after=0").get_json()
    assert state["arrivals"] == [
        {"id": state["last_slip_id"], "kind": "dare", "kind_label": "Dare", "author": None}
    ]
    again = client.get(f"/buckets/{code}/state?rev={state['rev']}").get_json()
    assert again == {"rev": state["rev"], "unchanged": True}
    assert "no-store" in client.get(f"/buckets/{code}/state").headers["Cache-Control"]

    drawn = client.post(f"/buckets/{code}/draw", headers=JSON).get_json()["draw"]
    assert drawn["body"] == "Sing" and drawn["kind_label"] == "Dare" and drawn["author"] is None
    feed = guest.get(f"/p/{code}/feed").get_json()
    assert feed["current"]["body"] == "Sing" and feed["in_count"] == 0

    empty = client.post(f"/buckets/{code}/draw", headers=JSON)
    assert empty.status_code == 409 and "No slips" in empty.get_json()["error"]


def test_draw_rejects_unknown_kind(client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    assert client.post(f"/buckets/{code}/draw", data={"kind": "x"}).status_code == 400


def test_signed_in_player_is_linked(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    html = client.get(f"/j/{code}").get_data(as_text=True)
    assert 'value="Test"' in html  # first name suggested
    client.post(f"/j/{code}", data={"nickname": "Rob"})
    manage = client.get(f"/buckets/{code}/manage").get_data(as_text=True)
    assert "Rob" in manage and "signed in" in manage


def test_enter_code(client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    assert client.get(f"/join?code={code.lower()}").headers["Location"] == f"/j/{code}"
    assert "No bucket has that code" in client.get("/join?code=ZZZZZ").get_data(as_text=True)
    assert client.get("/j/ZZZZZ").status_code == 404


def test_bad_nickname(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    resp = app.test_client().post(f"/j/{code}", data={"nickname": "   "})
    assert resp.status_code == 400 and "Pick a name" in resp.get_data(as_text=True)


def test_not_joined(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    stranger = app.test_client()
    assert stranger.get(f"/p/{code}").headers["Location"] == f"/j/{code}"
    resp = stranger.get(f"/p/{code}/feed")
    assert resp.status_code == 403 and resp.get_json()["rejoin"] == f"/j/{code}"
    assert stranger.post(f"/p/{code}/slips", data={"kind": "rule", "body": "x"}).status_code == 303


def test_removed_player_is_sent_back(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    guest = _join(app, code)
    state = client.get(f"/buckets/{code}/state").get_json()
    assert state["players"] == ["Alex"]
    manage = client.get(f"/buckets/{code}/manage").get_data(as_text=True)
    pid = manage.split("/players/")[1].split("/")[0]
    assert client.post(f"/buckets/{code}/players/{pid}/remove").status_code == 303
    assert guest.get(f"/p/{code}").headers["Location"] == f"/j/{code}"


def test_paused_and_ended(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    guest = _join(app, code)
    client.post(f"/buckets/{code}/accepting", data={"accepting": "0"})
    resp = guest.post(f"/p/{code}/slips", data={"kind": "rule", "body": "x"}, headers=JSON)
    assert resp.status_code == 409 and resp.get_json()["reason"] == "closed"
    client.post(f"/buckets/{code}/end")
    assert "This bucket has ended" in app.test_client().get(f"/j/{code}").get_data(as_text=True)
    assert client.post(f"/buckets/{code}/draw").status_code == 409


def test_manage_settings_and_delete(client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    client.post(
        f"/buckets/{code}/settings",
        data={"title": "Renamed", "accepting": "1", "replace_draws": "1", "kinds": list(svc.KINDS)},
    )
    state = client.get(f"/buckets/{code}/state").get_json()
    assert state["title"] == "Renamed" and state["replace_draws"] is True
    assert "Renamed" in client.get("/").get_data(as_text=True)
    assert client.post(f"/buckets/{code}/delete").status_code == 303
    assert client.get(f"/buckets/{code}").status_code == 404


def test_json_post_with_csrf_header(valid_env: dict[str, str], portal: FakePortal) -> None:
    """The scripts send the token in X-CSRFToken; without it the POST is refused."""
    db.upgrade(valid_env["DATABASE_PATH"], quiet=True)
    app = create_app({**valid_env, "TESTING": True})
    client = app.test_client()
    sign_in(client, portal)
    html = client.get("/").get_data(as_text=True)
    token = html.split('name="csrf_token" value="')[1].split('"')[0]
    resp = client.post("/buckets", data={"title": "x", "csrf_token": token})
    code = resp.headers["Location"].rsplit("/", 1)[-1]
    assert client.post(f"/buckets/{code}/dismiss", headers=JSON).status_code == 400
    ok = client.post(f"/buckets/{code}/dismiss", headers={**JSON, "X-CSRFToken": token})
    assert ok.status_code == 200


def test_every_page_starts_dark(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    """D-008: theme-default.js loads right after the vendored theme.js on every page."""
    code = _host(client, portal)
    guest = _join(app, code)
    pages = [
        client.get("/"),
        client.get(f"/buckets/{code}"),
        client.get(f"/buckets/{code}/manage"),
        guest.get(f"/p/{code}"),
        app.test_client().get("/join"),
        app.test_client().get("/no-such-page"),
    ]
    for resp in pages:
        html = resp.get_data(as_text=True)
        theme = html.index("/static/ui/theme.js")
        default = html.index("/static/js/theme-default.js")
        assert theme < default < html.index("<body"), resp.request.path


# --- enabled kinds (D-009) ---------------------------------------------------------------


def test_kinds_parse_and_clean() -> None:
    assert svc.parse_kinds("dare,rule") == ("rule", "dare")  # display order
    assert svc.parse_kinds("dare,nonsense") == ("dare",)
    assert svc.parse_kinds("") == tuple(svc.KINDS)  # never lock players out
    assert svc.clean_kinds(["question", "x"]) == ("question",)
    assert svc.clean_kinds([]) is None
    assert svc.ALL_KINDS == "rule,consequence,question,dare,other"  # = models/migration default


def test_new_bucket_takes_every_kind(conn: Connection) -> None:
    assert _bucket(conn).kinds == tuple(svc.KINDS)


def test_kind_turned_off_is_refused_but_old_slips_stay_drawable(conn: Connection) -> None:
    b = _bucket(conn)
    p = _player(conn, b)
    _slip(conn, b, p, "an old dare", "dare")
    svc.update_settings(
        conn,
        b,
        title=b.title,
        accepting=True,
        replace_draws=False,
        show_authors=False,
        kinds=["rule", "question"],
    )
    fresh = _fresh(conn, b)
    assert fresh.kinds == ("rule", "question")
    assert svc.add_slip(conn, fresh, p, "dare", "new dare")[0] is svc.AddResult.KIND_OFF
    assert svc.add_slip(conn, fresh, p, "rule", "a rule")[0] is svc.AddResult.OK
    assert svc.stage_state(conn, _fresh(conn, b), 0)["kinds"] == ["rule", "question"]
    assert svc.player_feed(conn, _fresh(conn, b), p.id)["kinds"] == ["rule", "question"]
    d = svc.draw(conn, _fresh(conn, b), "dare")
    assert d is not None and d["body"] == "an old dare"


def test_settings_save_kinds(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    base = {"title": "Party", "accepting": "1"}
    client.post(f"/buckets/{code}/settings", data={**base, "kinds": ["rule", "dare"]})
    assert client.get(f"/buckets/{code}/state").get_json()["kinds"] == ["rule", "dare"]
    manage = client.get(f"/buckets/{code}/manage").get_data(as_text=True)
    assert 'name="kinds" value="dare" checked' in manage
    assert 'name="kinds" value="question">' in manage

    resp = client.post(f"/buckets/{code}/settings", data=base, follow_redirects=True)
    assert "Keep at least one kind of slip turned on." in resp.get_data(as_text=True)
    assert client.get(f"/buckets/{code}/state").get_json()["kinds"] == ["rule", "dare"]

    guest = _join(app, code)
    html = guest.get(f"/p/{code}").get_data(as_text=True)
    assert 'value="question" disabled' in html and 'value="rule" checked' in html
    off = guest.post(f"/p/{code}/slips", data={"kind": "question", "body": "x"}, headers=JSON)
    assert off.status_code == 409 and off.get_json()["reason"] == "kind_off"
    ok = guest.post(f"/p/{code}/slips", data={"kind": "dare", "body": "x"}, headers=JSON)
    assert ok.status_code == 200 and ok.get_json()["feed"]["kinds"] == ["rule", "dare"]


def test_phone_defaults_to_first_enabled_kind(
    app: Flask, client: FlaskClient, portal: FakePortal
) -> None:
    code = _host(client, portal)
    client.post(f"/buckets/{code}/settings", data={"title": "Party", "kinds": ["question"]})
    html = _join(app, code).get(f"/p/{code}").get_data(as_text=True)
    assert 'value="question" checked' in html


# --- a player's own slips: edit and take back (D-010) ------------------------------------


def test_player_edits_and_takes_back_own_slips(conn: Connection) -> None:
    b = _bucket(conn)
    me, other = _player(conn, b), _player(conn, b, "Sam")
    mine = _slip(conn, b, me, "old text")
    theirs = _slip(conn, b, other, "not yours")
    rev = _fresh(conn, b).rev

    assert svc.edit_own_slip(conn, b, me.id, mine, "dare", "new text") is svc.EditResult.OK
    assert _fresh(conn, b).rev > rev
    assert svc.list_own_slips(conn, b, me.id) == [
        {"id": mine, "kind": "dare", "kind_label": "Dare", "body": "new text", "in": True}
    ]
    assert svc.edit_own_slip(conn, b, me.id, theirs, "rule", "x") is svc.EditResult.GONE
    assert svc.delete_own_slip(conn, b, me.id, theirs) is svc.EditResult.GONE

    svc.set_accepting(conn, _fresh(conn, b), False)  # paused: changes still allowed
    assert svc.edit_own_slip(conn, b, me.id, mine, "dare", "paused edit") is svc.EditResult.OK
    assert svc.delete_own_slip(conn, b, me.id, mine) is svc.EditResult.OK
    assert svc.list_own_slips(conn, b, me.id) == []
    assert svc.delete_own_slip(conn, b, me.id, mine) is svc.EditResult.GONE


def test_drawn_slips_and_ended_buckets_stay_as_they_are(conn: Connection) -> None:
    b = _bucket(conn)
    me = _player(conn, b)
    drawn = _slip(conn, b, me, "drawn one")
    assert svc.draw(conn, _fresh(conn, b)) is not None
    assert svc.edit_own_slip(conn, b, me.id, drawn, "rule", "x") is svc.EditResult.DRAWN
    assert svc.delete_own_slip(conn, b, me.id, drawn) is svc.EditResult.DRAWN
    assert svc.list_own_slips(conn, b, me.id)[0]["in"] is False

    kept = _slip(conn, b, me, "still in")
    svc.update_settings(
        conn,
        _fresh(conn, b),
        title=b.title,
        accepting=True,
        replace_draws=False,
        show_authors=False,
        kinds=["rule"],
    )
    assert svc.edit_own_slip(conn, b, me.id, kept, "dare", "x") is svc.EditResult.KIND_OFF
    svc.end_bucket(conn, _fresh(conn, b))
    assert svc.edit_own_slip(conn, b, me.id, kept, "rule", "x") is svc.EditResult.CLOSED


def test_my_slips_routes(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    code = _host(client, portal)
    me, other = _join(app, code), _join(app, code, "Sam")
    assert (
        me.post(f"/p/{code}/slips", data={"kind": "rule", "body": "mine"}, headers=JSON).status_code
        == 200
    )
    other.post(f"/p/{code}/slips", data={"kind": "dare", "body": "theirs"}, headers=JSON)

    got = me.get(f"/p/{code}/mine").get_json()
    assert [s["body"] for s in got["slips"]] == ["mine"]  # never another player's text
    assert got["live"] is True and got["feed"]["mine"] == 1
    sid = got["slips"][0]["id"]

    edited = me.post(f"/p/{code}/slips/{sid}", data={"kind": "question", "body": " changed "})
    assert edited.status_code == 200
    assert edited.get_json()["slips"][0] == {
        "id": sid,
        "kind": "question",
        "kind_label": "Question",
        "body": "changed",
        "in": True,
    }
    assert me.post(f"/p/{code}/slips/{sid}", data={"kind": "rule", "body": ""}).status_code == 400
    taken = other.post(f"/p/{code}/slips/{sid}/delete")
    assert taken.status_code == 409 and taken.get_json()["reason"] == "gone"

    gone = me.post(f"/p/{code}/slips/{sid}/delete").get_json()
    assert gone["slips"] == [] and gone["feed"]["in_count"] == 1

    stranger = app.test_client()
    assert stranger.get(f"/p/{code}/mine").status_code == 403
    assert stranger.post(f"/p/{code}/slips/{sid}/delete").status_code == 403


def test_play_page_has_my_slips_and_saved_sheets(
    app: Flask, client: FlaskClient, portal: FakePortal
) -> None:
    code = _host(client, portal)
    html = _join(app, code).get(f"/p/{code}").get_data(as_text=True)
    assert 'id="mine-sheet"' in html and 'id="saved-sheet"' in html
    assert "data-saved-url" not in html and "Kept on this device only." in html
    client.post(f"/j/{code}", data={"nickname": "Host"})
    signed = client.get(f"/p/{code}").get_data(as_text=True)
    assert 'data-saved-url="/saved"' in signed and "Kept with your account" in signed


# --- saved slips (D-010) -------------------------------------------------------------------


def test_saved_list_dedupes_and_caps(conn: Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "SAVED_MAX", 2)
    assert svc.save_slip(conn, "usr_a", "rule", "one") is svc.SaveResult.OK
    assert svc.save_slip(conn, "usr_a", "dare", "two") is svc.SaveResult.OK
    assert svc.save_slip(conn, "usr_a", "question", "one") is svc.SaveResult.OK  # moves up
    assert [(s["kind"], s["body"]) for s in svc.list_saved(conn, "usr_a")] == [
        ("question", "one"),
        ("dare", "two"),
    ]
    assert svc.save_slip(conn, "usr_a", "rule", "three") is svc.SaveResult.FULL
    assert svc.list_saved(conn, "usr_b") == []
    first = svc.list_saved(conn, "usr_a")[0]["id"]
    assert svc.delete_saved(conn, "usr_b", first) is False  # not theirs
    assert svc.delete_saved(conn, "usr_a", first) is True


def test_saved_routes_need_sign_in(app: Flask, client: FlaskClient, portal: FakePortal) -> None:
    guest = app.test_client()
    assert guest.post("/saved", data={"kind": "rule", "body": "x"}).status_code == 401
    assert guest.get("/saved").status_code in (302, 401)

    code = _host(client, portal)
    saved = client.post("/saved", data={"kind": "dare", "body": "keep me"}).get_json()["saved"]
    assert [s["body"] for s in saved] == ["keep me"]
    assert client.post("/saved", data={"kind": "nope", "body": "x"}).status_code == 400

    client.post(f"/j/{code}", data={"nickname": "Host"})
    resp = client.post(
        f"/p/{code}/slips",
        data={"kind": "rule", "body": "drop and keep", "save": "1"},
        headers=JSON,
    )
    assert resp.get_json()["saved"] is True
    bodies = [s["body"] for s in client.get("/saved").get_json()["saved"]]
    assert bodies == ["drop and keep", "keep me"]
    assert (
        client.post(f"/saved/{saved[0]['id']}/delete").get_json()["saved"][0]["body"]
        == "drop and keep"
    )

    # A guest's "save" tick is the browser's job: nothing lands in the table.
    g = _join(app, code, "Guest")
    assert (
        g.post(
            f"/p/{code}/slips", data={"kind": "rule", "body": "g", "save": "1"}, headers=JSON
        ).get_json()["saved"]
        is None
    )
