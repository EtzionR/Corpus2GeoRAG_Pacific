import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'support/legacy'))
from pipeline.stages.relations.current_event_refresh import read, pin, verify_scope_stream


def test_compressed_scope_keeps_order_types_and_duplicate_paths(tmp_path):
    import hashlib
    value=dict(candidates=[dict(path=[True,1,1.0,None,'אירוע'])]*3)
    p=tmp_path/'scope.json.gz'
    p.write_bytes(gzip.compress(json.dumps(value,ensure_ascii=False).encode('utf8'),mtime=0))
    assert read(p)==value
    assert pin(dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest()))==value


def test_legacy_json_still_readable(tmp_path):
    p=tmp_path/'scope.json';p.write_text('{"a":1}',encoding='utf-8-sig')
    assert read(p)=={'a':1}


def test_stream_verifier_preserves_scalar_types_and_rejects_trailing(tmp_path):
    import hashlib
    import pytest
    p=tmp_path/'scope.json.gz';p.write_bytes(gzip.compress(b'{"a":[true,1,1.0]}',mtime=0))
    ref=dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    verify_scope_stream(ref,{'a':[True,1,1.0]})
    with pytest.raises(ValueError,match='differs'):verify_scope_stream(ref,{'a':[1.0,1,1.0]})
    p.write_bytes(gzip.compress(b'{"a":[true,1,1.0]}x',mtime=0));ref['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='trailing'):verify_scope_stream(ref,{'a':[True,1,1.0]})
