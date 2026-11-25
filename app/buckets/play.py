"""Player routes (blueprint "play"): join by code or QR, add slips, watch draws.

All `@public`: guests and signed-in users join the same way (D-002). A player is
recognised by the entry in their session (`app/buckets/players.py`) plus the
`players` row, which the host can remove.
"""

from typing import Any

from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask.typing import ResponseReturnValue
from sqlalchemy import Row

from app.auth.guards import current_user, login_required, public
from app.buckets import players as seats
from app.buckets import service as svc
from app.db import get_db

bp = Blueprint("play", __name__)

ADD_MESSAGES = {
    svc.AddResult.CLOSED: "The host isn't taking new slips right now.",
    svc.AddResult.BUCKET_FULL: f"The bucket is full ({svc.MAX_SLIPS} slips).",
    svc.AddResult.PLAYER_FULL: f"You've added the most slips allowed ({svc.MAX_SLIPS_PER_PLAYER}).",
    svc.AddResult.TOO_FAST: "Easy there. Wait a moment before the next one.",
    svc.AddResult.KIND_OFF: "The host turned that kind of slip off. Pick another.",
}

EDIT_MESSAGES = {
    svc.EditResult.CLOSED: "This bucket has ended.",
    svc.EditResult.GONE: "That slip isn't in the bucket any more.",
    svc.EditResult.DRAWN: "That slip has been drawn, so it can't change now.",
    svc.EditResult.KIND_OFF: "The host turned that kind of slip off. Pick another.",
}
SAVED_FULL = f"Your saved list is full ({svc.SAVED_MAX}). Delete some to save more."


def _not_in(found: svc.Bucket) -> ResponseReturnValue:
    rejoin = url_for("play.join", code=found.code)
    return _no_store({"error": "You're not in this bucket.", "rejoin": rejoin}, 403)


def _wants_json() -> bool:
    return request.accept_mimetypes.best_match(["text/html", "application/json"]) == (
        "application/json"
    )


def _no_store(payload: dict[str, Any], status: int = 200) -> ResponseReturnValue:
    resp = jsonify(payload)
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _bucket_or_404(code: str) -> svc.Bucket:
    bucket = svc.get_bucket(get_db(), code)
    if bucket is None:
        abort(404)
    return bucket


def _seat(bucket: svc.Bucket) -> Row[Any] | None:
    """This browser's player in `bucket`, or None (dropping a stale session entry)."""
    pid = seats.player_id(bucket.code)
    if pid is None:
        return None
    player = svc.get_player(get_db(), bucket, pid)
    if player is None:
        seats.forget(bucket.code)
    return player


def _suggested_nickname() -> str:
    user = current_user()
    if user is None or not user.name:
        return ""
    first = user.name.split()[0] if user.name.split() else ""
    return first[: svc.NICKNAME_MAX]


@bp.get("/join")
@public
def enter_code() -> ResponseReturnValue:
    raw = request.args.get("code")
    error = None
    if raw is not None:
        code = svc.normalize_code(raw)
        if code is not None and svc.get_bucket(get_db(), code) is not None:
            return redirect(url_for("play.join", code=code))
        error = "No bucket has that code. Check it with the host."
    return render_template(
        "play/enter_code.html",
        page_title="Join a bucket",
        error=error,
        value=raw or "",
        code_len=svc.CODE_LEN,
    )


@bp.get("/j/<code>")
@public
def join(code: str) -> ResponseReturnValue:
    bucket = _bucket_or_404(code)
    if bucket.code != code:  # lower case or spaces in a typed link
        return redirect(url_for("play.join", code=bucket.code))
    if _seat(bucket) is not None:
        return redirect(url_for("play.bucket", code=bucket.code))
    return render_template(
        "play/join.html",
        page_title=f"Join {bucket.title}",
        bucket=bucket,
        nickname=_suggested_nickname(),
        nickname_max=svc.NICKNAME_MAX,
        error=None,
    )


