"""Generated six-table snapshots: SQL columns/schema must match committed data."""
import copy
from pathlib import Path
import shutil
import sqlite3
import pytest
from shapely.geometry import Point
import update_data_model as writer
from support.artifact_io import pin,read,write
from test_track_integration import request as storage_request,source_projection,seam


def relink_copy(tmp_path,result,sql,parameters=()):
    """Corrupt only a clone of a generated fixture, retaining its original journal."""
    changed=copy.deepcopy(result);path=tmp_path/'repinned-snapshot.sqlite'
    shutil.copyfile(result['database']['path'],path)
    with sqlite3.connect(path) as connection:
        connection.executescript(sql) if not parameters else connection.execute(sql,parameters)
    changed['database']=pin(path)
    manifest=read(changed['manifest']);manifest['database']=changed['database']
    changed['manifest']=write(tmp_path/'repinned-manifest.json',manifest)
    return changed


@pytest.mark.parametrize('fault',[
    'entity-name','mention-role','page-counterpart','geometry-wkb','geometry-crs',
    'event-key','relation-source','ordinal','unapproved-trigger','missing-constraints','lookalike-system-table'])
def test_rehashed_sql_only_or_schema_change_rejected_before_read_and_export(tmp_path,bundle,source_projection,fault):
    call,_=storage_request(tmp_path,bundle,source_projection)
    result=writer.update_data_model(**call)
    commands={
        'entity-name':("UPDATE entities SET name='uncommitted SQL name' WHERE entity_id='Q1' AND type='LOC'",()),
        'mention-role':("UPDATE mentions SET entity_id='Q1',entity_type='LOC'",()),
        'page-counterpart':("UPDATE wiki_pages SET counterpart_site=wiki_site,counterpart_page_id=wiki_page_id",()),
        'geometry-wkb':("UPDATE geography SET geometry_wkb=? WHERE place_id='Q1'",(Point(131,31).wkb,)),
        'geometry-crs':("UPDATE geography SET crs='EPSG:3857' WHERE place_id='Q1'",()),
        'event-key':("UPDATE events SET event_id='Q2'",()),
        'relation-source':("UPDATE relations SET subject_entity_id='Q2'",()),
        'ordinal':("UPDATE entities SET ordinal=ordinal+100",()),
        'unapproved-trigger':("CREATE TRIGGER unapproved_change BEFORE UPDATE ON entities BEGIN SELECT RAISE(FAIL,'unapproved'); END",()),
        'missing-constraints':("ALTER TABLE mentions RENAME TO old_mentions; CREATE TABLE mentions AS SELECT * FROM old_mentions; DROP TABLE old_mentions",()),
        'lookalike-system-table':("CREATE TABLE sqlitex_shadow(value TEXT)",()),
    }
    modified=relink_copy(tmp_path,result,*commands[fault])
    with pytest.raises(ValueError,match='SQLite (stored columns|storage schema)'):
        writer.read_model_snapshot(modified)
    with pytest.raises(ValueError,match='SQLite (stored columns|storage schema)'):
        seam().export_model(modified,tmp_path/'consumer')
    assert not (tmp_path/'consumer').exists()
    # The legitimate fixture remains independently readable and exportable.
    assert len(writer.read_model_snapshot(result)['tables']['Mentions'])==1


