"""App identity from copier (P:D-026, P:D-028) and the per-app session cookie (P:D-032)."""

import re
from pathlib import Path

import pytest
from flask import Flask

from app import meta
from tests.fake_portal import FakePortal, sign_in

ROOT = Path(__file__).resolve().parent.parent


def test_defaults_when_file_missing(tmp_path: Path) -> None:
    assert meta.load_meta(tmp_path / "app_meta.toml") == meta.DEFAULT


def test_reads_file(tmp_path: Path) -> None:
    path = tmp_path / "app_meta.toml"
    path.write_text('slug = "music"\ntitle = "SquadStream \\"beta\\""\n', encoding="utf-8")
    assert meta.load_meta(path) == meta.AppMeta(slug="music", title='SquadStream "beta"')


def test_reads_accent(tmp_path: Path) -> None:
    path = tmp_path / "app_meta.toml"
    path.write_text('slug = "music"\ntitle = "x"\naccent = "rose"\n', encoding="utf-8")
    assert meta.load_meta(path).accent == "rose"


def test_accent_defaults_to_sky_for_older_files(tmp_path: Path) -> None:
    """Apps created before template v0.2.0 have no accent until `copier update` (P:D-033)."""
    path = tmp_path / "app_meta.toml"
    path.write_text('slug = "music"\ntitle = "x"\n', encoding="utf-8")
    assert meta.load_meta(path).accent == "sky"


@pytest.mark.parametrize(
    "body",
    [
        'slug = "Music"\ntitle = "x"\n',
        'slug = "9lives"\ntitle = "x"\n',
        'slug = "a b"\ntitle = "x"\n',
        'slug = "music"\ntitle = ""\n',
        'slug = "music"\n',
        "slug = 1\ntitle = 'x'\n",
        'slug = "music"\ntitle = "x"\naccent = "teal"\n',
        'slug = "music"\ntitle = "x"\naccent = 3\n',
    ],
)
def test_invalid_file_fails_fast(tmp_path: Path, body: str) -> None:
    path = tmp_path / "app_meta.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match=r"app_meta\.toml"):
        meta.load_meta(path)


def test_session_cookie_is_named_per_app(app: Flask, portal: FakePortal) -> None:
    """Browsers share cookies across ports, so on localhost the portal (:5000) and each
    app must not all use Flask's default `session` cookie (P:D-032)."""
    name = app.config["SESSION_COOKIE_NAME"]
    assert name == f"{meta.APP_META.slug}_session"
    assert name != "session"
    resp = sign_in(app.test_client(), portal)
    assert any(h.startswith(f"{name}=") for h in resp.headers.getlist("Set-Cookie"))


# --- copier files (only in the template repo; a created app has none) -----------------


def _questions() -> set[str]:
    text = (ROOT / "copier.yml").read_text(encoding="utf-8")
    return set(re.findall(r"^([a-z][a-z0-9_]*):", text, flags=re.MULTILINE))


@pytest.mark.skipif(not (ROOT / "copier.yml").exists(), reason="created app: no copier files")
def test_copier_asks_four_questions() -> None:
    assert _questions() == {"slug", "title", "dev_port", "accent"}


@pytest.mark.skipif(not (ROOT / "copier.yml").exists(), reason="created app: no copier files")
def test_copier_accent_choices_match_meta() -> None:
    text = (ROOT / "copier.yml").read_text(encoding="utf-8")
    block = text.split("\naccent:", 1)[1]
    choices = set(re.findall(r"^\s+- ([a-z]+)$", block, flags=re.MULTILINE))
    assert choices == set(meta.ACCENTS)


@pytest.mark.skipif(not (ROOT / "copier.yml").exists(), reason="created app: no copier files")
def test_jinja_files_use_only_copier_answers() -> None:
    files = [p for p in ROOT.rglob("*.jinja") if ".venv" not in p.parts]
    assert files
    allowed = _questions()
    for path in files:
        used = set(re.findall(r"{{-?\s*([a-z][a-z0-9_]*)", path.read_text(encoding="utf-8")))
        assert used <= allowed, (path, used - allowed)


@pytest.mark.skipif(not (ROOT / "copier.yml").exists(), reason="created app: no copier files")
def test_template_rendered_files_have_no_plain_twin() -> None:
    """Copier writes `x.jinja` to `x`; a plain `x` next to it would be overwritten (P:D-028)."""
    for path in ROOT.rglob("*.jinja"):
        if ".venv" in path.parts or "{{" in path.name:
            continue
        assert not path.with_suffix("").exists(), path
