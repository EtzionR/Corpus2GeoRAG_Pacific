"""A verified occurrence identity survives raw types without consuming enrichment."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
import correct_identities
from test_context_corrections import member
from test_occurrence_link_exact import fixture, prepare


@pytest.mark.parametrize('raw_type', ['LOC', 'PER', 'ORG', 'MISC', 'DATE'])
def test_verified_event_link_keeps_identity_and_enrichment(tmp_path, raw_type):
    data = fixture('[[World War II|Truk]]', typ=raw_type,
                   labels={'Q362': 'World War II', 'Q11613': 'Truman'})
    target = data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids'] = ['Q362']
    target['cached_title_assertions'][0]['assertion']['qid'] = 'Q362'
    before = copy.deepcopy(data)
    pool, rows = prepare(tmp_path, data)
    row = rows['o0']
    assert (row['status'], row['qid'], row['protected_exact']) == ('IDENTITY', 'Q362', True)
    assert pool['groups'] == []  # This occurrence must never enter trigram matching.
    expected_routes = {'EVENT_SEPARATE', 'DATE_DEFERRED'} if raw_type == 'DATE' else {'EVENT_SEPARATE'}
    assert set(row['evidence']['enrichment_routes']) == expected_routes
    assert {g['route'] for g in pool['deferred_routes']['groups'] if 'o0' in g['occurrence_ids']} == expected_routes
    assert data == before


@pytest.mark.parametrize('raw_type', ['LOC', 'PER', 'ORG', 'MISC', 'DATE'])
def test_protected_event_alias_survives_raw_type(raw_type):
    m = member('Reports of Midway were cautious.', 'Midway', raw_type)
    before = copy.deepcopy(m)
    link = dict(anchor_start=m['selected_raw_start'], anchor_end=m['selected_raw_end'],
                anchor_text='Midway', candidate_qids=['Q173034'], status='IN',
                target_title='Battle of Midway')
    assert correct_identities.refine(m, 'Q173034', m['prepared_text'], [link],
                                    {'Battle of Midway': {'Q173034'}}, protected=True) is None
    assert m == before


@pytest.mark.parametrize('problem', ['raw_binding', 'local_binding', 'two_links', 'unresolved',
                                     'conflicting_target', 'no_covering_link', 'visible_conflict'])
def test_protected_alias_never_suppresses_conflicting_source_evidence(problem):
    text = 'Battle of Tarawa began.' if problem == 'visible_conflict' else 'Midway was decisive.'
    surface = 'Battle of Tarawa' if problem == 'visible_conflict' else 'Midway'
    m = member(text, surface, 'LOC')
    link = dict(anchor_start=0, anchor_end=len(surface), anchor_text=surface,
                candidate_qids=['Q173034'], status='IN', target_title='Battle of Midway')
    raw = text
    links = [link]
    if problem == 'raw_binding': raw = 'X' + text[1:]
    elif problem == 'local_binding': m['prepared_text'] = 'X' + text[1:]
    elif problem == 'two_links': links.append(dict(link))
    elif problem == 'unresolved': link['candidate_qids'] = []
    elif problem == 'conflicting_target': link['candidate_qids'] = ['Q2']
    elif problem == 'no_covering_link': links = []
    result = correct_identities.refine(m, 'Q173034', raw, links,
        {'Battle of Midway': {'Q173034'}, 'Battle of Tarawa': {'Q2'}}, protected=True)
    assert result['status'] == 'PENDING' and result['qid'] is None


def test_real_midway_source_alias_keeps_protected_identity():
    examples = Path(r'D:\Projects\GeoAI-rules-side-eval-20261106\matching_examples_reused.json')
    if not examples.is_file():
        pytest.skip('Local preserved source evidence is not available')
    sample = next(r for r in json.loads(examples.read_text(encoding='utf8')) if 'midway' in r.get('cases', []))
    def pinned(ref):
        data = Path(ref['path']).read_bytes()
        assert hashlib.sha256(data).hexdigest() == ref['sha256']
        return data
    unit = json.loads(pinned(sample['original_unit']))
    raw = pinned(sample['context_proposal']['source']).decode('utf8')
    m = next(m for m in unit['occurrences'] if m['occurrence_id'] == sample['occurrence_id'])
    from pipeline.stages.source.occurrence_link_exact import resolve_occurrence_links
    ledger = json.loads(pinned(sample['candidate_ledger']))
    proof = resolve_occurrence_links(unit['manifest'], [m], ledger, raw.encode('utf8'))[m['occurrence_id']]
    assert proof['status'] == 'EXACT' and proof['qid'] == 'Q173034'
    assert raw[125245:125272] == '[[Battle of Midway|Midway]]'
    assert m['entity_group'] == 'LOC'
    assert correct_identities.refine(m, 'Q173034', raw,
        [dict(proof['evidence']['link'], candidate_qids=[proof['qid']], status='IN')],
        {'Battle of Midway': {'Q173034'}}, protected=True) is None

def test_accepted_exact_event_still_requires_downstream_enrichment(tmp_path):
    from support.artifact_io import write
    from support.required_routes import required_routes
    outcomes = write(tmp_path/'all_occurrence_decision_evidence.json', [dict(
        occurrence_id='o0', status='IDENTITY', qid='Q362', protected_exact=True,
        reason=['PROTECTED_EXACT_UNCHANGED'], evidence=dict(enrichment_routes=['EVENT_SEPARATE']))])
    receipt = write(tmp_path/'matching.json', dict(policy_verification=outcomes))
    unit = dict(occurrences=[dict(occurrence_id='o0', entity_group='LOC')])
    assert required_routes(unit, receipt) == {'event_route': ['o0']}


def test_exact_result_keeps_enrichment_visible_to_legacy_event_processors():
    import matching
    mapping = [dict(occurrence_id='o0', group_id='g', route='PROTECTED_EXACT', protected_exact_qid='Q362')]
    exact = [dict(occurrence_id='o0', qid='Q362', evidence=dict(
        method='VERIFIED_OCCURRENCE_WIKIPEDIA_LINK_EXACT', enrichment_routes=['EVENT_SEPARATE']))]
    before = copy.deepcopy(exact)
    output = matching.match_pool([], [], mapping, exact, {})
    row = output['results'][0]
    assert (row['status'], row['qid'], row['protected_exact']) == ('IDENTITY', 'Q362', True)
    assert row['reason'] == ['PROTECTED_EXACT_UNCHANGED', 'EVENT_SEPARATE']
    assert output['patch']['decisions'] == before and exact == before
