"""Synthetic source -> real SQLite -> consumer readback across delivered tracks."""
import copy
import gzip
import importlib.util
import json
from pathlib import Path

import pytest
import geopandas as gpd
from shapely.geometry import Point
from source_artifacts import artifact_ref, read_json
from support.artifact_io import write, read, pin
from test_source import unit_fixture, write_ref
import source
import update_data_model as writer

ROOT = Path(__file__).resolve().parents[1]


def seam():
    path = ROOT/'integration.py'
    assert path.is_file(), 'Missing reviewed source/model/export integration seam'
    spec = importlib.util.spec_from_file_location('reviewed_integration',path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


@pytest.fixture
def source_projection(tmp_path):
    unit, unit_ref = unit_fixture(tmp_path)
    prepared = source.prepare_source(unit_ref,tmp_path/'prepared')
    projection = source.project_source_units([prepared],tmp_path/'projected')
    frontier = write(tmp_path/'frontier.json',dict(request_id='synthetic-integration-0',
        policy_hashes={'fixture':'a'*64},code_hashes={'source':artifact_ref(ROOT/'source.py')['sha256']},
        source_unit_refs=[unit_ref]))
    return unit,unit_ref,prepared,projection,frontier


def request(tmp_path,bundle,source_projection):
    unit,unit_ref,prepared,projection,frontier = source_projection
    source_component = seam().bind_source_units(projection,frontier,tmp_path/'source-component')
    geometry = tmp_path/'original-shapes.parquet'
    gpd.GeoDataFrame({'place_id':['Q1']},geometry=[Point(130,30)],crs='EPSG:4326').to_parquet(geometry,index=False)
    geometry_ref = pin(geometry)
    tables = copy.deepcopy(bundle['tables'])
    tables['geography'][0]['geometry_ref'] = dict(file=geometry.name,place_id='Q1',sha256=geometry_ref['sha256'])
    tables['entities'][0].update(name='Private source name',aliases=['private native alias'])
    public = copy.deepcopy(bundle['consumer_projection'])
    public['geography'][0]['geometry_ref'] = dict(file='geometries.parquet',place_id='Q1',sha256=geometry_ref['sha256'])
    special = write(tmp_path/'synthetic-special.json',dict(complete=True,synthetic_fixture_only=True,
        consumer_completion_admitted=False,publication=False))
    fields = ('metadata','mapping','directions','active_views','active_LOC','event_observation_ids','citations_by_node')
    projection_fields = {key:copy.deepcopy(bundle[key]) for key in fields}
    projection_fields.update(special_cases=special,consumer_projection=public)
    refs = {'source_units':source_component}
    for name, selected in [('counts',{'Entities':tables['entities']}),('events',{'Events':tables['events']}),
                          ('relations',{'Relations':tables['relations']}),('geography',{'Geography':tables['geography']}),
                          ('special_cases',{})]:
        document = dict(frontier_sha256=frontier['sha256'],tables=selected)
        if name == 'geography': document['geometry'] = geometry_ref
        if name == 'special_cases': document['consumer_export'] = projection_fields
        refs[name] = write(tmp_path/(name+'.json'),document)
    return dict(data_version='fixture_integration_only_A',parent_batch_no=None,frontier_ref=frontier,
        component_refs=refs,output_root=tmp_path/'models'), public


def test_source_to_sqlite_to_consumer_preserves_values_and_geometry(tmp_path,bundle,source_projection):
    call,public = request(tmp_path,bundle,source_projection)
    result = writer.update_data_model(**call)
    saved = writer.read_model_snapshot(result)
    rows = saved['tables']['Mentions']
    assert rows[0]['mention_id'] == source_projection[0]['occurrences'][0]['occurrence_id']
    assert rows[0]['raw'] == source_projection[0]['occurrences'][0]
    assert 'entity_id' not in rows[0] and 'match_score' not in rows[0]
    assert 'title' not in saved['tables']['Wiki Pages'][0]
    receipt = read(seam().export_model(result,tmp_path/'consumer'))
    assert receipt['readback_verified'] is True and receipt['consumer_completion_admitted'] is False
    with gzip.open(tmp_path/'consumer/model/entities.json.gz','rt',encoding='utf-8') as stream:
        assert json.load(stream) == public['entities']
    private = read(receipt['private_tables'])
    assert private['entities'][0]['name'] == 'Private source name'
    assert private['geography'][0]['geometry_ref']['file'] == 'original-shapes.parquet'
    assert writer.update_data_model(**call) == result


def test_explicit_frontier_membership_and_missing_fields_reported(tmp_path,source_projection):
    _,_,_,projection,frontier = source_projection
    original = read_json(projection)
    bound = read(seam().bind_source_units(projection,frontier,tmp_path/'bound'))
    assert bound['tables']['Mentions'] == original['mentions']
    assert bound['tables']['Wiki Pages'] == original['wiki_pages']
    assert bound['coverage']['source_scope_complete'] is True
    assert bound['coverage']['all132_fields_populated'] is False
    assert any(gap['field']=='match_score' for gap in bound['coverage']['field_gaps'])


@pytest.mark.parametrize('change',['missing-frontier-units','duplicate-frontier-unit','wrong-frontier-unit','changed-projection'])
def test_source_component_rejects_unproven_frontier_or_projection(tmp_path,source_projection,change):
    _,unit_ref,_,projection,frontier = source_projection
    value = read(frontier)
    if change == 'missing-frontier-units': value.pop('source_unit_refs')
    elif change == 'duplicate-frontier-unit': value['source_unit_refs'].append(unit_ref)
    elif change == 'wrong-frontier-unit': value['source_unit_refs'] = []
    else:
        data = read_json(projection);data['mentions'][0]['ner_score'] = 0
        projection = write_ref(tmp_path/'modified-projection.json',data)
    frontier = write(tmp_path/'other-frontier.json',value)
    with pytest.raises(ValueError): seam().bind_source_units(projection,frontier,tmp_path/'bound')
    assert not (tmp_path/'bound').exists()


def test_export_rejects_bundle_that_disagrees_with_committed_sqlite(tmp_path,bundle,source_projection):
    call,_ = request(tmp_path,bundle,source_projection)
    result = writer.update_data_model(**call)
    manifest = read(result['manifest']);changed = read(manifest['consumer_export'])
    changed['tables']['entities'][0]['name'] = 'Uncommitted replacement'
    manifest['consumer_export'] = write(tmp_path/'changed-bundle.json',changed)
    result['manifest'] = write(tmp_path/'changed-manifest.json',manifest)
    with pytest.raises(ValueError,match='SQLite'):
        seam().export_model(result,tmp_path/'consumer')
    assert not (tmp_path/'consumer').exists()


def test_export_rejects_unlinked_geometry_before_output(tmp_path,bundle,source_projection):
    call,_ = request(tmp_path,bundle,source_projection)
    result = writer.update_data_model(**call)
    replacement = tmp_path/'same-shapes-other-file.parquet'
    replacement.write_bytes(Path(result['geometry']['path']).read_bytes())
    result['geometry'] = pin(replacement)
    with pytest.raises(ValueError,match='linked'):
        seam().export_model(result,tmp_path/'consumer')
    assert not (tmp_path/'consumer').exists()


def test_two_batches_export_and_historical_replay_keep_original_snapshot(tmp_path,bundle,source_projection):
    call,_ = request(tmp_path,bundle,source_projection)
    first = writer.update_data_model(**call)
    old_digest = artifact_ref(first['database']['path'])['sha256']
    first_export = seam().export_model(first,tmp_path/'consumer0')
    folder = tmp_path/'second-source';folder.mkdir()
    unit,unit_ref = unit_fixture(folder,revision=18,oid='second-original-id',original_index=10)
    unit['manifest']['page_id'] = 5
    for shard in unit['shards']: shard['page_id'] = 5
    for row in unit['occurrences']: row['page_id'] = 5
    unit_ref = write_ref(Path(unit_ref['path']),unit)
    prepared = source.prepare_source(unit_ref,folder/'prepared')
    projected = source.project_source_units([source_projection[2],prepared],folder/'projection')
    frontier = read(call['frontier_ref'])
    frontier.update(request_id='synthetic-integration-1',source_unit_refs=[source_projection[1],unit_ref])
    frontier_ref = write(tmp_path/'frontier1.json',frontier)
    refs = {}
    for component,ref in call['component_refs'].items():
        if component == 'source_units':
            refs[component] = seam().bind_source_units(projected,frontier_ref,folder/'bound')
        else:
            document = read(ref);document['frontier_sha256'] = frontier_ref['sha256']
            refs[component] = write(tmp_path/('batch1-'+component+'.json'),document)
    next_call = dict(call,parent_batch_no=0,frontier_ref=frontier_ref,component_refs=refs)
    second = writer.update_data_model(**next_call)
    assert (second['batch_no'],second['parent_batch_no']) == (1,0)
    assert len(writer.read_model_snapshot(second)['tables']['Mentions']) == 2
    assert len(writer.read_model_snapshot(second)['tables']['Wiki Pages']) == 2
    assert read(seam().export_model(second,tmp_path/'consumer1'))['batch_no'] == 1
    assert writer.update_data_model(**call) == first
    assert seam().export_model(first,tmp_path/'consumer0') == first_export
    assert artifact_ref(first['database']['path'])['sha256'] == old_digest


def test_integrated_export_rejects_qa_json_database_placeholder(model,tmp_path):
    with pytest.raises(ValueError,match='linked'):
        seam().export_model(model,tmp_path/'consumer')
    assert not (tmp_path/'consumer').exists()


def test_same_source_adapter_bytes_at_another_path_are_valid_locators(tmp_path,source_projection):
    _,_,_,projection,frontier = source_projection
    value = read_json(projection)
    relocated = tmp_path/'same-source-code.py'
    relocated.write_bytes((ROOT/'source.py').read_bytes())
    value['adapters']['source'] = artifact_ref(relocated)
    projection = write_ref(tmp_path/'relocated-projection.json',value)
    bound = read(seam().bind_source_units(projection,frontier,tmp_path/'bound'))
    assert bound['tables']['Mentions'] == value['mentions']


@pytest.mark.parametrize('field',['consumer_projection','metadata','citations_by_node','active_views'])
def test_projection_only_rehash_cannot_change_a_committed_batch(tmp_path,bundle,source_projection,field):
    call,_=request(tmp_path,bundle,source_projection)
    result=writer.update_data_model(**call)
    manifest=read(result['manifest']);payload=read(manifest['consumer_export'])
    if field=='consumer_projection': payload[field]['entities'][0]['name']='Uncommitted consumer name'
    elif field=='metadata': payload[field]['scope']='Uncommitted metadata'
    elif field=='citations_by_node': payload[field]={'Q1::LOC':[{'fixture':'uncommitted source'}]}
    else: payload[field]=[]
    manifest['consumer_export']=write(tmp_path/'repinned-bundle.json',payload)
    result['manifest']=write(tmp_path/'repinned-manifest.json',manifest)
    with pytest.raises(ValueError,match='journal'):
        seam().export_model(result,tmp_path/'consumer')
    assert not (tmp_path/'consumer').exists()


@pytest.mark.parametrize('field',['code_hashes','source_hashes','policy_hashes'])
def test_rehashed_manifest_provenance_must_match_committed_journal(tmp_path,bundle,source_projection,field):
    call,_=request(tmp_path,bundle,source_projection)
    result=writer.update_data_model(**call)
    manifest=read(result['manifest']);manifest[field]={'uncommitted':'f'*64}
    result['manifest']=write(tmp_path/'repinned-manifest.json',manifest)
    with pytest.raises(ValueError,match='journal'):
        writer.read_model_snapshot(result)


@pytest.mark.parametrize('fault',['same-identity-claim','different-version','different-batch','hidden-gaps'])
def test_rehashed_coverage_must_match_full_committed_report(tmp_path,bundle,source_projection,fault):
    call,_=request(tmp_path,bundle,source_projection)
    result=writer.update_data_model(**call)
    coverage=read(result['coverage'])
    if fault=='same-identity-claim':coverage['all132_fields_populated']=True
    elif fault=='different-version':coverage['data_version']='fixture_other_version'
    elif fault=='different-batch':coverage['batch_no']+=1
    else:coverage['source_report']['field_gaps']=[]
    replacement=write(tmp_path/'uncommitted-coverage.json',coverage)
    result['coverage']=replacement
    manifest=read(result['manifest']);manifest['coverage']=replacement
    result['manifest']=write(tmp_path/'repinned-coverage-manifest.json',manifest)
    with pytest.raises(ValueError,match='Coverage.*journal'):
        seam().export_model(result,tmp_path/'consumer')
    assert not (tmp_path/'consumer').exists()


def test_valid_coverage_from_another_version_cannot_be_borrowed(tmp_path,bundle,source_projection):
    call,_=request(tmp_path,bundle,source_projection)
    first=writer.update_data_model(**call)
    second=writer.update_data_model(**dict(call,data_version='fixture_integration_only_B'))
    first['coverage']=second['coverage']
    manifest=read(first['manifest']);manifest['coverage']=second['coverage']
    first['manifest']=write(tmp_path/'cross-version-manifest.json',manifest)
    with pytest.raises(ValueError,match='Coverage.*journal'):
        writer.read_model_snapshot(first)


def test_coverage_digest_is_part_of_the_committed_batch_payload(tmp_path,bundle,source_projection):
    import sqlite3
    call,_=request(tmp_path,bundle,source_projection)
    result=writer.update_data_model(**call)
    with sqlite3.connect(Path(result['database']['path']).as_uri()+'?mode=ro&immutable=1',uri=True) as connection:
        payload=writer.journal.read(connection,0)
    assert payload.get('coverage_sha256')==result['coverage']['sha256']
