"""Read and write mimeapps.list (XDG MIME Applications Associations spec 1.0.1).

Writes are surgical: only the lines for the MIME type being changed are
touched, everything else (comments, ordering, other sections) is preserved,
a timestamped backup is taken first and the file is replaced atomically.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import xdg
from .desktop_entry import split_list

DEFAULTS = "Default Applications"
ADDED = "Added Associations"
REMOVED = "Removed Associations"

BACKUP_KEEP = 30


def lookup_files() -> list[Path]:
    """mimeapps.list files in precedence order (highest first), per the spec."""
    desktops = xdg.current_desktops()

    def level(d: Path) -> list[Path]:
        return [d / f"{desk}-mimeapps.list" for desk in desktops] + [d / "mimeapps.list"]

    files: list[Path] = []
    files += level(xdg.config_home())
    for d in xdg.config_dirs():
        files += level(d)
    files += level(xdg.data_home() / "applications")
    for d in xdg.data_dirs():
        files += level(d / "applications")
    return files


def user_file() -> Path:
    """The file we write to: $XDG_CONFIG_HOME/mimeapps.list."""
    return xdg.config_home() / "mimeapps.list"


def user_desktop_files() -> list[Path]:
    """Desktop-specific user files (e.g. kde-mimeapps.list). They override
    mimeapps.list, so a stale default there must be updated too."""
    return [xdg.config_home() / f"{d}-mimeapps.list" for d in xdg.current_desktops()]


# --- Parsing ---------------------------------------------------------------


@dataclass
class _Line:
    text: str
    group: str | None  # group the line belongs to; None before any header
    key: str | None = None  # set for key=value lines


@dataclass
class MimeAppsFile:
    path: Path
    lines: list[_Line] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> MimeAppsFile:
        f = cls(path)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return f
        group: str | None = None
        for raw in text.splitlines():
            s = raw.strip()
            if s.startswith("[") and s.endswith("]"):
                group = s[1:-1]
                f.lines.append(_Line(raw, group))
                continue
            key = None
            if group is not None and "=" in s and not s.startswith("#"):
                key = s.split("=", 1)[0].strip()
            f.lines.append(_Line(raw, group, key))
        return f

    # reading

    def get(self, group: str, mime: str) -> list[str]:
        for ln in self.lines:
            if ln.group == group and ln.key == mime:
                return split_list(ln.text.split("=", 1)[1])
        return []

    def groups(self) -> dict[str, dict[str, list[str]]]:
        out: dict[str, dict[str, list[str]]] = {}
        for ln in self.lines:
            if ln.key is not None and ln.group is not None:
                out.setdefault(ln.group, {}).setdefault(ln.key, split_list(ln.text.split("=", 1)[1]))
        return out

    # editing

    def set(self, group: str, mime: str, values: list[str]) -> None:
        """Set (or, with an empty list, delete) one key, keeping its position."""
        new_text = f"{mime}={';'.join(values)};" if values else None
        idx = [i for i, ln in enumerate(self.lines) if ln.group == group and ln.key == mime]
        if idx:
            first = idx[0]
            for i in reversed(idx[1:]):  # drop duplicates
                del self.lines[i]
            if new_text is None:
                del self.lines[first]
            else:
                self.lines[first] = _Line(new_text, group, mime)
            return
        if new_text is None:
            return
        header = [i for i, ln in enumerate(self.lines) if ln.key is None and ln.group == group and ln.text.strip() == f"[{group}]"]
        if not header:
            if self.lines and self.lines[-1].text.strip():
                self.lines.append(_Line("", self.lines[-1].group))
            self.lines.append(_Line(f"[{group}]", group))
            self.lines.append(_Line(new_text, group, mime))
            return
        # Insert after the last key=value line of that group (before trailing blanks).
        insert_at = header[0] + 1
        for i in range(header[0] + 1, len(self.lines)):
            ln = self.lines[i]
            if ln.group != group:
                break
            if ln.text.strip():
                insert_at = i + 1
        self.lines.insert(insert_at, _Line(new_text, group, mime))

    def render(self) -> str:
        return "\n".join(ln.text for ln in self.lines) + ("\n" if self.lines else "")

    def save(self, backup: bool = True) -> Path | None:
        """Atomically write the file; returns the backup path, if one was made."""
        target = Path(os.path.realpath(self.path))  # keep dotfile symlinks intact
        target.parent.mkdir(parents=True, exist_ok=True)
        backup_path = make_backup(target) if backup else None
        mode = target.stat().st_mode & 0o777 if target.exists() else 0o644
        fd, tmp = tempfile.mkstemp(prefix=".mimeapps.", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(self.render())
            os.chmod(tmp, mode)
            os.replace(tmp, target)
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise
        return backup_path


# --- Backups ---------------------------------------------------------------


def backup_dir() -> Path:
    return xdg.state_home() / "defaulter" / "backups"


def make_backup(target: Path) -> Path:
    """Copy target into the backup folder. A missing target is backed up as an
    empty file, so undoing the change that created it empties it again."""
    d = backup_dir()
    d.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000_000:09d}"
    dest = d / f"{stamp}__{target.name}"
    if target.exists():
        shutil.copy2(target, dest)
    else:
        dest.write_bytes(b"")
    # Remember where it came from, for undo.
    (d / f"{stamp}__{target.name}.origin").write_text(str(target), encoding="utf-8")
    _prune_backups(d)
    return dest


def _prune_backups(d: Path) -> None:
    backups = sorted(p for p in d.iterdir() if not p.name.endswith(".origin"))
    for old in backups[:-BACKUP_KEEP]:
        old.unlink(missing_ok=True)
        Path(str(old) + ".origin").unlink(missing_ok=True)


def list_backups() -> list[tuple[Path, Path]]:
    """(backup, original path) pairs, newest first."""
    d = backup_dir()
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.iterdir(), reverse=True):
        if p.name.endswith(".origin"):
            continue
        origin = Path(str(p) + ".origin")
        if origin.exists():
            out.append((p, Path(origin.read_text(encoding="utf-8").strip())))
    return out


# --- Effective associations --------------------------------------------------


@dataclass
class Associations:
    """Merged view of all mimeapps.list files for one MIME type."""

    defaults: list[str]  # candidate defaults, highest precedence first
    added: list[str]
    removed: set[str]
    default_source: dict[str, Path]  # app id -> file it was set as default in


def associations_for(mimes: list[str]) -> Associations:
    """Merge the lookup files for a MIME type (and its aliases).

    Per spec, a removal applies to the level it is in and all lower levels,
    so an app added at a low level but removed at a higher one stays removed.
    """
    defaults: list[str] = []
    added: list[str] = []
    removed: set[str] = set()
    source: dict[str, Path] = {}
    for path in lookup_files():
        if not path.is_file():
            continue
        f = MimeAppsFile.load(path)
        for mime in mimes:
            for app in f.get(DEFAULTS, mime):
                if app not in defaults:
                    defaults.append(app)
                    source.setdefault(app, path)
            for app in f.get(ADDED, mime):
                if app not in added and app not in removed:
                    added.append(app)
            removed.update(f.get(REMOVED, mime))
    return Associations(defaults, added, removed, source)


@dataclass
class Change:
    files: list[Path]
    backups: list[Path]


def set_default(mime: str, app_id: str) -> Change:
    """Make app_id the default for mime, the way KDE's own settings do:
    first in [Default Applications] and [Added Associations], and not in
    [Removed Associations]. Also fixes desktop-specific user files that
    would otherwise override the change."""
    written: list[Path] = []
    backups: list[Path] = []

    f = MimeAppsFile.load(user_file())
    f.set(DEFAULTS, mime, [app_id])
    added = [a for a in f.get(ADDED, mime) if a != app_id]
    f.set(ADDED, mime, [app_id, *added])
    f.set(REMOVED, mime, [a for a in f.get(REMOVED, mime) if a != app_id])
    b = f.save()
    written.append(f.path)
    if b:
        backups.append(b)

    for path in user_desktop_files():
        if not path.is_file():
            continue
        df = MimeAppsFile.load(path)
        touched = False
        if df.get(DEFAULTS, mime):
            df.set(DEFAULTS, mime, [app_id])
            touched = True
        rem = df.get(REMOVED, mime)
        if app_id in rem:
            df.set(REMOVED, mime, [a for a in rem if a != app_id])
            touched = True
        if touched:
            b = df.save()
            written.append(df.path)
            if b:
                backups.append(b)
    return Change(written, backups)


def reset_default(mime: str) -> Change:
    """Remove the user's own default for mime, so the system default applies.

    The old default is also taken out of [Added Associations]: KDE and GLib
    both treat that list as a preference order, so leaving it first there
    would keep it the default. Other added apps are left alone."""
    written: list[Path] = []
    backups: list[Path] = []
    for path in [user_file(), *user_desktop_files()]:
        if not path.is_file():
            continue
        f = MimeAppsFile.load(path)
        old = f.get(DEFAULTS, mime)
        if not old:
            continue
        f.set(DEFAULTS, mime, [])
        f.set(ADDED, mime, [a for a in f.get(ADDED, mime) if a not in old])
        b = f.save()
        written.append(f.path)
        if b:
            backups.append(b)
    return Change(written, backups)


def undo_last() -> Path | None:
    """Restore the newest backup over its original file. Returns the file
    restored, or None if there is nothing to undo. Call repeatedly to step
    further back."""
    backups = list_backups()
    if not backups:
        return None
    backup, original = backups[0]
    content = backup.read_bytes()
    backup.unlink()
    Path(str(backup) + ".origin").unlink(missing_ok=True)
    original.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mimeapps.", dir=original.parent)
    with os.fdopen(fd, "wb") as fh:
        fh.write(content)
    if original.exists():
        os.chmod(tmp, original.stat().st_mode & 0o777)
    os.replace(tmp, original)
    return original
