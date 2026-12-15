"""Declared candidate matching, pure decisions and protected occurrence merge.

Supply verified aliases/membership/holds from the source adapter. This stage
does not fetch evidence, complete DATE/Event routes, or write canonical state.
"""
import copy
import re
import unicodedata

# Stage-local parameters from the approved policy; original bytes are fixture-pinned.
POLICY = dict(version='owner-approved-trigram-length-prefix-v1-20261102',
    A=dict(short_max_alnum=5, short_floor=.3, short_margin=.2, long_floor=.5, long_margin=.1),
    B=dict(floor=.5, first_distinct_score_drop=.1, keep_equal_score_occurrences_together=True))
POLICY_SHA256 = 'bbf3329f1a560946b6f82cf48c964d3b5fcce6211bbc291f0391a1f8117e6ac5'
EPS = 1e-12


def normalize(text):
    """Case/accent fold and retain word tokens; raw source text is never replaced."""
    text = unicodedata.normalize('NFKD', text.casefold())
    return ' '.join(re.findall(r'[^\W_]+', ''.join(c for c in text if not unicodedata.combining(c))))


def grams(text):
    """Short strings have one whole-string gram; empty strings have none."""
    text = normalize(text)
    return frozenset(text[i:i+3] for i in range(len(text)-2)) if len(text) >= 3 else frozenset([text]) - {''}


def score(name, entity):
    """Best Dice trigram score over the label and supplied verified aliases."""
    left = grams(name)
    return max((2*len(left & right)/(len(left)+len(right))
        for label in [entity['name']] + (entity.get('aliases') or [])
        if (right := grams(label)) and left), default=0.)


def result(status, selected=(), reason=''):
    """Keep the baseline result shape and deterministic ID order."""
    return dict(status=status, selected=sorted(selected), reason=reason)


def a_length(name, scores):
    """Ellon uses .3/.2; longer names use .5/.1 (floor/additive margin)."""
    params = POLICY['A']
    short = sum(c.isalnum() for c in normalize(name)) <= params['short_max_alnum']
    floor = params['short_floor'] if short else params['long_floor']
    margin = params['short_margin'] if short else params['long_margin']
    ranked = sorted(scores, key=lambda q: (-scores[q], q))
    if not ranked:
        return result('PENDING', reason='EMPTY_DECLARED_POOL')
    best = scores[ranked[0]]
    if best < floor:
        return result('NONE', reason='COMPLETE_POOL_ALL_BELOW_FLOOR')
    if len(ranked) < 2:
        return result('PENDING', reason='NO_OTHER_ENTITY_FOR_MARGIN')
    runner = scores[ranked[1]]
    if best == runner:
        return result('PENDING', reason='TOP_ENTITY_TIE')
    if best-runner+EPS < margin:
        return result('PENDING', reason='INSUFFICIENT_ADDITIVE_MARGIN')
    return result('IDENTITY', [ranked[0]], 'LENGTH_FLOOR_AND_MARGIN')


def b_prefix(scores):
    """.9,.9,.75 selects both .9 occurrences at the first distinct .1 drop."""
    params = POLICY['B']
    levels = sorted(set(scores.values()), reverse=True)
    if not levels:
        return result('PENDING', reason='EMPTY_DECLARED_POOL')
    if levels[0] < params['floor']:
        return result('NONE', reason='COMPLETE_POOL_ALL_BELOW_FLOOR')
    for upper, lower in zip(levels, levels[1:]):
        if upper < params['floor']:
            break
        if upper-lower+EPS >= params['first_distinct_score_drop']:
            return result('IDENTITY', [q for q, value in scores.items() if value >= upper and value >= params['floor']], 'PREFIX_ABOVE_FIRST_CLEAR_DROP')
    return result('PENDING', reason='NO_CLEAR_DROP_ABOVE_FLOOR')


def reconcile(a, b, scores, pending):
    """Choose the highest eligible ID; agreement cannot promote a lower score."""
    proposals = set(a) | set(b)
    if not proposals:
        return result('PENDING' if pending else 'NONE', reason='UNRESOLVED_CHECK' if pending else 'COMPLETE_NEGATIVE_CHECKS')
    best = max(scores[q] for q in proposals)
    top = {q for q in proposals if scores[q] == best}
    if len(top) == 1:
        return result('IDENTITY', top, 'UNIQUE_HIGHEST_ELIGIBLE_TRIGRAM')
    both = top & set(a) & set(b)
    if len(both) == 1:
        return result('IDENTITY', both, 'UNIQUE_TOP_BIDIRECTIONAL_TRIGRAM_CONSENSUS')
    return result('PENDING', reason='ELIGIBLE_TOP_TIE')


