"""Small composition regression, not a full-corpus or upstream-producer test.

Only compact-frontier verification and Event-route admission are substituted
with explicitly synthetic verified-boundary fixtures. The actual materializer,
GEO admission/filter, final role selection, graph build, geometry writer and
consumer subprocess/readback execute unchanged.
"""
from copy import deepcopy
import csv
import gzip
import importlib
import json
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Point

from source_artifacts import artifact_ref, read_json, write_json
from support.artifact_io import content_hash
from support.backend import configure


def _csv(path,rows):
    with path.open('w',encoding='utf8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    return artifact_ref(path)


def _fixture(tmp_path,monkeypatch,bundle,admitted_event):
    modules=configure(tmp_path)
    materializer=modules['materializer']
    from pipeline.paths import consumer_path
    from pipeline.shared.main.GG_Data.pipeline.graph_export import build_graph
    compact_module=importlib.import_module('pipeline.stages.export.compact_checkpoint')
    event_module=importlib.import_module('pipeline.stages.export.event_input')
    counts=dict(decision_version='synthetic-E-LOC-P-PER',typed_counts=[
        dict(qid='Q1',entity_group='LOC',mention_count=1,page_count=1),
        dict(qid='Q2',entity_group='PER',mention_count=1,page_count=1)])
    count_receipt=dict(decision_binding=[],projection=counts,projection_sha256=content_hash(counts))
    metadata=deepcopy(bundle['metadata'])
    def native(qid,label):
        return dict(envelope=dict(requested_qid=qid,entity=dict(id=qid,claims={},labels={'en':dict(value=label)})),
            provenance=dict(provider='SYNTHETIC_VERIFIED_BOUNDARY',record_id=qid))
    registry=write_json(tmp_path,'native_registry.json',dict(selected_references={
        'Q1':native('Q1','Event E'),'Q2':native('Q2','Person P')},native_producer_graph=dict(metadata=metadata)))
    mapping=_csv(tmp_path/'mapping.csv',bundle['mapping'])
    directions=_csv(tmp_path/'directions.csv',bundle['directions'])
    assertion=dict(bundle['tables']['relations'][0],observation_id='assertion-A',subject_entity_id='Q1',object_entity_id='Q2',time_from=None,time_to=None,time_point=None)
    # Ordinary producer has A once and both bare-QID views, just like the native
    # ordinary route. Event admission has already deduplicated A from its list.
    raw_entities=[dict(entity_id='Q1',type='LOC',name='Event E',aliases=[]),
                  dict(entity_id='Q2',type='PER',name='Person P',aliases=[])]
    ordinary_graph,_=build_graph(raw_entities,[],[assertion],bundle['mapping'],bundle['directions'],metadata)
    relation=dict(counts=deepcopy(counts),relations=[assertion],active_views=ordinary_graph['edges'],
        input_binding=dict(count_receipt_sha256=content_hash(count_receipt),native_registry_sha256=registry['sha256'],
            mapping_sha256=mapping['sha256'],direction_sha256=directions['sha256']),
        catalog_artifacts=dict(mapping=mapping,directions=directions,extension_version=metadata['relation_map_version'],saved_property_sources=[]))
    relation_receipt=dict(decision_binding=[],projection=relation,projection_sha256=content_hash(relation))
    geoparquet=tmp_path/'source_geometries.parquet'
    gpd.GeoDataFrame({'place_id':['Q1']},geometry=[Point(0,0)],crs='EPSG:4326').to_parquet(geoparquet,index=False)
    geography=tmp_path/'source_geography.json.gz'
    geography.write_bytes(gzip.compress(json.dumps([dict(place_id='Q1',mask_result='EXCLUDE',geometry_ref=dict(
        file=geoparquet.name,place_id='Q1',sha256=artifact_ref(geoparquet)['sha256']))]).encode(),mtime=0))
    geo_artifacts={name:artifact_ref(path) for name,path in dict(geography=geography,geoparquet=geoparquet).items()}
    projection=dict(scope_kind='FULL_LOC_POPULATION',scope_qids=['Q1'],
        geography_path=str(geography),geoparquet_path=str(geoparquet),
        artifact_sha256={ref['path']:ref['sha256'] for ref in geo_artifacts.values()},
        source_binding=dict(count_receipt_sha256=content_hash(count_receipt),relation_receipt_sha256=content_hash(relation_receipt)))
    count_snapshot=write_json(tmp_path,'count_snapshot.json',counts)
    geo_handoff=write_json(tmp_path,'geo_producer_boundary.json',dict(synthetic_verified_boundary=True))
    loc_module=importlib.import_module('pipeline.stages.export.active_loc_projection')
    geo_admission=write_json(tmp_path,'geo_admission.json',dict(counts_snapshot=count_snapshot,
        GEO_code=artifact_ref(loc_module.__file__),GEO_handoff=geo_handoff,native_registry=registry,
        decisions=[dict(qid='Q1',entity_type='LOC',mask_result='EXCLUDE',allow_active_LOC=False)],
        active_typed_nodes=1,active_LOC=0,artifacts=geo_artifacts,test_only=True))
    geometry_receipt=dict(decision_binding=[],projection=projection,projection_sha256=content_hash(projection),
        active_LOC_projection_required=True,source_receipt=geo_admission)
    event_data=dict(status='VERIFIED_EVENT_CONSUMER_INPUTS',input_sha256={},
        entities=[dict(entity_id='Q1',type='event',name='Event E',aliases=[],sources=[])],
        events=[dict(event_id='Q1',start_date=[],end_date=[],point_date=[])],relations=[],
        selection_version='synthetic-approved-event',scope_version='synthetic-same-frontier',event_route_complete=True,test_only=True)
    event_route=write_json(tmp_path,'event_admission_boundary.json',dict(synthetic_verified_boundary=True))
    original_event=deepcopy(event_data)
    # Explicit test substitutes: no upstream matching, counts or Event producer
    # is claimed to run here. All downstream composition guards remain real.
    monkeypatch.setattr(compact_module,'verify_compact_frontier',lambda *args:(dict(decision_binding=[],test_only=True),{}))
    def load_event(*args,**kwargs):
        assert kwargs['count_receipt']==count_receipt and kwargs['native_registry']==registry
        return event_data
    monkeypatch.setattr(event_module,'load_event_route',load_event)
    parameters=dict(compact_frontier=dict(synthetic_verified_boundary=True),count_receipt=count_receipt,
        relation_receipt=relation_receipt,geometry_receipt=geometry_receipt,native_registry=registry,
        source_receipts=[geo_handoff,count_snapshot,registry],consumer_root=consumer_path())
    if admitted_event:parameters['event_route']=event_route
    before=deepcopy(parameters)
    source_pins=[artifact_ref(p) for p in tmp_path.iterdir() if p.is_file()]
    return materializer,parameters,before,event_data,original_event,source_pins,assertion


@pytest.mark.parametrize('admitted_event',[True,False],ids=['admitted-event-survives-geo','no-event-remains-excluded'])
def test_materializer_keeps_ordinary_assertion_for_event_but_not_excluded_place(tmp_path,monkeypatch,bundle,admitted_event):
    module,parameters,before,event_data,original_event,source_pins,assertion=_fixture(tmp_path,monkeypatch,bundle,admitted_event)
    output=tmp_path/'components'
    result=module.materialize_components(output,**parameters)
    def model(name):
        with gzip.open(output/'model'/name,'rt',encoding='utf8') as stream:return json.load(stream)
    entities=model('entities.json.gz');events=model('events.json.gz');relations=model('relations.json.gz')
    graph=json.loads((output/'graph.json').read_text())
    readback=json.loads((output/'private/readback.json').read_text())
    summary=module.read(output/'private/data_exceptions.json')
    expected_assertions=1 if admitted_event else 0
    assert relations==([assertion] if admitted_event else [])
    assert len([r for r in relations if r['observation_id']=='assertion-A'])==expected_assertions
    assert {r['id'] for r in graph['edges']}==({'assertion-A','assertion-A::REVERSE'} if admitted_event else set())
    if admitted_event:
        forward=next(r for r in graph['edges'] if r['id']=='assertion-A')
        reverse=next(r for r in graph['edges'] if r['id']=='assertion-A::REVERSE')
        assert (forward['source'],forward['target'])==('Q1','Q2')
        assert (reverse['source'],reverse['target'],reverse['source_edge_id'])==('Q2','Q1','assertion-A')
        assert any(r['entity_id']=='Q1' and r['type']=='event' for r in entities)
        assert [r['event_id'] for r in events]==['Q1']
    else:
        assert all(r['entity_id']!='Q1' for r in entities) and not events
    assert not any(r['entity_id']=='Q1' and r['type']=='LOC' for r in entities)
    assert not any(r['id']=='Q1::LOC' for r in graph['nodes'])
    assert model('geography.json.gz')==[]
    assert gpd.read_parquet(output/'model/geometries.parquet').empty
    assert readback['status']=='PASS_FRESH_COMPONENT_CONSUMER_READBACK'
    assert readback['checks']==dict(nodes=2 if admitted_event else 1,edges=2*expected_assertions,
        geometries=0,support_identities=expected_assertions)
    assert all(value>=0 for key,value in summary.items() if type(value) is int)
    assert summary['raw_relation_views']==2 and summary['exported_relation_views']==2*expected_assertions
    assert summary['excluded_relation_views']==2*(1-expected_assertions)
    assert parameters==before and event_data==original_event
    assert all(artifact_ref(ref['path'])==ref for ref in source_pins)
    assert read_json(artifact_ref(result['receipt_path']))['publication'] is False