def test_generated_six_table_verified_route_citation_full_export_and_retry(tmp_path,bundle):
    """Generated supplied stage rows; actual storage/export, not producer execution."""
    import gzip
    import json
    import source
    import complete_special_cases as routes
    from source_artifacts import artifact_ref,read_json
    from support.artifact_io import content_hash
    from support.citations import source_for
    from test_source import unit_fixture,write_ref
    folder=tmp_path/'generated';folder.mkdir()
    unit,unit_ref=unit_fixture(folder)
    raw=Path(unit['manifest']['source_path']).read_text(encoding='utf-8')
    row=unit['occurrences'][0];start=raw.index('Tokyo')
    row.update(entity_id='Q1',entity_type='LOC',Text=raw,start=start,end=start+5,
        selected_raw_start=start,selected_raw_end=start+5,source_position_role='VERIFIED_ORIGINAL_CONTAINING_PLACEMENT')
    unit['decisions']=[dict(occurrence_id=row['occurrence_id'],qid='Q1',evidence=dict(method='GENERATED_SUPPLIED_STAGE_ROW'))]
    unit['pending_evidence']=[]
    unit_ref=write_ref(Path(unit_ref['path']),unit)
    prepared=source.prepare_source(unit_ref,folder/'prepared')
    projected=source.project_source_units([prepared],folder/'projected')
    frontier=write(folder/'frontier.json',dict(request_id='generated-verified-export-0',policy_hashes={'fixture':'a'*64},
        code_hashes={'source':artifact_ref(Path(source.__file__))['sha256']},source_unit_refs=[unit_ref]))
    package=(unit,unit_ref,prepared,projected,frontier)
    call,public=storage_request(tmp_path,bundle,package)
    evidence=write(folder/'all_occurrence_decision_evidence.json',[dict(occurrence_id=row['occurrence_id'],reason=[])])
    matching=write(folder/'matching.json',dict(unit_ref=unit_ref,source_scope={k:unit['manifest'][k] for k in source.SCOPE_FIELDS},
        decision_version=unit['version'],input_occurrences_sha256=content_hash(unit['occurrences']),policy_verification=evidence,
        synthetic_fixture_only=True,matching_execution='NOT_RUN_GENERATED_SUPPLIED_STAGE_ROW'))
    derived=routes.prepare_special_case_inputs([unit_ref],[matching],folder/'required')
    verified=routes.verify_special_case_receipts(derived,[],None,folder/'verified')
    assert read(verified)['complete'] is True
    assert read(verified)['processor_execution_performed'] is False
    citation=source_for(row,unit['manifest'],raw)
    assert citation['position']['retained_text_raw_span']==[0,len(raw)]
    assert citation['extraction_revision_id'] is None and citation['position']['original_extraction_position_proven'] is False
    component=read(call['component_refs']['special_cases'])
    component['consumer_export'].update(special_cases=verified,citations_by_node={'Q1::LOC':[citation]})
    call['component_refs']['special_cases']=write(folder/'verified-special-component.json',component)
    result=writer.update_data_model(**call)
    saved=writer.read_model_snapshot(result)
    assert all(saved['tables'][table] for table in writer.TABLE_KEYS)
    assert saved['tables']['Mentions'][0]['raw']==row
    assert 'title' not in saved['tables']['Wiki Pages'][0]
    output=tmp_path/'full-consumer';receipt=seam().export_model(result,output)
    value=read(receipt);graph=json.loads((output/'graph.json').read_text(encoding='utf-8'))
    loc=next(n for n in graph['nodes'] if n['id']=='Q1::LOC')
    org=next(n for n in graph['nodes'] if n['id']=='Q1::ORG')
    assert loc['sources']==[citation] and 'geometry' in loc and 'geometry' not in org
    with gzip.open(output/'model/entities.json.gz','rt',encoding='utf-8') as stream:
        assert content_hash(json.load(stream))==content_hash(public['entities'])
    assert read(result['coverage'])['all132_fields_populated'] is False
    assert value['consumer_completion_admitted'] is False and value['publication'] is False
    assert seam().export_model(result,output)==receipt


def test_working_sql_drift_is_rejected_before_advancing_batch(tmp_path,bundle,source_projection):
    call,_=storage_request(tmp_path,bundle,source_projection)
    first=writer.update_data_model(**call)
    working=Path(call['output_root'])/call['data_version']/'working.sqlite'
    with sqlite3.connect(working) as connection:
        connection.execute("UPDATE entities SET name='uncommitted working name' WHERE entity_id='Q1' AND type='LOC'")
    frontier=read(call['frontier_ref']);frontier['request_id']='generated-second-update'
    new_frontier=write(tmp_path/'second-frontier.json',frontier);refs={}
    for component,ref in call['component_refs'].items():
        document=read(ref);document['frontier_sha256']=new_frontier['sha256']
        refs[component]=write(tmp_path/('second-'+component+'.json'),document)
    with pytest.raises(ValueError,match='SQLite stored columns'):
        writer.update_data_model(**dict(call,parent_batch_no=0,frontier_ref=new_frontier,component_refs=refs))
    with sqlite3.connect(working) as connection:
        import json
        identity=json.loads(connection.execute('SELECT identity_json FROM model_meta').fetchone()[0])
        assert identity['batch_no']==0
        assert connection.execute('SELECT COUNT(*) FROM batch_journal').fetchone()[0]==1
    assert writer.read_model_snapshot(first)['identity']['batch_no']==0
    assert not (working.parent/'batch_000001').exists()


