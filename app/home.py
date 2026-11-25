"""Public pages (blueprint "public"). The endpoint must stay `public.index`: the vendored
templates link the brand and error pages to it (P:R-009 note)."""

from flask import Blueprint, render_template
from flask.typing import ResponseReturnValue

from app.auth.guards import current_user, public
from app.buckets import service as svc
from app.db import get_db

bp = Blueprint("public", __name__)


@bp.get("/")
@public
def index() -> ResponseReturnValue:
    user = current_user()
    hosted = svc.list_host_buckets(get_db(), user.sub) if user else []
    return render_template(
        "public/index.html",
        hosted=hosted,
        title_max=svc.TITLE_MAX,
        code_len=svc.CODE_LEN,
        kinds=svc.KINDS,
    )
