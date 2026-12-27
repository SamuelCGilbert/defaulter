"""Small fuzzy matcher for the app search box (no literal substring filters).

Scores a query against text as an ordered subsequence, rewarding matches at
word starts, consecutive runs and early positions, fzf-style. Multiple
space-separated terms must all match (in any field).
"""

from __future__ import annotations

import unicodedata


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def _is_boundary(text: str, i: int) -> bool:
    if i == 0:
        return True
    prev, cur = text[i - 1], text[i]
    return (not prev.isalnum()) or (prev.islower() and cur.isupper())


def score(query: str, text: str) -> float | None:
    """Score one term against one string. None means no match; higher is better."""
    if not query:
        return 0.0
    q, t = _fold(query), _fold(text)
    if not t:
        return None
    best: float | None = None
    # Try each start position of the first character; keep the best alignment.
    start = t.find(q[0])
    while start != -1:
        s = _align(q, t, text, start)
        if s is not None and (best is None or s > best):
            best = s
        start = t.find(q[0], start + 1)
    return best


def _align(q: str, t: str, raw: str, start: int) -> float | None:
    total = 0.0
    run = 0
    pos = start
    prev = -2
    for ch in q:
        pos = t.find(ch, pos)
        if pos == -1:
            return None
        bonus = 1.0
        if pos == prev + 1:
            run += 1
            bonus += 2.0 * run
        else:
            run = 0
            if prev >= 0:
                bonus -= min(0.1 * (pos - prev - 1), 1.0)  # gap penalty
        if pos < len(raw) and _is_boundary(raw, pos):
            bonus += 3.0
        total += bonus
        prev = pos
        pos += 1
    total -= 0.05 * start  # earlier is better
    if t.startswith(q):
        total += 5.0
    return total


def match(query: str, fields: list[str]) -> float | None:
    """Score a whole query (space-separated terms) against several fields.
    Every term must match some field; the first field (e.g. name) counts most."""
    terms = query.split()
    if not terms:
        return 0.0
    total = 0.0
    for term in terms:
        best = None
        for i, f in enumerate(fields):
            s = score(term, f)
            if s is not None:
                s *= 1.0 if i == 0 else 0.6
                best = s if best is None else max(best, s)
        if best is None:
            return None
        total += best
    return total
