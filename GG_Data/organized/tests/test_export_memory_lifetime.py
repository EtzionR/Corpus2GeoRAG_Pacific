"""Prevent verification copies surviving into the second full export load."""
import weakref
import pytest
from test_track_integration import seam

class Tracked(dict):pass

def test_verification_models_released_before_export_reload(monkeypatch,tmp_path):
    module=seam();refs=[]
    def snapshot(_):
        value=Tracked(tables={'Entities':[{'entity_id':'Q1','type':'LOC','unknown':None}]})
        refs.append(weakref.ref(value));return value
    def load(_):
        value=Tracked(tables={'entities':[{'entity_id':'Q1','type':'LOC','unknown':None}]})
        refs.append(weakref.ref(value));return value
    def export(*args):
        assert len(refs)==2 and all(ref() is None for ref in refs)
        return 'released-before-reload'
    monkeypatch.setattr(module.update_data_model,'read_model_snapshot',snapshot)
    monkeypatch.setattr(module.create_file,'load_model',load)
    monkeypatch.setattr(module.create_file,'create_file',export)
    assert module.export_model({},tmp_path/'unused')=='released-before-reload'

@pytest.mark.parametrize('left,right',[(True,1),(1,1.0),(None,False),(-0.0,0.0)])
def test_streamed_table_comparison_preserves_type_and_float_distinctions(monkeypatch,tmp_path,left,right):
    module=seam()
    monkeypatch.setattr(module.update_data_model,'read_model_snapshot',lambda _:dict(tables={'Entities':[{'value':left}]}))
    monkeypatch.setattr(module.create_file,'load_model',lambda _:dict(tables={'entities':[{'value':right}]}))
    with pytest.raises(ValueError,match='raw tables differ'):module.export_model({},tmp_path/'unused')
