"""Frozen approved runtime declarations; see source_manifest.json."""

from __future__ import annotations

import re

import mwparserfromhell as mw

from .prepare_mentions import positions

from .recover_page_qids import PREFIXES, template_targets

CITATION = {
    "citation",
    "sfn",
    "sfnm",
    "sfnp",
    "harv",
    "harvnb",
    "harvtxt",
    "harvcol",
    "harvcolnb",
    "harvp",
    "harvc",
}

BACK = {
    "references",
    "sources",
    "bibliography",
    "further reading",
    "works cited",
    "cited works",
    "citations",
}

RELATED = {"see also", "external links"}

NOTES = {"notes", "footnotes", "explanatory notes"}

CONTROL = {
    "authority control",
    "short description",
    "defaultsort",
    "reflist",
    "refbegin",
    "refend",
    "commons category",
    "commons",
    "wikiquote",
    "portal",
    "portal bar",
    "ribbon devices",
    "rp",
    "use dmy dates",
    "use mdy dates",
    "use british english",
    "use american english",
    "citation needed",
    "cn",
    "fact",
    "clarify",
    "clarification needed",
    "update inline",
    "update",
    "when",
    "who",
    "which",
    "dubious",
    "disputed inline",
}

NAVIGATION = {
    "main",
    "see also",
    "further",
    "australian commando units of the second world war",
    "australian commando raids of the second world war",
}

IMAGE_KEYS = {"image", "image name", "logo", "signature", "image seal"}

CAPTION_KEYS = {"caption", "image caption", "map caption", "logo caption"}

DISPLAY_STYLES = {
    "align",
    "salign",
    "width",
    "style",
    "class",
    "liststyle",
    "itemstyle",
    "indent",
    "fontsize",
    "bgcolor",
    "border",
    "padding",
    "color",
    "clear",
}

QUOTE_GROUPS = (
    ("text", "content", "quotetext", "quote", "1"),
    ("sign", "cite", "author", "by", "personquoted", "2"),
    ("title", "publication", "ts", "quotesource", "3"),
    ("source", "4"),
    ("char", "character", "5"),
)

TEMPLATE_TEXT_GROUPS = {
    "nihongo": (("1",), ("2",), ("3",), ("extra", "4"), ("extra2", "5")),
    "nihongo2": (("1",),),
    **{name: QUOTE_GROUPS for name in ("blockquote", "quote", "quotation")},
    "quote box": (
        ("text", "content", "quotetext", "quote", "1"),
        ("author", "2"),
        ("source", "3"),
        ("title",),
    ),
}

LIST_TEMPLATES = {
    "plainlist",
    "plain list",
    "hlist",
    "ubl",
    "unbulleted list",
    "bulleted list",
    "ordered list",
}

def normal(value: object) -> str:
    return " ".join(str(value).replace("_", " ").split()).casefold()

def template_text_fields(node: object) -> tuple[set[str], set[str]] | None:
    """Return supported display/control keys, or preserve the template for review.

    These rules follow the documented fields, not arbitrary historical rendering.
    Source order is retained for monotonic character origins. Cquote is deliberately
    unsupported here: its positional meanings depend on namespace/template version.
    """
    family = normal(node.name)
    groups = TEMPLATE_TEXT_GROUPS[family]
    values = {normal(p.name): str(p.value).strip() for p in node.params}
    keys = set(values)
    fields = set().union(*map(set, groups))
    controls = (
        {"lead"}
        if family == "nihongo"
        else {"help"} if family == "nihongo2" else DISPLAY_STYLES | {"multiline"}
    )
    if family == "quote box":
        controls |= {
            "halign",
            "qalign",
            "quoted",
            "tclass",
            "qclass",
            "tstyle",
            "qstyle",
            "sstyle",
            "title bg",
            "title fnt",
        }
    if keys - fields - controls or any(len(keys & set(group)) > 1 for group in groups):
        return None
    if family == "nihongo" and not (values.get("2") or values.get("3")):
        return None
    if family in {"blockquote", "quote", "quotation", "quote box"}:
        if not any(values.get(key) for key in groups[0]):
            return None
        # Blockquote shows a character/speaker only with another attribution.
        if (
            family != "quote box"
            and keys & set(groups[4])
            and not any(values.get(key) for group in groups[1:4] for key in group)
        ):
            return None
    return keys & fields, controls

