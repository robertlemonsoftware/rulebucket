"""Host routes (blueprint "host"): create buckets, the big screen, draws, moderation.

Every route here needs a signed-in user (`@login_required`) who owns the bucket; anyone
else gets 404, so a code can't be probed for its host.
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

from app.auth.guards import current_user, login_required
from app.buckets import service as svc
from app.buckets.links import join_short, join_url, qr_svg
from app.db import get_db

bp = Blueprint("host", __name__)


def _wants_json() -> bool:
    return request.accept_mimetypes.best_match(["text/html", "application/json"]) == (
        "application/json"
    )


def _own(code: str) -> svc.Bucket:
    user = current_user()
    bucket = svc.get_bucket(get_db(), code)
    if user is None or bucket is None or bucket.host_sub != user.sub:
        abort(404)
    return bucket


def _no_store(payload: dict[str, Any], status: int = 200) -> ResponseReturnValue:
    resp = jsonify(payload)
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _back(bucket: svc.Bucket) -> ResponseReturnValue:
    return redirect(url_for("host.manage", code=bucket.code), 303)


@bp.post("/buckets")
@login_required
def create() -> ResponseReturnValue:
    user = current_user()
    if user is None:  # unreachable: @login_required
        abort(401)
    title = svc.clean_title(request.form.get("title", ""))
    if title is None:
        flash(f"Give the bucket a name of up to {svc.TITLE_MAX} characters.", "danger")
        return redirect(url_for("public.index"), 303)
    bucket = svc.create_bucket(get_db(), user.sub, title)
    if bucket is None:
        flash(
            f"You already have {svc.MAX_LIVE_BUCKETS} live buckets. End one to start another.",
            "warning",
        )
        return redirect(url_for("public.index"), 303)
    return redirect(url_for("host.stage", code=bucket.code), 303)


@bp.get("/buckets/<code>")
@login_required
def stage(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    link = join_url(bucket.code)
    return render_template(
        "host/stage.html",
        page_title=bucket.title,
        bucket=bucket,
        join_link=link,
        join_short=join_short(bucket.code),
        qr=qr_svg(link),
        # No arrivals on first paint: only slips added after the page loads fly in.
        state=svc.stage_state(get_db(), bucket, after_slip_id=2**62),
        kinds=svc.KINDS,
        kind_tags=svc.KIND_TAGS,
    )


@bp.get("/buckets/<code>/state")
@login_required
def state(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    rev = request.args.get("rev", type=int)
    after = max(0, request.args.get("after", default=0, type=int) or 0)
    if rev is not None and rev == bucket.rev:
        return _no_store({"rev": bucket.rev, "unchanged": True})
    return _no_store(svc.stage_state(get_db(), bucket, after))


@bp.post("/buckets/<code>/draw")
@login_required
def draw(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    if not bucket.is_live:
        return _no_store({"error": "This bucket has ended."}, 409)
    raw_kind = request.form.get("kind") or None
    kind = svc.clean_kind(raw_kind) if raw_kind else None
    if raw_kind and kind is None:
        return _no_store({"error": "Unknown kind of slip."}, 400)
    result = svc.draw(get_db(), bucket, kind)
    if result is None:
        label = svc.KINDS[kind].lower() + " slips" if kind else "slips"
        return _no_store({"error": f"No {label} left in the bucket."}, 409)
    return _no_store({"draw": result})


@bp.post("/buckets/<code>/dismiss")
@login_required
def dismiss(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    svc.dismiss(get_db(), bucket)
    return _no_store({"ok": True})


@bp.post("/buckets/<code>/accepting")
@login_required
def accepting(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    value = request.form.get("accepting") == "1"
    svc.set_accepting(get_db(), bucket, value)
    if _wants_json():
        return _no_store({"accepting": value})
    return redirect(url_for("host.stage", code=bucket.code), 303)


@bp.post("/buckets/<code>/slips/<int:slip_id>/return")
@login_required
def put_back(code: str, slip_id: int) -> ResponseReturnValue:
    bucket = _own(code)
    done = svc.put_back(get_db(), bucket, slip_id)
    if _wants_json():
        return _no_store({"ok": done}, 200 if done else 404)
    flash(
        "Slip put back in the bucket." if done else "That slip is gone.",
        "success" if done else "warning",
    )
    return _back(bucket)


@bp.get("/buckets/<code>/manage")
@login_required
def manage(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    conn = get_db()
    return render_template(
        "host/manage.html",
        page_title=f"Manage {bucket.title}",
        bucket=bucket,
        slips=svc.list_slips(conn, bucket),
        players=svc.list_players(conn, bucket),
        history=svc.list_draws(conn, bucket),
        counts=svc.counts(conn, bucket),
        kinds=svc.KINDS,
        kind_tags=svc.KIND_TAGS,
        title_max=svc.TITLE_MAX,
    )


@bp.post("/buckets/<code>/settings")
@login_required
def settings(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    title = svc.clean_title(request.form.get("title", ""))
    if title is None:
        flash(f"Give the bucket a name of up to {svc.TITLE_MAX} characters.", "danger")
        return _back(bucket)
    kinds = svc.clean_kinds(request.form.getlist("kinds"))
    if kinds is None:
        flash("Keep at least one kind of slip turned on.", "danger")
        return _back(bucket)
    svc.update_settings(
        get_db(),
        bucket,
        title=title,
        accepting=request.form.get("accepting") == "1",
        replace_draws=request.form.get("replace_draws") == "1",
        show_authors=request.form.get("show_authors") == "1",
        kinds=kinds,
    )
    flash("Settings saved.", "success")
    return _back(bucket)


@bp.post("/buckets/<code>/slips/<int:slip_id>/delete")
@login_required
def delete_slip(code: str, slip_id: int) -> ResponseReturnValue:
    bucket = _own(code)
    done = svc.delete_slip(get_db(), bucket, slip_id)
    flash("Slip deleted." if done else "That slip is already gone.", "success" if done else "info")
    return _back(bucket)


@bp.post("/buckets/<code>/players/<int:player_id>/remove")
@login_required
def remove_player(code: str, player_id: int) -> ResponseReturnValue:
    bucket = _own(code)
    done = svc.remove_player(get_db(), bucket, player_id)
    flash(
        "Player removed, with their slips still in the bucket."
        if done
        else "That player is already gone.",
        "success" if done else "info",
    )
    return _back(bucket)


@bp.post("/buckets/<code>/refill")
@login_required
def refill(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    count = svc.refill(get_db(), bucket)
    flash(f"{count} drawn slip{'s' if count != 1 else ''} put back.", "success")
    return _back(bucket)


@bp.post("/buckets/<code>/end")
@login_required
def end(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    svc.end_bucket(get_db(), bucket)
    flash("Bucket ended. Players can no longer join or add slips.", "success")
    return _back(bucket)


@bp.post("/buckets/<code>/delete")
@login_required
def delete(code: str) -> ResponseReturnValue:
    bucket = _own(code)
    svc.delete_bucket(get_db(), bucket)
    flash(f"Deleted {bucket.title}.", "success")
    return redirect(url_for("public.index"), 303)
