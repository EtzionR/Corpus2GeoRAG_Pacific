"""Exact pinned original pure reducers; no original paths, CLI or self-checks.

Function provenance is in reference_counts_manifest.json. Only these functions
run here; no original producer module or its top-level code is imported.
"""


import hashlib
import json
import re
from copy import deepcopy
from collections import defaultdict
from itertools import combinations


SCOPE_FIELDS = ("input_sha256", "wiki_site", "page_id", "support_revision_id", "source_sha256", "policy_version")


def membership_status(manifest, shards):
    scope_fields = (
        "input_sha256", "wiki_site", "page_id", "support_revision_id",
        "source_sha256", "policy_version",
    )
    scope = tuple(manifest[field] for field in scope_fields)
    rows = manifest["expected_row_indices"]
    if any(type(index) is not int or index < 0 for index in rows):
        raise ValueError("Expected row indices must be nonnegative integers")
    expected = set(rows)
    if len(expected) != len(rows):
        raise ValueError("Declared occurrence IDs must be unique")
    received = set()
    for shard in shards:
        if tuple(shard[field] for field in scope_fields) != scope:
            raise ValueError("Shard input/source/page/revision/policy binding differs")
        indices = shard["row_indices"]
        if any(type(index) is not int or index < 0 for index in indices):
            raise ValueError("Received row indices must be nonnegative integers")
        if not set(indices) <= expected:
            raise ValueError("Shard contains an undeclared occurrence")
        received.update(indices)
    missing = sorted(expected - received)
    revision = manifest["support_revision_id"]
    return {
        "membership_complete": not missing and type(revision) is int and revision > 0,
        "missing_row_indices": missing,
        "received_occurrences": len(received),
    }


def validate_source_bytes(source_bytes, expected_sha256):
    """Reject bytes that differ from the pinned digest without changing them."""
    if hashlib.sha256(source_bytes).hexdigest() != expected_sha256:
        raise ValueError("Source bytes do not match declared SHA-256")


def source_membership_ready(manifest, shards, source_bytes):
    """Check declared source/membership only, not grouping or matching eligibility."""
    validate_source_bytes(source_bytes, manifest["source_sha256"])
    return membership_status(manifest, shards)["membership_complete"]


def replace_unit(state, handoff, source_bytes):
    """Validate completely, then append a version; only the latest contributes."""
    manifest = handoff["manifest"]
    if not source_membership_ready(manifest, handoff["shards"], source_bytes):
        raise ValueError("Source unit is not closed")
    key = tuple(manifest[field] for field in SCOPE_FIELDS)
    if any(value in (None, "") for value in key):
        raise ValueError("Missing source unit scope")
    rows = handoff["occurrences"]
    members = {}
    indices = []
    for member in rows:
        if (member["wiki_site"], member["page_id"], member["revision_id"]) != (
                manifest["wiki_site"], manifest["page_id"], manifest["support_revision_id"]):
            raise ValueError("Occurrence page/revision scope differs")
        occurrence = member["occurrence_id"]
        index = member["original_row_index"]
        if not isinstance(occurrence, str) or not occurrence or occurrence in members:
            raise ValueError("Duplicate or invalid occurrence identity")
        if type(index) is not int or index < 0:
            raise ValueError("Invalid occurrence row index")
        if not isinstance(member["entity_group"], str) or not member["entity_group"]:
            raise ValueError("Missing supplied occurrence type")
        members[occurrence] = member
        indices.append(index)
    if len(indices) != len(set(indices)) or set(indices) != set(manifest["expected_row_indices"]):
        raise ValueError("Occurrence membership differs from closed manifest")
    decisions = {}
    for decision in handoff["decisions"]:
        occurrence = decision["occurrence_id"]
        if occurrence not in members or occurrence in decisions:
            raise ValueError("Unknown or repeated occurrence decision")
        qid = decision["qid"]
        if qid is not None and (not isinstance(qid, str) or not re.fullmatch(r"Q[1-9][0-9]*", qid)):
            raise ValueError("Accepted decision must contain one exact QID or None")
        if "evidence" not in decision:
            raise ValueError("Occurrence decision lacks evidence")
        decisions[occurrence] = decision
    version = handoff["version"]
    if not isinstance(version, str) or not version:
        raise ValueError("Missing supplied decision version")
    history = state.get(key, [])
    if history:
        current = history[-1]
        if version == current["version"]:
            if handoff != current:
                raise ValueError("Existing version has different content")
            return False  # An exact replay never contributes twice.
        if any(old["version"] == version for old in history):
            raise ValueError("Cannot restore a stale decision version")
        if manifest != current["manifest"] or rows != current["occurrences"]:
            raise ValueError("Replacement must preserve the same closed source scope and members")
    expected_prior = history[-1]["version"] if history else None
    if handoff["prior_version"] != expected_prior:
        raise ValueError("Declared prior version is not the active version")
    replacement = deepcopy(handoff)  # Complete validation precedes the only state mutation.
    state[key] = [*history, replacement]
    return True


def active_occurrences(state):
    """Retain complete members and distinguish no decision from explicit None."""
    # ponytail: rebuild the tiny active view; add an incremental index only after measurement.
    active = []
    for key, history in state.items():
        current = history[-1]
        decisions = {d["occurrence_id"]: d for d in current["decisions"]}
        active.extend(dict(unit_scope=dict(zip(SCOPE_FIELDS, key)), decision_version=current["version"],
                           member=deepcopy(member), decision=deepcopy(decisions.get(member["occurrence_id"])))
                      for member in current["occurrences"])
    return active


