import gzip,json,sqlite3
from pathlib import Path
import pytest
import create_file,update_data_model as writer
from test_track_integration import request,source_projection

def test_opt_in_model_connections_never_use_disk_temp(monkeypatch):
    monkeypatch.setattr(writer,'_MODEL_MEMORY_ONLY',True)
    with writer._connect(':memory:') as c:
        assert c.execute('PRAGMA temp_store').fetchone()[0]==2

def test_snapshot_row_verification_uses_keys_not_full_row_sort(tmp_path,bundle,source_projection):
    call,_=request(tmp_path,bundle,source_projection);model=writer.update_data_model(**call)
    with sqlite3.connect(model['database']['path']) as c:
        committed=writer.journal.read(c,0);queries=[];c.set_trace_callback(queries.append)
        writer._verify_sql_projection(c,committed)
    assert not any('ORDER BY ORDINAL' in q.upper() for q in queries)
    assert any('WHERE ENTITY_ID=' in q.upper() for q in queries)

@pytest.mark.parametrize('value',[
    [],[{'unicode':'\u05e9\u05dc\u05d5\u05dd\U0001f600','types':[True,1,1.0,None,-0.0,2**100]}],
    [{'id':i,'value':'abc'*20} for i in range(10000)],
    [{'large_scalar':'\U0001f600'*30000}],
])
def test_stream_gzip_is_byte_identical_to_previous_codec(tmp_path,value):
    path=tmp_path/'public.json.gz'
    create_file._write_json_gzip(path,value)
    expected=gzip.compress(json.dumps(value,ensure_ascii=False,allow_nan=False).encode(),mtime=0)
    assert path.read_bytes()==expected
    assert json.loads(gzip.decompress(expected))==value
