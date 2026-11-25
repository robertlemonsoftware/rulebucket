"""Bucket logic: codes, players, slips and random draws (SQLAlchemy Core, no Flask).

Every change to a bucket bumps `buckets.rev`, so the host screen and the phones can
poll cheaply and skip unchanged state (D-003). Writes that check a limit first run in
one BEGIN IMMEDIATE transaction, so two requests at once can't both squeeze in.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import Connection, Row, RowMapping, delete, func, insert, select, update

from app.db import transaction
from app.models import buckets, draws, players, saved_slips, slips

# --- limits (D-005) --------------------------------------------------------------------

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: easy to read aloud
CODE_LEN = 5
TITLE_MAX = 60
BODY_MAX = 280
NICKNAME_MAX = 16
MAX_LIVE_BUCKETS = 10  # per host
MAX_PLAYERS = 100  # per bucket, removed players included
MAX_SLIPS = 500  # per bucket
MAX_SLIPS_PER_PLAYER = 50
SUBMIT_COOLDOWN = timedelta(seconds=2)
BUCKET_TTL = timedelta(hours=24)
ARRIVALS_MAX = 12  # new slips sent to the host screen per poll
ROSTER_MAX = 40  # nicknames sent to the host screen
SAVED_MAX = 200  # saved slips per user (D-010)

# Kinds of slip, in display order. Tag colors come from the `ui.tag` statuses.
KINDS: dict[str, str] = {
    "rule": "Rule",
    "consequence": "Consequence",
    "question": "Question",
    "dare": "Dare",
    "other": "Other",
}
KIND_TAGS: dict[str, str] = {
    "rule": "accent",
    "consequence": "danger",
    "question": "success",
    "dare": "warning",
    "other": "neutral",
}
DEFAULT_KIND = "rule"
ALL_KINDS = ",".join(KINDS)  # buckets.kinds default: every kind on (D-009)
DEFAULT_TITLE = "Rule Bucket"
DEFAULT_SHOW_AUTHORS = False  # slips are anonymous unless the host turns names on (D-007)


def now() -> datetime:
    """Current UTC time. Tests replace this module attribute."""
    return datetime.now(UTC).replace(microsecond=0)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# --- input cleaning --------------------------------------------------------------------

_SPACES = re.compile(r"\s+")


def _clean(raw: object, limit: int) -> str | None:
    """One line of text: control characters dropped, whitespace runs collapsed, trimmed.
    None if blank or longer than `limit`."""
    if not isinstance(raw, str):
        return None
    text = "".join(
        " " if ch in "\r\n\t" else ch
        for ch in unicodedata.normalize("NFC", raw)
        if ch in "\r\n\t" or unicodedata.category(ch)[0] != "C"
    )
    text = _SPACES.sub(" ", text).strip()
    return text if 0 < len(text) <= limit else None


def clean_title(raw: object) -> str | None:
    if isinstance(raw, str) and not raw.strip():
        return DEFAULT_TITLE
    return _clean(raw, TITLE_MAX)


def clean_body(raw: object) -> str | None:
    return _clean(raw, BODY_MAX)


def clean_nickname(raw: object) -> str | None:
    return _clean(raw, NICKNAME_MAX)


def clean_kind(raw: object) -> str | None:
    return raw if isinstance(raw, str) and raw in KINDS else None


def parse_kinds(raw: object) -> tuple[str, ...]:
    """Enabled kinds from `buckets.kinds` ("rule,dare"), in display order. Unknown names
    are dropped; nothing left means every kind (never lock players out by accident)."""
    wanted = set(raw.split(",")) if isinstance(raw, str) else set()
    picked = tuple(k for k in KINDS if k in wanted)
    return picked or tuple(KINDS)


def clean_kinds(raw: Sequence[object]) -> tuple[str, ...] | None:
    """Kinds ticked in the settings form, in display order; None if none are."""
    picked = tuple(k for k in KINDS if k in raw)
    return picked or None


def normalize_code(raw: object) -> str | None:
    """Upper-cased join code, or None if it can't be one (wrong length or letters)."""
    if not isinstance(raw, str):
        return None
    code = raw.strip().upper().replace(" ", "").replace("-", "")
    if len(code) != CODE_LEN or any(ch not in CODE_ALPHABET for ch in code):
        return None
    return code


