"""Configuration resolution — env or config file, never argv (spec §4.1).

A token on the command line lands in shell history and ``ps`` output, so the
client refuses to accept one there. It reads the token from ``CALIPER_TOKEN`` or
from ``~/.config/caliper/config.toml``; the base URL may come from ``CALIPER_URL``,
the config file, or a ``--url`` flag (a URL is not a secret).

Resolution order (first hit wins):
  token:  $CALIPER_TOKEN            -> config.toml [caliper] token
  url:    --url flag               -> $CALIPER_URL -> config.toml [caliper] url
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CADENCE_S = 20.0
DEFAULT_STALE_AFTER_S = 90


class ConfigError(Exception):
    """Raised with an actionable message when required config is missing."""


def config_path() -> Path:
    """Honour XDG_CONFIG_HOME; default to ~/.config/caliper/config.toml."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    return Path(base) / "caliper" / "config.toml"


def _load_file(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"could not read {path}: {exc}") from exc
    section = data.get("caliper")
    return section if isinstance(section, dict) else {}


@dataclass(frozen=True)
class Config:
    url: str
    token: str | None
    cadence_s: float
    stale_after_s: int


def resolve(url_flag: str | None = None) -> Config:
    """Resolve the runtime config. Raises ConfigError with a fix-it message when
    the base URL cannot be determined; a missing token is tolerated here so
    ``--help`` and offline ``verify --file`` still work (the HTTP layer reports
    the 401 when a token is actually required)."""
    file_cfg = _load_file(config_path())

    url = url_flag or os.environ.get("CALIPER_URL") or file_cfg.get("url")
    if not url:
        raise ConfigError(
            "no server URL — pass --url, set CALIPER_URL, or add\n"
            "  [caliper]\n  url = \"https://...\"\n"
            f"to {config_path()}")

    token = os.environ.get("CALIPER_TOKEN") or file_cfg.get("token")

    cadence = file_cfg.get("cadence_seconds", DEFAULT_CADENCE_S)
    stale = file_cfg.get("stale_after_seconds", DEFAULT_STALE_AFTER_S)
    try:
        cadence = float(cadence)
        stale = int(stale)
    except (TypeError, ValueError):
        cadence, stale = DEFAULT_CADENCE_S, DEFAULT_STALE_AFTER_S

    return Config(url=url.rstrip("/"), token=token or None,
                  cadence_s=max(1.0, cadence), stale_after_s=max(1, stale))
