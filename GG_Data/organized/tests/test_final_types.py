"""Post-GEO priority keeps identity evidence and never consumes Place."""
from copy import deepcopy
from pathlib import Path
import ast
import pytest
from support.final_types import finalize_entities

def node(qid, kind, source="Wikidata"):
    return dict(entity_id=qid, type=kind, name=qid, sources=[dict(provider=source)], aliases=[])

def test_midway_event_wins_only_over_nonplace_roles():
    rows=[node("Q173034","MISC","Daniel"),node("Q173034","event"),node("Q173034","LOC")]
    before=deepcopy(rows)
    result,audit=finalize_entities(rows)
    assert [(r["entity_id"],r["type"]) for r in result]==[("Q173034","event"),("Q173034","LOC")]
    assert audit["redirected_typed_ids"]=={"Q173034::MISC":"Q173034::event"}
    assert rows==before
    assert result[0]["sources"]==[dict(provider="Wikidata"),dict(provider="Daniel")]

def test_priority_source_independent_and_place_identity_not_invented():
    rows=[node("Q1","DATE"),node("Q1","PER","Wikidata"),node("Q1","ORG","Daniel"),node("Q1","MISC")]
    result,audit=finalize_entities(rows)
    assert [r["type"] for r in result]==["ORG"]
    reverse,_=finalize_entities(list(reversed(rows)))
    assert [r["type"] for r in reverse]==["ORG"]
    assert not any(r["type"]=="LOC" for r in result)
    place=node("SYN_COORD_1","LOC")
    assert finalize_entities([place])[0]==[place]
    assert finalize_entities([node("Q2","DATE")])[0][0]["type"]=="DATE"

def test_place_and_event_payloads_and_unknown_type_safety():
    rows=[dict(node("Q1","LOC"), geometry_ref={"place_id":"Q1"}),node("Q1","event"),node("Q1","ORG")]
    result,audit=finalize_entities(rows)
    assert result[0]==rows[0]
    assert [r["type"] for r in result]==["LOC","event"]
    assert "Q1::LOC" not in audit["redirected_typed_ids"]
    with pytest.raises(ValueError,match="Unsupported"):finalize_entities([node("Q1","NEW")])

def test_duplicate_exact_row_collapses_without_source_loss():
    row=node("Q1","event")
    assert finalize_entities([row,deepcopy(row)])[0]==[row]
    conflict=dict(row,name="Different")
    with pytest.raises(ValueError,match="Conflicting"):finalize_entities([row,conflict])

def test_materializer_applies_policy_after_geo_and_before_graph():
    path=Path(__file__).parents[1]/"support/legacy/pipeline/stages/export/materialize_components_v2.py"
    tree=ast.parse(path.read_text(encoding="utf-8-sig"))
    body=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="materialize_components")
    calls={}
    for n in ast.walk(body):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name):
            calls.setdefault(n.func.id,[]).append(n.lineno)
    assert min(calls["admit_population"])<min(calls["finalize_entities"])<min(calls["build_graph"])


def test_merged_role_citations_follow_verified_redirect_only():
    unit=dict(occurrences=[dict(occurrence_id='a',entity_group='MISC'),dict(occurrence_id='b',entity_group='LOC')],
              decisions=[dict(occurrence_id='a',qid='Q1'),dict(occurrence_id='b',qid='Q1')])
    from support.model_inputs import citation_assignments
    actual=citation_assignments(unit,[],{'Q1'},redirects={'Q1::MISC':'Q1::event'})
    assert actual==[('a','Q1::event'),('b','Q1::LOC'),('b','Q1::event')]
    assert unit['occurrences'][0]['entity_group']=='MISC'
    with pytest.raises(ValueError,match='same identity'):
        citation_assignments(unit,[],set(),redirects={'Q1::MISC':'Q2::event'})


def test_typed_views_redirect_without_changing_assertions_or_bare_qids():
    import support.final_types as policy
    rows=[dict(id='a',source='Q1::MISC',target='Q2',kind='CO_MENTIONED',count=2),
          dict(id='b',source='Q1',target='Q2::LOC',kind='NATIVE',count=1)]
    before=deepcopy(rows)
    actual=policy.finalize_views(rows,{'Q1::MISC':'Q1::event'})
    assert actual==[dict(rows[0],source='Q1::event'),rows[1]]
    assert rows==before
    with pytest.raises(ValueError,match='same identity'):
        policy.finalize_views(rows,{'Q1::MISC':'Q9::event'})

def test_date_identity_remains_in_model_without_dangling_graph_relations(bundle):
    from support.graph_projection import build_graph
    data=deepcopy(bundle['consumer_projection'])
    data['entities'].append(node('Q999','DATE'))
    relation=dict(data['relations'][0],subject_entity_id='Q999',observation_id='temporal-test')
    data['relations'].append(relation)
    before=deepcopy(data)
    graph,report=build_graph(data['entities'],data['events'],data['relations'],
                            bundle['mapping'],bundle['directions'],bundle['metadata'])
    assert data==before
    assert all(r['wikidata_id']!='Q999' for r in graph['nodes'])
    assert all(r['id'] not in {'temporal-test','temporal-test::REVERSE'} for r in graph['edges'])
    assert report['model_only_date_rows']>=1


def test_intermediate_date_keeps_relations_until_final_role_is_known(bundle):
    from support.graph_projection import build_graph
    data=deepcopy(bundle['consumer_projection'])
    data['entities'].append(node('Q999','DATE'))
    relation=dict(data['relations'][0],subject_entity_id='Q999',observation_id='temporal-event-test')
    data['relations'].append(relation)
    intermediate,_=build_graph(data['entities'],data['events'],data['relations'],
        bundle['mapping'],bundle['directions'],bundle['metadata'],include_temporal=True)
    assert any(r['id']=='Q999::DATE' for r in intermediate['nodes'])
    assert any(r['id']=='temporal-event-test' for r in intermediate['edges'])
    data['entities'].append(node('Q999','event'))
    data['events'].append(dict(data['events'][0],event_id='Q999'))
    final,_=finalize_entities(data['entities'])
    graph,_=build_graph(final,data['events'],data['relations'],
        bundle['mapping'],bundle['directions'],bundle['metadata'])
    assert any(r['id']=='Q999::event' for r in graph['nodes'])
    assert any(r['id']=='temporal-event-test' for r in graph['edges'])


def test_geographically_excluded_place_keeps_admitted_event_assertions():
    import support.final_types as policy
    from support.active_scope import active_views
    original=[dict(qid='Q2',entity_group='ORG',mention_count=1,page_count=1)]
    events=[node('Q1','event')]
    original_before=deepcopy(original)
    population=policy.with_event_roles(original,events)
    rows=[dict(id='native',source='Q1',target='Q2'),
          dict(id='place-only',source='Q1::LOC',target='Q2')]
    assert active_views(rows,population)==[rows[0]]
    assert original==original_before
    assert not any(r['qid']=='Q1' and r['entity_group']=='LOC' for r in population)
    assert {r['qid'] for r in population}=={'Q1','Q2'}

def test_materializer_uses_event_roles_before_relation_scope():
    text=(Path(__file__).parents[1]/'support/legacy/pipeline/stages/export/materialize_components_v2.py').read_text(encoding='utf8')
    assert "relation_population=with_event_roles(population,event_data['entities'] if event_data is not None else [])" in text
    assert "qids={r['qid'] for r in relation_population}" in text
    assert "active_views(relation['active_views'],relation_population)" in text