# --- buckets ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Bucket:
    id: int
    code: str
    host_sub: str
    title: str
    status: str
    accepting: bool
    replace_draws: bool
    show_authors: bool
    kinds: tuple[str, ...]  # kinds players may add; slips already in stay drawable
    rev: int
    current_draw_id: int | None
    created_at: str
    expires_at: str
    ended_at: str | None

    @classmethod
    def from_row(cls, row: Row[Any]) -> Bucket:
        m = row._mapping
        return cls(
            id=int(m["id"]),
            code=str(m["code"]),
            host_sub=str(m["host_sub"]),
            title=str(m["title"]),
            status=str(m["status"]),
            accepting=bool(m["accepting"]),
            replace_draws=bool(m["replace_draws"]),
            show_authors=bool(m["show_authors"]),
            kinds=parse_kinds(m["kinds"]),
            rev=int(m["rev"]),
            current_draw_id=m["current_draw_id"],
            created_at=str(m["created_at"]),
            expires_at=str(m["expires_at"]),
            ended_at=m["ended_at"],
        )

    @property
    def is_live(self) -> bool:
        """Live and not past its 24 hours: players may join and the host may draw."""
        return self.status == "live" and iso(now()) < self.expires_at

    @property
    def is_open(self) -> bool:
        """Live and taking new slips."""
        return self.is_live and self.accepting


def _new_code(conn: Connection) -> str:
    for _ in range(20):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
        if conn.scalar(select(buckets.c.id).where(buckets.c.code == code)) is None:
            return code
    raise RuntimeError("could not find a free join code")  # 28.6M codes; never in practice


def count_live_buckets(conn: Connection, host_sub: str) -> int:
    query = (
        select(func.count())
        .select_from(buckets)
        .where(
            buckets.c.host_sub == host_sub,
            buckets.c.status == "live",
            buckets.c.expires_at > iso(now()),
        )
    )
    return int(conn.scalar(query) or 0)


def create_bucket(conn: Connection, host_sub: str, title: str) -> Bucket | None:
    """A new live bucket, or None when the host already has MAX_LIVE_BUCKETS."""
    with transaction(conn):
        if count_live_buckets(conn, host_sub) >= MAX_LIVE_BUCKETS:
            return None
        started = now()
        new_id = conn.execute(
            insert(buckets).values(
                code=_new_code(conn),
                host_sub=host_sub,
                title=title,
                show_authors=DEFAULT_SHOW_AUTHORS,
                created_at=iso(started),
                expires_at=iso(started + BUCKET_TTL),
            )
        ).inserted_primary_key
    bucket = get_bucket_by_id(conn, int(new_id[0]))  # type: ignore[index]
    if bucket is None:  # just inserted in this connection
        raise RuntimeError("new bucket not found")
    return bucket


def get_bucket(conn: Connection, code: object) -> Bucket | None:
    clean = normalize_code(code)
    if clean is None:
        return None
    row = conn.execute(select(buckets).where(buckets.c.code == clean)).first()
    return Bucket.from_row(row) if row else None


def get_bucket_by_id(conn: Connection, bucket_id: int) -> Bucket | None:
    row = conn.execute(select(buckets).where(buckets.c.id == bucket_id)).first()
    return Bucket.from_row(row) if row else None


def list_host_buckets(conn: Connection, host_sub: str) -> list[dict[str, Any]]:
    """The host's buckets, newest first, with slip counts."""
    in_count = (
        select(func.count())
        .select_from(slips)
        .where(slips.c.bucket_id == buckets.c.id, slips.c.state == "in")
        .scalar_subquery()
    )
    total = (
        select(func.count())
        .select_from(slips)
        .where(slips.c.bucket_id == buckets.c.id)
        .scalar_subquery()
    )
    rows = conn.execute(
        select(buckets, in_count.label("in_count"), total.label("total"))
        .where(buckets.c.host_sub == host_sub)
        .order_by(buckets.c.id.desc())
    ).all()
    return [
        {"bucket": Bucket.from_row(r), "in_count": int(r.in_count), "total": int(r.total)}
        for r in rows
    ]


def _bump(conn: Connection, bucket_id: int, **values: Any) -> None:
    conn.execute(
        update(buckets).where(buckets.c.id == bucket_id).values(rev=buckets.c.rev + 1, **values)
    )


def update_settings(
    conn: Connection,
    bucket: Bucket,
    *,
    title: str,
    accepting: bool,
    replace_draws: bool,
    show_authors: bool,
    kinds: Sequence[str] | None = None,
) -> None:
    values: dict[str, Any] = {}
    if kinds is not None:
        values["kinds"] = ",".join(parse_kinds(",".join(kinds)))
    _bump(
        conn,
        bucket.id,
        title=title,
        accepting=accepting,
        replace_draws=replace_draws,
        show_authors=show_authors,
        **values,
    )


