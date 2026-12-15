"""Reduced saved data only. No model SQLite or large output files are written.

Exercise actual JSON journal parser, consumer graph/geometry/gzip and QA code.
SQL backend full-model validation is covered only by small fixtures plus the
opt-in SQLite heap/temp cap, not falsely presented as a missing real snapshot.
"""
import gc,hashlib,io,json,os,shutil,sys,threading,time,zlib
from pathlib import Path
import psutil
import update_data_model as writer
import create_file
from support import storage_json_v3 as codec,journal_v3 as journal
from support.artifact_io import pin,read,checked_path
from support.output_validation import qa_model,qa_graph,add_geometry
from support.active_scope import active_views

HERE=Path(__file__).resolve().parent
OUT=HERE/'full_ram_evidence_0001'

def main():
    if OUT.exists():raise ValueError('Existing evidence: reconcile instead of repeating')
    OUT.mkdir();started=time.monotonic();process=psutil.Process();phase=['source_preparation'];samples=[];done=threading.Event();completed=[]
    def observe():
        while not done.wait(.25):
            value=dict(seconds=time.monotonic()-started,phase=phase[0],rss=process.memory_info().rss,
                available=psutil.virtual_memory().available,C_free=shutil.disk_usage('C:/').free)
            samples.append(value)
            if value['rss']>12*1024**3 or value['available']<8*1024**3 or value['C_free']<10*1024**3 or value['seconds']>1200:
                (OUT/'result.json').write_text(json.dumps(dict(status='GUARD_STOP',last=value,completed=completed,peak_rss=max(v['rss'] for v in samples),no_model_written=True),indent=2),encoding='utf-8')
                print('OWN_PREFLIGHT_GUARD_STOP',value,flush=True);os._exit(83)
            if len(samples)%80==0:print(json.dumps(value),flush=True)
    def finished(name,**extra):
        value=dict(phase=name,seconds=time.monotonic()-started,rss=process.memory_info().rss,**extra)
        completed.append(value);print(json.dumps(value),flush=True)
        (OUT/'progress.json').write_text(json.dumps(completed,indent=2),encoding='utf-8')
    thread=threading.Thread(target=observe,daemon=True);thread.start()
    try:
        root=HERE.parent/'geoai_reduced_official_completion_20261104/reduced_outputs/replay_0008'
        result=json.loads((root/'result.json').read_text(encoding='utf-8'))
        prepared=writer._prepare_request(result['data_version_proposed'],None,pin(root/'model_frontier-1/frontier.json'),result['components'])
        prepared['identity']=dict(schema_version=writer.SCHEMA_VERSION,data_version=result['data_version_proposed'],batch_no=0,parent_batch_no=None,frontier_sha256=prepared['frontier_ref']['sha256'])
        prepared['coverage_sha256']=codec.digest(writer._coverage_report(prepared,prepared['identity']))
        finished('source_preparation',counts={k:len(v) for k,v in prepared['tables'].items()})
        phase[0]='journal_encode_in_memory';pending=bytearray();chunks=[];raw_digest=hashlib.sha256();raw_bytes=0
        def append(data):
            nonlocal raw_bytes
            compressed=zlib.compress(data,6)
            if len(compressed)>journal.CHUNK_BYTES+1024:raise ValueError('Compressed chunk bound')
            chunks.append((len(data),hashlib.sha256(compressed).hexdigest(),compressed));raw_digest.update(data);raw_bytes+=len(data)
        for part in codec.parts(prepared):
            offset=0
            while offset<len(part):
                take=min(journal.CHUNK_BYTES-len(pending),len(part)-offset);pending.extend(part[offset:offset+take]);offset+=take
                if len(pending)==journal.CHUNK_BYTES:append(bytes(pending));pending.clear()
        if pending:append(bytes(pending));pending.clear()
        finished('journal_encode_in_memory',raw_bytes=raw_bytes,compressed_bytes=sum(len(v[2]) for v in chunks),chunks=len(chunks))
        def raw_chunks():
            digest=hashlib.sha256();total=0
            for size,expected,data in chunks:
                if len(data)>journal.CHUNK_BYTES+1024 or hashlib.sha256(data).hexdigest()!=expected:raise ValueError('Chunk hash/bound')
                decoder=zlib.decompressobj();raw=decoder.decompress(data,journal.CHUNK_BYTES+1)
                if len(raw)!=size or not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:raise ValueError('Chunk decode bound')
                digest.update(raw);total+=len(raw);yield raw
            if total!=raw_bytes or digest.hexdigest()!=raw_digest.hexdigest():raise ValueError('Full transport differs')
        phase[0]='journal_parser_with_source_model_live'
        with io.BufferedReader(journal._ChunkReader(raw_chunks())) as stream:committed=codec.load(stream)
        writer.validate_model_integrity(committed['tables'])
        finished('journal_parser_with_source_model_live',counts={k:len(v) for k,v in committed['tables'].items()})
        geometry=committed['geometry'];bundle={**committed['identity'],'tables':{writer.TABLE_NAMES[k]:v for k,v in committed['tables'].items()},**committed['projection']}
        del prepared,committed;gc.collect()
        phase[0]='consumer_graph_geometry_QA';qa_model(bundle,geometry)
        graph=add_geometry(create_file.project_model(bundle),geometry,bundle['active_LOC']);qa=qa_graph(graph,bundle['active_LOC'])
        finished('consumer_graph_geometry_QA',qa=qa)
        phase[0]='public_gzip_all_arrays';public=create_file.consumer_tables(bundle)
        population=[dict(qid=r['entity_id'],entity_group=r['type']) for r in public['entities'] if r['type']!='DATE']
        public['cooccurrence_support']=[r for r in active_views(bundle['active_views'],population) if r.get('kind')=='CO_MENTIONED']
        compressed_sizes={}
        for name,rows in public.items():compressed_sizes[name]=sum(map(len,create_file._gzip_parts(rows)))
        finished('public_gzip_all_arrays',compressed_bytes=compressed_sizes)
        # QA a fresh reconstruction of the actual graph bytes while bundle+graph
        # remain live, without copying the graph artifact to disk.
        phase[0]='graph_JSON_readback_QA'
        with io.BufferedReader(journal._ChunkReader(codec.parts(graph))) as stream:readback=codec.load(stream)
        qa_graph(readback,bundle['active_LOC']);finished('graph_JSON_readback_QA')
        del graph,readback,public,population,rows;gc.collect()
        phase[0]='final_model_reload_with_bundle_live'
        with io.BufferedReader(journal._ChunkReader(raw_chunks())) as stream:second=codec.load(stream)
        second_bundle={**second['identity'],'tables':{writer.TABLE_NAMES[k]:v for k,v in second['tables'].items()},**second['projection']}
        qa_model(second_bundle,geometry)
        if second_bundle!=bundle:raise ValueError('Final unchanged-model comparison differs')
        finished('final_model_reload_with_bundle_live')
        (OUT/'result.json').write_text(json.dumps(dict(status='PASS_MEASURED_RAM_PHASES_NOT_FULL_DB_ADMISSION',completed=completed,
            peak_rss=max([v['rss'] for v in samples]+[v['rss'] for v in completed]),seconds=time.monotonic()-started,
            no_model_written=True,no_matching=True,large_output_files_written=False,
            limitations=['Transport bytes held in bounded compressed chunks in RAM, no SQLite journal DB created.',
            'Real SQLite full snapshot validation not executed; small fixtures exercise it with actual DBs. The dedicated caller must enforce MEMORY temp and 256 MiB SQLite hard heap cap.',
            'Graph JSON readback uses the actual parser+qa_graph; qa_created_files filesystem hashing and Parquet readback are covered by existing fixtures, not a newly written full export.',
            'Measured RSS phases and synchronous SQLite heap cap do not prove physical full-model disk allocation. Independent per-volume review remains required.']),indent=2),encoding='utf-8')
    except BaseException as e:
        (OUT/'result.json').write_text(json.dumps(dict(status='FAILED',phase=phase[0],error=repr(e),completed=completed,no_model_written=True),indent=2),encoding='utf-8');raise
    finally:done.set();thread.join(2)

if __name__=='__main__':main()
