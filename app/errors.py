"""Error pages from the design system (P:DESIGN.md §7.2). No exception details shown."""

from flask import Flask, render_template
from flask.typing import ResponseReturnValue
from werkzeug.exceptions import HTTPException


def init_errors(app: Flask) -> None:
    @app.errorhandler(403)
    def forbidden(_error: HTTPException) -> ResponseReturnValue:
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error: HTTPException) -> ResponseReturnValue:
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_error: Exception) -> ResponseReturnValue:
        return render_template("errors/500.html"), 500
