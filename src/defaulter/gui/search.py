"""Rank applications and file types for keyboard selection."""

from __future__ import annotations

from dataclasses import replace

from .. import api
from ..fuzzy import match

# Explicit examples keep the scope of each change visible (one MIME type).
COMMON = {
    "Links": ("x-scheme-handler/https", "x-scheme-handler/http", "x-scheme-handler/mailto"),
    "Files": ("pdf", "txt", "jpg", "png", "mp3", "mp4", "zip"),
}
LINK_NAMES = {
    "x-scheme-handler/https": "Web browser",
    "x-scheme-handler/http": "Web browser",
    "x-scheme-handler/mailto": "Email client",
}


# Category names people use in the app menu, in preferred order for ties.
KEYWORDS = {
    "x-scheme-handler/https": ("web browser", "browser"),
    "x-scheme-handler/http": ("web browser", "browser"),
    "x-scheme-handler/mailto": ("mail", "email", "mail client"),
    "text/plain": ("text",),
    "image/jpeg": ("images", "photos"),
    "image/png": ("images",),
    "audio/mpeg": ("music", "audio"),
    "video/mp4": ("videos",),
    "application/zip": ("archives",),
}


def app_results(choices: list[api.Choice], query: str) -> list[api.Choice]:
    if not query:
        return choices
    hits = []
    for choice in choices:
        app = choice.app
        score = match(query, [app.name, app.generic_name, app.id, *app.keywords])
        if score is not None:
            hits.append((score, choice))
    # The API's fit order breaks ties. A precise name beats a weak keyword hit
    # even when that keyword belongs to the current default.
    hits.sort(key=lambda hit: hit[0], reverse=True)
    return [choice for _, choice in hits]


def _exact_type(types: list[api.FileType], query: str) -> api.FileType | None:
    # An extension can map to multiple types. Keep Qt's preferred type and
    # alternatives so that the picker can offer the same switch as a file.
    if query.startswith(("/", "~/", "mailto:")) or "://" in query:
        try:
            return api.resolve(query)
        except ValueError:
            return None
    if "/" in query:
        return api.from_mime(query)
    if " " not in query:
        ft = api.from_extension(query)
        if ft.mime != "application/octet-stream":
            return ft
        scheme = f"x-scheme-handler/{query.lower()}"
        return next((ft for ft in types if ft.mime == scheme), None)
    return None


def type_results(types: list[api.FileType], query: str) -> list[api.FileType]:
    hits = []
    for ft in types:
        keywords = KEYWORDS.get(ft.mime, ())
        fields = [ft.comment, *ft.names, *ft.patterns, *keywords]
        score = match(query, fields)
        if score is not None:
            for keyword in keywords:
                bonus = match(query, [keyword])
                if bonus is not None:
                    score = max(score, bonus)
            priority = list(KEYWORDS).index(ft.mime) if keywords else len(KEYWORDS)
            hits.append((-score, priority, ft.comment, ft))
    hits.sort(key=lambda hit: hit[:3])
    results = [hit[-1] for hit in hits]
    exact = _exact_type(types, query)
    if exact:
        results = [exact, *(ft for ft in results if ft.mime != exact.mime)]
    return results


def with_extension(ft: api.FileType) -> api.FileType:
    if ft.extension or ft.path:
        return ft
    for pattern in ft.patterns:
        if pattern.startswith("*.") and pattern[2:].isalnum():
            return replace(ft, extension=pattern[2:])
    return ft
