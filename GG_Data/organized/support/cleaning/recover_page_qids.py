"""Frozen approved runtime declarations; see source_manifest.json."""

from __future__ import annotations

from typing import Any

from .collect_entities import PROTECTED

PREFIXES = {
    "uss": "USS",
    "united states ship": "USS",
    "jsub": "Japanese submarine",
    "japanese submarine": "Japanese submarine",
    "hms": "HMS",
    "hmas": "HMAS",
    "ss": "SS",
    "usns": "USNS",
    "usat": "USAT",
    "hmcs": "HMCS",
}

def template_targets(
    text: str, *, include_unsupported: bool = False
) -> list[dict[str, Any]]:
    """Extract documented targets with literal name offsets, without rendering.

    A standard parser handles nesting and pipes. Only the listed ship families
    are expanded. Current rules do not prove historical template behavior.
    """
    import mwparserfromhell

    masked = PROTECTED.sub(lambda match: " " * len(match.group()), text)
    rows, cursors = [], {}
    for node in mwparserfromhell.parse(masked).filter_templates(recursive=True):
        literal = str(node)
        start = masked.find(literal, cursors.get(literal, 0))
        if start < 0:
            raise ValueError("Parsed template cannot be bound to literal source")
        cursors[literal] = start + len(literal)
        family = str(node.name).strip().replace("_", " ").lower()
        supported = (
            family == "ship" or family in PREFIXES or family in {"sclass", "sclass2"}
        )
        if not supported and not include_unsupported:
            continue
        params, spans, duplicate = {}, {}, False
        offset = start + 2 + len(str(node.name))
        for param in node.params:
            key, value = str(param.name).strip().lower(), str(param.value)
            duplicate |= key in params
            params[key] = value.strip()
            value_start = (
                offset + 1 + (len(str(param.name)) + 1 if param.showkey else 0)
            )
            trimmed_start = value_start + len(value) - len(value.lstrip())
            spans[key] = (trimmed_start, trimmed_start + len(params[key]))
            offset += 1 + len(str(param))
        status, title, display = "REVIEW_UNSUPPORTED_TEMPLATE", None, None
        name_key = "2" if family == "ship" else "1"
        name = params.get(name_key)
        rule = None
        if supported:
            rule_family = (
                "Ship"
                if family == "ship"
                else "Sclass"
                if family.startswith("sclass")
                else "Japanese_submarine"
                if PREFIXES[family] == "Japanese submarine"
                else "USS"
                if PREFIXES[family] == "USS"
                else family.upper()
            )
            rule = f"https://en.wikipedia.org/wiki/Template:{rule_family}/doc"
            is_class = family.startswith("sclass")
            maximum = 5 if is_class else 4 if family == "ship" else 3
            allowed = {str(i) for i in range(1, maximum + 1)} | (
                {"wl", "up"} if not is_class else set()
            )
            status = "SUPPORTED_DOCUMENTED_SHIP_TARGET"
            if duplicate:
                status = "REVIEW_DUPLICATE_PARAMETER"
            elif params.keys() - allowed:
                status = "REVIEW_UNSUPPORTED_PARAMETERS"
            elif any(any(c in value for c in "{}[]<>#:") for value in params.values()):
                status = "REVIEW_NESTED_OR_MARKUP_PARAMETER"
            elif not name:
                status = "REVIEW_UNSUPPORTED_TARGET"
            elif params.get("wl", "").lower() in {"no", "n", "false", "0"}:
                status = "UNLINKED_TEMPLATE"
            elif params.get("wl", "").lower() not in {"", "yes"} or params.get(
                "up", ""
            ).lower() not in {"", "yes", "no"}:
                status = "REVIEW_UNSUPPORTED_PARAMETERS"
            if status == "SUPPORTED_DOCUMENTED_SHIP_TARGET":
                if is_class:
                    kind, control = params.get("2", ""), params.get("3", "")
                    if not kind:
                        status = "REVIEW_UNSUPPORTED_TARGET"
                    elif control not in {"", "0", "1", "2", "3", "4", "5"}:
                        status = "REVIEW_UNSUPPORTED_DISPLAY"
                    else:
                        title = f"{name}-class {kind}"
                        if params.get("5"):
                            title += f" ({params['5']})"
                        display = (
                            name
                            if control == "5"
                            else f"{name} class"
                            if control == "4"
                            else f"{name}-class"
                        )
                        if control in {"", "1", "2", "3"}:
                            display += f" {kind}"
                else:
                    prefix = (
                        params.get("1", "") if family == "ship" else PREFIXES[family]
                    )
                    identifier = params.get("3" if family == "ship" else "2", "")
                    control = params.get("4" if family == "ship" else "3", "")
                    if control not in {"", "1", "2", "3", "5", "6"}:
                        status = "REVIEW_UNSUPPORTED_DISPLAY"
                    else:
                        title = " ".join(value for value in (prefix, name) if value)
                        suffix = f" ({identifier})" if identifier else ""
                        title += suffix
                        display = {
                            "": title,
                            "1": identifier,
                            "2": name,
                            "3": name + suffix,
                            "5": " ".join(
                                value for value in (prefix, identifier) if value
                            ),
                            "6": " ".join(value for value in (prefix, name) if value),
                        }[control]
        name_start, name_end = spans.get(name_key, (None, None))
        rows.append(
            dict(
                target_title=title,
                raw_start=start,
                raw_end=start + len(literal),
                raw_text=text[start : start + len(literal)],
                link_origin=f"RAW_{family.upper().replace(' ', '_')}_TEMPLATE",
                template_name=family,
                template_status=status,
                name=name,
                name_start=name_start,
                name_end=name_end,
                display_name=display,
                target_rule=rule,
                target_rule_temporal_basis="DOCUMENTED_RULE_NOT_HISTORICAL_TEMPLATE_SNAPSHOT",
            )
        )
    return sorted(rows, key=lambda row: (row["raw_start"], row["raw_end"]))