def next_request(tmp_path,call,changed_entity=False):
    """Pin another generated batch, optionally requiring correction authorization."""
    frontier=read(call['frontier_ref']);frontier['request_id']='generated-drift-followup'
    frontier_ref=write(tmp_path/'followup-frontier.json',frontier);refs={}
    for component,ref in call['component_refs'].items():
        document=read(ref);document['frontier_sha256']=frontier_ref['sha256']
        if component=='counts' and changed_entity:
            row=next(row for row in document['tables']['Entities'] if row['entity_id']=='Q1' and row['type']=='ORG')
            row['name']='Changed without correction authorization'
        refs[component]=write(tmp_path/('followup-'+component+'.json'),document)
    return dict(call,parent_batch_no=0,frontier_ref=frontier_ref,component_refs=refs)


@pytest.mark.parametrize('fault',[
    'deleted-entity','deleted-mention','dropped-mentions','deleted-meta',
    'wrong-meta','deleted-journal','deleted-meta-and-journal','dropped-journal','extra-trigger'])
def test_prior_working_drift_rejected_without_repair_or_batch_advance(tmp_path,bundle,source_projection,fault):
    call,_=storage_request(tmp_path,bundle,source_projection)
    first=writer.update_data_model(**call)
    followup=next_request(tmp_path,call,changed_entity=fault=='deleted-entity')
    if fault=='deleted-entity':
        # The same correction is rejected on an undamaged store first.
        with pytest.raises(ValueError,match='Explicit correction authorization'):
            writer.update_data_model(**followup)
    working=Path(call['output_root'])/call['data_version']/'working.sqlite'
    commands={
        'deleted-entity':"DELETE FROM entities WHERE entity_id='Q1' AND type='ORG'",
        'deleted-mention':'DELETE FROM mentions',
        'dropped-mentions':'DROP TABLE mentions',
        'deleted-meta':'DELETE FROM model_meta',
        'wrong-meta':"UPDATE model_meta SET identity_json=json_set(identity_json,'$.batch_no',99)",
        'deleted-journal':'DELETE FROM batch_journal',
        'deleted-meta-and-journal':'DELETE FROM batch_journal; DELETE FROM model_meta',
        'dropped-journal':'DROP TABLE batch_journal',
        'extra-trigger':"CREATE TRIGGER injected BEFORE UPDATE ON entities BEGIN SELECT RAISE(FAIL,'injected'); END",
    }
    with sqlite3.connect(working) as connection:
        connection.executescript(commands[fault])
        before=list(connection.iterdump())
    with pytest.raises(ValueError,match='SQLite (stored columns|storage schema|working)'):
        writer.update_data_model(**followup)
    with sqlite3.connect(working) as connection:
        # Detect even an outside-transaction repair or new attempt record.
        assert list(connection.iterdump())==before
    assert writer.read_model_snapshot(first)['identity']['batch_no']==0
    assert not (working.parent/'batch_000001').exists()


def test_replay_also_checks_latest_working_state(tmp_path,bundle,source_projection):
    call,_=storage_request(tmp_path,bundle,source_projection)
    first=writer.update_data_model(**call)
    working=Path(call['output_root'])/call['data_version']/'working.sqlite'
    with sqlite3.connect(working) as connection:
        connection.execute('DELETE FROM mentions')
    with pytest.raises(ValueError,match='SQLite stored columns'):
        writer.update_data_model(**call)
    assert writer.read_model_snapshot(first)['identity']['batch_no']==0


def test_lost_working_database_is_not_reinitialized_over_committed_snapshots(tmp_path,bundle,source_projection):
    call,_=storage_request(tmp_path,bundle,source_projection)
    first=writer.update_data_model(**call)
    working=Path(call['output_root'])/call['data_version']/'working.sqlite'
    working.write_bytes(b'')  # Only this generated fixture's mutable store.
    with pytest.raises(ValueError,match='SQLite working state is missing'):
        writer.update_data_model(**call)
    with sqlite3.connect(working) as connection:
        assert connection.execute('SELECT name FROM sqlite_master').fetchall()==[]
    assert writer.read_model_snapshot(first)['identity']['batch_no']==0
