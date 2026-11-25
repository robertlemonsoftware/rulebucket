"""Routes for the example feature (blueprint "example")."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from app.auth.guards import current_user, entitled, entitlement, recheck
from app.db import get_db
from app.example.service import (
    FEATURE_KEY,
    LIMIT_KEY,
    MAX_TITLE,
    add_item,
    clean_title,
    list_items,
)

bp = Blueprint("example", __name__)


def _limit() -> int:
    # Least-privileged default (0) when the key is missing or not a number (P:DESIGN §5.5).
    return max(0, entitlement(LIMIT_KEY, default=0))


@bp.get("/items")
@entitled(FEATURE_KEY)
def index() -> ResponseReturnValue:
    user = current_user()
    if user is None:  # unreachable: @entitled already required a user
        abort(401)
    return render_template(
        "example/items.html",
        page_title="Example items",
        items=list_items(get_db(), user.sub),
        limit=_limit(),
        max_title=MAX_TITLE,
    )


@bp.post("/items")
@entitled(FEATURE_KEY)
def add() -> ResponseReturnValue:
    back = redirect(url_for("example.index"), 303)
    # P:D-025: ask the portal again before an action that uses up a limit.
    user = recheck(force=True)
    if user is None:
        flash("We couldn't confirm your access with RobLemon.net. Please try again.", "danger")
        return back
    if user.entitlements.get(FEATURE_KEY) is not True:
        abort(403)
    title = clean_title(request.form.get("title", ""))
    if title is None:
        flash(f"Enter a title of 1 to {MAX_TITLE} characters.", "danger")
        return back
    limit = _limit()
    if add_item(get_db(), user.sub, title, limit=limit):
        flash("Item added.", "success")
    else:
        flash(f"You've reached your limit of {limit} items.", "warning")
    return back
