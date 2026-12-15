"""Read-only exact source partition and preserved failed-model inventory."""
import collections,datetime,hashlib,json,shutil,sqlite3,zlib
from pathlib import Path
import pyarrow.parquet as pq
from source_artifacts import artifact_ref,read_json

HERE=Path(__file__).resolve().parent
TASK=HERE.parent

def main():
    input_path=TASK/'geoai_integration/corpus_intake/input/georag_selected_v2_PART_OF.parquet'
    hold_path=TASK/'geoai_integration/candidate_p05/runs/jobs/partof521_organized_resume1/fresh_cpu-1/generation/quarantine.jsonl'
    inp=artifact_ref(input_path);hold=artifact_ref(hold_path)
    assert inp['sha256']=='d85fd8896d119b75487c198ffc66d8d94336af1546c7f1a639786f3819b55cf8'
    assert hold['sha256']=='dc9b67c1fb63a812b8bdfd3a3d13e2c4fbadc62b24169c7cc3bd5622f32284bc'
    held={};reasons=collections.Counter();statuses=collections.Counter()
    with hold_path.open(encoding='utf8') as f:
        for line in f:
            row=json.loads(line);idx=row['source_row_index']
            if idx in held:raise ValueError('Duplicate held source index')
            if row['none_decision'] is not False:raise ValueError('Source hold silently treated as NONE')
            held[idx]=row['raw'];reasons[row['reason']]+=1;statuses[row['status']]+=1
    position=0;raw_rows=0;held_reconstruction=0
    for batch in pq.ParquetFile(input_path).iter_batches(batch_size=8192):
        for row in batch.to_pylist():
            if position in held:
                if held[position]!=row:raise ValueError('Held raw source row cannot be reconstructed exactly')
                held_reconstruction+=1
            position+=1
    raw_rows=position
    result=read_json(artifact_ref(HERE/'corrected_downstream_0003/RESULT.json'))
    event=read_json(result['event']);frontier=read_json(event['frozen_frontier'])
    seen=set();heads={tuple(h['scope']):h['active_head'] for h in frontier['frontier']}
    with sqlite3.connect('file:'+Path(frontier['database']['path']).as_posix()+'?mode=ro&immutable=1',uri=True) as db:
        for scope,sha,version,payload in db.execute('SELECT a.scope,c.sha256,c.version,c.payload FROM active a JOIN contributions c ON c.seq=a.seq'):
            raw=zlib.decompress(payload)
            if hashlib.sha256(raw).hexdigest()!=sha or heads[tuple(json.loads(scope))]!={'sha256':sha,'version':version}:raise ValueError('CPU head binding differs')
            unit=json.loads(raw)
            for row in unit['occurrences']:
                idx=row['original_row_index']
                if idx in seen or idx in held:raise ValueError('Duplicate or overlapping source population')
                seen.add(idx)
    if seen|held.keys()!=set(range(raw_rows)) or len(seen)!=106853 or len(held)!=63655 or held_reconstruction!=63655:
        raise ValueError('Full input partition does not close')
    path=Path('D:/Projects/GeoAI_reduced_model_gate_20261104/daniel_partof_20261103_native_completion_v1/working.sqlite')
    failed_ref=artifact_ref(path)
    if failed_ref['sha256']!='a554abea7d06008065612be05210742e55a580fc9cef5e53c85a5ea43cb9b4d4':raise ValueError('Failed attempt changed; no retry allowed')
    with sqlite3.connect('file:'+path.as_posix()+'?mode=ro&immutable=1',uri=True) as db:
        quick=db.execute('PRAGMA quick_check').fetchone()[0]
        counts={t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ['entities','mentions','wiki_pages','geography','events','relations','batch_journal','journal_chunks','model_meta']}
        attempts=[dict(attempt_no=r[0],request_id=r[1],status=r[2],detail=json.loads(r[3])) for r in db.execute('SELECT attempt_no,request_id,status,detail_json FROM attempts')]
    if quick!='ok' or any(counts.values()):raise ValueError('Failed attempt no longer an empty rolled-back model')
    report=dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),input=inp,hold_ledger=hold,
        raw_rows=raw_rows,admitted_rows=len(seen),held_rows=len(held),duplicate_rows=0,overlap_rows=0,
        every_source_index_present_exactly_once=True,every_held_raw_row_exactly_reconstructed=True,
        hold_reasons=dict(reasons),hold_statuses=dict(statuses),corrected_frontier=event['frozen_frontier'],
        failed_model=dict(database=failed_ref,bytes=path.stat().st_size,quick_check=quick,counts=counts,attempts=attempts,
                          files=[dict(path=str(p),bytes=p.stat().st_size) for p in path.parent.rglob('*') if p.is_file()]),
        real_model_retry=False,committed_new_batches=0,free_bytes={v:shutil.disk_usage(v+':/').free for v in ['C','D']})
    with (HERE/'CONSERVATION_AND_FAILED_ATTEMPT.json').open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
    print(json.dumps({k:report[k] for k in ['raw_rows','admitted_rows','held_rows','every_source_index_present_exactly_once','every_held_raw_row_exactly_reconstructed','committed_new_batches','free_bytes']}))

if __name__=='__main__':main()
