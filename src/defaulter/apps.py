"""Discover installed applications from .desktop files and launch them."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import xdg
from .desktop_entry import KeyFile

GROUP = "Desktop Entry"


@dataclass(frozen=True)
class AppInfo:
    id: str  # desktop file ID, e.g. "org.kde.kate.desktop"
    path: Path
    name: str
    generic_name: str = ""
    comment: str = ""
    icon: str = ""  # theme icon name or absolute path
    exec: str = ""
    try_exec: str = ""
    terminal: bool = False
    no_display: bool = False
    mime_types: tuple[str, ...] = field(default_factory=tuple)
    categories: tuple[str, ...] = field(default_factory=tuple)
    keywords: tuple[str, ...] = field(default_factory=tuple)
    flatpak_id: str = ""  # X-Flatpak, set for Flatpak apps
    snap: bool = False
    initial_preference: int = 0  # KDE's tie-breaker between handlers (higher wins)

    @property
    def source(self) -> str:
        """Short human label for where the app came from."""
        if self.flatpak_id:
            return "Flatpak"
        if self.snap:
            return "Snap"
        p = str(self.path)
        if p.startswith(str(xdg.data_home())):
            return "User"
        return "System"


def desktop_file_id(path: Path, apps_dir: Path) -> str:
    """Spec: the path below applications/ with '/' replaced by '-'."""
    rel = path.relative_to(apps_dir)
    return "-".join(rel.parts)


def _visible_here(kf: KeyFile) -> bool:
    desktops = xdg.current_desktops()
    only = [d.lower() for d in kf.get_list(GROUP, "OnlyShowIn")]
    not_in = [d.lower() for d in kf.get_list(GROUP, "NotShowIn")]
    if only and not any(d in only for d in desktops):
        return False
    return not (not_in and any(d in not_in for d in desktops))


def _try_exec_ok(try_exec: str) -> bool:
    if not try_exec:
        return True
    if os.path.isabs(try_exec):
        return os.access(try_exec, os.X_OK)
    return shutil.which(try_exec) is not None


def parse_app(app_id: str, path: Path) -> AppInfo | None:
    """Parse a .desktop file. Returns None for entries that are not launchable
    applications (wrong type, Hidden, no Exec, missing TryExec, wrong desktop)."""
    try:
        kf = KeyFile.load(path)
    except OSError:
        return None
    if GROUP not in kf.groups:
        return None
    if (kf.get(GROUP, "Type") or "Application") != "Application":
        return None
    if kf.get_bool(GROUP, "Hidden"):
        return None
    exec_ = kf.get(GROUP, "Exec") or ""
    if not exec_ and not kf.get_bool(GROUP, "DBusActivatable"):
        return None
    try_exec = kf.get(GROUP, "TryExec") or ""
    if not _try_exec_ok(try_exec):
        return None
    if not _visible_here(kf):
        return None
    name = kf.get_localized(GROUP, "Name") or app_id.removesuffix(".desktop")
    return AppInfo(
        id=app_id,
        path=path,
        name=name,
        generic_name=kf.get_localized(GROUP, "GenericName") or "",
        comment=kf.get_localized(GROUP, "Comment") or "",
        icon=kf.get(GROUP, "Icon") or "",
        exec=exec_,
        try_exec=try_exec,
        terminal=kf.get_bool(GROUP, "Terminal"),
        no_display=kf.get_bool(GROUP, "NoDisplay"),
        mime_types=tuple(kf.get_list(GROUP, "MimeType")),
        categories=tuple(kf.get_list(GROUP, "Categories")),
        keywords=tuple(kf.get_list(GROUP, "Keywords")),
        flatpak_id=kf.get(GROUP, "X-Flatpak") or "",
        snap="/snapd/" in str(path) or bool(kf.get(GROUP, "X-SnapInstanceName")),
        initial_preference=_int(kf.get(GROUP, "InitialPreference")),
    )


def _int(v: str | None) -> int:
    try:
        return int(v or 0)
    except ValueError:
        return 0


def iter_desktop_files() -> dict[str, Path]:
    """Map desktop ID -> file, honouring precedence (first directory wins)."""
    found: dict[str, Path] = {}
    for apps_dir in xdg.application_dirs():
        if not apps_dir.is_dir():
            continue
        for root, dirs, files in os.walk(apps_dir, followlinks=True):
            dirs.sort()
            for fn in sorted(files):
                if not fn.endswith(".desktop"):
                    continue
                path = Path(root) / fn
                try:
                    app_id = desktop_file_id(path, apps_dir)
                except ValueError:
                    continue
                found.setdefault(app_id, path)
    return found


def load_apps() -> dict[str, AppInfo]:
    """All launchable applications, keyed by desktop ID. A Hidden entry in a
    higher-precedence directory removes the app, as the spec requires."""
    apps: dict[str, AppInfo] = {}
    for app_id, path in iter_desktop_files().items():
        info = parse_app(app_id, path)
        if info is not None:
            apps[app_id] = info
    return apps


# --- Launching -------------------------------------------------------------

_FIELD_CODES = set("fFuUickdDnNvm")


def _split_exec(exec_: str) -> list[str]:
    # Exec uses its own quoting rules, close enough to POSIX shell words for
    # real-world entries. Key-file escapes ("\\\\" -> "\\") are undone first.
    return shlex.split(exec_.replace("\\\\", "\\"))


def expand_exec(app: AppInfo, paths: list[str]) -> list[str]:
    """Build argv from the Exec line for the given local file paths."""
    args: list[str] = []
    used_files = False
    for word in _split_exec(app.exec):
        if word in ("%F", "%U"):
            args.extend(paths)
            used_files = True
            continue
        if word in ("%f", "%u"):
            if paths:
                args.append(paths[0])
            used_files = True
            continue
        if word == "%i":
            if app.icon:
                args.extend(["--icon", app.icon])
            continue
        out = []
        i = 0
        while i < len(word):
            if word[i] == "%" and i + 1 < len(word):
                code = word[i + 1]
                if code == "%":
                    out.append("%")
                elif code in ("f", "u") and paths:
                    out.append(paths[0])
                    used_files = True
                elif code == "c":
                    out.append(app.name)
                elif code == "k":
                    out.append(str(app.path))
                elif code not in _FIELD_CODES:
                    out.append(word[i : i + 2])
                i += 2
                continue
            out.append(word[i])
            i += 1
        if out:
            args.append("".join(out))
    if paths and not used_files:
        args.extend(paths)
    return args


def launch(app: AppInfo, paths: list[str]) -> subprocess.Popen:
    """Start the app detached from us, with the given files."""
    gio = shutil.which("gio")
    if gio and app.path.is_file():
        # gio handles DBusActivatable, Terminal=true and field codes for us.
        cmd = [gio, "launch", str(app.path), *paths]
    else:
        cmd = expand_exec(app, paths)
        if app.terminal:
            term = shutil.which("konsole") or shutil.which("x-terminal-emulator") or shutil.which("xterm")
            if term:
                cmd = [term, "-e", *cmd]
    return subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
