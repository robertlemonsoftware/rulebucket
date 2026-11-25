"""Configuration from the environment, validated at startup (fail fast).

In development, `flask run` loads `.env` automatically (python-dotenv). In
production the process environment is the only source. Tests pass a mapping.
"""

import re
from collections.abc import Mapping
from typing import Any

REQUIRED_VARS: tuple[str, ...] = (
    "PORTAL_URL",
    "SSO_CLIENT_ID",
    "SSO_CLIENT_SECRET",
    "SSO_REDIRECT_URI",
    "SECRET_KEY",
    "DATABASE_PATH",
)


# Optional, with safe defaults. APP_ENV=dev turns off the Secure cookie flag and HSTS
# so plain-HTTP localhost works; anything unset is treated as prod (P:D-031).
APP_ENVS: tuple[str, ...] = ("dev", "prod")
DEFAULT_APP_ENV = "prod"

# Optional: the address phones use to reach this app, for the join link and QR code
# (e.g. http://192.168.1.20:5003 when testing on the LAN). Unset: the address the host
# screen was opened on. Scheme and host[:port] only.
OPTIONAL_VARS: tuple[str, ...] = ("JOIN_BASE_URL",)
_BASE_URL_RE = re.compile(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?")


class ConfigError(RuntimeError):
    """Raised when required configuration is missing. Names keys, never values."""


def load_config(source: Mapping[str, Any]) -> dict[str, Any]:
    """Return the required settings from `source`, or raise ConfigError naming every gap."""
    missing = sorted(
        name
        for name in REQUIRED_VARS
        if not isinstance(source.get(name), str) or not source[name].strip()
    )
    if missing:
        raise ConfigError(
            "Missing required environment variables: "
            + ", ".join(missing)
            + ". Copy .env.example to .env and fill them in."
        )
    settings: dict[str, Any] = {name: source[name].strip() for name in REQUIRED_VARS}
    app_env = str(source.get("APP_ENV") or DEFAULT_APP_ENV).strip().lower()
    if app_env not in APP_ENVS:
        raise ConfigError(f"APP_ENV must be one of: {', '.join(APP_ENVS)}.")
    settings["APP_ENV"] = app_env
    join_base = str(source.get("JOIN_BASE_URL") or "").strip().rstrip("/")
    if join_base and not _BASE_URL_RE.fullmatch(join_base):
        raise ConfigError("JOIN_BASE_URL must look like http://host:port (no path).")
    settings["JOIN_BASE_URL"] = join_base or None
    return settings
