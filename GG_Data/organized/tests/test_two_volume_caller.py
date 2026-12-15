from pathlib import Path
import json
import subprocess,sys
import pytest
import two_volume_resume as caller
from support.artifact_io import pin,write

def plan(tmp_path):
    return dict(data_version='synthetic_resource_gate',parent_batch_no=None,
        model_root='D:/Projects/GeoAI_resource_gate_fixture_not_created',
        export_root=str(tmp_path/'export'),temp_root=str(tmp_path/'temp'))

def test_preflight_rejects_shared_or_cloud_volume(tmp_path):
    p=plan(tmp_path);p['model_root']=str(tmp_path/'models')
    with pytest.raises(ValueError,match='D'):caller.inspect_roots(p)

def test_unknown_outputs_and_failed_partials_block_without_writes(tmp_path):
    p=plan(tmp_path);root=Path(p['export_root']);root.mkdir();partial=root/'file.partial-uncertain';partial.write_text('preserve')
    report=caller.preflight(p)
    assert report['status']=='BLOCKED_EXISTING_OUTPUTS'
    assert partial.read_text()=='preserve'
    assert not Path(p['temp_root']).exists()

def test_capacity_never_pools_volumes():
    r=caller.capacity({'C':100_000_000_000,'D':1})
    assert not r['fits'] and r['shortfall']['D']>0
    assert r['C_reserve']==10*1024**3 and r['D_reserve']==2*1024**3

def test_existing_roots_cannot_get_credit_from_unverified_files(tmp_path):
    p=plan(tmp_path);root=Path(p['temp_root']);root.mkdir();(root/'old.dat').write_text('unknown')
    assert caller.preflight(p)['status']=='BLOCKED_EXISTING_OUTPUTS'

def test_mounts_must_resolve_to_distinct_native_volumes(tmp_path,monkeypatch):
    monkeypatch.setattr(caller,'_volume_id',lambda p:'same-volume')
    with pytest.raises(ValueError,match='distinct'):caller.inspect_roots(plan(tmp_path))

def test_sqlite_writable_file_cap_is_enforced_not_estimated(tmp_path):
    path=tmp_path/'toy-capped.sqlite'
    program=r'''
import sqlite3,sys
from pathlib import Path
import two_volume_resume as caller
caller.MAX_MODEL_BYTES=8*4096
assert caller.enable_sqlite_memory_policy()<=256*1024**2
c=caller.writer._connect(sys.argv[1])
assert c.execute('PRAGMA temp_store').fetchone()[0]==2
assert c.execute('PRAGMA max_page_count').fetchone()[0]==8
c.execute('CREATE TABLE toy(value BLOB)');c.commit()
try:c.execute('INSERT INTO toy VALUES(?)',(b'x'*1024**2,));c.commit()
except sqlite3.DatabaseError as e:assert 'full' in str(e).lower(),str(e)
else:raise AssertionError('Page cap did not reject growth')
c.close()
assert Path(sys.argv[1]).stat().st_size<=8*4096
'''
    child=subprocess.run([sys.executable,'-B','-c',program,str(path)],capture_output=True,text=True,timeout=20)
    assert child.returncode==0,child.stderr

def measured_plan():
    path=Path(caller.__file__).parent/'full_ram_evidence_0001/RAM_ADMISSION_BINDING.json'
    value=json.loads(path.read_text())
    return dict(component_refs=value['component_refs'],frontier_ref=value['frontier_ref'],memory_preflight_ref=pin(path))

def test_previous_memory_proof_is_not_silently_rebound_to_changed_writer():
    # The post-insert writer fix changes its signed code hash. Keep the original
    # measured report intact: resource admission must await explicit re-review.
    with pytest.raises(ValueError,match='other code'):caller.verify_memory_preflight(measured_plan())

def test_rehashed_aggregate_cannot_reduce_pinned_memory_peak(tmp_path):
    p=measured_plan();value=json.loads(Path(p['memory_preflight_ref']['path']).read_text())
    value['peak_rss']=True;p['memory_preflight_ref']=write(tmp_path/'altered.json',value)
    with pytest.raises(ValueError,match='pinned measurement'):caller.verify_memory_preflight(p)
