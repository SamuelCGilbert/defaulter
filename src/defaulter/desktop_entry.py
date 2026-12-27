"""Minimal, spec-compliant reader for freedesktop.org desktop entries.

Follows the Desktop Entry Specification 1.5: key files with groups, value
escapes, ``;``-separated lists and localised keys (``Name[de_DE]``).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_LOCALE_KEY = re.compile(r"^([A-Za-z0-9-]+)\[([^\]]+)\]$")


_ESCAPES = {"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}


def unescape(value: str) -> str:
    out = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append(_ESCAPES.get(nxt, "\\" + nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def split_list(value: str) -> list[str]:
    """Split a ``;``-separated value, honouring ``\\;`` escapes."""
    items: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value) and value[i + 1] == ";":
            cur.append(";")
            i += 2
            continue
        if ch == ";":
            items.append(unescape("".join(cur)))
            cur = []
        else:
            cur.append(ch)
        i += 1
    if cur:
        items.append(unescape("".join(cur)))
    return [x for x in (s.strip() for s in items) if x]


def locale_candidates(lang: str | None = None) -> list[str]:
    """Locale keys to try, most specific first (spec: lang_COUNTRY@MODIFIER ...)."""
    if lang is None:
        for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
            lang = os.environ.get(var)
            if lang:
                break
    if not lang or lang in ("C", "POSIX"):
        return []
    # lang_COUNTRY.ENCODING@MODIFIER -> drop the encoding.
    lang, _, modifier = lang.partition("@")
    lang = lang.split(".", 1)[0]
    base, _, country = lang.partition("_")
    cands = []
    if country and modifier:
        cands.append(f"{base}_{country}@{modifier}")
    if country:
        cands.append(f"{base}_{country}")
    if modifier:
        cands.append(f"{base}@{modifier}")
    cands.append(base)
    return cands


@dataclass
class KeyFile:
    groups: dict[str, dict[str, str]] = field(default_factory=dict)

    @classmethod
    def parse(cls, text: str) -> KeyFile:
        kf = cls()
        group: dict[str, str] | None = None
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                name = line[1:-1]
                # Spec: duplicate groups are invalid; keep the first.
                group = kf.groups.setdefault(name, {})
                continue
            if group is None or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            # First occurrence wins, like GLib.
            group.setdefault(key, value.strip())
        return kf

    @classmethod
    def load(cls, path: str | os.PathLike) -> KeyFile:
        return cls.parse(Path(path).read_text(encoding="utf-8", errors="replace"))

    def get(self, group: str, key: str, default: str | None = None) -> str | None:
        return self.groups.get(group, {}).get(key, default)

    def get_localized(self, group: str, key: str, langs: list[str] | None = None) -> str | None:
        g = self.groups.get(group, {})
        for loc in langs if langs is not None else locale_candidates():
            v = g.get(f"{key}[{loc}]")
            if v is not None:
                return unescape(v)
        v = g.get(key)
        return unescape(v) if v is not None else None

    def get_bool(self, group: str, key: str) -> bool:
        return (self.get(group, key) or "").strip().lower() == "true"

    def get_list(self, group: str, key: str) -> list[str]:
        v = self.get(group, key)
        return split_list(v) if v else []
