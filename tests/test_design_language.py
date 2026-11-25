"""Design language v1, HUD-lite (P:D-033, U-1): tokens, contrast, geometry, macros.

Spec: ../roblemon-portal/docs/DESIGN_LANGUAGE.md (§3 tokens, §5 patterns, §7 checklist).
"""

import re
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import meta

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "app" / "static" / "ui"
TOKENS = (UI / "tokens.css").read_text(encoding="utf-8")
COMPONENTS = (UI / "components.css").read_text(encoding="utf-8")
BASE = (ROOT / "app" / "templates" / "ui" / "base.html").read_text(encoding="utf-8")

# Landing tile colors (portal static/landing/landing.css `.mod--<accent>`); an app's accent
# must match its tile. Light values are darkened to reach 4.5:1 on white (§5).
LANDING_ACCENTS = {
    "sky": "56 189 248",
    "rose": "251 113 133",
    "emerald": "52 211 153",
    "amber": "251 191 36",
    "orange": "251 146 60",
    "slate": "226 232 240",
    "pink": "244 114 182",
    "green": "74 222 128",
    "yellow": "250 204 21",
    "indigo": "129 140 248",
    "cyan": "34 211 238",
}


def _block(selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", TOKENS)
    assert match, selector
    return match.group(1)


def _var(block: str, name: str) -> str:
    match = re.search(rf"{re.escape(name)}\s*:\s*([^;]+);", block)
    assert match, name
    return match.group(1).strip()


def _rgb(value: str) -> tuple[int, int, int]:
    value = value.strip()
    if value.startswith("#"):
        h = value[1:7]
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r, g, b = (int(p) for p in value.split())
    return r, g, b


def _contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    def lum(c: tuple[int, int, int]) -> float:
        def ch(v: int) -> float:
            s = v / 255
            return s / 12.92 if s <= 0.03928 else float(((s + 0.055) / 1.055) ** 2.4)

        return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# --- tokens (§3) --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("--bg", "#02040b"),
        ("--surface-1", "#0a1120"),
        ("--surface-2", "#101a2e"),
        ("--border", "#1a2740"),
        ("--border-strong", "#2a3a58"),
        ("--text", "#e6f1ff"),
        ("--text-muted", "#8090a8"),
        ("--text-faint", "#334155"),
        ("--on-accent", "#02040b"),
        ("--success-rgb", "52 211 153"),
        ("--warning-rgb", "251 191 36"),
        ("--danger-rgb", "251 113 133"),
        ("--cut-sm", "6px"),
        ("--cut-md", "10px"),
        ("--cut-lg", "16px"),
    ],
)
def test_dark_token_values(name: str, value: str) -> None:
    assert _var(_block(":root"), name).lower() == value


def test_fonts_are_space_grotesk_and_jetbrains_mono() -> None:
    root = _block(":root")
    assert _var(root, "--font-ui").startswith('"Space Grotesk"')
    assert _var(root, "--font-mono").startswith('"JetBrains Mono"')
    assert "Hanken" not in TOKENS + BASE and "IBM Plex" not in TOKENS + BASE
    assert "family=Space+Grotesk" in BASE and "family=JetBrains+Mono" in BASE


def test_accent_is_a_triplet_and_names_keep_working() -> None:
    """`--c` is an RGB triplet (tints via rgb(var(--c) / .1)); old names still resolve."""
    root = _block(":root")
    assert _var(root, "--c") == LANDING_ACCENTS["sky"]  # template default
    assert _var(root, "--accent") == "rgb(var(--c))"
    assert _var(root, "--info") == "rgb(var(--c))"  # focus ring follows the app
    for status in ("success", "warning", "danger"):
        assert _var(root, f"--{status}") == f"rgb(var(--{status}-rgb))"


def test_every_accent_has_dark_and_light_values() -> None:
    assert set(LANDING_ACCENTS) == set(meta.ACCENTS)
    for name, dark in LANDING_ACCENTS.items():
        assert _var(_block(f'[data-accent="{name}"]'), "--c") == dark, name
        light = _var(_block(f'[data-theme="light"][data-accent="{name}"]'), "--c")
        assert _contrast(_rgb(light), (255, 255, 255)) >= 4.5, name


def test_dark_contrast() -> None:
    root = _block(":root")
    bg = _rgb(_var(root, "--bg"))
    surfaces = [bg, _rgb(_var(root, "--surface-1")), _rgb(_var(root, "--surface-2"))]
    for surface in surfaces:
        assert _contrast(_rgb(_var(root, "--text-muted")), surface) >= 4.5
        assert _contrast(_rgb(_var(root, "--text")), surface) >= 7
    on = _rgb(_var(root, "--on-accent"))
    for name, triplet in LANDING_ACCENTS.items():
        assert _contrast(_rgb(triplet), bg) >= 4.5, name  # accent as text
        assert _contrast(on, _rgb(triplet)) >= 4.5, name  # text on accent fill


def test_light_contrast() -> None:
    light = _block('[data-theme="light"]')
    muted = _rgb(_var(light, "--text-muted"))
    for surface in ("--bg", "--surface-1", "--surface-2"):
        assert _contrast(muted, _rgb(_var(light, surface))) >= 4.5, surface
    for status in ("success", "warning", "danger"):
        assert _contrast(_rgb(_var(light, f"--{status}-rgb")), (255, 255, 255)) >= 4.5


