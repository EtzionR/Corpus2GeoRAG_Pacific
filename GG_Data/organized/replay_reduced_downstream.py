"""Replay only downstream from Daniel's already committed 521-unit CPU result.

This separate local generation preserves batch0. It never imports/calls the CPU
runner. Historical Event/source/geometry semantics remain unchanged.
"""
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import threading
import time

import psutil
import producers
import complete_special_cases
import update_data_model as writer
from integration import export_model
from support.model_inputs import prepare_components
from source_artifacts import read_json, write_json
from state import RunState
from support.native_catalog import prepare_native_catalog

HERE = Path(__file__).resolve().parent
BASE = HERE.parent/'geoai_integration'
OLD_JOB = BASE/'candidate_p05/runs/jobs/partof521_organized_resume1'
OUT = HERE/'reduced_outputs/replay_0008'
VERSION = 'daniel_partof_20261103_native_completion_v1'
INPUT_SHA = 'd85fd8896d119b75487c198ffc66d8d94336af1546c7f1a639786f3819b55cf8'


def file_ref(path):
    with Path(path).open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return dict(path=str(Path(path).resolve()), sha256=digest)


def require_scope(hand, input_sha):
    if (hand.get('data_version') != 'daniel_partof_20261103' or hand.get('batch_no') != 0
            or hand.get('CPU_units') != 521 or hand.get('input_rows') != 170508 or input_sha != INPUT_SHA):
        raise ValueError('Not the authorized frozen reduced input/baseline')


def old_stage(name):
    return json.loads((OLD_JOB/(name+'-1')/'stage_result.json').read_text(encoding='utf-8'))['result']


def model_frontier_value(old,registry,code,catalog,baseline_model):
    """Bind the exact catalog used by both completed native relation producers."""
    return dict(old,request_id='daniel-partof-native-completion-20261104-v1',
        route_registry=registry,code_hashes=code,derived_from_model=baseline_model,
        mapping=catalog['mapping'],directions=catalog['directions'])


