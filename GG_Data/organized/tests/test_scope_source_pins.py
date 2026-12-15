from pathlib import Path
import hashlib
import sys

import pytest
from shapely.geometry import Point

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'support/legacy'))
from pipeline.stages.geometry import wire_pacific_mask as mask


def test_one_source_is_pinned_before_and_after_whole_classification(tmp_path,monkeypatch):
    p=tmp_path/'source.bin';p.write_bytes(b'fixed');ref=dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    original=mask.digest;calls=[]
    def tracked(path):
        if str(path)==str(p):calls.append(str(path))
        return original(path)
    monkeypatch.setattr(mask,'digest',tracked)
    result=mask.scope_geo_map({q:'LOC' for q in ['Q1','Q2','Q3']},{q:Point(139,35) for q in ['Q1','Q2','Q3']},{q:ref for q in ['Q1','Q2','Q3']})
    assert len(result['decisions'])==3 and len(calls)==2


def test_source_change_during_last_classification_is_rejected(tmp_path,monkeypatch):
    p=tmp_path/'source.bin';p.write_bytes(b'fixed');ref=dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest());original=mask.classify_loc
    def changing(*args,**kwargs):
        value=original(*args,**kwargs);p.write_bytes(b'changed');return value
    monkeypatch.setattr(mask,'classify_loc',changing)
    with pytest.raises(ValueError,match='Geometry source changed'):mask.scope_geo_map({'Q1':'LOC'},{'Q1':Point(139,35)},{'Q1':ref})
