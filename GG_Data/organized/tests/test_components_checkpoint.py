"""Small runner orchestration fixture; no real corpus or writer executes."""
from pathlib import Path
from types import SimpleNamespace
import pytest
import run
from source_artifacts import read_json,write_json


def test_components_checkpoint_stops_before_model_writer(tmp_path,monkeypatch):
    home=tmp_path/'runner';home.mkdir();monkeypatch.setattr(run,'HERE',home)
    monkeypatch.setattr(run.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*1024**3))
    empty=write_json(tmp_path,'empty.json',{})
    calls=[]
    def stage(name):
        def action(*args,**kwargs):
            calls.append(name);return write_json(args[-1],name+'.json',dict(stage=name))
        return action
    monkeypatch.setattr(run.source,'project_source_units',stage('source_tables'))
    for method,name in [('prepare_snapshot','snapshot'),('prepare_counts','counts'),('prepare_events','event'),
                        ('prepare_ordinary','ordinary'),('prepare_geometry','geometry'),('prepare_native_model','native')]:
        monkeypatch.setattr(run.producers,method,stage(name))
    monkeypatch.setattr(run.complete_special_cases,'complete_cases',stage('special'))
    def components(*args):
        calls.append('components')
        return dict(counts=write_json(args[-1],'counts.json',dict(frontier_sha256=args[0]['sha256'])))
    monkeypatch.setattr(run,'prepare_components',components)
    def forbidden(*args,**kwargs):raise AssertionError('Checkpoint invoked model writer/export')
    monkeypatch.setattr(run.update_data_model,'update_data_model',forbidden)
    monkeypatch.setattr(run,'export_model',forbidden)
    plan=dict(schema='geoai-organized-run-v1',run_id='fixture_components',data_version='fixture_new_version',
              units=[],original_frontier=empty,event_config=empty,geometry_resources=empty,request_id='fixture-request',
              route_registry=empty,mapping=empty,directions=empty,policy_hashes={},parent_batch_no=None,
              components_only=True)
    plan_ref=write_json(tmp_path,'plan.json',plan)
    result=read_json(run.run_pipeline(plan_ref))
    assert result['status']=='COMPONENTS_READY_NOT_MODEL_WRITTEN'
    assert result['data_version']=='fixture_new_version' and result['parent_batch_no'] is None
    assert result['plan']==plan_ref and result['components']['counts']['sha256']
    assert read_json(result['frontier'])['request_id']=='fixture-request'
    assert result['requires_resource_admission'] is True
    assert result['publication'] is False and result['model_written'] is False
    assert calls[-1]=='components' and not (home/'runs/models').exists()


def test_checkpoint_modes_cannot_be_combined(tmp_path,monkeypatch):
    monkeypatch.setattr(run,'HERE',tmp_path)
    plan=write_json(tmp_path,'bad.json',dict(schema='geoai-organized-run-v1',reference_only=True,components_only=True))
    with pytest.raises(ValueError,match='checkpoint'):run.run_pipeline(plan)
    assert not (tmp_path/'runs').exists()