def citation_only_ref(contents: object) -> bool:
    """Match a complete short citation, never author/year inside explanatory prose."""
    text = " ".join(str(contents).replace("''", "").split())
    return (
        re.fullmatch(
            r"[A-ZÀ-ÖØ-Þ][\w’'.-]*(?:\s+(?:[A-ZÀ-ÖØ-Þ][\w’'.-]*|&|and|et|al\.?))*"
            r"(?:\s*(?:\((?:18|19|20)\d{2}[a-z]?\)|(?:18|19|20)\d{2}[a-z]?),?\s*|\s*,\s*)(?:pp?\.|pages?)\s*"
            r"[0-9ivxlcdm]+(?:\s*[-–—,]\s*[0-9ivxlcdm]+)*\.?",
            text,
        )
        is not None
    )

def source_intervals(raw: str) -> tuple[list[tuple], list[tuple]]:
    """Map parser nodes to literal source ranges, including nested exceptions."""
    code = mw.parse(raw)
    ship_rules = {(r["raw_start"], r["raw_end"]): r for r in template_targets(raw)}
    spans, headings = [], []

    def add(left: int, right: int, role: str, detail: str = "") -> None:
        if right > left:
            spans.append((left, right, role, detail))

    def gallery_filename(value: str) -> bool:
        return (
            re.fullmatch(
                r"(?is)\s*(?:(?:file|image):)?[^|\n{}<>]+\.(?:jpe?g|png|svg|gif|webp|tiff?)\s*",
                value,
            )
            is not None
        )

    def check_unparsed(wikicode: object, offset: int) -> None:
        # Unclosed constructs become Text nodes; never treat their contents as prose.
        for child in wikicode.nodes:
            literal = str(child)
            if type(child).__name__ == "Text":
                match = re.search(
                    r"\{\{|\[\[|\}\}|\]\]|<!--|</?(?:ref|references|gallery)\b",
                    literal,
                    re.I,
                )
                if match:
                    add(
                        offset + match.start(), offset + len(literal), "unparsed_markup"
                    )
            offset += len(literal)

    check_unparsed(code, 0)

    cursor = 0
    for node in code.nodes:
        if type(node).__name__ == "Heading":
            headings.append((cursor, node.level, str(node.title).strip()))
        cursor += len(str(node))
    if cursor != len(raw):
        raise ValueError("Parser did not preserve raw source positions")

    for kind, nodes in [
        ("template", code.filter_templates()),
        ("tag", code.filter_tags()),
        ("link", code.filter_wikilinks()),
        ("external", code.filter_external_links()),
        ("comment", code.filter_comments()),
        ("heading", code.filter_headings()),
    ]:
        seen = set()
        for node in nodes:
            literal = str(node)
            if literal in seen:
                continue
            seen.add(literal)
            for start in positions(raw, literal):
                end = start + len(literal)
                if kind in {"comment", "heading"}:
                    add(start, end, kind)
                elif kind == "template":
                    family = normal(node.name)
                    if family.startswith("cite ") or family in CITATION:
                        role = "citation"
                    elif family in {"london gazette", "csr"} and all(
                        normal(p.name)
                        in (
                            {"issue", "date", "page", "pages", "supp"}
                            if family == "london gazette"
                            else {"register", "id", "shipname", "access-date"}
                        )
                        or not str(p.value).strip()
                        for p in node.params
                    ):
                        role = "citation"
                    elif family.startswith("infobox"):
                        role = "infobox"
                    elif (
                        family in CONTROL
                        or family.endswith("-stub")
                        or family.startswith("defaultsort:")
                    ):
                        role = "page_control"
                    elif family in NAVIGATION or family.startswith(
                        ("navbox", "sidebar")
                    ):
                        role = "navigation"
                    elif family in {"efn", "efn-lr", "refn", "note", "notetag"}:
                        role = "reference_note"
                    elif family == "coord":
                        role = "coordinates"
                    else:
                        role = "unknown_template"
                    # For supported helpers, only specified display parameters are eligible.
                    display = set()
                    controls = set()
                    if family in {"ship", "sclass", "sclass2"} | set(PREFIXES):
                        rule = ship_rules.get((start, end), {})
                        if (
                            rule.get("template_status")
                            == "SUPPORTED_DOCUMENTED_SHIP_TARGET"
                        ):
                            params = {
                                str(p.name).strip(): str(p.value).strip()
                                for p in node.params
                            }
                            if family.startswith("sclass"):
                                display = (
                                    {"1"}
                                    if params.get("3") in {"4", "5"}
                                    else {"1", "2"}
                                )
                            else:
                                prefix = {"1"} if family == "ship" else set()
                                name = {"2" if family == "ship" else "1"}
                                identifier = {"3" if family == "ship" else "2"}
                                mode = params.get("4" if family == "ship" else "3", "")
                                display = {
                                    "": prefix | name | identifier,
                                    "1": identifier,
                                    "2": name,
                                    "3": name | identifier,
                                    "5": prefix | identifier,
                                    "6": prefix | name,
                                }[mode]
                            controls = set(params) - display
                    elif family in {
                        "nowrap",
                        "nobr",
                        "nobreak",
                        "small",
                        "big",
                        "lang",
                    }:
                        display = {"2"} if family == "lang" else {"1"}
                        controls = {"1"} if family == "lang" else set()
                    elif family in TEMPLATE_TEXT_GROUPS:
                        selection = template_text_fields(node)
                        if selection is not None:
                            display, controls = selection
                    elif family in LIST_TEMPLATES:
                        display = (
                            {"1"}
                            if family in {"plainlist", "plain list"}
                            else {
                                normal(p.name)
                                for p in node.params
                                if str(p.name).strip().isdigit()
                            }
                        )
                        controls = DISPLAY_STYLES | {"start", "type", "horizontal"}
                    elif family == "font color" and node.has("2"):
                        display = {"3"} if node.has("3") else {"2"}
                        controls = {"1", "2"} - display
                    elif family == "gallery":
                        positional = [
                            p for p in node.params if str(p.name).strip().isdigit()
                        ]
                        if (
                            positional
                            and len(positional) % 2 == 0
                            and all(
                                str(p.name).strip() == str(i + 1)
                                and (i % 2 or gallery_filename(str(p.value)))
                                for i, p in enumerate(positional)
                            )
                        ):
                            display = {str(p.name).strip() for p in positional[1::2]}
                            controls = (
                                {str(p.name).strip() for p in positional[::2]}
                                | DISPLAY_STYLES
                                | {"noborder", "mode", "height", "whitebg"}
                            )
                    elif family == "multiple image":
                        display = {
                            normal(p.name)
                            for p in node.params
                            if re.fullmatch(r"caption\d*|footer|header", normal(p.name))
                        }
                        controls = DISPLAY_STYLES | {
                            normal(p.name)
                            for p in node.params
                            if re.fullmatch(
                                r"(?:image|alt|width|height|link)\d*|direction|total width|perrow|image gap|caption align|footer align|header align",
                                normal(p.name),
                            )
                        }
                    elif family in {"flag", "flagcountry"}:
                        display = {"name"} if node.has("name") else {"1"}
                        controls = {"2", "size", "image", "variant"} | (
                            {"1"} if node.has("name") else set()
                        )
                    elif family in {"flagicon", "flagicon image", "usn flag"}:
                        role = "page_control"
                    if display:
                        role = "display_template"
                        keys = [normal(p.name) for p in node.params]
                        if len(keys) != len(set(keys)):
                            display, role = set(), "unknown_template"
                    add(start, end, role, family)
                    add(
                        start + 2,
                        start + 2 + len(str(node.name)),
                        "template_name",
                        family,
                    )
                    cursor = start + 2 + len(str(node.name))
                    for parameter in node.params:
                        value = str(parameter.value)
                        left = cursor + 1 + len(str(parameter)) - len(value)
                        right = left + len(value)
                        if raw[left:right] != value:
                            raise ValueError("Template parameter offset mismatch")
                        key = normal(parameter.name)
                        check_unparsed(parameter.value, left)
                        if parameter.showkey:
                            add(cursor + 1, left - 1, "parameter_key", key)
                        if display:
                            add(
                                left,
                                right,
                                (
                                    "display_value"
                                    if key in display
                                    else (
                                        "template_control"
                                        if key in controls
                                        else "unknown_template"
                                    )
                                ),
                                family + " / " + key,
                            )
                        if family.startswith("infobox") and (
                            key in IMAGE_KEYS
                            or key.startswith("image ")
                            and key not in CAPTION_KEYS
                            or key.endswith(" image")
                        ):
                            plain = (
                                "[[" not in value
                                and "{{" not in value
                                and re.search(
                                    r"\.(?:jpe?g|png|svg|gif|webp|tiff?|pdf)\b",
                                    value,
                                    re.I,
                                )
                            )
                            add(
                                left,
                                right,
                                "image_field" if plain else "image_field_review",
                                key,
                            )
                        if family.startswith("infobox") and key in CAPTION_KEYS:
                            add(left, right, "caption", key)
                        cursor += 1 + len(str(parameter))
                elif kind == "tag":
                    tag = normal(node.tag)
                    if (
                        node.contents is not None
                        and not node.wiki_markup
                        and tag != "gallery"
                    ):
                        content_start = literal.find(">") + 1
                        check_unparsed(node.contents, start + content_start)
                    if not node.wiki_markup and literal.startswith("<"):
                        # Tag attributes and closing tags are syntax, not displayed names.
                        add(start, start + literal.find(">") + 1, "tag_markup", tag)
                        closing = literal.rfind("</")
                        if closing >= 0:
                            add(start + closing, end, "tag_markup", tag)
                    role = {
                        "ref": "reference_note",
                        "references": "reference_note",
                        "table": "article_table",
                        "tr": "article_table",
                        "td": "article_table",
                        "th": "article_table",
                        "li": "article_list",
                        "ul": "article_list",
                        "ol": "article_list",
                        "blockquote": "quotation",
                        "gallery": "gallery_review",
                        "nowiki": "protected_text",
                        "pre": "protected_text",
                        "source": "protected_text",
                        "syntaxhighlight": "protected_text",
                        "math": "protected_text",
                    }.get(tag)
                    if tag == "gallery" and node.contents is not None:
                        # Gallery contents are opaque to the outer parser. Parse each
                        # supported caption locally and rebase every nested source range.
                        role = "gallery_construct"
                        line_start = start + literal.find(">") + 1
                        for line in str(node.contents).splitlines(keepends=True):
                            body = line.rstrip("\r\n")
                            filename, separator, caption = body.partition("|")
                            if not body.strip():
                                pass
                            elif gallery_filename(filename):
                                add(
                                    line_start,
                                    line_start + len(filename),
                                    "image_filename",
                                    filename.strip(),
                                )
                                if separator and caption:
                                    caption_start = line_start + len(filename) + 1
                                    fields = (
                                        mw.parse("{{media|" + caption + "}}")
                                        .filter_templates(recursive=False)[0]
                                        .params
                                    )
                                    add(
                                        caption_start,
                                        caption_start + len(caption),
                                        (
                                            "gallery_review"
                                            if len(fields) != 1
                                            else (
                                                "image_option"
                                                if re.match(
                                                    r"(?is)\s*(?:alt|link)\s*=", caption
                                                )
                                                else "caption"
                                            )
                                        ),
                                    )
                                    nested, _ = source_intervals(caption)
                                    for a, b, nested_role, detail in nested:
                                        add(
                                            caption_start + a,
                                            caption_start + b,
                                            nested_role,
                                            detail,
                                        )
                            else:
                                add(
                                    line_start, line_start + len(body), "gallery_review"
                                )
                            line_start += len(line)
                    if tag == "ref" and citation_only_ref(node.contents):
                        role = "citation"
                    if role:
                        add(start, end, role, tag)
                elif kind == "link":
                    add(start, end, "link_construct")
                    title = str(node.title).strip()
                    prefix = title.split(":", 1)[0].casefold()
                    if prefix == "category":
                        add(start, end, "category_metadata", title)
                    elif prefix in {"file", "image"}:
                        add(
                            start + 2,
                            start + 2 + len(str(node.title)),
                            "image_filename",
                            title,
                        )
                        if node.text is not None:
                            # Parse top-level pipe fields without splitting nested caption links.
                            fields = (
                                mw.parse("{{media|" + str(node.text) + "}}")
                                .filter_templates(recursive=False)[0]
                                .params
                            )
                            left = start + 3 + len(str(node.title))
                            framed = any(
                                str(p).strip().casefold()
                                in {"thumb", "thumbnail", "frame"}
                                for p in fields
                            )
                            visible_fields = []
                            for field in fields:
                                value = str(field)
                                option = re.fullmatch(
                                    r"(?is)(?:thumb(?:nail)?(?:=.*)?|frame(?:less)?|border|left|right|center|none|baseline|sub|super|top|text-top|middle|bottom|text-bottom|\d*(?:x\d+)?px|upright(?:=.*)?|(?:alt|link|page|class|lang)\s*=.*)",
                                    value.strip(),
                                )
                                add(
                                    left,
                                    left + len(value),
                                    "image_option" if option else "media_review",
                                    title,
                                )
                                if not option:
                                    visible_fields.append((left, left + len(value)))
                                left += len(value) + 1
                            # Image options may follow the caption. Require one visible field.
                            if framed and len(visible_fields) == 1:
                                caption_left, caption_right = visible_fields[0]
                                spans.remove(
                                    (caption_left, caption_right, "media_review", title)
                                )
                                add(caption_left, caption_right, "caption", title)
                    elif node.text is not None:
                        add(
                            start + 2,
                            start + 2 + len(str(node.title)),
                            "hidden_link_target",
                            title,
                        )
                elif kind == "external":
                    url = str(node.url)
                    left = start + literal.find(url)
                    add(left, left + len(url), "url", url[:120])
    return sorted(set(spans)), headings

def section_path(headings: list[tuple], point: int) -> list[str]:
    stack = []
    for start, level, title in headings:
        if start > point:
            break
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
    return [title for _, title in stack]
