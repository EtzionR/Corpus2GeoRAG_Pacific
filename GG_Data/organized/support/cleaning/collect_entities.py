"""Frozen approved runtime declarations; see source_manifest.json."""

from __future__ import annotations

import re

PROTECTED = re.compile(r"<!--[\s\S]*?(?:-->|$)|<(?:nowiki|pre|source|syntaxhighlight|math)\b[^>]*/\s*>|<(nowiki|pre|source|syntaxhighlight|math)\b[^>]*>[\s\S]*?(?:</\1\s*>|$)", re.I)