# --- geometry and voice (§3, §4, §7) ------------------------------------------------


def test_chamfers_replace_radius() -> None:
    radii = re.findall(r"border-radius:\s*([^;]+);", COMPONENTS)
    assert radii and all(r.strip() == "50%" for r in radii), radii  # circles only
    for selector in (".btn", ".input", ".card", ".search", ".thumb", ".tag"):
        rule = re.search(rf"(^|\n){re.escape(selector)}\s*\{{([^}}]*)\}}", COMPONENTS)
        assert rule and "clip-path" in rule.group(2), selector


def test_no_all_caps_labels_or_flavor() -> None:
    assert "uppercase" not in COMPONENTS
    assert "letter-spacing: .12em" not in COMPONENTS


def test_motion_respects_reduced_motion() -> None:
    assert "prefers-reduced-motion: reduce" in COMPONENTS
    assert "cubic-bezier(.2, .8, .2, 1)" in TOKENS


# --- shell -----------------------------------------------------------------------------


def test_accent_attribute_from_app_meta(client: FlaskClient) -> None:
    html = client.get("/").get_data(as_text=True)
    assert f'data-accent="{meta.APP_META.accent}"' in html


def test_only_inline_style_is_the_sprite(client: FlaskClient) -> None:
    html = client.get("/").get_data(as_text=True)
    assert html.count("style=") == 1
    assert 'style="position:absolute"' in html


def test_brand_shows_app_title(client: FlaskClient) -> None:
    html = client.get("/").get_data(as_text=True)
    assert re.search(r'class="brand"[^>]*>\s*<span class="brand__mark"', html)
    assert f"{meta.APP_META.title}\n" in html or f"{meta.APP_META.title}<" in html


# --- macros (§5) -------------------------------------------------------------------------


def _render(app: Flask, source: str, **ctx: object) -> str:
    with app.test_request_context("/"):
        tpl = app.jinja_env.from_string('{% import "ui/macros.html" as ui %}' + source)
        return tpl.render(**ctx)


def test_tabbar_marks_the_current_item(app: Flask) -> None:
    html = _render(
        app,
        "{{ ui.tabbar([('/s', 'Stream', 'g', False), ('/songs', 'Songs', 'q', True)]) }}",
    )
    assert '<nav class="tabbar" aria-label="Main">' in html
    assert re.search(r'href="/songs" aria-current="page"', html)
    assert html.count("aria-current") == 1
    assert "Stream" in html and "Songs" in html


def test_search_is_a_labelled_command_bar(app: Flask) -> None:
    html = _render(app, '{{ ui.search("q", "Search songs", value="<x>", placeholder="Song") }}')
    assert 'role="search"' in html
    assert 'type="search"' in html and 'name="q"' in html
    assert 'class="visually-hidden"' in html and "Search songs" in html
    assert 'class="search__prompt" aria-hidden="true">&gt;</span>' in html
    assert 'value="&lt;x&gt;"' in html  # escaped
    assert 'aria-label="Clear search"' in html


def test_highlight_wraps_the_match_and_escapes(app: Flask) -> None:
    html = _render(app, '{{ ui.highlight("Mr. <Bright>side", "bri") }}')
    assert html == "Mr. &lt;<mark>Bri</mark>ght&gt;side"
    assert _render(app, '{{ ui.highlight("Yellow", "") }}') == "Yellow"
    assert _render(app, '{{ ui.highlight("Yellow", "zz") }}') == "Yellow"


def test_thumb_placeholder_and_lazy_image(app: Flask) -> None:
    assert _render(app, "{{ ui.thumb() }}") == '<span class="thumb" aria-hidden="true"></span>'
    html = _render(app, '{{ ui.thumb("/a.jpg") }}')
    assert 'loading="lazy"' in html and 'alt=""' in html and 'class="thumb"' in html


def test_skeleton_rows_are_hidden_from_screen_readers(app: Flask) -> None:
    html = _render(app, '{{ ui.skeleton_rows(3, "Loading songs") }}')
    assert html.count('class="list-row list-row--skeleton"') == 3
    assert 'aria-hidden="true"' in html
    assert 'role="status"' in html and "Loading songs" in html


def test_tag_toast_fab(app: Flask) -> None:
    assert _render(app, '{{ ui.tag("Unavailable", "warning") }}') == (
        '<span class="tag tag--warning">Unavailable</span>'
    )
    toast = _render(app, '{{ ui.toast("Requested.", "success") }}')
    assert 'role="status"' in toast and "toast--success" in toast
    fab = _render(app, '{{ ui.fab("Add song", "/songs/new", "p") }}')
    assert 'class="btn btn--primary fab"' in fab and 'href="/songs/new"' in fab


def test_empty_state_has_a_heading_and_action(app: Flask) -> None:
    html = _render(app, '{{ ui.empty_state("No songs yet", "Add one.", "Add song", "/n") }}')
    assert "<h2>No songs yet</h2>" in html and 'href="/n"' in html