def set_accepting(conn: Connection, bucket: Bucket, accepting: bool) -> None:
    _bump(conn, bucket.id, accepting=accepting)


def end_bucket(conn: Connection, bucket: Bucket) -> None:
    if bucket.status == "live":
        _bump(conn, bucket.id, status="ended", ended_at=iso(now()))


def delete_bucket(conn: Connection, bucket: Bucket) -> None:
    conn.execute(delete(buckets).where(buckets.c.id == bucket.id))


# --- players ---------------------------------------------------------------------------


def add_player(conn: Connection, bucket: Bucket, nickname: str, sub: str | None) -> int | None:
    """New player id, or None when the bucket has MAX_PLAYERS."""
    with transaction(conn):
        count = conn.scalar(
            select(func.count()).select_from(players).where(players.c.bucket_id == bucket.id)
        )
        if int(count or 0) >= MAX_PLAYERS:
            return None
        new_id = conn.execute(
            insert(players).values(
                bucket_id=bucket.id, nickname=nickname, sub=sub, joined_at=iso(now())
            )
        ).inserted_primary_key
        _bump(conn, bucket.id)
    return int(new_id[0])  # type: ignore[index]


def get_player(conn: Connection, bucket: Bucket, player_id: int) -> Row[Any] | None:
    """The player if they are in this bucket and haven't been removed."""
    return conn.execute(
        select(players).where(
            players.c.id == player_id,
            players.c.bucket_id == bucket.id,
            players.c.removed_at.is_(None),
        )
    ).first()


def rename_player(conn: Connection, bucket: Bucket, player_id: int, nickname: str) -> None:
    conn.execute(
        update(players)
        .where(players.c.id == player_id, players.c.bucket_id == bucket.id)
        .values(nickname=nickname)
    )
    _bump(conn, bucket.id)


def list_players(conn: Connection, bucket: Bucket) -> Sequence[Row[Any]]:
    slip_count = (
        select(func.count())
        .select_from(slips)
        .where(slips.c.player_id == players.c.id)
        .scalar_subquery()
    )
    return conn.execute(
        select(players, slip_count.label("slip_count"))
        .where(players.c.bucket_id == bucket.id, players.c.removed_at.is_(None))
        .order_by(players.c.id)
    ).all()


def remove_player(conn: Connection, bucket: Bucket, player_id: int) -> bool:
    """Remove a player and take their slips still in the bucket back out."""
    with transaction(conn):
        done = conn.execute(
            update(players)
            .where(
                players.c.id == player_id,
                players.c.bucket_id == bucket.id,
                players.c.removed_at.is_(None),
            )
            .values(removed_at=iso(now()))
        ).rowcount
        if not done:
            return False
        conn.execute(
            delete(slips).where(
                slips.c.bucket_id == bucket.id,
                slips.c.player_id == player_id,
                slips.c.state == "in",
            )
        )
        _bump(conn, bucket.id)
    return True


# --- slips -----------------------------------------------------------------------------


class AddResult(StrEnum):
    OK = "ok"
    CLOSED = "closed"
    BUCKET_FULL = "bucket_full"
    PLAYER_FULL = "player_full"
    TOO_FAST = "too_fast"
    KIND_OFF = "kind_off"


def add_slip(
    conn: Connection, bucket: Bucket, player: Row[Any], kind: str, body: str
) -> tuple[AddResult, int | None]:
    """Put a slip in the bucket. Returns the result and the new slip id."""
    with transaction(conn):
        fresh = get_bucket_by_id(conn, bucket.id)
        if fresh is None or not fresh.is_open:
            return AddResult.CLOSED, None
        if kind not in fresh.kinds:
            return AddResult.KIND_OFF, None
        total = conn.scalar(
            select(func.count()).select_from(slips).where(slips.c.bucket_id == bucket.id)
        )
        if int(total or 0) >= MAX_SLIPS:
            return AddResult.BUCKET_FULL, None
        mine = conn.execute(
            select(func.count(), func.max(slips.c.created_at)).where(slips.c.player_id == player.id)
        ).one()
        if int(mine[0] or 0) >= MAX_SLIPS_PER_PLAYER:
            return AddResult.PLAYER_FULL, None
        if mine[1] and now() - parse_iso(str(mine[1])) < SUBMIT_COOLDOWN:
            return AddResult.TOO_FAST, None
        new_id = conn.execute(
            insert(slips).values(
                bucket_id=bucket.id,
                player_id=player.id,
                author=player.nickname,
                kind=kind,
                body=body,
                created_at=iso(now()),
            )
        ).inserted_primary_key
        _bump(conn, bucket.id)
    return AddResult.OK, int(new_id[0])  # type: ignore[index]


