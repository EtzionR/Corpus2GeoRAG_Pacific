"""Named SMALL synthetic storage/export fixtures; never accepts a real dataset.

Retains outputs and partial files. Initial disk ceiling is 250 MiB, RSS 2 GiB.
Measured peaks are samples plus transaction/backup boundary captures, not a
claim of exhaustive transient allocation or full-data capacity.
"""
import base64,ctypes,json,os,random,shutil,sqlite3,sys,threading,time
from pathlib import Path
import psutil

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'tests'))
import update_data_model as writer
from support.artifact_io import read,write
from test_track_integration import request,source_projection,seam

ROOT=HERE/'resource_evidence_v3_0003'
MAX_DISK=250*1024**2
api=ctypes.WinDLL('kernel32',use_last_error=True)
api.GetCompressedFileSizeW.argtypes=[ctypes.c_wchar_p,ctypes.POINTER(ctypes.c_uint32)]
api.GetCompressedFileSizeW.restype=ctypes.c_uint32
api.CreateFileW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
api.CreateFileW.restype=ctypes.c_void_p
api.GetFileInformationByHandleEx.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p,ctypes.c_uint32]
api.CloseHandle.argtypes=[ctypes.c_void_p]
class FileStandardInfo(ctypes.Structure):
    _fields_=[('allocated',ctypes.c_longlong),('eof',ctypes.c_longlong),('links',ctypes.c_uint32),('deleted',ctypes.c_ubyte),('directory',ctypes.c_ubyte)]