@bp.post("/j/<code>")
@public
def join_post(code: str) -> ResponseReturnValue:
    bucket = _bucket_or_404(code)
    if not bucket.is_live:
        return redirect(url_for("play.join", code=bucket.code), 303)
    existing = _seat(bucket)
    if existing is not None:
        return redirect(url_for("play.bucket", code=bucket.code), 303)
    nickname = svc.clean_nickname(request.form.get("nickname", ""))
    if nickname is None:
        return render_template(
            "play/join.html",
            page_title=f"Join {bucket.title}",
            bucket=bucket,
            nickname=request.form.get("nickname", "")[: svc.NICKNAME_MAX * 2],
            nickname_max=svc.NICKNAME_MAX,
            error=f"Pick a name of 1 to {svc.NICKNAME_MAX} characters.",
        ), 400
    user = current_user()
    pid = svc.add_player(get_db(), bucket, nickname, user.sub if user else None)
    if pid is None:
        flash(f"This bucket is full ({svc.MAX_PLAYERS} players).", "warning")
        return redirect(url_for("play.join", code=bucket.code), 303)
    seats.remember(bucket.code, pid)
    return redirect(url_for("play.bucket", code=bucket.code), 303)


@bp.get("/p/<code>")
@public
def bucket(code: str) -> ResponseReturnValue:
    found = _bucket_or_404(code)
    player = _seat(found)
    if player is None:
        return redirect(url_for("play.join", code=found.code))
    conn = get_db()
    return render_template(
        "play/bucket.html",
        page_title=found.title,
        bucket=found,
        player=player,
        feed=svc.player_feed(conn, found, player.id),
        kinds=svc.KINDS,
        kind_tags=svc.KIND_TAGS,
        default_kind=svc.DEFAULT_KIND if svc.DEFAULT_KIND in found.kinds else found.kinds[0],
        body_max=svc.BODY_MAX,
        signed_in=current_user() is not None,
        saved_max=svc.SAVED_MAX,
    )


@bp.post("/p/<code>/slips")
@public
def add_slip(code: str) -> ResponseReturnValue:
    found = _bucket_or_404(code)
    player = _seat(found)
    as_json = _wants_json()
    back = redirect(url_for("play.bucket", code=found.code), 303)
    if player is None:
        if as_json:
            return _no_store(
                {
                    "error": "You're not in this bucket.",
                    "rejoin": url_for("play.join", code=found.code),
                },
                403,
            )
        return redirect(url_for("play.join", code=found.code), 303)
    kind = svc.clean_kind(request.form.get("kind"))
    body = svc.clean_body(request.form.get("body", ""))
    if kind is None or body is None:
        message = f"Write something of 1 to {svc.BODY_MAX} characters."
        if as_json:
            return _no_store({"error": message}, 400)
        flash(message, "danger")
        return back
    result, _slip_id = svc.add_slip(get_db(), found, player, kind, body)
    if result is not svc.AddResult.OK:
        message = ADD_MESSAGES[result]
        if as_json:
            return _no_store({"error": message, "reason": result.value}, 409)
        flash(message, "warning")
        return back
    saved = None
    user = current_user()
    if user is not None and request.form.get("save"):
        saved = svc.save_slip(get_db(), user.sub, kind, body) is svc.SaveResult.OK
    if as_json:
        fresh = svc.get_bucket_by_id(get_db(), found.id) or found
        return _no_store(
            {
                "ok": True,
                "kind_label": svc.KINDS[kind],
                "saved": saved,
                "feed": svc.player_feed(get_db(), fresh, player.id),
            }
        )
    flash(f"{svc.KINDS[kind]} added to the bucket.", "success")
    if saved is False:
        flash(SAVED_FULL, "warning")
    return back


