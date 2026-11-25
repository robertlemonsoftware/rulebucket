"""App identity: slug, title and accent (P:D-026, P:D-028, P:D-033).

Copier writes `app_meta.toml` from its answers when an app is created. The template
repo has no such file (only `app_meta.toml.jinja`), so it runs on `DEFAULT`. Change the
answers with `copier update --vcs-ref=:current:`, never by editing the file by hand.

Template-owned plumbing (change it in the template, not in apps).
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

META_FILE = Path(__file__).resolve().parent.parent / "app_meta.toml"
# Also the subdomain (music -> music.roblemon.net) and the session cookie prefix.
SLUG_RE = re.compile(r"[a-z][a-z0-9-]{0,29}")
# The app's accent is its landing-tile color (portal `public/service.py` ACCENTS); the
# values live in static/ui/tokens.css as `[data-accent="<name>"]` (P:D-033).
ACCENTS = frozenset(
    {
        "sky",
        "rose",
        "emerald",
        "amber",
        "orange",
        "slate",
        "pink",
        "green",
        "yellow",
        "indigo",
        "cyan",
    }
)
DEFAULT_ACCENT = "sky"


@dataclass(frozen=True)
class AppMeta:
    slug: str
    title: str
    accent: str = DEFAULT_ACCENT


DEFAULT = AppMeta(slug="app", title="RobLemon app")


def load_meta(path: Path = META_FILE) -> AppMeta:
    """Read `path`, or return DEFAULT if it doesn't exist. Bad contents stop startup."""
    if not path.exists():
        return DEFAULT
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"app_meta.toml is not valid TOML: {exc}") from exc
    slug, title = data.get("slug"), data.get("title")
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise ValueError("app_meta.toml: slug must be lowercase letters, digits or '-'")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("app_meta.toml: title must be a non-empty string")
    # Missing in apps created before template v0.2.0, until their next `copier update`.
    accent = data.get("accent", DEFAULT_ACCENT)
    if not isinstance(accent, str) or accent not in ACCENTS:
        raise ValueError(f"app_meta.toml: accent must be one of {', '.join(sorted(ACCENTS))}")
    return AppMeta(slug=slug, title=title, accent=accent)


APP_META = load_meta()