def list_slips(conn: Connection, bucket: Bucket) -> Sequence[Row[Any]]:
    return conn.execute(
        select(slips).where(slips.c.bucket_id == bucket.id).order_by(slips.c.id.desc())
    ).all()


def delete_slip(conn: Connection, bucket: Bucket, slip_id: int) -> bool:
    with transaction(conn):
        done = conn.execute(
            delete(slips).where(slips.c.id == slip_id, slips.c.bucket_id == bucket.id)
        ).rowcount
        if done:
            current = _current_slip_id(conn, bucket)
            values: dict[str, Any] = {}
            if current is None and bucket.current_draw_id is not None:
                values["current_draw_id"] = None  # its draw row went with it
            _bump(conn, bucket.id, **values)
    return bool(done)


def put_back(conn: Connection, bucket: Bucket, slip_id: int) -> bool:
    """Return a drawn slip to the bucket; clears the reveal if it was showing."""
    with transaction(conn):
        done = conn.execute(
            update(slips)
            .where(slips.c.id == slip_id, slips.c.bucket_id == bucket.id)
            .values(state="in")
        ).rowcount
        if done:
            values: dict[str, Any] = {}
            if _current_slip_id(conn, bucket) == slip_id:
                values["current_draw_id"] = None
            _bump(conn, bucket.id, **values)
    return bool(done)


def refill(conn: Connection, bucket: Bucket) -> int:
    """Put every drawn slip back. Returns how many went back."""
    with transaction(conn):
        count = conn.execute(
            update(slips)
            .where(slips.c.bucket_id == bucket.id, slips.c.state == "out")
            .values(state="in")
        ).rowcount
        _bump(conn, bucket.id, current_draw_id=None)
    return int(count)


# --- draws -----------------------------------------------------------------------------


def draw(conn: Connection, bucket: Bucket, kind: str | None = None) -> dict[str, Any] | None:
    """Pick a random slip still in the bucket (of `kind`, if given). None if there's none.

    Without replacement (the default) the slip leaves the bucket; with `replace_draws`
    it stays in and can come up again."""
    with transaction(conn):
        query = select(slips.c.id).where(slips.c.bucket_id == bucket.id, slips.c.state == "in")
        if kind is not None:
            query = query.where(slips.c.kind == kind)
        candidates = conn.execute(query).scalars().all()
        if not candidates:
            return None
        slip_id = secrets.choice(candidates)
        fresh = get_bucket_by_id(conn, bucket.id)
        if fresh is None:
            return None
        if not fresh.replace_draws:
            conn.execute(update(slips).where(slips.c.id == slip_id).values(state="out"))
        draw_id = conn.execute(
            insert(draws).values(bucket_id=bucket.id, slip_id=slip_id, drawn_at=iso(now()))
        ).inserted_primary_key[0]  # type: ignore[index]
        _bump(conn, bucket.id, current_draw_id=draw_id)
        fresh = get_bucket_by_id(conn, bucket.id)
    if fresh is None:  # deleted between the draw and this read
        return None
    return current_draw(conn, fresh)


def dismiss(conn: Connection, bucket: Bucket) -> None:
    """Hide the revealed slip (the screen goes back to the bucket)."""
    if bucket.current_draw_id is not None:
        _bump(conn, bucket.id, current_draw_id=None)


def _current_slip_id(conn: Connection, bucket: Bucket) -> int | None:
    if bucket.current_draw_id is None:
        return None
    value = conn.scalar(select(draws.c.slip_id).where(draws.c.id == bucket.current_draw_id))
    return int(value) if value is not None else None


def _draw_dict(m: RowMapping, number: int, show_authors: bool) -> dict[str, Any]:
    return {
        "draw_id": int(m["draw_id"]),
        "number": number,
        "slip_id": int(m["slip_id"]),
        "kind": m["kind"],
        "kind_label": KINDS.get(m["kind"], "Other"),
        "body": m["body"],
        "author": m["author"] if show_authors else None,
        "in_bucket": m["state"] == "in",
        "drawn_at": m["drawn_at"],
    }


