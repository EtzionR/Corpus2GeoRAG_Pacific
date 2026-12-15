import copy
import pytest
import create_file as api


@pytest.mark.parametrize('problem',['duplicate_node','duplicate_edge','dangling','bad_geometry','missing_LOC'])
def test_duplicates_dangling_edges_bad_geometry_and_missing_stage(bundle,problem):
    graph = api.project_model(bundle)
    if problem == 'duplicate_node': graph['nodes'].append(copy.deepcopy(graph['nodes'][0]))
    if problem == 'duplicate_edge': graph['edges'].append(copy.deepcopy(graph['edges'][0]))
    if problem == 'dangling': graph['edges'][0]['target'] = 'Q999'
    if problem == 'bad_geometry': graph['nodes'][0]['geometry'] = {'type':'Polygon','coordinates':[]}
    if problem == 'missing_LOC': graph['nodes'] = [n for n in graph['nodes'] if n['type'] != 'location']
    with pytest.raises(ValueError): api.qa_graph(graph,bundle['active_LOC'],require_geometry=True)


def test_no_qa_claim_of_completion(bundle):
    graph = api.project_model(bundle)
    result = api.qa_graph(graph,bundle['active_LOC'],require_geometry=False)
    assert result['nodes'] == 4
    assert result['consumer_completion_admitted'] is False


@pytest.mark.parametrize('problem',['duplicate_mention','duplicate_page','duplicate_typed_entity','duplicate_base_relation','dangling_event','wrong_geometry_hash'])
def test_model_qa_rejects_duplicate_business_keys_and_broken_provenance(bundle,problem):
    tables = bundle['tables']
    if problem == 'duplicate_mention': tables['mentions'] *= 2
    if problem == 'duplicate_page': tables['wiki_pages'] *= 2
    if problem == 'duplicate_typed_entity': tables['entities'].append(copy.deepcopy(tables['entities'][0]))
    if problem == 'duplicate_base_relation': tables['relations'] *= 2
    if problem == 'dangling_event': tables['events'][0]['event_id'] = 'Q999'
    if problem == 'wrong_geometry_hash': tables['geography'][0]['geometry_ref'] = dict(file='geometries.parquet',place_id='Q1',sha256='bad')
    with pytest.raises(ValueError): api.qa_model(bundle,{'sha256':'good'})
