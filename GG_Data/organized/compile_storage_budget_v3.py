"""Conservative first-batch budget from measured saved inputs; no DB creation."""
import hashlib,json,math,shutil
from pathlib import Path
import pyarrow.parquet as pq

HERE=Path(__file__).resolve().parent
def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    m=load(HERE/'SAVED_REDUCED_SIZE_MEASUREMENTS.json')
    root=HERE.parent/'geoai_reduced_official_completion_20261104/reduced_outputs/replay_0008'
    result=load(root/'result.json');pre=load(result['preflight']['path'])
    ref=load(result['components']['geography']['path'])['geometry'];gp=Path(ref['path'])
    with gp.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==ref['sha256']
    metadata=json.loads(pq.read_schema(gp).metadata[b'geo']);column=metadata['primary_column']
    wkb=[x for x in pq.read_table(gp,columns=[column],use_threads=False).column(0).to_pylist() if x]
    w=sum(map(len,wkb));n=m['total_rows'];t=m['canonical_business_row_bytes'];tables=m['tables']
    typed=sum(v['typed_column_upper_bytes'] for v in tables.values())+542*12+4*5
    pk=sum(v['pk_column_upper_bytes'] for v in tables.values())
    jraw=pre['journal_payload_bytes_exact']+65536;chunks=math.ceil(jraw/1024**2);compressed=jraw+chunks*1024
    attempt=m['artifact_pin_json_bytes']+2*(root/'model_frontier-1/frontier.json').stat().st_size+65536+16384
    payload=t+typed+pk+w+384*n+compressed+256*chunks+attempt
    working=math.ceil(payload/4092)*4096+4*4096*(n+chunks+8)+16*1024**2
    coverage=sum(v['key_presence_bytes'] for v in tables.values())+m['source_coverage_json_bytes']+1024**2
    special=Path(result['components']['special_cases']['path']).stat().st_size
    graph=Path(load(result['native']['path'])['graph']['path']).stat().st_size
    parts=dict(canonical_business_rows_exact=t,largest_sql_row_upper_before_wkb=max(v['maximum_sql_row_upper_bytes'] for v in tables.values()),
        geoparquet_exact=gp.stat().st_size,wkb_exact=w,largest_wkb_exact=max(map(len,wkb)),
        raw_journal_previous_exact=pre['journal_payload_bytes_exact'],raw_journal_v3_upper=jraw,
        compressed_chunk_data_upper_incompressible=compressed,chunk_count_upper=chunks,
        commitment_file_enforced_max=1024**2,attempt_detail_upper=attempt,
        working_sqlite_logical_upper=working,snapshot_copy_logical_upper=working,
        rollback_journal_first_batch_upper=attempt+8*1024**2,coverage_json_upper=coverage,
        consumer_bundle_json_upper=jraw+65536,final_export_private_tables_upper=t+n+4096,
        final_export_graph_upper=graph+special+1024**2,
        final_export_gzip_files_upper=math.ceil(2*special*1.001)+65536,
        manifests_and_receipts_allowance=2*1024**2)
    final=(2*working+parts['consumer_bundle_json_upper']+coverage+parts['final_export_private_tables_upper']+
        parts['final_export_graph_upper']+parts['final_export_gzip_files_upper']+gp.stat().st_size+parts['manifests_and_receipts_allowance'])
    peak=max(working+parts['rollback_journal_first_batch_upper']+2*1024**2,final)
    report=dict(scope='First successful batch 0 in a NEW empty v3 target only. No prior history/retry partials.',components=parts,
        first_batch_conservative_logical_peak=peak,illustrative_allocation_margin=512*1024**2,
        system_reserve=10*1024**3,reasoned_budget_plus_reserve=peak+512*1024**2+10*1024**3,
        old_guard_required=pre['required_free_policy_bytes'],current_free_bytes={v:shutil.disk_usage(v+':/').free for v in ['C','D']},
        capacity_admitted=False,memory_admitted=False,guard_changed=False,real_model_written=False,
        derivation=[
          'All business JSON row bytes and typed/PK scalar byte upper sizes counted in one streaming pass; six saved component hashes verified.',
          'V3 adds small code/path/hash descriptors only to the prior exactly counted journal. A 64 KiB allowance bounds these additions; source/table/projection/identity values are unchanged.',
          'Chunk writer enforces compressed bytes <= raw bytes + 1024 bytes for each <=1 MiB chunk. This is an incompressible upper, not a measured full-data compression ratio.',
          'SQLite budget uses 4096-byte pages, 4092 overflow payload bytes, 384 bytes per business record, measured typed/PK bytes, WKB, chunk metadata and attempt inputs. Four extra pages per record/index pair plus 16 MiB overcharge B-tree leaf/interior fragmentation. This is a reasoned logical budget requiring independent review, not a measured full SQLite file.',
          'Snapshot is one full working-DB copy. Temporary and final names share the same destination-volume file after rename. No extra simultaneous snapshot copy is assumed.',
          'First transaction rollback covers the initially empty schema plus committed attempt metadata; 8 MiB allowance beyond bounded attempt metadata. Corrections/older history need a new budget.',
          'Coverage key-list bytes counted per row plus report allowance. Consumer bundle is a subset of canonical journal content.',
          'Export private tables use exact business bytes plus JSON delimiters. Public gzip inputs are subsets of the projection component; allow double canonical bytes for JSON whitespace and gzip expansion. Graph upper adds native graph plus the entire projection for citations/geometry.',
          'NTFS allocation can exceed EOF; 512 MiB allocation margin is illustrative, not proved for every filesystem setting. Sample allocation uses FileStandardInfo.AllocationSize. Old guard/system reserve are unchanged; neither a tiny sample nor this logical budget admits full-data capacity.'],
        memory_limits=[
          'Real saved component scan RSS peaked at 52,805,632 bytes, one row at a time. No DB or matching was run.',
          'Actual v3 full-write/snapshot/export RSS has NOT been measured. Preparation/table lists, immutable journal JSON objects, consumer deepcopies and per-array gzip serialization still materialize values.',
          'UTF-8 conversion/chunk/decompression buffers are bounded. Stdlib encoder can still construct one escaped scalar token; business SQL rows remain bounded by SQLite per-row length.',
          'Retain existing 12 GiB process, 8 GiB available RAM and disk reserve guards on any later approved run. No full-data memory-fit claim.'])
    (HERE/'STORAGE_BUDGET_V3.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['first_batch_conservative_logical_peak','reasoned_budget_plus_reserve','old_guard_required','current_free_bytes','capacity_admitted','memory_admitted']}))


if __name__=='__main__':main()