def _draw_query() -> Any:
    return select(
        draws.c.id.label("draw_id"),
        draws.c.drawn_at,
        slips.c.id.label("slip_id"),
        slips.c.kind,
        slips.c.body,
        slips.c.author,
        slips.c.state,
    ).join(slips, slips.c.id == draws.c.slip_id)


def current_draw(conn: Connection, bucket: Bucket) -> dict[str, Any] | None:
    """The slip on screen now, or None."""
    if bucket.current_draw_id is None:
        return None
    row = conn.execute(_draw_query().where(draws.c.id == bucket.current_draw_id)).first()
    if row is None:
        return None
    number = conn.scalar(
        select(func.count())
        .select_from(draws)
        .where(draws.c.bucket_id == bucket.id, draws.c.id <= bucket.current_draw_id)
    )
    return _draw_dict(row._mapping, int(number or 0), bucket.show_authors)


def list_draws(conn: Connection, bucket: Bucket) -> list[dict[str, Any]]:
    """Every draw, newest first (the host always sees authors here)."""
    rows = conn.execute(
        _draw_query().where(draws.c.bucket_id == bucket.id).order_by(draws.c.id)
    ).all()
    history = [_draw_dict(r._mapping, i, True) for i, r in enumerate(rows, start=1)]
    return history[::-1]


# --- poll payloads ---------------------------------------------------------------------


def counts(conn: Connection, bucket: Bucket) -> dict[str, Any]:
    rows = conn.execute(
        select(slips.c.kind, slips.c.state, func.count())
        .where(slips.c.bucket_id == bucket.id)
        .group_by(slips.c.kind, slips.c.state)
    ).all()
    by_kind = dict.fromkeys(KINDS, 0)
    in_total = out_total = 0
    for kind, state, n in rows:
        if state == "in":
            in_total += n
            by_kind[kind] = by_kind.get(kind, 0) + n
        else:
            out_total += n
    player_count = conn.scalar(
        select(func.count())
        .select_from(players)
        .where(players.c.bucket_id == bucket.id, players.c.removed_at.is_(None))
    )
    return {
        "in": in_total,
        "out": out_total,
        "total": in_total + out_total,
        "players": int(player_count or 0),
        "by_kind": by_kind,
    }


def _status(bucket: Bucket) -> str:
    return "live" if bucket.is_live else "ended"


def stage_state(conn: Connection, bucket: Bucket, after_slip_id: int) -> dict[str, Any]:
    """Everything the host screen shows. Slip text is never sent here until drawn."""
    arrivals = conn.execute(
        select(slips.c.id, slips.c.kind, slips.c.author)
        .where(slips.c.bucket_id == bucket.id, slips.c.id > after_slip_id)
        .order_by(slips.c.id)
        .limit(ARRIVALS_MAX)
    ).all()
    last_id = conn.scalar(select(func.max(slips.c.id)).where(slips.c.bucket_id == bucket.id))
    roster = conn.execute(
        select(players.c.nickname)
        .where(players.c.bucket_id == bucket.id, players.c.removed_at.is_(None))
        .order_by(players.c.id.desc())
        .limit(ROSTER_MAX)
    ).scalars()
    return {
        "rev": bucket.rev,
        "status": _status(bucket),
        "title": bucket.title,
        "accepting": bucket.accepting,
        "replace_draws": bucket.replace_draws,
        "kinds": list(bucket.kinds),
        "counts": counts(conn, bucket),
        "players": list(roster),
        "arrivals": [
            {
                "id": r.id,
                "kind": r.kind,
                "kind_label": KINDS.get(r.kind, "Other"),
                "author": r.author if bucket.show_authors else None,
            }
            for r in arrivals
        ],
        "last_slip_id": int(last_id or 0),
        "current": current_draw(conn, bucket),
    }


def player_feed(conn: Connection, bucket: Bucket, player_id: int) -> dict[str, Any]:
    mine = conn.scalar(
        select(func.count()).select_from(slips).where(slips.c.player_id == player_id)
    )
    in_count = conn.scalar(
        select(func.count())
        .select_from(slips)
        .where(slips.c.bucket_id == bucket.id, slips.c.state == "in")
    )
    return {
        "rev": bucket.rev,
        "status": _status(bucket),
        "accepting": bucket.accepting,
        "open": bucket.is_open,
        "kinds": list(bucket.kinds),
        "in_count": int(in_count or 0),
        "mine": int(mine or 0),
        "current": current_draw(conn, bucket),
    }


# --- a player's own slips (D-010) ------------------------------------------------------


