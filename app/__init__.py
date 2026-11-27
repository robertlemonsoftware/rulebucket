"""Application factory."""

import os
from collections.abc import Mapping
from typing import Any

from flask import Flask, jsonify
from flask.typing import ResponseReturnValue
from werkzeug.middleware.proxy_fix import ProxyFix

from app.auth.client import init_portal
from app.auth.guards import init_guards, public
from app.auth.routes import bp as auth_bp
from app.auth.session import configure_session
from app.buckets import host_bp, play_bp
from app.config import OPTIONAL_VARS, REQUIRED_VARS, load_config
from app.db import init_db
from app.errors import init_errors
from app.home import bp as public_bp
from app.meta import APP_META
from app.security import init_security

__version__ = "0.1.0"
APP_TITLE = APP_META.title  # from app_meta.toml (copier, P:D-028)


def create_app(config: Mapping[str, Any] | None = None) -> Flask:
    """Build the app. `config=None` reads os.environ; tests pass a mapping.

    Keys in `config` beyond the required ones (e.g. TESTING) are applied as-is.
    """
    source: Mapping[str, Any] = os.environ if config is None else config
    app = Flask(__name__)
    app.config.from_mapping(load_config(source))
    if config is not None:
        app.config.update(
            {k: v for k, v in config.items() if k not in (*REQUIRED_VARS, *OPTIONAL_VARS)}
        )

    hops = app.config["PROXY_FIX_HOPS"]
    if hops:
        # D-011 (as SquadStream D-042): trust X-Forwarded-For/-Proto from exactly `hops`
        # proxies (nginx, P:D-005), so join links and QR codes use https and request.remote_addr
        # is the real client. Host comes from nginx's Host header.
        app.wsgi_app = ProxyFix(  # type: ignore[method-assign]
            app.wsgi_app, x_for=hops, x_proto=hops
        )

    configure_session(app)
    init_security(app)
    init_db(app)
    init_portal(app)
    init_guards(app)
    init_errors(app)
    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(host_bp)
    app.register_blueprint(play_bp)
    app.context_processor(
        lambda: {
            "app_version": __version__,
            "app_title": APP_TITLE,
            "ui_accent": APP_META.accent,  # <html data-accent>, P:D-033
            "portal_url": app.config["PORTAL_URL"],
        }
    )

    # Must stay unauthenticated for uptime checks.
    @app.get("/healthz")
    @public
    def healthz() -> ResponseReturnValue:
        return jsonify(status="ok")

    return app