def decide_pool(groups, entities, *, complete=True):
    """Evaluate the complete declared pool; global source coverage stays unknown."""
    gids = [g['id'] for g in groups]
    qids = [e['id'] for e in entities]
    if len(set(gids)) != len(gids) or len(set(qids)) != len(qids):
        raise ValueError('Duplicate group or identity')
    if any(not re.fullmatch(r'Q[1-9][0-9]*', q) for q in qids):
        raise ValueError('Verified QID required')
    if not complete:
        return dict(groups={gid: dict(result('PENDING', reason='INCOMPLETE_DECLARED_INVENTORY'), qid=None) for gid in gids}, A={}, B={}, pair_scores={})
    scores = {g['id']: {e['id']: score(g['name'], e) for e in entities} for g in groups}
    a = {g['id']: a_length(g['name'], scores[g['id']]) for g in groups}
    b = {q: b_prefix({gid: scores[gid][q] for gid in gids}) for q in qids}
    final = {}
    for gid in gids:
        bv = [q for q in qids if gid in b[q]['selected']]
        pending = a[gid]['status'] == 'PENDING' or any(b[q]['status'] == 'PENDING' for q in qids)
        decision = reconcile(a[gid]['selected'], bv, scores[gid], pending)
        decision.update(qid=decision['selected'][0] if decision['selected'] else None, A=copy.deepcopy(a[gid]), B_ids=bv,
            eligible_routes={q: (['trigram_raw_length'] if q in a[gid]['selected'] else []) +
                (['trigram_entity_prefix'] if q in bv else []) for q in sorted(set(a[gid]['selected']) | set(bv))},
            global_completeness_claim=False)
        final[gid] = decision
    return dict(groups=final, A=a, B=b, pair_scores=scores)


def merge_occurrences(mapping, group_decisions, exact_decisions, holds):
    """Copy exact decisions unchanged; occurrence-specific holds override proposals."""
    exact = {d['occurrence_id']: d for d in exact_decisions}
    if len(exact) != len(exact_decisions):
        raise ValueError('Duplicate protected exact decision')
    ids = [m['occurrence_id'] for m in mapping]
    if len(ids) != len(set(ids)) or not set(exact) <= set(ids):
        raise ValueError('Occurrence membership mismatch')
    rows, residual = [], []
    for member in mapping:
        oid, gid, route = member['occurrence_id'], member['group_id'], member['route']
        if oid in exact:
            if route != 'PROTECTED_EXACT' or member.get('protected_exact_qid') != exact[oid]['qid']:
                raise ValueError('Protected exact binding differs')
            rows.append(dict(occurrence_id=oid, group_id=gid, status='IDENTITY', qid=exact[oid]['qid'],
                reason=['PROTECTED_EXACT_UNCHANGED']+exact[oid]['evidence'].get('enrichment_routes', []),
                protected_exact=True, evidence=copy.deepcopy(exact[oid]['evidence'])))
            continue
        reasons = list(holds.get(oid, []))
        if route != 'ORDINARY_MODEL_INPUT':
            reasons.append(route)
        decision = group_decisions.get(gid)
        if decision is None and route == 'ORDINARY_MODEL_INPUT':
            reasons.append('NO_COMPLETE_DECLARED_GROUP_CHECK')
        status = 'PENDING' if reasons else decision['status']
        qid = None if reasons else decision['qid']
        evidence = dict(policy_version=POLICY['version'], policy_sha256=POLICY_SHA256,
            source_route=route, scope_hold_reasons=sorted(set(reasons)), group_proposal=copy.deepcopy(decision),
            none_decision=status == 'NONE', none_scope='DECLARED_CANDIDATE_POOL_ONLY', global_completeness_claim=False,
            model_calls=0, identity_acceptance_distinct_from_consumer_population=True)
        rows.append(dict(occurrence_id=oid, group_id=gid, status=status, qid=qid,
            reason=sorted(set(reasons)) if reasons else [decision['reason']], protected_exact=False, evidence=evidence))
        if status in ('IDENTITY', 'NONE'):
            residual.append(dict(occurrence_id=oid, qid=qid, evidence=dict(evidence,
                decision='ACCEPTED_IDENTITY' if status == 'IDENTITY' else 'EXPLICIT_NONE')))
    return dict(patch=dict(decision_version=POLICY['version'], decisions=copy.deepcopy(exact_decisions)+residual),
        residual_patch=dict(decision_version=POLICY['version']+':residual', decisions=residual), results=rows)


def match_pool(groups, entities, mapping, exact_decisions, holds, *, complete=True):
    """One pure entrypoint for supplied candidates, matching, and occurrence outcomes."""
    pool = decide_pool(groups, entities, complete=complete)
    return dict(group_cases=pool, **merge_occurrences(mapping, pool['groups'], exact_decisions, holds))


def match_unit(prepared_ref, output_dir):
    """Verify a pinned existing prepared manifest, then return an immutable patch."""
    from pathlib import Path
    from source_artifacts import artifact_ref, read_bytes, read_json, write_json
    root = Path(__file__).resolve().parent
    verifier_pin = read_json(artifact_ref(root/'support/matching_adapter_manifest.json'))
    read_bytes(dict(path=str(root/verifier_pin['output']), sha256=verifier_pin['output_sha256']))
    from support.verified_matching import apply_prepared_unit
    read_json(prepared_ref)
    manifest = Path(prepared_ref['path'])
    if manifest.name != 'manifest.json':
        raise ValueError('Pinned prepared manifest.json required; use match_pool for unverified inputs')
    value = apply_prepared_unit(manifest.parent, expected_manifest_sha256=prepared_ref['sha256'])
    value['transport'] = dict(prepared_manifest=copy.deepcopy(prepared_ref), wrapper=artifact_ref(Path(__file__)),
        verifier=artifact_ref(Path(apply_prepared_unit.__code__.co_filename)), artifacts=artifact_ref(root/'source_artifacts.py'), completion_admitted=False)
    read_bytes(prepared_ref)
    return write_json(output_dir, 'matching.json', value)


def prepare_c2_matching(commit_ref, frontier_ref, output_dir):
    """Replay one admitted frozen C2 commit and expose exact active-unit custody."""
    from support.c2_bridge import prepare
    return prepare(commit_ref,frontier_ref,output_dir)