class EditResult(StrEnum):
    OK = "ok"
    CLOSED = "closed"  # the bucket has ended
    GONE = "gone"  # not this player's, or already deleted
    DRAWN = "drawn"  # out of the bucket: drawn slips stay as they were
    KIND_OFF = "kind_off"


def list_own_slips(conn: Connection, bucket: Bucket, player_id: int) -> list[dict[str, Any]]:
    """Everything this player wrote in `bucket`, newest first. Sent only to that player."""
    rows = conn.execute(
        select(slips.c.id, slips.c.kind, slips.c.body, slips.c.state)
        .where(slips.c.bucket_id == bucket.id, slips.c.player_id == player_id)
        .order_by(slips.c.id.desc())
    ).all()
    return [
        {
            "id": r.id,
            "kind": r.kind,
            "kind_label": KINDS.get(r.kind, "Other"),
            "body": r.body,
            "in": r.state == "in",
        }
        for r in rows
    ]


def _own_slip_in(
    conn: Connection, bucket: Bucket, player_id: int, slip_id: int
) -> tuple[EditResult, Bucket | None, Any]:
    fresh = get_bucket_by_id(conn, bucket.id)
    if fresh is None or not fresh.is_live:
        return EditResult.CLOSED, None, None
    row = conn.execute(
        select(slips.c.kind, slips.c.state).where(
            slips.c.id == slip_id,
            slips.c.bucket_id == bucket.id,
            slips.c.player_id == player_id,
        )
    ).one_or_none()
    if row is None:
        return EditResult.GONE, None, None
    if row.state != "in":
        return EditResult.DRAWN, None, None
    return EditResult.OK, fresh, row


def edit_own_slip(
    conn: Connection, bucket: Bucket, player_id: int, slip_id: int, kind: str, body: str
) -> EditResult:
    """Change a slip the player wrote, while it is still in the bucket. Allowed while the
    host has paused new slips; a kind the host turned off may only be kept, not chosen."""
    with transaction(conn):
        result, fresh, row = _own_slip_in(conn, bucket, player_id, slip_id)
        if result is not EditResult.OK or fresh is None or row is None:
            return result
        if kind != row.kind and kind not in fresh.kinds:
            return EditResult.KIND_OFF
        conn.execute(update(slips).where(slips.c.id == slip_id).values(kind=kind, body=body))
        _bump(conn, bucket.id)
    return EditResult.OK


def delete_own_slip(conn: Connection, bucket: Bucket, player_id: int, slip_id: int) -> EditResult:
    """Take back a slip the player wrote, while it is still in the bucket."""
    with transaction(conn):
        result, _fresh, _row = _own_slip_in(conn, bucket, player_id, slip_id)
        if result is not EditResult.OK:
            return result
        conn.execute(delete(slips).where(slips.c.id == slip_id))
        _bump(conn, bucket.id)
    return EditResult.OK


# --- saved slips: a signed-in user's list to reuse in later buckets (D-010) -------------


class SaveResult(StrEnum):
    OK = "ok"
    FULL = "full"


def list_saved(conn: Connection, sub: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        select(saved_slips.c.id, saved_slips.c.kind, saved_slips.c.body)
        .where(saved_slips.c.sub == sub)
        .order_by(saved_slips.c.saved_at.desc(), saved_slips.c.id.desc())
    ).all()
    return [
        {"id": r.id, "kind": r.kind, "kind_label": KINDS.get(r.kind, "Other"), "body": r.body}
        for r in rows
    ]


def save_slip(conn: Connection, sub: str, kind: str, body: str) -> SaveResult:
    """Add to the user's saved list. Saving the same text again moves it to the top and
    takes the new kind instead of making a copy."""
    with transaction(conn):
        stamp = iso(now())
        moved = conn.execute(
            update(saved_slips)
            .where(saved_slips.c.sub == sub, saved_slips.c.body == body)
            .values(kind=kind, saved_at=stamp)
        ).rowcount
        if moved:
            return SaveResult.OK
        total = conn.scalar(
            select(func.count()).select_from(saved_slips).where(saved_slips.c.sub == sub)
        )
        if int(total or 0) >= SAVED_MAX:
            return SaveResult.FULL
        conn.execute(insert(saved_slips).values(sub=sub, kind=kind, body=body, saved_at=stamp))
    return SaveResult.OK


def delete_saved(conn: Connection, sub: str, saved_id: int) -> bool:
    with transaction(conn):
        done = conn.execute(
            delete(saved_slips).where(saved_slips.c.id == saved_id, saved_slips.c.sub == sub)
        ).rowcount
    return bool(done)
