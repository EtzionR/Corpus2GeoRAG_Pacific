"""Full reference counts for an explicit admitted cohort; no canonical writes.

Snapshot import and in-memory correction checks are separate. A partial cohort
never becomes a global production denominator or a completed consumer result.
"""
from pathlib import Path
from source import SCOPE_FIELDS, validate_unit
from source_artifacts import artifact_ref, read_bytes, read_json, write_json
from support.reference_counts import (aggregate_units, pair_counts, content_hash,
    decision_binding, refresh_for_decision, require_current as _require_current)


def count_state(state, *, include_pairs=False):
    """Original ContributionStore count projection; current versions alone count.

    Deduplicate original input rows across revisions, keep conflicts unresolved,
    and use physical pages for denominators. Pair expansion is explicit because
    its all-pairs output grows quadratically; normal snapshot counts omit it.
    """
    if type(include_pairs) is not bool:raise ValueError('Pair-expansion mode must be boolean')
    aggregate = aggregate_units(state)
    frontier = [dict(scope=dict(zip(SCOPE_FIELDS,key)),decision_version=history[-1]['version'],
        contribution_sha256=content_hash(history[-1])) for key,history in sorted(state.items())]
    result = dict(frontier=frontier,frontier_sha256=content_hash(frontier),
        identity_counts=aggregate['identity_counts'],typed_counts=aggregate['typed_counts'],
        physical_pages=aggregate['unique_physical_pages'],unique_occurrences=aggregate['unique_occurrences'],
        support_records=aggregate['support_records'],
        pending_occurrences=sum(bool(row['pending_supports']) for row in aggregate['occurrences']),
        explicit_unmatched_occurrences=sum(None in row['decision_values'] for row in aggregate['occurrences']),
        conflicted_occurrences=sum(row['identity_conflict'] or 'page_or_type_conflict' in row['not_counted_reasons'] for row in aggregate['occurrences']))
    if include_pairs:result['pairs'] = pair_counts(state)
    return result


def _recompute(state, previous, history, *, include_pairs=False):
    """Always rebuild the whole selected active cohort after any changed unit."""
    result = count_state(state,include_pairs=include_pairs)
    history.append(dict(frontier_sha256=result['frontier_sha256'],counts_sha256=content_hash(result)))
    return result


def require_current(receipt, state):
    """Bind the full derived projection to active units, beyond its own digest.

    A caller can edit a count and rehash it. Recompute the expected projection
    from the supplied active source state before any reuse or downstream check.
    """
    fields = {'decision_binding','projection','projection_sha256',
        'stale_previous_projection_rejected','recomputation','consumer_export'}
    if (not isinstance(receipt,dict) or set(receipt)!=fields
            or receipt['consumer_export'] is not False
            or receipt['recomputation']!='EXPLICIT_SYNCHRONOUS_FULL_REFERENCE'
            or type(receipt['stale_previous_projection_rejected']) is not bool):
        raise ValueError('Expected private full-reference count receipt')
    if content_hash(receipt['decision_binding'])!=content_hash(decision_binding(state)):
        raise ValueError('Stale projection: type-sensitive decision frontier differs')
    _require_current(receipt,state)
    expected = count_state(state,include_pairs='pairs' in receipt['projection'])
    if content_hash(receipt['projection'])!=content_hash(expected):
        raise ValueError('Counts projection differs from active source state')


def refresh_counts(state, handoff, source_bytes, previous, history, *, include_pairs=False):
    """Apply original replacement/refresh rules to caller-owned memory only.

    The adapter rejects changed/rehashed prior projections. The original hook
    validates prior versions and rejects stale restoration, then commits memory
    only after recomputation succeeds.
    This is not a durable cross-stage transaction or production admission.
    """
    if type(include_pairs) is not bool:raise ValueError('Pair-expansion mode must be boolean')
    if previous is not None and ('pairs' in previous['projection']) != include_pairs:
        raise ValueError('Counts pair-expansion mode differs; use the original mode')
    if previous is not None:require_current(previous,state)
    validate_unit(handoff)
    versions = state.get(tuple(handoff['manifest'][field] for field in SCOPE_FIELDS),[])
    if versions:
        current = versions[-1]
        # Python treats1.0 andTrue as equal. Exact replays and immutable source
        # records must compare canonical JSON, preserving their distinct types.
        if handoff['version']==current['version']:
            if content_hash(handoff)!=content_hash(current):
                raise ValueError('Existing version has type-sensitive content differences')
        elif (content_hash(handoff['manifest'])!=content_hash(current['manifest'])
                or content_hash(handoff['occurrences'])!=content_hash(current['occurrences'])):
            raise ValueError('Replacement must preserve exact source scope and member types')
    def recompute(current, prior, revisions):
        return _recompute(current,prior,revisions,include_pairs=include_pairs)
    return refresh_for_decision(state,handoff,source_bytes,previous,history,recompute)


def prepare_counts(unit_refs, frontier_ref, output_dir):
    """Count selected sealed units only after exact frozen active-head binding."""
    frontier = read_json(frontier_ref)
    entries = frontier['frontier']
    if (not unit_refs or frontier.get('status')!='READY_CPU_ONLY'
            or content_hash(frontier['active_units'])!=content_hash(len(entries))):
        raise ValueError('Nonempty selected cohort and immutable CPU frontier required')
    state, pins = {}, [frontier_ref]
    for unit_ref in unit_refs:
        unit = read_json(unit_ref);validate_unit(unit);pins.append(unit_ref)
        key = tuple(unit['manifest'][field] for field in SCOPE_FIELDS)
        selected = [entry for entry in entries if content_hash(entry['scope'])==content_hash(list(key))]
        if key in state or len(selected)!=1:
            raise ValueError('Duplicate or missing selected source scope')
        expected = dict(version=unit['version'],sha256=content_hash(unit))
        if content_hash(selected[0]['active_head'])!=content_hash(expected):
            raise ValueError('Selected active decision head differs')
        raw_ref = dict(path=str(Path(unit_ref['path']).with_name('source.private.bin')),sha256=unit['manifest']['source_sha256'])
        read_bytes(raw_ref);pins.append(raw_ref)
        state[key] = [unit]
    result = dict(schema='geoai-selected-counts-v1',count_scope='DECLARED_COHORT_ONLY',
        selected_units=len(state),frozen_frontier_units=len(entries),complete_frontier=len(state)==len(entries),
        counts=count_state(state),unit_refs=unit_refs,frozen_frontier=frontier_ref,
        pair_expansion_performed=False,consumer_completion_admitted=False,publication=False,
        adapter=artifact_ref(__file__),reference=artifact_ref(Path(__file__).parent/'support/reference_counts.py'))
    for ref in pins:read_bytes(ref)
    return write_json(output_dir,'counts.json',result)
