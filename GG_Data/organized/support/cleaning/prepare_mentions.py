"""Frozen approved runtime declarations; see source_manifest.json."""

from __future__ import annotations

def positions(text: str, fragment: str) -> list[int]:
    """Keep every literal placement, including overlapping copies."""
    if not fragment:
        return []
    result, start = [], 0
    while (start := text.find(fragment, start)) >= 0:
        result.append(start)
        start += 1
    return result
