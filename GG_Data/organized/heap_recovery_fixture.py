"""Synthetic actual SQLite NOMEM -> exact batch-0 recovery in a new process."""
from pathlib import Path
import json,subprocess,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'tests'))
from test_track_integration import request,source_projection
from support.artifact_io import read,write

def main():
    root=HERE/'heap_recovery_0001'
    if root.exists():raise ValueError('Existing evidence: do not repeat')
    root.mkdir();bundle=json.loads((HERE/'fixtures/consumer.json').read_text(encoding='utf-8'))
    call,_=request(root,bundle,source_projection.__wrapped__(root))
    document=read(call['component_refs']['source_units'])
    document['tables']['Mentions'][0]['raw']['synthetic_resource_scalar']='x'*(2*1024**2)
    call['component_refs']['source_units']=write(root/'generated_mentions.json',document)
    call['data_version']='synthetic_heap_recovery';call['output_root']=str(root/'models')
    path=root/'call.json';path.write_text(json.dumps(call),encoding='utf-8')
    program=r'''
import json,sqlite3,sys
from pathlib import Path
import update_data_model as writer
call=json.loads(Path(sys.argv[1]).read_text());mode=sys.argv[2]
writer._MODEL_MEMORY_ONLY=True
with sqlite3.connect(':memory:') as c:limit=c.execute('PRAGMA hard_heap_limit='+('1048576' if mode=='low' else '268435456')).fetchone()[0]
if mode=='low':
 try:writer.update_data_model(**call)
 except MemoryError:pass
 else:raise AssertionError('Actual SQLite hard heap cap must reject oversized row')
 with sqlite3.connect(Path(call['output_root'])/call['data_version']/'working.sqlite') as c:
  assert c.execute('SELECT COUNT(*) FROM batch_journal').fetchone()[0]==0
  assert c.execute('SELECT COUNT(*) FROM mentions').fetchone()[0]==0
 print(json.dumps(dict(status='PASS_NOMEM_NO_COMMITTED_BATCH',heap_limit=limit)))
else:
 result=writer.update_data_model(**call)
 assert result['batch_no']==0 and writer.update_data_model(**call)==result
 snapshot=writer.read_model_snapshot(result)
 assert len(snapshot['tables']['Mentions'][0]['raw']['synthetic_resource_scalar'])==2*1024**2
 print(json.dumps(dict(status='PASS_SAME_INPUT_RECOVERY_BATCH0_NO_DUPLICATE',model=result,heap_limit=limit)))
'''
    results=[]
    for mode in ['low','recover']:
        child=subprocess.run([sys.executable,'-B','-c',program,str(path),mode],capture_output=True,text=True,timeout=90)
        (root/(mode+'.stdout.txt')).write_text(child.stdout,encoding='utf-8');(root/(mode+'.stderr.txt')).write_text(child.stderr,encoding='utf-8')
        if child.returncode:raise RuntimeError((mode,child.returncode,child.stdout,child.stderr))
        results.append(json.loads(child.stdout))
    (root/'result.json').write_text(json.dumps(dict(results=results,synthetic_only=True),indent=2),encoding='utf-8')
    print(json.dumps(results))

if __name__=='__main__':main()
