"""One small synthetic dedicated-child C/D caller fixture; retain all outputs."""
from pathlib import Path
import json,subprocess,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'tests'))
from test_track_integration import request,source_projection
from support.artifact_io import read
import update_data_model as writer
import two_volume_resume as caller

def main():
    tag=sys.argv[1] if len(sys.argv)>1 else '0001'
    if tag not in {'0001','0002'}:raise ValueError('Named fixture case only')
    root=HERE/('caller_fixture_'+tag)
    d=Path('D:/Projects/GeoAI_resource_gate_fixture_20261104'+('' if tag=='0001' else '_'+tag))
    if root.exists() or d.exists():raise ValueError('Existing fixture: reconcile instead of repeating')
    root.mkdir()
    bundle=json.loads((HERE/'fixtures/consumer.json').read_text(encoding='utf-8'))
    call,_=request(root,bundle,source_projection.__wrapped__(root))
    plan=dict(data_version='synthetic_resource_gate_0001',parent_batch_no=None,frontier_ref=call['frontier_ref'],
        component_refs=call['component_refs'],model_root=str(d),export_root=str(root/'export'),temp_root=str(root/'scratch'))
    p=root/'plan.json';p.write_text(json.dumps(plan),encoding='utf-8')
    child=subprocess.run([sys.executable,'-B','two_volume_resume.py',str(p),'--execute-synthetic'],capture_output=True,text=True,timeout=90)
    (root/'child_stdout.txt').write_text(child.stdout,encoding='utf-8');(root/'child_stderr.txt').write_text(child.stderr,encoding='utf-8')
    if child.returncode:raise RuntimeError((child.returncode,child.stdout,child.stderr))
    result=json.loads(child.stdout);model=result['model'];saved=writer.read_model_snapshot(model)
    assert model['batch_no']==0 and model['data_version']=='synthetic_resource_gate_0001'
    assert result['temporary_disk_sorter_limit']==0 and 0<result['sqlite_heap_limit']<=256*1024**2
    private=read(read(result['export'])['private_tables'])
    assert writer._encoded(private)==writer._encoded({writer.TABLE_NAMES[k]:v for k,v in saved['tables'].items()})
    blocked=caller.preflight(plan);assert blocked['status']=='BLOCKED_EXISTING_OUTPUTS'
    evidence=dict(status='PASS_SYNTHETIC_CALLER_C_D_SNAPSHOT_EXPORT_READBACK_AND_RERUN_BLOCK',result=result,
        blocked_rerun=blocked,real_dataset_created=False,originals_changed=False)
    (root/'result.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8');print(json.dumps(evidence))

if __name__=='__main__':main()
