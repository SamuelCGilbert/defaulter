"""Work out which MIME type a file, extension or name refers to.

Uses Qt's QMimeDatabase, which reads the same shared-mime-info database as
Dolphin, Nautilus and xdg-mime, so we agree with the file manager.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from PySide6.QtCore import QMimeDatabase, QMimeType

_db: QMimeDatabase | None = None

# Too generic to be useful as "can open" evidence.
GENERIC = {"application/octet-stream", "text/plain", "all/all", "all/allfiles"}


def db() -> QMimeDatabase:
    global _db
    if _db is None:
        _db = QMimeDatabase()
    return _db


@dataclass(frozen=True)
class FileType:
    mime: str  # canonical name, e.g. "video/x-matroska"
    comment: str  # human description, e.g. "Matroska video"
    icon_name: str
    generic_icon_name: str
    patterns: tuple[str, ...]  # e.g. ("*.mkv",)
    aliases: tuple[str, ...]
    ancestors: tuple[str, ...]  # every parent type, nearest first
    extension: str = ""  # the extension the user started from, if any
    path: str = ""  # the file the user started from, if any
    alternatives: tuple[str, ...] = field(default_factory=tuple)  # other types sharing the extension

    @property
    def names(self) -> list[str]:
        """The type and its aliases: every key mimeapps.list may use for it."""
        return [self.mime, *self.aliases]

    @property
    def media_wildcard(self) -> str:
        return self.mime.split("/", 1)[0] + "/*"


def _from_qt(mt: QMimeType, **extra) -> FileType:
    return FileType(
        mime=mt.name(),
        comment=mt.comment() or mt.name(),
        icon_name=mt.iconName(),
        generic_icon_name=mt.genericIconName(),
        patterns=tuple(mt.globPatterns()),
        aliases=tuple(mt.aliases()),
        ancestors=tuple(mt.allAncestors()),
        **extra,
    )


def _extension_of(name: str) -> str:
    base = os.path.basename(name)
    if "." not in base.strip("."):
        return ""
    # Prefer the longest known multi-part suffix (tar.gz) via the database.
    suffix = db().suffixForFileName(base)
    return suffix or base.rsplit(".", 1)[1]


SCHEME_PREFIX = "x-scheme-handler/"
_SCHEME_LABELS = {
    "http": "Web links (http)",
    "https": "Web links (https)",
    "mailto": "Email links (mailto)",
    "tel": "Phone links (tel)",
    "magnet": "Magnet links",
}


def from_scheme(scheme: str) -> FileType:
    """Link handlers (x-scheme-handler/https) are not in the MIME database
    but are set the same way; this is how the default browser is chosen."""
    scheme = scheme.lower().rstrip(":/")
    icon = {"http": "internet-web-browser", "https": "internet-web-browser", "mailto": "internet-mail"}.get(
        scheme, "applications-internet"
    )
    return FileType(
        mime=SCHEME_PREFIX + scheme,
        comment=_SCHEME_LABELS.get(scheme, f"{scheme}: links"),
        icon_name=icon,
        generic_icon_name=icon,
        patterns=(),
        aliases=(),
        ancestors=(),
    )


def from_mime(name: str) -> FileType | None:
    if name.startswith(SCHEME_PREFIX) and len(name) > len(SCHEME_PREFIX):
        return from_scheme(name[len(SCHEME_PREFIX) :])
    mt = db().mimeTypeForName(name)
    return _from_qt(mt) if mt.isValid() else None


def installed_types() -> list[FileType]:
    """Types known to the desktop's shared MIME database."""
    return [_from_qt(mt) for mt in db().allMimeTypes()]


def from_extension(ext: str) -> FileType:
    ext = ext.lstrip(".").lstrip("*.")
    fake = f"file.{ext}"
    matches = [m for m in db().mimeTypesForFileName(fake) if m.isValid()]
    if not matches:
        mt = db().mimeTypeForName("application/octet-stream")
        return _from_qt(mt, extension=ext)
    best = db().mimeTypeForFile(fake, QMimeDatabase.MatchMode.MatchExtension)
    if not best.isValid() or best.name() not in [m.name() for m in matches]:
        best = matches[0]
    alts = tuple(m.name() for m in matches if m.name() != best.name())
    return _from_qt(best, extension=ext, alternatives=alts)


def from_path(path: str) -> FileType:
    """Type of an existing file. Goes by the extension first, as file managers
    do for associations, and only sniffs the content when the extension is
    unknown or missing."""
    path = os.path.abspath(path)
    ext = _extension_of(path)
    if os.path.isdir(path):
        return _from_qt(db().mimeTypeForName("inode/directory"), path=path)
    if ext:
        ft = from_extension(ext)
        if ft.mime != "application/octet-stream":
            return FileType(**{**ft.__dict__, "path": path})
    mt = db().mimeTypeForFile(path, QMimeDatabase.MatchMode.MatchDefault)
    return _from_qt(mt, extension=ext, path=path)


def resolve(target: str) -> FileType:
    """Accept a file path, '.ext' / 'ext', or a MIME type name."""
    t = target.strip()
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", t) and not t.lower().startswith("file://"):
        return from_scheme(t.split(":", 1)[0])  # a URL: its link handler
    if t.lower().startswith("mailto:"):
        return from_scheme("mailto")
    if t.lower().startswith("file://"):
        from urllib.parse import unquote, urlparse

        t = unquote(urlparse(t).path)
    if os.path.exists(t):
        return from_path(t)
    if "/" in t and not t.startswith((".", "/", "~")):
        ft = from_mime(t)
        if ft:
            return ft
        raise ValueError(f"Unknown MIME type: {t}")
    if t.startswith("~"):
        p = os.path.expanduser(t)
        if os.path.exists(p):
            return from_path(p)
    if "/" in t or os.sep in t:
        # A path that doesn't exist: still go by its name.
        ext = _extension_of(t)
        if not ext:
            raise ValueError(f"No such file and no extension: {t}")
        return FileType(**{**from_extension(ext).__dict__, "path": os.path.abspath(t)})
    if "." in t.strip(".") and not t.startswith("."):
        return from_extension(_extension_of(t))  # a file name like "notes.md"
    return from_extension(t)