def preflight(version, frontier, components, folder):
    """Count the exact prospective inline journal without creating a model DB."""
    prepared = writer._prepare_request(version, None, frontier, components)
    identity = dict(schema_version=writer.SCHEMA_VERSION, data_version=version,
                    batch_no=0, parent_batch_no=None, frontier_sha256=frontier['sha256'])
    prepared['identity'] = identity
    prepared['coverage_sha256'] = hashlib.sha256(writer._encoded(writer._coverage_report(prepared, identity))).hexdigest()
    encoder = json.JSONEncoder(sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    size = sum(len(part.encode('utf-8')) for part in encoder.iterencode(prepared))
    component_bytes = sum(Path(ref['path']).stat().st_size for ref in components.values())
    connection = sqlite3.connect(':memory:')
    try: limit = connection.getlimit(sqlite3.SQLITE_LIMIT_LENGTH)
    finally: connection.close()
    required = 10*1024**3 + max(2*1024**3, 8*component_bytes+256*1024**2)
    report = dict(journal_payload_bytes_exact=size, sqlite_value_limit=limit,
        inline_payload_fits_with_row_margin=size+4096 < limit, component_logical_bytes=component_bytes,
        required_free_policy_bytes=required, free_bytes_observed=shutil.disk_usage(HERE).free,
        table_counts={k:len(v) for k,v in prepared['tables'].items()}, source_hold_rows=63655,
        no_model_DB_created=True, unapproved_chunked_storage_used=False)
    print(json.dumps(dict(phase='DB_PREFLIGHT', **report)), flush=True)
    return write_json(folder, 'report.json', report)


def main():
    sys.addaudithook(lambda event,args: (_ for _ in ()).throw(RuntimeError('Offline replay blocks network'))
                    if event == 'socket.connect' else None)
    hand_ref = file_ref(BASE/'partof_comparison100/FULL_CORPUS_HANDOFF.json')
    hand = read_json(hand_ref)
    conservation = read_json(hand['raw_input_conservation'])
    require_scope(hand, conservation['original_input']['sha256'])
    if file_ref(conservation['original_input']['path'])['sha256'] != INPUT_SHA:
        raise ValueError('Frozen reduced input bytes changed')
    original = read_json(hand['result'])
    units = original['fresh_cpu']['units']; matches = original['fresh_cpu']['matches']
    if len(units) != 521 or len(matches) != 521: raise ValueError('Frozen CPU scope changed')
    cpu = original['cpu_frontier']; counts = old_stage('counts'); geometry = old_stage('geometry')
    projected = old_stage('source_tables')
    completion = json.loads((HERE/'reduced_outputs/native_registry_0001/completion_receipt.json').read_text(encoding='utf-8'))
    registry = completion['result']['native_registry']
    if completion['request']['qids'] != sorted(row['qid'] for row in read_json(
            read_json(file_ref(OLD_JOB/'ordinary-1/native/HANDOFF.json'))['relation_receipt'])['projection']['counts']['identity_counts']):
        raise ValueError('Completed native registry has another accepted-QID scope')
    code = {str(p.relative_to(HERE)):file_ref(p)['sha256'] for p in HERE.rglob('*.py')
            if not any(x.startswith('.') or x in {'reduced_outputs','tests','__pycache__'} for x in p.relative_to(HERE).parts)}
    binding = dict(baseline=hand_ref, registry=registry, code_sha256=code, data_version=VERSION,
                   CPU_execution='REUSED_FROZEN_NO_RECOMPUTATION', full_corpus_frozen=True)
    start = time.monotonic(); done = threading.Event()
    def monitor():
        while not done.wait(20):
            rss=psutil.Process().memory_info().rss;free=shutil.disk_usage(HERE).free
            print(json.dumps(dict(phase='REDUCED_DOWNSTREAM',elapsed_seconds=round(time.monotonic()-start,1),
                                 rss_bytes=rss,free_bytes=free,pid=os.getpid())),flush=True)
            if free<12*1024**3 or rss>12*1024**3 or psutil.virtual_memory().available<8*1024**3:
                print('STOPPED_OWN_REDUCED_RUN_RESOURCE_GUARD',flush=True);os._exit(82)
    threading.Thread(target=monitor,daemon=True).start()
    try:
        with RunState(OUT,binding) as state:
            def stage(name,inputs,action):
                reserve=10*1024**3;headroom=2*1024**3
                if name=='update_data_model':headroom=max(headroom,8*sum(Path(r['path']).stat().st_size for r in inputs['components'].values())+256*1024**2)
                if shutil.disk_usage(HERE).free<reserve+headroom:raise ValueError('Unchanged free-space gate before '+name)
                result=state.stage(name,inputs,action)
                if shutil.disk_usage(HERE).free<reserve:raise ValueError('Unchanged system reserve after '+name)
                gc.collect();return result
            def reuse_completed(name,previous_run='replay_0004',**custody):
                previous=HERE/'reduced_outputs'/previous_run
                with sqlite3.connect((previous/'checkpoints.sqlite').as_uri()+'?mode=ro',uri=True) as db:
                    saved=db.execute('SELECT status,attempt,result_json FROM stages WHERE name=?',(name,)).fetchone()
                if not saved or saved[0]!='DONE':raise ValueError('Cannot reuse unfinished stage: '+name)
                receipt=file_ref(previous/(name+'-'+str(saved[1]))/'stage_result.json')
                value=read_json(receipt)
                if value['result'] != json.loads(saved[2]):raise ValueError('Prior checkpoint/receipt differs')
                return stage(name+'_reused',dict(prior_receipt=receipt,cpu=cpu,registry=registry,**custody),lambda out:value['result'])
            catalog=reuse_completed('native_catalog')
            event=reuse_completed('event')
            ordinary=reuse_completed('ordinary')
            native=reuse_completed('native_model','replay_0006')
            old_frontier=read_json(read_json(hand['model']['manifest'])['frontier'])
            def frontier_action(out):
                value=model_frontier_value(old_frontier,registry,code,read_json(catalog),hand['model'])
                return write_json(out,'frontier.json',value)
            frontier=stage('model_frontier',dict(cpu=cpu,registry=registry),frontier_action)
            previous_frontier=file_ref(HERE/'reduced_outputs/replay_0007/model_frontier-1/frontier.json')
            previous=read_json(previous_frontier);current=read_json(frontier)
            for field in ['source_unit_refs','cpu_frontier','route_registry','policy_hashes']:
                if writer._encoded(previous[field])!=writer._encoded(current[field]):
                    raise ValueError('Cannot reuse special-case custody after scope/policy change: '+field)
            cases=reuse_completed('special_cases','replay_0007',
                current_frontier=frontier,prior_frontier=previous_frontier)
            components=stage('model_inputs',dict(frontier=frontier,source=projected,native=native,event=event,ordinary=ordinary,cases=cases),
                lambda out:prepare_components(frontier,projected,native,event,ordinary,cases,out))
            check=stage('db_preflight',dict(frontier=frontier,components=components,data_version=VERSION),
                lambda out:preflight(VERSION,frontier,components,out))
            report=read_json(check)
            if not report['inline_payload_fits_with_row_margin']:
                result=dict(status='DOWNSTREAM_COMPLETE_DB_BLOCKED_INLINE_SQLITE_VALUE_LIMIT',native=native,
                    components=components,preflight=check,data_version_proposed=VERSION,DB_created=False,
                    batch0_preserved=True,source_hold_rows=63655,publication=False)
            else:
                model=stage('update_data_model',dict(frontier=frontier,components=components),lambda out:
                    writer.update_data_model(VERSION,None,frontier,components,HERE/'reduced_outputs/models'))
                consumer=stage('create_file',model,lambda out:export_model(model,out/'consumer'))
                result=dict(status='REDUCED_NATIVE_COMPLETION_DB_AND_EXPORT_READY',model=model,consumer=consumer,
                    native=native,source_hold_rows=63655,batch0_preserved=True,publication=False)
            ref=write_json(OUT,'result.json',result);print(json.dumps(dict(result=ref,**result)),flush=True)
    finally:done.set()


if __name__=='__main__':main()