def disk_tree(root=None):
    root=root or ROOT
    logical=allocated=fallbacks=0
    for p in root.rglob('*'):
        if not p.is_file():continue
        try:
            size=p.stat().st_size;ctypes.set_last_error(0)
            handle=api.CreateFileW('\\\\?\\'+str(p.resolve()),0x80,7,None,3,0,None)
            error=ctypes.get_last_error();info=FileStandardInfo()
            if handle in (None,ctypes.c_void_p(-1).value):
                if error in (2,3):continue
                # Open journal metadata can be unavailable; count a conservative
                # cluster-rounded upper value, and disclose this fallback.
                physical=((size+4095)//4096)*4096;fallbacks+=1
            else:
                try:
                    if not api.GetFileInformationByHandleEx(handle,1,ctypes.byref(info),ctypes.sizeof(info)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    physical=info.allocated
                finally:api.CloseHandle(handle)
            logical+=size;allocated+=physical
        except FileNotFoundError:continue
    return dict(logical_bytes=logical,allocated_bytes_or_upper=allocated,allocation_fallback_files=fallbacks)


def main():
    if ROOT.exists():raise ValueError('Named benchmark already exists; preserve and reconcile it')
    ROOT.mkdir();bundle=json.loads((HERE/'fixtures/consumer.json').read_text(encoding='utf-8'))
    retained=[disk_tree(p) for p in HERE.glob('resource_evidence_v3_*') if p!=ROOT]
    retained_logical=sum(v['logical_bytes'] for v in retained)
    retained_allocated=sum(v['allocated_bytes_or_upper'] for v in retained)
    process=psutil.Process();done=threading.Event();samples=[];lock=threading.Lock();phase=['setup'];case_name=['none']
    baseline_rss=process.memory_info().rss
    def capture(label):
        values=disk_tree();values.update(rss_bytes=process.memory_info().rss,phase=label,case=case_name[0],time=time.monotonic())
        with lock:samples.append(values)
        if (values['allocated_bytes_or_upper']+retained_allocated>MAX_DISK or values['logical_bytes']+retained_logical>MAX_DISK
            or values['rss_bytes']>2*1024**3 or shutil.disk_usage(ROOT).free<12*1024**3
            or psutil.virtual_memory().available<8*1024**3):
            print('OWN_SYNTHETIC_BENCHMARK_RESOURCE_GUARD',values,flush=True);os._exit(83)
        return values
    def observe():
        last=0
        while not done.wait(.1):
            value=capture(phase[0])
            if time.monotonic()-last>20:
                print(json.dumps(dict(phase=phase[0],case=case_name[0],rss=value['rss_bytes'],scratch=value['allocated_bytes_or_upper'])),flush=True);last=time.monotonic()
    original_connect=sqlite3.connect
    class Observed(sqlite3.Connection):
        def backup(self,target,**kwargs):
            kwargs.update(pages=256,progress=lambda *args:capture('snapshot-backup'))
            return super().backup(target,**kwargs)
    def connect(*args,**kwargs):
        kwargs.setdefault('factory',Observed);return original_connect(*args,**kwargs)
    sqlite3.connect=connect
    original_bind=writer._bind_new_journal
    def observed_bind(*args,**kwargs):
        capture('before-journal-inside-transaction');value=original_bind(*args,**kwargs)
        capture('sealed-journal-before-commit');return value
    writer._bind_new_journal=observed_bind
    thread=threading.Thread(target=observe,daemon=True);thread.start();results=[]
    try:
        for count,entropy in [(128,False),(512,True),(1024,True)]:
            name=f'synthetic_storage_budget_{count}';case_name[0]=name;folder=ROOT/name;folder.mkdir()
            start=capture('case-start');started=time.monotonic();phase[0]='prepare-generated-input'
            package=source_projection.__wrapped__(folder);call,_=request(folder,bundle,package)
            call['data_version']=name
            component=read(call['component_refs']['source_units']);template=component['tables']['Mentions'][0]
            rows=[];rng=random.Random(20261104)
            for n in range(count):
                raw=dict(template['raw'],synthetic_payload=(base64.b64encode(rng.randbytes(768)).decode() if entropy else 'repeat-'*146))
                rows.append(dict(template,mention_id='synthetic-'+str(n),raw=raw))
            component['tables']['Mentions']=rows;component['coverage']['synthetic_fixture_only']=True
            call['component_refs']['source_units']=write(folder/'generated-mentions.json',component)
            phase[0]='write-model';model=writer.update_data_model(**call);capture('model-ready')
            phase[0]='export-and-readback';export=seam().export_model(model,folder/'export');end=capture('export-ready')
            with original_connect(folder/'models'/name/'working.sqlite') as c:
                marker=writer.journal.header(c,0)[1]
                chunks=c.execute('SELECT COUNT(*),SUM(stored_bytes) FROM journal_chunks').fetchone()
                sqlite_info=dict(page_size=c.execute('PRAGMA page_size').fetchone()[0],journal_mode=c.execute('PRAGMA journal_mode').fetchone()[0])
            with lock:own=[v for v in samples if v['case']==name]
            files={str(p.relative_to(folder)):p.stat().st_size for p in folder.rglob('*') if p.is_file()}
            results.append(dict(name=name,generated_mentions=count,entropy=entropy,seconds=round(time.monotonic()-started,3),
                raw_journal_bytes=marker['raw_bytes'],compressed_journal_bytes=chunks[1],chunks=chunks[0],
                final_delta_logical_bytes=end['logical_bytes']-start['logical_bytes'],
                final_delta_allocated_bytes_or_upper=end['allocated_bytes_or_upper']-start['allocated_bytes_or_upper'],
                observed_peak_incremental_logical_bytes=max(v['logical_bytes'] for v in own)-start['logical_bytes'],
                observed_peak_incremental_allocated_bytes_or_upper=max(v['allocated_bytes_or_upper'] for v in own)-start['allocated_bytes_or_upper'],
                peak_rss_bytes=max(v['rss_bytes'] for v in own),baseline_rss_bytes=baseline_rss,
                allocation_fallback_samples=sum(v['allocation_fallback_files']>0 for v in own),sqlite=sqlite_info,
                model=model,export=export,files=files))
            print(json.dumps({k:v for k,v in results[-1].items() if k not in {'model','export','files'}}),flush=True)
        phase[0]='complete'
    finally:
        done.set();thread.join(2);sqlite3.connect=original_connect;writer._bind_new_journal=original_bind
    (ROOT/'resource_results.json').write_text(json.dumps(dict(cases=results,initial_disk_budget=MAX_DISK,
        whole_scratch_final=disk_tree(),baseline_rss_bytes=baseline_rss,
        previously_retained_logical_bytes=retained_logical,previously_retained_allocated_bytes=retained_allocated,
        full_data_execution=False,guard_unchanged=True,limitations=['Synthetic compression is not a full-data ratio','100ms samples may miss brief peaks; boundary hooks included','Working/table objects and individual JSON scalar tokens still materialize']),indent=2),encoding='utf-8')
    (ROOT/'resource_samples.json').write_text(json.dumps(samples),encoding='utf-8')
    print('RESOURCE_EVIDENCE_READY',ROOT,flush=True)


if __name__=='__main__':main()
