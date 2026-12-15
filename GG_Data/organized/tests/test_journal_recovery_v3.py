"""Small generated requests only; no production data or model population."""
import copy,importlib.util,json,sqlite3
from pathlib import Path
import pytest
import update_data_model as writer
from support.artifact_io import read,write
from test_track_integration import request,source_projection,seam


def expanded(tmp_path,bundle,source_projection,count=80):
    call,_=request(tmp_path,bundle,source_projection)
    component=read(call['component_refs']['source_units']);first=component['tables']['Mentions'][0]
    component['tables']['Mentions']=[dict(copy.deepcopy(first),mention_id='generated-'+str(n)) for n in range(count)]
    call['component_refs']['source_units']=write(tmp_path/'expanded.json',component)
    return call


def state(call):
    path=Path(call['output_root'])/call['data_version']/'working.sqlite'
    with sqlite3.connect(path) as c:
        return tuple(c.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
            for table in ['batch_journal','mentions','journal_chunks'])


@pytest.mark.parametrize('point',['during_chunks','after_intent_before_commit','after_commit','after_artifacts'])
def test_failure_and_exact_recovery_without_duplicate_batch(tmp_path,bundle,source_projection,monkeypatch,point):
    call=expanded(tmp_path,bundle,source_projection)
    monkeypatch.setattr(writer.journal,'CHUNK_BYTES',2048)
    with monkeypatch.context() as patch:
        if point=='during_chunks':
            original=writer.journal.zlib.compress;count=[0]
            def interrupted(*a,**kw):
                count[0]+=1
                if count[0]==3:raise OSError('during chunks')
                return original(*a,**kw)
            patch.setattr(writer.journal.zlib,'compress',interrupted)
        elif point=='after_intent_before_commit':
            original=writer._bind_new_journal
            def interrupted(*a,**kw):original(*a,**kw);raise OSError('after intent before commit')
            patch.setattr(writer,'_bind_new_journal',interrupted)
        elif point=='after_commit':
            patch.setattr(writer,'_export_committed',lambda *a,**kw:(_ for _ in ()).throw(OSError('after commit')))
        else:
            patch.setattr(writer,'_verify_result',lambda *a,**kw:(_ for _ in ()).throw(OSError('after artifacts')))
        with pytest.raises(OSError):writer.update_data_model(**call)
    before=state(call)
    assert before[:2]==((0,0) if point in {'during_chunks','after_intent_before_commit'} else (1,80))
    result=writer.update_data_model(**call)
    assert result['batch_no']==0 and len(writer.read_model_snapshot(result)['tables']['Mentions'])==80
    assert state(call)[0]==1
    assert writer.update_data_model(**call)==result


def test_projection_scalar_can_span_chunks_but_oversize_sql_business_row_fails_atomically(tmp_path,bundle,source_projection,monkeypatch):
    call=expanded(tmp_path,bundle,source_projection,1)
    projection=read(call['component_refs']['special_cases']);projection['consumer_export']['metadata']['scope']='scalar-'+'א'*70000
    call['component_refs']['special_cases']=write(tmp_path/'scalar.json',projection)
    connect=sqlite3.connect
    def limited(*a,**kw):
        c=connect(*a,**kw);c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,65536);return c
    monkeypatch.setattr(writer.sqlite3,'connect',limited);monkeypatch.setattr(writer.journal,'CHUNK_BYTES',4096)
    result=writer.update_data_model(**call)
    assert read(read(result['manifest'])['consumer_export'])['metadata']['scope']==projection['consumer_export']['metadata']['scope']
    other=dict(call,data_version='synthetic_oversize_row')
    rows=read(other['component_refs']['source_units']);rows['tables']['Mentions'][0]['raw']['huge']='x'*70000
    other['component_refs']=dict(other['component_refs'],source_units=write(tmp_path/'oversize-row.json',rows))
    with pytest.raises(sqlite3.DataError):writer.update_data_model(**other)
    assert state(other)==(0,0,0)


@pytest.mark.parametrize('pending',[False,True])
def test_preserved_legacy_snapshot_read_and_verified_replay_without_migration(tmp_path,bundle,source_projection,monkeypatch,pending):
    baseline=json.loads((Path(writer.__file__).parent/'STORAGE_BASELINE_PINS.json').read_text(encoding='utf-8'))
    path=Path(baseline['source'])/'update_data_model.py'
    spec=importlib.util.spec_from_file_location('preserved_legacy_writer',path)
    legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
    call,_=request(tmp_path,bundle,source_projection)
    if pending:
        with monkeypatch.context() as patch:
            patch.setattr(legacy,'_export_committed',lambda *a,**kw:(_ for _ in ()).throw(OSError('legacy after commit')))
            with pytest.raises(OSError):legacy.update_data_model(**call)
        result=writer.update_data_model(**call)
    else:
        result=legacy.update_data_model(**call)
        assert writer.update_data_model(**call)==result
    assert writer.read_model_snapshot(result)['tables']['Mentions']
    missing=Path(call['component_refs']['counts']['path']);missing.rename(missing.with_suffix('.held'))
    assert writer.read_model_snapshot(result)['tables']['Mentions']
    with sqlite3.connect(result['database']['path']) as c:assert c.execute('PRAGMA user_version').fetchone()[0]==0
    assert read(result['manifest']).get('storage_format',writer.journal.LEGACY_FORMAT)==writer.journal.LEGACY_FORMAT
    assert read(seam().export_model(result,tmp_path/'legacy-consumer'))['readback_verified'] is True


def test_pinned_immutable_read_does_not_require_original_component_files_but_updates_do(tmp_path,bundle,source_projection):
    call,_=request(tmp_path,bundle,source_projection);result=writer.update_data_model(**call)
    path=Path(call['component_refs']['counts']['path']);path.rename(path.with_suffix('.held'))
    assert writer.read_model_snapshot(result)['tables']['Entities']
    with pytest.raises(ValueError):writer.update_data_model(**call)
