"""Frozen approved behavior; provenance is in fixtures/index.json."""
import re
from collections import defaultdict


def graph_node_id(entity_id: str, entity_type: str) -> str:
    """S2T section 4: separate typed QID nodes; preserve per-mention SYN IDs."""
    if re.fullmatch(r"Q[1-9][0-9]*", entity_id):
        if not entity_type or "::" in entity_type:
            raise ValueError(f"Invalid stored entity type: {entity_type!r}")
        return f"{entity_id}::{entity_type}"
    if entity_id.startswith("SYN_"):
        return entity_id
    raise ValueError(f"Unexpected model entity ID: {entity_id!r}")


def endpoint_index(nodes: list[dict], edges: list[dict]) -> dict[str, tuple[str, ...]]:
    """Resolve QID endpoints to separate typed nodes without expanding edges.

    Node `wikidata_id` retains its original QID. Every edge remains the same
    assertion object; no endpoint type winner or Cartesian product is created.
    """
    by_qid: dict[str, list[str]] = defaultdict(list)
    seen = set()
    for node in nodes:
        if node["id"] in seen:
            raise ValueError(f"Duplicate graph node: {node['id']}")
        seen.add(node["id"])
        qid = node.get("wikidata_id")
        if qid is not None:
            if not re.fullmatch(r"Q[1-9][0-9]*", qid) or not node["id"].startswith(
                qid + "::"
            ):
                raise ValueError(f"Invalid typed graph identity: {node['id']}")
            by_qid[qid].append(node["id"])
        elif not node["id"].startswith("SYN_"):
            raise ValueError(f"Missing original Wikidata ID: {node['id']}")
    for edge in edges:
        for field in ("source", "target"):
            if edge[field] not in by_qid:
                raise ValueError(f"Unknown QID edge endpoint: {edge[field]}")
    return {qid: tuple(ids) for qid, ids in by_qid.items()}
