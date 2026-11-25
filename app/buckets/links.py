"""Join links and the QR code that points at them."""

from urllib.parse import urlsplit

import segno
from flask import current_app, url_for
from markupsafe import Markup


def join_url(code: str) -> str:
    """Absolute link a phone opens to join bucket `code` (JOIN_BASE_URL if set)."""
    base = current_app.config.get("JOIN_BASE_URL")
    if base:
        return str(base) + url_for("play.join", code=code)
    return url_for("play.join", code=code, _external=True)


def join_short(code: str) -> str:
    """`host/join`, the address to type in when the QR code can't be scanned."""
    parts = urlsplit(join_url(code))
    return f"{parts.netloc}{url_for('play.enter_code')}"


def qr_svg(url: str) -> Markup:
    """Inline SVG QR code. Colors come from app.css (`.qr`, `.qr__line`), not segno."""
    svg = segno.make(url, error="m").svg_inline(
        dark="black",
        light=None,
        scale=1,
        border=2,
        omitsize=True,
        svgclass="qr",
        lineclass="qr__line",
    )
    # segno builds the SVG itself from the URL bits; nothing from the request is echoed.
    return Markup(svg)  # noqa: S704  # nosec B704
