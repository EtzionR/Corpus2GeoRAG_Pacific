"""Frozen producer comparisons; a changed threshold, route, or exact row must fail."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def load_json(name):
    return json.loads((FIXTURES / name).read_text(encoding='utf8'))


def policy():
    path = ROOT / 'matching.py'
    assert path.is_file(), 'The combined pure matching stage has not been extracted'
    spec = importlib.util.spec_from_file_location('candidate_matching', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_current_policy_parameters_and_all_occurrence_outcomes():
    fixture = load_json('unit3_matching.json')
    inputs = copy.deepcopy(fixture['inputs'])
    output = policy().match_pool(**inputs)
    assert output == fixture['expected']
    assert inputs == fixture['inputs']
    assert len(output['results']) == 121
    assert {s: sum(r['status'] == s for r in output['results']) for s in ('IDENTITY', 'PENDING')} == {
        'IDENTITY': 55, 'PENDING': 66}


def test_declared_pool_exact_and_hold_membership():
    fixture = load_json('unit3_matching.json')
    inputs = fixture['inputs']
    output = policy().match_pool(**inputs)
    exact = inputs['exact_decisions']
    assert output['patch']['decisions'][:len(exact)] == exact
    assert {r['occurrence_id'] for r in output['results']} == {r['occurrence_id'] for r in inputs['mapping']}
    for row in output['results']:
        if row['occurrence_id'] in inputs['holds'] and not row['protected_exact']:
            assert row['status'] == 'PENDING' and row['qid'] is None
    deferred = {m['occurrence_id'] for m in inputs['mapping']
                if m['route'] not in ('ORDINARY_MODEL_INPUT', 'PROTECTED_EXACT')}
    assert deferred
    assert all(r['status'] == 'PENDING' for r in output['results'] if r['occurrence_id'] in deferred)


def test_threshold_margin_prefix_and_tie_goldens():
    module = policy()
    for case in load_json('policy_edges.json'):
        a = module.a_length(case['name'], case['scores'])
        b = module.b_prefix(case['scores'])
        assert a == case['a']
        assert b == case['b']
    for index, case in enumerate(load_json('policy_edges.json')):
        assert module.reconcile(case['a']['selected'], case['b']['selected'], case['scores'], bool(index % 2)) == case['reconciled']


def test_incomplete_pool_never_invents_none():
    inputs = load_json('unit3_matching.json')['inputs']
    inputs['complete'] = False
    output = policy().match_pool(**inputs)
    assert all(row['protected_exact'] or row['status'] == 'PENDING' for row in output['results'])
    assert output['residual_patch']['decisions'] == []
    assert output['group_cases']['pair_scores'] == {}


def test_complete_negative_is_declared_pool_only():
    inputs = dict(groups=[dict(id='g', name='xyz')], entities=[dict(id='Q1', name='abc')],
        mapping=[dict(occurrence_id='o', group_id='g', route='ORDINARY_MODEL_INPUT')], exact_decisions=[], holds={})
    row = policy().match_pool(**inputs)['results'][0]
    assert row['status'] == 'NONE' and row['qid'] is None
    assert row['evidence']['none_scope'] == 'DECLARED_CANDIDATE_POOL_ONLY'
    assert row['evidence']['global_completeness_claim'] is False


def test_aliases_symmetric_and_identity_not_consumed():
    module = policy()
    output = module.decide_pool([dict(id='a', name='Omphis'), dict(id='b', name='Omphis'), dict(id='c', name='unrelated')],
        [dict(id='Q1', name='Taxiles', aliases=['Omphis']), dict(id='Q2', name='Other', aliases=[])])
    assert output['groups']['a']['qid'] == output['groups']['b']['qid'] == 'Q1'
    assert output['B']['Q1']['selected'] == ['a', 'b']


@pytest.mark.parametrize('change, message', [
    ('duplicate_group', 'Duplicate group or identity'),
    ('duplicate_qid', 'Duplicate group or identity'),
    ('invalid_qid', 'Verified QID required'),
    ('duplicate_occurrence', 'Occurrence membership mismatch'),
    ('duplicate_exact', 'Duplicate protected exact decision'),
    ('exact_binding', 'Protected exact binding differs'),
])
def test_rejects_invalid_membership(change, message):
    inputs = load_json('unit3_matching.json')['inputs']
    if change == 'duplicate_group':
        inputs['groups'].append(inputs['groups'][0])
    elif change == 'duplicate_qid':
        inputs['entities'].append(inputs['entities'][0])
    elif change == 'invalid_qid':
        inputs['entities'][0]['id'] = 'Q0'
    elif change == 'duplicate_occurrence':
        inputs['mapping'].append(inputs['mapping'][0])
    elif change == 'duplicate_exact':
        inputs['exact_decisions'].append(inputs['exact_decisions'][0])
    else:
        oid = inputs['exact_decisions'][0]['occurrence_id']
        next(m for m in inputs['mapping'] if m['occurrence_id'] == oid)['protected_exact_qid'] = 'Q999999'
    with pytest.raises(ValueError, match=message):
        policy().match_pool(**inputs)


def test_fixture_pins_and_local_parameters_match_approved_policy():
    index = load_json('index.json')
    for name, digest in index['files'].items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == digest
    module = policy()
    original = load_json('approved_policy.json')
    assert module.POLICY['version'] == original['version']
    assert module.POLICY['A'] == original['A']
    assert module.POLICY['B'] == original['B']
    assert module.EPS == original['numeric_tolerance']
    assert module.POLICY_SHA256 == index['baseline_policy_sha256']