def aggregate_units(state):
    """Deduplicate original rows; keep every revision's evidence separately."""
    # ponytail: rebuild this tiny view; use an index only after measured scale requires it.
    groups = defaultdict(list)
    all_pages = set()
    support_records = active_occurrences(state)
    for support in support_records:
        scope, member = support["unit_scope"], support["member"]
        input_hash, row_index = scope.get("input_sha256"), member.get("original_row_index")
        if not isinstance(input_hash, str) or not input_hash or type(row_index) is not int or row_index < 0:
            raise ValueError("Stable original occurrence identity requires input_sha256 and original_row_index")
        groups[(input_hash, row_index)].append(support)
        all_pages.add((scope["wiki_site"], scope["page_id"]))
    occurrences = []
    typed_mentions, typed_pages = defaultdict(set), defaultdict(set)
    identity_mentions, identity_pages = defaultdict(set), defaultdict(set)
    for origin, supports in sorted(groups.items()):
        supports.sort(key=lambda row: json.dumps(row["unit_scope"], sort_keys=True))
        values = {row["decision"]["qid"] for row in supports if row["decision"] is not None}
        pending = sum(row["decision"] is None for row in supports)
        pages = {(row["unit_scope"]["wiki_site"], row["unit_scope"]["page_id"]) for row in supports}
        kinds = {row["member"]["entity_group"] for row in supports}
        reasons = []
        if len(values) > 1:
            reasons.append("identity_conflict")
        if pending:
            reasons.append("pending_decision")
        if None in values:
            reasons.append("explicit_unmatched")
        if len(pages) != 1 or len(kinds) != 1:
            reasons.append("page_or_type_conflict")
        occurrences.append(dict(original_identity=dict(input_sha256=origin[0], original_row_index=origin[1]),
                                supports=supports, decision_values=sorted(values, key=lambda value: value or ""),
                                identity_conflict=len(values) > 1, pending_supports=pending,
                                not_counted_reasons=reasons))
        # Partial counts contain only fully decided, uncontested observed supports.
        # Conflicts stay as evidence above; this function never arbitrates them.
        if not reasons:
            qid, kind = next(iter(values)), next(iter(kinds))
            typed_mentions[(qid, kind)].add(origin)
            typed_pages[(qid, kind)].update(pages)
            identity_mentions[qid].add(origin)
            identity_pages[qid].update(pages)
    return dict(unique_occurrences=len(groups), support_records=len(support_records), unique_physical_pages=len(all_pages),
                occurrences=occurrences,
                typed_counts=[dict(qid=qid, entity_group=kind, mention_count=len(mentions), page_count=len(typed_pages[(qid, kind)]))
                              for (qid, kind), mentions in sorted(typed_mentions.items())],
                identity_counts=[dict(qid=qid, mention_count=len(mentions), page_count=len(identity_pages[qid]))
                                 for qid, mentions in sorted(identity_mentions.items())],
                counts_scope="Partial uncontested fully decided observed occurrences; no conflict resolution or consumer export")


def pair_counts(state):
    pages = {}
    for occurrence in aggregate_units(state)["occurrences"]:
        if occurrence["not_counted_reasons"]:
            continue  # Existing reducer decides eligibility; pending/conflict/unmatched stay in its evidence.
        qid = occurrence["decision_values"][0]
        for support in occurrence["supports"]:
            scope = support["unit_scope"]
            pages.setdefault(qid, set()).add((scope["wiki_site"], scope["page_id"]))
    # ponytail: rebuild all pairs for this three-identity fixture; index affected pairs only after scale is approved.
    pairs = []
    for source, target in combinations(sorted(pages), 2):
        shared = len(pages[source] & pages[target])
        pairs.append(dict(source_qid=source, target_qid=target, shared_page_count=shared,
                          source_page_count=len(pages[source]), target_page_count=len(pages[target]),
                          source_strength=shared / len(pages[source]), target_strength=shared / len(pages[target])))
    return pairs


def content_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def decision_binding(state):
    # Bind every active unit: another page can change a shared identity's denominator.
    return [dict(scope=list(key), decision_version=versions[-1]['version'],
                 decision_content_sha256=content_hash(versions[-1]))
            for key, versions in sorted(state.items())]


def require_current(receipt, state):
    if receipt['decision_binding'] != decision_binding(state):
        raise ValueError('Stale projection: decision frontier changed')
    if receipt['projection_sha256'] != content_hash(receipt['projection']):
        raise ValueError('Projection content differs from its private receipt')


def refresh_for_decision(state, handoff, source_bytes, previous, history, recompute):
    """Validate/replay E4, then synchronously call an explicitly supplied refresh function."""
    working, pair_history = deepcopy(state), deepcopy(history)
    replace_unit(working, handoff, source_bytes)
    stale = False
    if previous is not None:
        try:
            require_current(previous, working)
        except ValueError:
            stale = True
        else:
            return previous  # Same complete dependency and projection: no recomputation/history append.
    projection = recompute(working, None if previous is None else previous['projection'], pair_history)
    result = dict(decision_binding=decision_binding(working), projection=projection,
                  projection_sha256=content_hash(projection), stale_previous_projection_rejected=stale,
                  recomputation='EXPLICIT_SYNCHRONOUS_FULL_REFERENCE', consumer_export=False)
    require_current(result, working)
    # Commit only after successful recomputation. This is not an on-disk cross-stage transaction.
    state.clear()
    state.update(working)
    history[:] = pair_history
    return result
