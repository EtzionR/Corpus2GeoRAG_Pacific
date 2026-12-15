"""Frozen approved runtime declarations; see source_manifest.json."""

from __future__ import annotations

import html

import re

from dataclasses import dataclass

import mwparserfromhell as mw

from .filter_source_content import CITATION, CONTROL, DISPLAY_STYLES, IMAGE_KEYS, LIST_TEMPLATES, NAVIGATION, TEMPLATE_TEXT_GROUPS, normal, template_text_fields

from .recover_page_qids import PREFIXES, template_targets

@dataclass
class CleanText:
    text: str
    origins: list[tuple[int, int]]
    review_spans: list[tuple[int, int]]
    removed_spans: list[tuple[int, int]]
    source_length: int

def _intervals(spans: list[tuple[int, int]], length: int) -> list[tuple[int, int]]:
    for start, end in spans:
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= length:
            raise ValueError("Invalid end-exclusive source interval")
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged

def clean_text(
    text: str,
    excluded: list[tuple[int, int]] | None = None,
    uncertain: list[tuple[int, int]] | None = None,
) -> CleanText:
    """Keep supported visible values and their exact source character spans."""
    excluded = _intervals(excluded or [], len(text))
    reviews = _intervals(uncertain or [], len(text))
    hidden = bytearray(len(text))
    for start, end in excluded:
        hidden[start:end] = b"\1" * (end - start)
    chars: list[str] = []
    origins: list[tuple[int, int]] = []

    def emit(value: str, start: int, end: int | None = None) -> None:
        if end is not None:
            if any(hidden[start:end]):
                return
            chars.extend(value)
            origins.extend([(start, end)] * len(value))
        else:
            for i, char in enumerate(value, start):
                if not hidden[i]:
                    chars.append(char)
                    origins.append((i, i + 1))

    def separator(anchor: int) -> None:
        if chars and not chars[-1].isspace():
            emit("\n", anchor, anchor)

    def unknown(literal: str, start: int) -> None:
        emit(literal, start)
        reviews.append((start, start + len(literal)))

    def parameters(node: object, start: int) -> list[tuple[str, str, int]]:
        result = []
        cursor = start + 2 + len(str(node.name))
        for param in node.params:
            value = str(param.value)
            left = cursor + 1 + len(str(param)) - len(value)
            result.append((normal(param.name), value, left))
            cursor += 1 + len(str(param))
        return result

    def template(node: object, start: int) -> None:
        literal, family = str(node), normal(node.name)
        params = parameters(node, start)
        keys = [key for key, _, _ in params]
        if (
            family.startswith("cite ")
            or family in CITATION | CONTROL | NAVIGATION
            or family.startswith(("navbox", "sidebar", "defaultsort:"))
            or family.endswith("-stub")
        ):
            return
        if family in {"efn", "efn-lr", "refn", "note", "notetag"}:
            return
        if len(set(keys)) != len(keys):
            unknown(literal, start)
            return
        display: set[str] | None = None
        allowed: set[str] = set(keys)
        if family.startswith("infobox"):
            display = set(keys) - IMAGE_KEYS - DISPLAY_STYLES
            # In this ship template, class names the vessel class, not CSS styling.
            if family == "infobox ship/characteristics":
                display.add("class")
        elif family in {"nowrap", "nobr", "nobreak", "small", "big", "lang"}:
            display = {"2"} if family == "lang" else {"1"}
            allowed = {"1", "2", "3", "4", "5", "help", "lead", "extra", "extra2"}
        elif family in LIST_TEMPLATES:
            display = {key for key in keys if key.isdigit()}
            allowed = display | DISPLAY_STYLES | {"start", "type", "horizontal"}
        elif family in TEMPLATE_TEXT_GROUPS:
            selection = template_text_fields(node)
            if selection is None:
                unknown(literal, start)
                return
            display, controls = selection
            allowed = display | controls
        elif family == "font color":
            display = {"3"} if "3" in keys else {"2"}
            allowed = {"1", "2", "3"}
        if display is not None and display & set(keys) and not set(keys) - allowed:
            for key, value, left in params:
                if key in display:
                    if (
                        family.startswith("infobox")
                        or family in LIST_TEMPLATES
                        or family in TEMPLATE_TEXT_GROUPS
                    ):
                        separator(left)
                    visit(value, left)
            return
        # Reuse documented ship rules. Generated prefixes/punctuation use insertion
        # anchors; displayed parameter text retains its own literal source span.
        rules = template_targets(literal)
        rule = next(
            (r for r in rules if r["raw_start"] == 0 and r["raw_end"] == len(literal)), None
        )
        if rule and rule["template_status"] == "SUPPORTED_DOCUMENTED_SHIP_TARGET":
            values = {
                key: (value.strip(), left + len(value) - len(value.lstrip()))
                for key, value, left in params
            }

            def generated(value: str) -> tuple[str, int, int]:
                return value, start, start

            def field(key: str) -> tuple[str, int, int | None]:
                value, left = values.get(key, ("", start))
                return value, left, None

            name = field("2" if family == "ship" else "1")
            if family.startswith("sclass"):
                mode = values.get("3", ("", start))[0]
                pieces = [name]
                if mode != "5":
                    pieces.append(generated(" class" if mode == "4" else "-class"))
                if mode in {"", "0", "1", "2", "3"}:
                    pieces.extend([generated(" "), field("2")])
            else:
                prefix = field("1") if family == "ship" else generated(PREFIXES[family])
                identifier = field("3" if family == "ship" else "2")
                mode = values.get("4" if family == "ship" else "3", ("", start))[0]
                suffix = [generated(" ("), identifier, generated(")")] if identifier[0] else []
                pieces = {
                    "": [prefix, generated(" ") if prefix[0] else generated(""), name, *suffix],
                    "1": [identifier],
                    "2": [name],
                    "3": [name, *suffix],
                    "5": [
                        prefix,
                        generated(" ") if prefix[0] and identifier[0] else generated(""),
                        identifier,
                    ],
                    "6": [prefix, generated(" ") if prefix[0] else generated(""), name],
                }[mode]
            if "".join(p[0] for p in pieces) == rule["display_name"]:
                boundary = start
                for value, left, right in pieces:
                    if value and right is None:
                        if left < boundary:
                            # Reordered named parameters cannot preserve source order.
                            unknown(literal, start)
                            return
                        boundary = left + len(value)
                boundary = start
                for value, left, right in pieces:
                    if right is None:
                        emit(value, left)
                        if value:
                            boundary = left + len(value)
                    elif not any(hidden[start : start + len(literal)]):
                        emit(value, boundary, boundary)
                return
        unknown(literal, start)

    def visit(value: object, offset: int) -> None:
        cursor = offset
        code = value if isinstance(value, mw.wikicode.Wikicode) else mw.parse(str(value))
        for node in code.nodes:
            literal, kind = str(node), type(node).__name__
            end = cursor + len(literal)
            if kind == "Text":
                # The parser leaves malformed constructs as text. Keep them for review.
                malformed = re.search(
                    r"\{\{|\[\[|\}\}|\]\]|<!--|</?(?:ref|references|gallery)\b", literal, re.I
                )
                if malformed:
                    reviews.append((cursor + malformed.start(), end))
                at = 0
                for match in re.finditer(r"(?m)^[*#:;]+[ \t]*|__[A-Z_]+__", literal):
                    point = cursor + match.start()
                    if match.group().startswith("__") and match.group() not in {
                        "__TOC__",
                        "__NOTOC__",
                        "__FORCETOC__",
                        "__NOEDITSECTION__",
                    }:
                        reviews.append((point, cursor + match.end()))
                        continue
                    # A Text node can begin after an inline link/tag, mid-sentence.
                    if (
                        not match.group().startswith("__")
                        and point
                        and text[point - 1] not in "\r\n"
                    ):
                        continue
                    emit(literal[at : match.start()], cursor + at)
                    at = match.end()
                emit(literal[at:], cursor + at)
            elif kind == "HTMLEntity":
                emit(html.unescape(literal), cursor, end)
            elif kind == "Wikilink":
                title = str(node.title).strip()
                # A leading colon turns a category/file instruction into a visible link.
                if title.startswith(":") or title.split(":", 1)[0].casefold() not in {
                    "file",
                    "image",
                    "category",
                }:
                    visible = node.text if node.text is not None else node.title
                    left = cursor + 2 + (len(str(node.title)) + 1 if node.text is not None else 0)
                    if node.text is None and title.startswith(":"):
                        skip = str(visible).index(":") + 1
                        visible, left = str(visible)[skip:], left + skip
                    visit(visible, left)
            elif kind == "Template":
                template(node, cursor)
            elif kind == "Heading":
                separator(cursor)
                visit(node.title, cursor + node.level)
                separator(end)
            elif kind == "ExternalLink":
                if node.title is not None:
                    left = cursor + 1 + len(str(node.url)) + (0 if node.suppress_space else 1)
                    visit(node.title, left)
            elif kind == "Tag":
                tag = normal(node.tag)
                if tag in {"ref", "references"}:
                    pass
                elif tag in {
                    "b",
                    "i",
                    "em",
                    "strong",
                    "span",
                    "small",
                    "big",
                    "sup",
                    "sub",
                    "p",
                    "div",
                    "blockquote",
                    "poem",
                    "table",
                    "tr",
                    "td",
                    "th",
                    "li",
                    "ul",
                    "ol",
                    "br",
                    "hr",
                }:
                    blocks = {"p", "div", "blockquote", "poem", "table", "tr", "li", "ul", "ol"}
                    if tag in blocks | {"td", "th", "br", "hr"}:
                        separator(cursor)
                    if not node.self_closing:
                        if node.wiki_markup:
                            opening = (
                                len(node.wiki_markup)
                                + sum(len(str(a)) for a in node.attributes)
                                + len(node.padding or "")
                                + len(node.wiki_style_separator or "")
                            )
                        else:
                            opening = (
                                1
                                + len(str(node.tag))
                                + sum(len(str(a)) for a in node.attributes)
                                + len(node.padding or "")
                                + 1
                            )
                        contents = str(node.contents)
                        if literal[opening : opening + len(contents)] != contents:
                            raise ValueError("Parser tag source offsets do not round-trip")
                        visit(node.contents, cursor + opening)
                    if tag in blocks:
                        separator(end)
                else:
                    unknown(literal, cursor)
            elif kind != "Comment":
                unknown(literal, cursor)
            cursor = end
        if cursor != offset + len(str(value)):
            raise ValueError("Parser source offsets do not round-trip")

    visit(text, 0)
    present = bytearray(len(text))
    for start, end in origins:
        present[start:end] = b"\1" * (end - start)
    removed = [(m.start(), m.end()) for m in re.finditer(b"\0+", present)]
    return CleanText("".join(chars), origins, _intervals(reviews, len(text)), removed, len(text))
