"""Explicit saved-component caller. Default CLI is READ-ONLY preflight.

Real execution requires independent review and a pinned full-memory report;
this task never invokes it on real data. Existing run.py is not changed.
Any existing/partial output blocks this fresh-batch caller: recover only after
stopped-state inventory, using the writer's verified same-batch recovery API.
"""
import argparse,ctypes,json,os,shutil,sqlite3,threading,time
import hashlib
from pathlib import Path
import psutil
import update_data_model as writer
from integration import export_model
from support.artifact_io import read
from support import journal_v3,storage_json_v3

GiB=1024**3
C_REQUIRED=15_219_379_236  # Prior reviewed-layout estimate less sorter FILE allowance.
D_REQUIRED=15_774_114_004  # Includes one retained failed snapshot and 512 MiB margin.
MAX_MODEL_BYTES=3_976_720_384
SQLITE_HEAP_BYTES=256*1024**2
QA_EXTRA_BYTES=1024**3  # Whole graph text/UTF-8 and extra Parquet QA buffers.

def _volume_id(path):
    p=Path(path)
    while not p.exists():p=p.parent
    mount=ctypes.create_unicode_buffer(32768);guid=ctypes.create_unicode_buffer(128)
    api=ctypes.windll.kernel32
    if not api.GetVolumePathNameW(str(p),mount,len(mount)) or not api.GetVolumeNameForVolumeMountPointW(mount.value,guid,len(guid)):
        raise OSError('Cannot verify native output volume: '+str(path))
    return guid.value.casefold()

def capacity(free):
    shortfall={'C':max(0,C_REQUIRED-free['C']),'D':max(0,D_REQUIRED-free['D'])}
    return dict(free=free,required={'C':C_REQUIRED,'D':D_REQUIRED},shortfall=shortfall,
        fits=not any(shortfall.values()),C_reserve=10*GiB,D_reserve=2*GiB,
        caveat='Reasoned first-batch bounds; independent physical allocation review required. No volume pooling.')

def inspect_roots(plan):
    roots={}
    for name,drive in [('model_root','D:'),('export_root','C:'),('temp_root','C:')]:
        raw=Path(plan[name])
        if not raw.is_absolute():raise ValueError('Explicit absolute root required: '+name)
        p=raw.resolve()
        if p.drive.upper()!=drive:raise ValueError(name+' must resolve onto '+drive)
        if p==Path(p.anchor):raise ValueError('Volume root cannot be an output root')
        roots[name]=p
    if any(a==b or a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(roots.values()) for b in list(roots.values())[i+1:]):
        raise ValueError('Output/temp roots overlap')
    volumes={k:_volume_id(v) for k,v in roots.items()}
    if (volumes['model_root']==volumes['export_root'] or volumes['export_root']!=volumes['temp_root']
        or volumes['model_root']!=_volume_id(Path('D:/')) or volumes['export_root']!=_volume_id(Path('C:/'))):
        raise ValueError('Expected distinct native C and D volumes, including mounted paths')
    return roots

def preflight(plan):
    roots=inspect_roots(plan);files=[]
    for name,root in roots.items():
        if root.exists():
            if not root.is_dir():files.append(dict(root=name,path=str(root),kind='not-directory'));continue
            for p in root.rglob('*'):
                if p.is_file() or p.is_symlink():files.append(dict(root=name,path=str(p),logical_bytes=p.stat().st_size))
                if len(files)>1000:raise ValueError('Existing output inventory exceeds bounded caller scope')
    receipt=roots['export_root'].with_name(roots['export_root'].name+'.run_result.json')
    if receipt.exists():files.append(dict(root='run_result',path=str(receipt),logical_bytes=receipt.stat().st_size))
    owner=roots['export_root'].with_name(roots['export_root'].name+'.owner.json')
    if owner.exists():files.append(dict(root='owner',path=str(owner),logical_bytes=owner.stat().st_size))
    report=dict(roots={k:str(v) for k,v in roots.items()},existing_files=files,
        real_execution_review_required=True,legacy_runner_guard_changed=False)
    if files:return dict(report,status='BLOCKED_EXISTING_OUTPUTS')
    report['capacity']=capacity({v:shutil.disk_usage(v+':/').free for v in ['C','D']})
    if not report['capacity']['fits']:return dict(report,status='BLOCKED_CAPACITY')
    required={'counts','events','geography','relations','source_units','special_cases'}
    if set(plan.get('component_refs',{}))!=required or 'frontier_ref' not in plan:
        return dict(report,status='BLOCKED_MISSING_SAVED_INPUT_REFS')
    writer._version_name(plan['data_version'])
    if plan.get('parent_batch_no') is not None:raise ValueError('This bounded caller admits fresh batch 0 only')
    return dict(report,status='LAYOUT_PREFLIGHT_PASSED_REVIEW_STILL_REQUIRED')

