"""Public pages (blueprint "public"). The endpoint must stay `public.index`: the vendored
templates link the brand and error pages to it (P:R-009 note)."""

from flask import Blueprint, render_template
from flask.typing import ResponseReturnValue

from app.auth.guards import public

bp = Blueprint("public", __name__)


@bp.get("/")
@public
def index() -> ResponseReturnValue:
    return render_template("public/index.html")