@bp.get("/p/<code>/feed")
@public
def feed(code: str) -> ResponseReturnValue:
    found = _bucket_or_404(code)
    player = _seat(found)
    if player is None:
        return _no_store(
            {
                "error": "You're not in this bucket.",
                "rejoin": url_for("play.join", code=found.code),
            },
            403,
        )
    rev = request.args.get("rev", type=int)
    if rev is not None and rev == found.rev:
        return _no_store({"rev": found.rev, "unchanged": True})
    return _no_store(svc.player_feed(get_db(), found, player.id))


@bp.post("/p/<code>/leave")
@public
def leave(code: str) -> ResponseReturnValue:
    found = _bucket_or_404(code)
    seats.forget(found.code)
    flash(f"You left {found.title}. Your slips stay in the bucket.", "info")
    return redirect(url_for("play.enter_code"), 303)


# --- a player's own slips: list, edit, take back (D-010). JSON only: the page's
# "My slips" sheet needs JS, and so does nothing else here.


def _mine(found: svc.Bucket, player: Row[Any]) -> ResponseReturnValue:
    conn = get_db()
    fresh = svc.get_bucket_by_id(conn, found.id) or found
    return _no_store(
        {
            "ok": True,
            "live": fresh.is_live,
            "slips": svc.list_own_slips(conn, fresh, player.id),
            "feed": svc.player_feed(conn, fresh, player.id),
        }
    )


def _edit_done(found: svc.Bucket, player: Row[Any], result: svc.EditResult) -> ResponseReturnValue:
    if result is not svc.EditResult.OK:
        return _no_store({"error": EDIT_MESSAGES[result], "reason": result.value}, 409)
    return _mine(found, player)


@bp.get("/p/<code>/mine")
@public
def my_slips(code: str) -> ResponseReturnValue:
    found = _bucket_or_404(code)
    player = _seat(found)
    if player is None:
        return _not_in(found)
    return _mine(found, player)


@bp.post("/p/<code>/slips/<int:slip_id>")
@public
def edit_slip(code: str, slip_id: int) -> ResponseReturnValue:
    found = _bucket_or_404(code)
    player = _seat(found)
    if player is None:
        return _not_in(found)
    kind = svc.clean_kind(request.form.get("kind"))
    body = svc.clean_body(request.form.get("body", ""))
    if kind is None or body is None:
        return _no_store({"error": f"Write something of 1 to {svc.BODY_MAX} characters."}, 400)
    return _edit_done(
        found, player, svc.edit_own_slip(get_db(), found, player.id, slip_id, kind, body)
    )


@bp.post("/p/<code>/slips/<int:slip_id>/delete")
@public
def delete_slip(code: str, slip_id: int) -> ResponseReturnValue:
    found = _bucket_or_404(code)
    player = _seat(found)
    if player is None:
        return _not_in(found)
    return _edit_done(found, player, svc.delete_own_slip(get_db(), found, player.id, slip_id))


# --- saved slips (D-010): signed-in users only; guests keep theirs in the browser. ----


def _saved_list(sub: str) -> ResponseReturnValue:
    return _no_store({"ok": True, "saved": svc.list_saved(get_db(), sub)})


def _sub() -> str:
    user = current_user()
    if user is None:  # @login_required already refused this request
        abort(401)
    return user.sub


@bp.get("/saved")
@login_required
def saved() -> ResponseReturnValue:
    return _saved_list(_sub())


@bp.post("/saved")
@login_required
def save() -> ResponseReturnValue:
    sub = _sub()
    kind = svc.clean_kind(request.form.get("kind"))
    body = svc.clean_body(request.form.get("body", ""))
    if kind is None or body is None:
        return _no_store({"error": f"Write something of 1 to {svc.BODY_MAX} characters."}, 400)
    if svc.save_slip(get_db(), sub, kind, body) is not svc.SaveResult.OK:
        return _no_store({"error": SAVED_FULL, "reason": "full"}, 409)
    return _saved_list(sub)


@bp.post("/saved/<int:saved_id>/delete")
@login_required
def unsave(saved_id: int) -> ResponseReturnValue:
    sub = _sub()
    svc.delete_saved(get_db(), sub, saved_id)
    return _saved_list(sub)