def enable_sqlite_memory_policy():
    # This limit cannot be raised back with PRAGMA; use a dedicated process.
    with sqlite3.connect(':memory:') as c:
        limit=c.execute('PRAGMA hard_heap_limit=268435456').fetchone()[0]
        if type(limit)is not int or not 0<limit<=256*1024**2:raise ValueError('SQLite hard heap limit unavailable')
        options={r[0] for r in c.execute('PRAGMA compile_options')}
        if 'TEMP_STORE=1' not in options:raise ValueError('Unverified SQLite temporary-storage build')
    if writer._MODEL_MEMORY_ONLY:raise ValueError('Use a fresh dedicated process for resource policy')
    writer._MODEL_MEMORY_ONLY=True
    original_connect=writer._connect
    def bounded_connect(*args,**kwargs):
        connection=original_connect(*args,**kwargs)
        try:
            if connection.execute('PRAGMA page_size').fetchone()[0]!=4096:
                raise ValueError('Unverified SQLite page size')
            pages=MAX_MODEL_BYTES//4096
            if connection.execute('PRAGMA page_count').fetchone()[0]>pages:
                raise ValueError('Existing SQLite file exceeds reviewed model cap')
            # Read-only snapshots cannot grow. New writable working/backup
            # connections additionally enforce the bound inside SQLite itself.
            if 'mode=ro' not in str(args[0]):
                actual=connection.execute('PRAGMA max_page_count='+str(pages)).fetchone()[0]
                if actual>pages:raise ValueError('SQLite page cap unavailable')
            return connection
        except BaseException:
            connection.close();raise
    writer._connect=bounded_connect
    return limit

def verify_memory_preflight(plan):
    # One bounded decoder for all resource-proof files, as for commitments.
    memory=journal_v3.read_commitment(plan['memory_preflight_ref'])
    raw=journal_v3.read_commitment(memory['raw_measurement'])
    pins=journal_v3.read_commitment(memory['runtime_pins'])
    for key in ['status','completed','peak_rss','no_model_written','no_matching']:
        if storage_json_v3.digest(memory.get(key))!=storage_json_v3.digest(raw.get(key)):
            raise ValueError('Memory report differs from pinned measurement')
    if raw.get('status')!='PASS_MEASURED_RAM_PHASES_NOT_FULL_DB_ADMISSION':raise ValueError('Memory measurement incomplete')
    peak=raw.get('peak_rss')
    if type(peak)is not int or peak<=0 or peak+SQLITE_HEAP_BYTES+QA_EXTRA_BYTES>=12*GiB:
        raise ValueError('Memory budget does not include SQLite and filesystem QA allowance')
    phases={v['phase'] for v in raw['completed']}
    needed={'source_preparation','journal_parser_with_source_model_live','consumer_graph_geometry_QA',
        'public_gzip_all_arrays','graph_JSON_readback_QA','final_model_reload_with_bundle_live'}
    if not needed<=phases or len(phases)!=len(raw['completed']):raise ValueError('Required full-memory phases not verified')
    if (memory.get('component_refs')!=plan['component_refs'] or memory.get('frontier_ref')!=plan['frontier_ref']
        or pins['component_refs']!=plan['component_refs'] or pins['frontier_ref']!=plan['frontier_ref']):
        raise ValueError('Memory preflight belongs to other inputs')
    code_root=Path(__file__).resolve().parent
    expected={n:hashlib.sha256((code_root/n).read_bytes()).hexdigest() for n in
        ['update_data_model.py','create_file.py','integration.py','support/journal_v3.py','support/storage_json_v3.py']}
    if (memory.get('runtime_code_sha256')!=expected or {n:pins['code'][n]['sha256'] for n in expected}!=expected):
        raise ValueError('Memory preflight belongs to other code')
    return dict(measured_peak=peak,SQLite_heap_cap=SQLITE_HEAP_BYTES,extra_QA_allowance=QA_EXTRA_BYTES,
        total_reasoned_RAM=peak+SQLITE_HEAP_BYTES+QA_EXTRA_BYTES)

