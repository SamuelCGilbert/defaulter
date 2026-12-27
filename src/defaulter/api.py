"""Public API used by the CLI and the GUI. Keep the GUI on this module only.

Typical flow::

    ft = api.resolve("~/Videos/clip.mkv")       # FileType
    choices = api.choices_for(ft)                # list[Choice], best first
    current = api.current_default(ft)            # AppInfo | None
    api.set_default(ft, "mpv.desktop")           # Change (files + backups)
    api.undo()                                   # restore the last backup
"""

from __future__ import annotations

import enum
import shutil
import subprocess
from dataclasses import dataclass

from . import apps as _apps
from . import filetypes, mimeapps
from .apps import AppInfo
from .filetypes import GENERIC, FileType, from_extension, from_mime, resolve
from .mimeapps import Change

__all__ = [
    "AppInfo",
    "Change",
    "Choice",
    "FileType",
    "Group",
    "all_apps",
    "available_types",
    "choices_for",
    "current_default",
    "from_extension",
    "from_mime",
    "launch",
    "refresh_caches",
    "reload",
    "reset_default",
    "resolve",
    "set_default",
    "undo",
    "user_default",
]


class Group(enum.IntEnum):
    """How well an app fits a file type, best first."""

    DEFAULT = 0  # the current default
    RECOMMENDED = 1  # declares this exact type (or was associated with it)
    COMPATIBLE = 2  # declares a parent type or a media wildcard (e.g. text/plain, video/*)
    OTHER = 3  # everything else

    @property
    def label(self) -> str:
        return {0: "Current default", 1: "Recommended", 2: "Also works", 3: "Other applications"}[self.value]


@dataclass(frozen=True)
class Choice:
    app: AppInfo
    group: Group
    reason: str  # short explanation, e.g. "Handles text/plain"


_cache: dict[str, AppInfo] | None = None


def all_apps(refresh: bool = False) -> dict[str, AppInfo]:
    """Installed applications keyed by desktop ID (cached; refresh=True rescans)."""
    global _cache
    if _cache is None or refresh:
        _cache = _apps.load_apps()
    return _cache


def available_types() -> list[FileType]:
    """Searchable file types and link handlers, including app-specific schemes."""
    schemes = {"http", "https", "mailto", "tel", "magnet"}
    for app in all_apps().values():
        for name in app.mime_types:
            if name.startswith(filetypes.SCHEME_PREFIX):
                schemes.add(name.removeprefix(filetypes.SCHEME_PREFIX))
    return filetypes.installed_types() + [filetypes.from_scheme(s) for s in sorted(schemes) if s]


def reload() -> None:
    all_apps(refresh=True)


def _declares(app: AppInfo, names: list[str]) -> bool:
    return any(m in app.mime_types for m in names)


def current_default(ft: FileType) -> AppInfo | None:
    """The app that opens this type now, as file managers resolve it."""
    apps = all_apps()
    assoc = mimeapps.associations_for(ft.names)
    for app_id in assoc.defaults:
        if app_id in apps:
            return apps[app_id]
    for app_id in assoc.added:
        if app_id in apps:
            return apps[app_id]
    # No explicit choice: the handler with the highest InitialPreference
    # (KDE's rule), then desktop-file precedence order.
    handlers = [a for a in apps.values() if _declares(a, ft.names) and a.id not in assoc.removed]
    if handlers:
        return max(handlers, key=lambda a: a.initial_preference)  # max() keeps the first on ties
    # Fall back through parent types (e.g. text/x-python -> text/plain).
    for parent in ft.ancestors:
        if parent in GENERIC - {"text/plain"}:
            continue
        pft = from_mime(parent)
        if pft:
            app = current_default(pft)
            if app:
                return app
    return None


def user_default(ft: FileType) -> str | None:
    """The default set in the user's own mimeapps.list, if any (app ID)."""
    for path in [*mimeapps.user_desktop_files(), mimeapps.user_file()]:
        if path.is_file():
            f = mimeapps.MimeAppsFile.load(path)
            for name in ft.names:
                vals = f.get(mimeapps.DEFAULTS, name)
                if vals:
                    return vals[0]
    return None


def choices_for(ft: FileType, include_hidden: bool = False) -> list[Choice]:
    """Every app, grouped by fit and sorted by name within a group.

    Apps with NoDisplay=true are only listed when they handle the type
    (many real handlers are hidden from menus) unless include_hidden is set.
    """
    apps = all_apps()
    assoc = mimeapps.associations_for(ft.names)
    current = current_default(ft)
    parents = [p for p in ft.ancestors if p not in GENERIC or p == "text/plain"]
    wildcard = ft.media_wildcard

    out: list[Choice] = []
    for app in apps.values():
        if current and app.id == current.id:
            out.append(Choice(app, Group.DEFAULT, "Opens this now"))
            continue
        if app.id in assoc.removed:
            group, reason = Group.OTHER, "Removed from this type's list"
        elif _declares(app, ft.names):
            group, reason = Group.RECOMMENDED, f"Handles {ft.mime}"
        elif app.id in assoc.added:
            group, reason = Group.RECOMMENDED, "Associated with this type before"
        elif hit := next((p for p in parents if p in app.mime_types), None):
            group, reason = Group.COMPATIBLE, f"Handles {hit}"
        elif wildcard in app.mime_types:
            group, reason = Group.COMPATIBLE, f"Handles {wildcard}"
        else:
            group, reason = Group.OTHER, ""
        if app.no_display and group == Group.OTHER and not include_hidden:
            continue
        out.append(Choice(app, group, reason))
    out.sort(key=lambda c: (c.group, c.app.name.casefold(), c.app.id))
    return out


def set_default(ft: FileType, app_id: str) -> Change:
    if app_id not in all_apps():
        raise KeyError(f"No installed application with ID {app_id!r}")
    change = mimeapps.set_default(ft.mime, app_id)
    refresh_caches()
    return change


def reset_default(ft: FileType) -> Change:
    change = mimeapps.Change([], [])
    for name in ft.names:
        c = mimeapps.reset_default(name)
        change.files += c.files
        change.backups += c.backups
    refresh_caches()
    return change


def undo():
    restored = mimeapps.undo_last()
    if restored:
        refresh_caches()
    return restored


def launch(app: AppInfo, paths: list[str]) -> None:
    _apps.launch(app, paths)


def refresh_caches() -> None:
    """Nudge desktop caches so the change shows up at once. Best effort."""
    for tool in ("kbuildsycoca6", "kbuildsycoca5"):
        exe = shutil.which(tool)
        if exe:
            subprocess.Popen(
                [exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
            )
            break
