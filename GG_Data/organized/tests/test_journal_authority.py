import copy,json,sqlite3
from pathlib import Path
import pytest
import update_data_model as writer
from support.artifact_io import read,write,pin
from test_track_integration import request,source_projection,seam
from test_storage_projection import next_request


def rewrite(c,payload):
    """Attack a synthetic working store; rewrite hashes but not source inputs."""
    if not hasattr(writer,'journal'):
        c.execute('UPDATE batch_journal SET payload_json=? WHERE batch_no=0',(writer._encoded(payload).decode(),))
        return
    marker=writer.journal.header(c,0)[1];saved=marker['commitment']
    result=c.execute('SELECT result_json FROM batch_journal WHERE batch_no=0').fetchone()[0]
    c.execute('DELETE FROM journal_chunks WHERE batch_no=0');c.execute('DELETE FROM batch_journal WHERE batch_no=0')
    writer.journal.store(c,0,payload['request_id'],payload['request_key'],payload)
    writer.journal.bind(c,0,saved)
    c.execute('UPDATE batch_journal SET result_json=? WHERE batch_no=0',(result,))


def payload(c):
    return writer.journal.read(c,0) if hasattr(writer,'journal') else json.loads(c.execute('SELECT payload_json FROM batch_journal').fetchone()[0])


def test_mutable_journal_and_working_row_cannot_authorize_correction(tmp_path,bundle,source_projection):
    call,_=request(tmp_path,bundle,source_projection);first=writer.update_data_model(**call)
    follow=next_request(tmp_path,call,changed_entity=True)
    path=Path(call['output_root'])/call['data_version']/'working.sqlite'
    with sqlite3.connect(path) as c:
        value=payload(c);row=next(r for r in value['tables']['Entities'] if r['entity_id']=='Q1' and r['type']=='ORG')
        row['name']='Changed without correction authorization'
        c.execute('UPDATE entities SET name=?,row_json=? WHERE entity_id=? AND type=?',(row['name'],writer._encoded(row).decode(),'Q1','ORG'))
        rewrite(c,value)
    with pytest.raises(ValueError):writer.update_data_model(**follow)
    assert writer.read_model_snapshot(first)['tables']['Entities']!=value['tables']['Entities']


def test_pending_recovery_rejects_projection_rehashed_even_in_external_proof(tmp_path,bundle,source_projection,monkeypatch):
    call,_=request(tmp_path,bundle,source_projection)
    with monkeypatch.context() as patch:
        patch.setattr(writer,'_export_committed',lambda *a,**kw:(_ for _ in ()).throw(OSError('after commit')))
        with pytest.raises(OSError):writer.update_data_model(**call)
    path=Path(call['output_root'])/call['data_version']/'working.sqlite'
    with sqlite3.connect(path) as c:
        value=payload(c);value['projection']['metadata']['scope']='REPLACED AFTER COMMIT'
        rewrite(c,value)
        if hasattr(writer,'journal'):
            marker=writer.journal.header(c,0)[1];ref=marker['commitment'];proof=read(ref)
            proof['prepared_sha256']=marker['sha256'];proof['raw_bytes']=marker['raw_bytes']
            # Deliberately corrupt the synthetic external proof too. The pinned
            # source components remain unchanged and must still be re-derived.
            Path(ref['path']).write_text(json.dumps(proof),encoding='utf-8')
            marker['commitment']=pin(ref['path'])
            c.execute('UPDATE batch_journal SET payload_json=?',(json.dumps(marker),))
    with pytest.raises(ValueError):writer.update_data_model(**call)
    assert not (Path(call['output_root'])/call['data_version']/'batch_000000/manifest.json').exists()


def test_v3_is_explicit_and_reader_rejects_inline_downgrade(tmp_path,bundle,source_projection):
    call,_=request(tmp_path,bundle,source_projection);result=writer.update_data_model(**call)
    assert read(result['manifest']).get('storage_format')=='geoai-json-zlib-chunks-v3'
    with sqlite3.connect(result['database']['path']) as c:
        value=payload(c);c.execute('DELETE FROM journal_chunks');c.execute('UPDATE batch_journal SET payload_json=?',(writer._encoded(value).decode(),))
    changed=copy.deepcopy(result);changed['database']=pin(result['database']['path'])
    manifest=read(result['manifest']);manifest['database']=changed['database'];manifest['storage_format']='geoai-json-inline-v1'
    changed['manifest']=write(tmp_path/'downgraded.json',manifest)
    with pytest.raises(ValueError):writer.read_model_snapshot(changed)
