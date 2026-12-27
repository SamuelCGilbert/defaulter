"""XDG Base Directory helpers. Read the environment on every call so tests
(and long-running GUIs after a session change) see current values."""

from __future__ import annotations

import os
from pathlib import Path


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def _dir(var: str, default: Path) -> Path:
    v = os.environ.get(var, "").strip()
    return Path(v) if v and os.path.isabs(v) else default


def _dirs(var: str, default: list[str]) -> list[Path]:
    v = os.environ.get(var, "").strip()
    parts = [p for p in (v.split(":") if v else default) if p and os.path.isabs(p)]
    seen: set[str] = set()
    out: list[Path] = []
    for p in parts:
        key = os.path.normpath(p)
        if key not in seen:
            seen.add(key)
            out.append(Path(key))
    return out


def config_home() -> Path:
    return _dir("XDG_CONFIG_HOME", _home() / ".config")


def data_home() -> Path:
    return _dir("XDG_DATA_HOME", _home() / ".local" / "share")


def state_home() -> Path:
    return _dir("XDG_STATE_HOME", _home() / ".local" / "state")


def config_dirs() -> list[Path]:
    return _dirs("XDG_CONFIG_DIRS", ["/etc/xdg"])


# File managers are sometimes started without Flatpak's exports on the path;
# these are appended so Flatpak apps still show up. Relative entries are
# taken from the data home.
FALLBACK_DATA_DIRS = ["flatpak/exports/share", "/var/lib/flatpak/exports/share"]


def data_dirs() -> list[Path]:
    dirs = _dirs("XDG_DATA_DIRS", ["/usr/local/share", "/usr/share"])
    for extra in FALLBACK_DATA_DIRS:
        p = Path(extra) if os.path.isabs(extra) else data_home() / extra
        if p not in dirs and p.is_dir():
            dirs.append(p)
    return dirs


def current_desktops() -> list[str]:
    """Lower-cased names from $XDG_CURRENT_DESKTOP, in order (e.g. ['kde'])."""
    v = os.environ.get("XDG_CURRENT_DESKTOP", "")
    return [d.strip().lower() for d in v.split(":") if d.strip()]


def application_dirs() -> list[Path]:
    """Where .desktop files live, highest precedence first."""
    return [d / "applications" for d in [data_home(), *data_dirs()]]
