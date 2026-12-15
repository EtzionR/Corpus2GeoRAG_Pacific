"""These fail if the adapter loses typed identities, dates, or existing views."""
import copy
import json
from pathlib import Path
import pytest
import create_file as api

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'


@pytest.fixture
def bundle():
    return json.loads((FIXTURES/'consumer.json').read_text())


def test_typed_nodes_base_relations_and_active_scope_contract(bundle):
    before = copy.deepcopy(bundle)
    graph = api.project_model(bundle)
    assert [n['id'] for n in graph['nodes']] == ['Q1::LOC','Q1::ORG','Q2::PER','Q3::event']
    assert graph['nodes'][-1]['attributes'] == {'start_date': '+1890-00-00T00:00:00Z'}
    assert [e['id'] for e in graph['edges']] == ['co-a','co-b','native-one','native-one::REVERSE']
    assert graph['edges'][0]['strength'] == 0.5
    assert graph['edges'][1]['strength'] == 1.0
    assert graph['edges'][2]['source'] == 'Q3'
    assert len(bundle['tables']['relations']) == 1
    assert bundle == before


def test_duplicate_native_observations_rejected(bundle):
    bundle['consumer_projection']['relations'] *= 2
    with pytest.raises(ValueError, match='Duplicate'):
        api.project_model(bundle)


def test_missing_reverse_default_rejected(bundle):
    bundle['active_views'].pop(0)
    with pytest.raises(ValueError, match='reverse'):
        api.project_model(bundle)


def test_inactive_raw_relations_remain_evidence_outside_graph(bundle):
    outside = dict(bundle['tables']['relations'][0],observation_id='outside',subject_entity_id='Q5',object_entity_id='Q2')
    bundle['tables']['relations'].append(outside)
    graph = api.project_model(bundle)
    assert 'outside' not in {e['id'] for e in graph['edges']}
    assert bundle['tables']['relations'][-1] == outside


def test_event_relation_provenance_is_explicit_not_inferred_from_endpoint(bundle):
    bundle['event_observation_ids'] = []
    graph = api.project_model(bundle)
    assert [e['id'] for e in graph['edges']] == ['co-a','co-b']
