"""Resolve final entity roles only after geolocation, without changing raw evidence."""
from collections import defaultdict
from copy import deepcopy

PRIORITY = ("event", "ORG", "PER", "MISC", "DATE")


def finalize_entities(entities):
    """Keep Place plus one non-Place role per exact existing entity identity.

    No identity matching, geolocation, native-class override or raw-type rewrite
    happens here. Call after the complete verified GEO and Event admissions.
    """
    by_id = defaultdict(dict)
    order = []
    for row in entities:
        qid, kind = row["entity_id"], row["type"]
        if kind not in (*PRIORITY, "LOC"):
            raise ValueError("Unsupported final entity type: " + kind)
        key = (qid, kind)
        if kind in by_id[qid]:
            if by_id[qid][kind] != row:
                raise ValueError("Conflicting duplicate typed entity: " + str(key))
            continue
        by_id[qid][kind] = row
        order.append(key)
    selected, redirects, changes = {}, {}, []
    for qid, roles in by_id.items():
        winner = next((kind for kind in PRIORITY if kind in roles), None)
        if "LOC" in roles:
            selected[qid, "LOC"] = deepcopy(roles["LOC"])
        if winner is None:
            continue
        row = deepcopy(roles[winner])
        removed = [kind for kind in roles if kind not in {"LOC", winner}]
        for kind in removed:
            redirects[qid + "::" + kind] = qid + "::" + winner
            for field in ("sources", "aliases"):
                for value in roles[kind].get(field, []):
                    if value not in row.setdefault(field, []):
                        row[field].append(deepcopy(value))
        selected[qid, winner] = row
        if removed:
            changes.append(dict(entity_id=qid, kept_non_place=winner,
                                removed_non_place=removed, place_preserved="LOC" in roles))
    result = [selected[key] for key in order if key in selected]
    audit = dict(policy="post-geo-event-org-person-misc-time-v1",
                 applied_after_geolocation=True, source_independent=True,
                 raw_types_changed=False, identity_qids_changed=False,
                 redirected_typed_ids=redirects, changes=changes)
    return result, audit

def finalize_views(rows, redirects):
    """Redirect only merged typed endpoints; keep assertion IDs and raw support."""
    for before, after in redirects.items():
        if before.split("::")[0] != after.split("::")[0] or before.endswith("::LOC") or after.endswith("::LOC"):
            raise ValueError("Final role redirects must preserve the same identity and never consume Place")
    return [dict(row, **{key: redirects.get(row[key], row[key])
                         for key in ("source", "target")}) for row in rows]


def graph_relations(entities, relations):
    """DATE-only identities stay in the temporal model, not the agent graph."""
    temporal = {row["entity_id"] for row in entities if row["type"] == "DATE"}
    temporal -= {row["entity_id"] for row in entities if row["type"] != "DATE"}
    return [row for row in relations
            if row["subject_entity_id"] not in temporal and row.get("object_entity_id") not in temporal]


def with_event_roles(population, event_entities):
    """Scope assertions to GEO-safe raw roles plus independently admitted Events.

    This does not merge raw types or restore geographically excluded Places.
    """
    result = list(population)
    existing = {(row["qid"], row["entity_group"]) for row in population}
    for row in event_entities:
        if row["type"] != "event":
            raise ValueError("Only admitted Event entities may extend relation scope")
        key = (row["entity_id"], "event")
        if key not in existing:
            result.append(dict(qid=key[0], entity_group=key[1]))
            existing.add(key)
    return result
