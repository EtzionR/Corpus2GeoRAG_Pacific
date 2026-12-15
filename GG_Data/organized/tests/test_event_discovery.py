import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'support/legacy'))
from pipeline.stages.relations.event_discovery import discover_assigned_events, load_types


def node(qid, cls='Q178561', rank='normal'):
    return dict(record=dict(id=qid, claims={'P31': [dict(rank=rank, mainsnak=dict(
        snaktype='value', property='P31', datavalue=dict(value=dict(id=cls))))]}),
        source=dict(provider='WIKIDATA', record_id=qid, sha256='abc'), coverage='FULL')


def scope(qid, records):
    return dict(qid=qid, keep_event=qid != 'Q3', reason='NATIVE_P361')


def test_discovers_assigned_events_beyond_four_without_reidentification():
    records = {'Q1': node('Q1'), 'Q2': node('Q2'), 'Q3': node('Q3')}
    before = json.dumps(records, sort_keys=True)
    found = discover_assigned_events(records, {'Q1', 'Q3'}, {'Q178561'}, scope)
    assert list(found['accepted']) == ['Q1']
    assert found['recognized_assigned_qids'] == ['Q1', 'Q3']
    assert found['accepted']['Q1']['recognition']['native_P31'][0]['rank'] == 'normal'
    assert before == json.dumps(records, sort_keys=True)


@pytest.mark.parametrize('change', ['human', 'deprecated', 'missing_source', 'partial', 'wrong_id'])
def test_never_promotes_unverified_or_non_event(change):
    n = node('Q1')
    if change == 'human': n = node('Q1', cls='Q5')
    if change == 'deprecated': n = node('Q1', rank='deprecated')
    if change == 'missing_source': n.pop('source')
    if change == 'partial': n['coverage'] = 'PARTIAL'
    if change == 'wrong_id': n['record']['id'] = 'Q2'
    assert not discover_assigned_events({'Q1': n}, {'Q1'}, {'Q178561'}, scope)['accepted']


def test_type_parameters_bound_to_original_approval(tmp_path):
    p = tmp_path / 'types.csv'; p.write_text('root_qid,subtype_qid\nQ1190554,Q178561\n', encoding='utf8')
    a = tmp_path / 'approval.json'
    a.write_text(json.dumps(dict(status='RECOGNITION_RULE_ACCEPTED', root_qid='Q1190554',
        parameter_hashes={'event_types.csv': hashlib.sha256(p.read_bytes()).hexdigest()})), encoding='utf8')
    assert load_types(a, p) == {'Q178561'}
    p.write_text('root_qid,subtype_qid\nQ1190554,Q5\n', encoding='utf8')
    with pytest.raises(ValueError, match='changed'): load_types(a, p)
