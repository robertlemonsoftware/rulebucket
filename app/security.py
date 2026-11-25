"""Security baseline for every app (P:R-010, P:D-031).

- CSRF on every state-changing request (Flask-WTF). Forms include
  `<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">`.
- Security headers and a CSP with a per-request nonce on every response. Inline
  scripts need `nonce="{{ csp_nonce() }}"`; inline styles are not allowed.
- HSTS only when APP_ENV is prod. Cookie flags are set in `app/auth/session.py`.
- Images load from this site only, unless the app's `create_app` adds an origin with
  `allow_image_origins(app, "https://host")` (exact https origins, no paths or wildcards).

Template-owned plumbing: candidate for `roblemon-ui` / a shared package.
"""

import re
import secrets

from flask import Flask, Response, current_app, g
from flask_wtf import CSRFProtect

csrf = CSRFProtect()

# Google Fonts until R-011 self-hosts them.
FONT_CSS_ORIGIN = "https://fonts.googleapis.com"
FONT_FILE_ORIGIN = "https://fonts.gstatic.com"

# The one inline style the vendored ui/base.html uses: the icon sprite's
# style="position:absolute". Remove when the design system moves it to a class
# (P:R-009 note, P:D-031).
STYLE_ATTR_HASHES = ("'sha256-/3kWSXHts8LrwfemLzY9W0tOv5I4eLIhrf0pT8cU0WI='",)

# Exact https origin, lower case, no port, path or wildcard: nothing that could break out
# of the CSP directive.
IMG_ORIGIN_RE = re.compile(
    r"https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+"
)
IMG_ORIGINS_KEY = "csp_img_origins"  # app.extensions

HSTS = "max-age=31536000"  # 1 year; no includeSubDomains/preload (the portal owns the apex)

BASE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def csp_nonce() -> str:
    """This request's CSP nonce (also available in templates)."""
    if "csp_nonce" not in g:
        g.csp_nonce = secrets.token_urlsafe(18)
    nonce: str = g.csp_nonce
    return nonce


def allow_image_origins(app: Flask, *origins: str) -> None:
    """Let this app's pages load images from `origins` (CSP `img-src`), e.g.
    `allow_image_origins(app, "https://i.ytimg.com")`. Raises ValueError for anything
    but an exact https origin."""
    allowed: tuple[str, ...] = app.extensions.get(IMG_ORIGINS_KEY, ())
    for origin in origins:
        if not IMG_ORIGIN_RE.fullmatch(origin):
            raise ValueError(f"not an https origin: {origin!r}")
        if origin not in allowed:
            allowed = (*allowed, origin)
    app.extensions[IMG_ORIGINS_KEY] = allowed


def content_security_policy(nonce: str, img_origins: tuple[str, ...] = ()) -> str:
    directives = {
        "default-src": "'self'",
        "script-src": f"'self' 'nonce-{nonce}'",
        "style-src": " ".join(("'self'", "'unsafe-hashes'", *STYLE_ATTR_HASHES, FONT_CSS_ORIGIN)),
        "font-src": f"'self' {FONT_FILE_ORIGIN}",
        "img-src": " ".join(("'self'", "data:", *img_origins)),
        "connect-src": "'self'",
        "object-src": "'none'",
        "base-uri": "'none'",
        "form-action": "'self'",
        "frame-ancestors": "'none'",
    }
    return "; ".join(f"{name} {value}" for name, value in directives.items())


def _set_headers(response: Response) -> Response:
    for name, value in BASE_HEADERS.items():
        response.headers.setdefault(name, value)
    img_origins: tuple[str, ...] = current_app.extensions.get(IMG_ORIGINS_KEY, ())
    response.headers.setdefault(
        "Content-Security-Policy", content_security_policy(csp_nonce(), img_origins)
    )
    if current_app.config["APP_ENV"] == "prod":
        response.headers.setdefault("Strict-Transport-Security", HSTS)
    return response


def init_security(app: Flask) -> None:
    csrf.init_app(app)
    app.after_request(_set_headers)
    app.context_processor(lambda: {"csp_nonce": csp_nonce})