def execute_saved_components(plan,*,reviewed_real_data=False):
    """Only invoke in a fresh dedicated child after resource/code review."""
    check=preflight(plan)
    if check['status']!='LAYOUT_PREFLIGHT_PASSED_REVIEW_STILL_REQUIRED':raise ValueError(check)
    if not plan['data_version'].startswith('synthetic_'):
        if not reviewed_real_data:raise ValueError('Real data execution has not been explicitly reviewed')
        if plan['data_version']!='daniel_partof_20261103_native_completion_v1':
            raise ValueError('This caller is scoped only to the approved reduced data version')
        verify_memory_preflight(plan)
    roots=inspect_roots(plan)
    if (psutil.Process().memory_info().rss>12*GiB or psutil.virtual_memory().available<8*GiB
        or not capacity({v:shutil.disk_usage(v+':/').free for v in ['C','D']})['fits']):
        raise ValueError('Fresh synchronous resource check failed')
    # Exclusively reserve new roots/owner; any race or uncertain previous attempt
    # stops rather than reusing outputs. Do not create export_root itself, since
    # create_file publishes it by exclusive sibling-directory rename.
    roots['model_root'].mkdir(parents=True,exist_ok=False)
    roots['temp_root'].mkdir(parents=True,exist_ok=False)
    roots['export_root'].parent.mkdir(parents=True,exist_ok=True)
    owner=roots['export_root'].with_name(roots['export_root'].name+'.owner.json')
    with owner.open('x',encoding='utf-8') as f:json.dump(dict(pid=os.getpid(),roots=check['roots'],data_version=plan['data_version']),f)
    os.environ['TMP']=os.environ['TEMP']=str(roots['temp_root'])
    native=ctypes.create_unicode_buffer(32768)
    if not ctypes.windll.kernel32.GetTempPathW(len(native),native) or Path(native.value).resolve()!=roots['temp_root']:
        raise ValueError('Native temporary directory differs')
    heap_limit=enable_sqlite_memory_policy();process=psutil.Process();done=threading.Event();failed=threading.Event();phase=['model']
    def stop_for_resources(state):
        failed.set()  # An observed violation cannot be cleared by a later sample.
        def diagnose():
            try:(roots['temp_root']/'guard_stop.json').write_text(json.dumps(state),encoding='utf-8')
            except BaseException:pass
        try:
            # Diagnostics must neither throw nor indefinitely delay termination.
            logger=threading.Thread(target=diagnose,daemon=True)
            logger.start();logger.join(.02)
        except BaseException:pass
        finally:os._exit(83)
    def check_resources():
        if failed.is_set():stop_for_resources(dict(phase=phase[0],reason='PREVIOUS_GUARD_FAILURE'))
        try:
            state=dict(phase=phase[0],rss=process.memory_info().rss,available=psutil.virtual_memory().available,
                C_free=shutil.disk_usage('C:/').free,D_free=shutil.disk_usage('D:/').free)
            exceeded=(state['rss']>12*GiB or state['available']<8*GiB or state['C_free']<10*GiB or state['D_free']<2*GiB)
        except BaseException as error:
            stop_for_resources(dict(phase=phase[0],reason='RESOURCE_SAMPLE_FAILED',error_type=type(error).__name__))
            return
        if exceeded:stop_for_resources(state)
    def observe():
        try:
            while not done.wait(.1):check_resources()
        except BaseException as error:
            stop_for_resources(dict(phase=phase[0],reason='RESOURCE_WATCHER_FAILED',error_type=type(error).__name__))
    thread=threading.Thread(target=observe,daemon=True);thread.start()
    try:
        # Roots have exclusive ownership. The writer's own version lock and
        # source-bound journal remain responsible for transaction/replay safety.
        if inspect_roots(plan)!=roots:raise ValueError('Resolved output roots changed before model write')
        model=writer.update_data_model(plan['data_version'],None,plan['frontier_ref'],plan['component_refs'],roots['model_root'])
        with (roots['temp_root']/'model_checkpoint.json').open('x',encoding='utf-8') as f:json.dump(model,f)
        phase[0]='export'
        if shutil.disk_usage('C:/').free<C_REQUIRED or shutil.disk_usage('D:/').free<2*GiB:
            raise ValueError('MODEL_COMMITTED_EXPORT_BLOCKED_CAPACITY; checkpoint preserved')
        if inspect_roots(plan)!=roots:raise ValueError('Resolved output roots changed')
        exported=export_model(model,roots['export_root'])
        result=dict(model=model,export=exported,roots=check['roots'],sqlite_heap_limit=heap_limit,
            temporary_disk_sorter_limit=0,maximum_model_sqlite_bytes=MAX_MODEL_BYTES,
            publication=False,runtime_deployed=False)
        phase[0]='success_check'
        check_resources()
        # Complete any in-flight sample before publishing success. A failed or
        # unresponsive observer must never leave a successful caller behind.
        done.set();thread.join(2)
        if thread.is_alive() or failed.is_set():
            stop_for_resources(dict(phase=phase[0],reason='RESOURCE_WATCHER_NOT_HEALTHY'))
        check_resources()
        path=roots['export_root'].with_name(roots['export_root'].name+'.run_result.json')
        with path.open('x',encoding='utf-8') as f:json.dump(result,f)
        return result
    finally:done.set();thread.join(2)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('plan')
    parser.add_argument('--execute-synthetic',action='store_true')
    args=parser.parse_args();plan=json.loads(Path(args.plan).read_text(encoding='utf-8'))
    if args.execute_synthetic:
        if not plan['data_version'].startswith('synthetic_'):raise ValueError('CLI execution is synthetic-only pending independent review')
        print(json.dumps(execute_saved_components(plan)))
    else:print(json.dumps(preflight(plan)))
