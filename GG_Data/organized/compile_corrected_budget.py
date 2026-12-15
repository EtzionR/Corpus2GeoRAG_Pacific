"""New-input bounds only, never a guard override or population admission."""
import json,math,shutil
from pathlib import Path
import pyarrow.parquet as pq

HERE=Path(__file__).resolve().parent
MiB=1024**2;GiB=1024**3
def load(p):return json.loads(Path(p).read_text(encoding='utf8'))

def main():
    m=load(HERE/'CORRECTED_SIZE_MEASUREMENTS.json');result=load(HERE/'corrected_downstream_0003/RESULT.json')
    geo=load(result['components']['geography']['path'])['geometry'];gp=Path(geo['path'])
    column=json.loads(pq.read_schema(gp).metadata[b'geo'])['primary_column']
    wkbs=[x for x in pq.read_table(gp,columns=[column],use_threads=False).column(0).to_pylist() if x]
    wkb=sum(map(len,wkbs));tables=m['tables'];n=m['total_rows'];t=m['canonical_business_row_bytes']
    frontier=Path(result['frontier']['path']).stat().st_size
    # Prepared journal stores subsets of the component documents, never the
    # complete documents plus their tables a second time. All component EOFs
    # overcharge their envelopes. WKB is stored as hex; pins/frontier/code/identity
    # are charged separately and conservatively. This is an upper, not exact J.
    jraw=sum(x['bytes'] for x in m['components'])+2*wkb+2*frontier+2*m['artifact_pin_json_bytes']+2*MiB
    chunks=math.ceil(jraw/MiB);compressed=jraw+1024*chunks
    typed=sum(v['typed_column_upper_bytes'] for v in tables.values())+tables['Geography']['rows']*12+tables['Events']['rows']*5
    pk=sum(v['pk_column_upper_bytes'] for v in tables.values())
    attempt=m['artifact_pin_json_bytes']+2*frontier+65536+16384
    payload=t+typed+pk+wkb+384*n+compressed+256*chunks+attempt
    working=math.ceil(payload/4092)*4096+4*4096*(n+chunks+8)+16*MiB
    coverage=sum(v['key_presence_bytes'] for v in tables.values())+m['source_coverage_json_bytes']+MiB
    special=Path(result['components']['special_cases']['path']).stat().st_size
    graph=Path(load(result['native']['path'])['graph']['path']).stat().st_size
    export_parts=dict(private_tables=t+n+4096,graph=graph+special+MiB,
        gzip_arrays=math.ceil(2*special*1.001)+65536,geometry=gp.stat().st_size,metadata=2*MiB)
    export=sum(export_parts.values())
    d=dict(working_sqlite=working,snapshot=working,consumer_bundle=jraw+65536,coverage=coverage,
        commitment=MiB,metadata=2*MiB,rollback_first_batch=attempt+8*MiB,
        one_retained_failed_snapshot=working,allocation_margin=512*MiB,reserve=2*GiB)
    c=dict(export=export,one_retained_failed_export=export,allocation_margin=512*MiB,reserve=10*GiB,
        SQLite_disk_sort=0)
    for v in [c,d]:v['required_free']=sum(v.values())
    free={v:shutil.disk_usage(v+':/').free for v in ['C','D']}
    report=dict(scope='Corrected reduced saved inputs only; NEW EMPTY roots; no model DB, no retry',
        measured=dict(rows={k:v['rows'] for k,v in tables.items()},business_JSON_bytes=t,geometry_WKB_bytes=wkb,
                      maximum_WKB_bytes=max(map(len,wkbs)),component_EOF_bytes=sum(x['bytes'] for x in m['components']),
                      downstream_parent_RSS_peak=result['resources']['peak_rss'],
                      row_stream_sizing_RSS_sampled=m['peak_rss_sampled_bytes']),
        reasoned_upper=dict(raw_journal=jraw,compressed_chunks_incompressible=compressed,chunk_count=chunks,
            working_DB=working,largest_SQL_row=max(v['maximum_sql_row_upper_bytes'] for v in tables.values())+max(map(len,wkbs))+256,
            coverage=coverage,export_parts=export_parts),C=c,D=d,fresh_free_bytes=free,
        shortfall={v:max(0,vals['required_free']-free[v]) for v,vals in [('C',c),('D',d)]},
        existing_unchanged_DB_EOF_cap=3976720384,
        reasoned_DB_upper_above_existing_cap=max(0,working-3976720384),
        reviewed_old_thresholds_not_rebound=dict(C=15219379236,D=15774114004),
        capacity_admitted=False,memory_admitted=False,guard_changed=False,DB_written=False,
        limitations=[
          'Journal upper uses all component EOFs plus hex WKB, frontier, pin maps and 2 MiB metadata allowance. Exact full prepared-journal bytes have not been encoded for corrected inputs.',
          'DB/page upper preserves the prior reviewed conservative formula: four extra pages per row/chunk, 384 bytes per row, measured typed/key bytes and 16 MiB B-tree allowance. It is not a physical DB measurement.',
          'One complete failed snapshot/export allowance is prospective. Old failed roots already consume actual current free space and are not subtracted twice; no deletion or partial reuse is assumed.',
          'MEMORY temp and SQLite heap 256 MiB must remain enforced; rollback stays on D. No disk spill is assumed or permitted in this layout.',
          'Downstream parent RSS excludes native GraphStore child RSS and does not exercise journal decode, model snapshot verification, consumer reload and final export concurrently.',
          'Corrected input/code bindings invalidate the prior full RAM preflight for admission. Reusing its measured peak or its signed report is forbidden.',
          'Do not increase the DB cap or weaken resource guards to make this estimate pass. Review/tighten an evidenced upper or obtain a reviewed safe execution plan before population.'],
        next_gates=['Independent review of identity refinements, Event role expansion, source custody and post-insert fix.',
          'Resolve conservative DB upper versus unchanged EOF cap; per-volume bound needs review.',
          'Guarded read-only full-memory preflight bound to these corrected components/code, without real model DB.',
          'Fresh stopped-state inventory and unique new roots before any explicit same-version batch-0 recovery plan.'])
    with (HERE/'CORRECTED_RESOURCE_BUDGET.json').open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
    print(json.dumps({k:report[k] for k in ['C','D','fresh_free_bytes','shortfall','reasoned_DB_upper_above_existing_cap','capacity_admitted','memory_admitted']}))

if __name__=='__main__':main()
