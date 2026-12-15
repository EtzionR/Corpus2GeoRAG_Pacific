"""Toy only: observe OWN native handles, including delete-on-close sorter files."""
import ctypes,json,os,sqlite3,sys,time
from pathlib import Path
from ctypes import wintypes as W

K=ctypes.WinDLL('kernel32',use_last_error=True);N=ctypes.WinDLL('ntdll')
K.GetCurrentProcess.restype=W.HANDLE
N.NtQueryInformationProcess.argtypes=[W.HANDLE,W.ULONG,ctypes.c_void_p,W.ULONG,ctypes.POINTER(W.ULONG)]
N.NtQueryInformationProcess.restype=ctypes.c_long
K.GetFileInformationByHandleEx.argtypes=[W.HANDLE,ctypes.c_int,ctypes.c_void_p,W.DWORD]
K.GetFinalPathNameByHandleW.argtypes=[W.HANDLE,W.LPWSTR,W.DWORD,W.DWORD]
class Entry(ctypes.Structure):
    _fields_=[('handle',W.HANDLE),('handles',ctypes.c_size_t),('pointers',ctypes.c_size_t),('access',W.ULONG),('type',W.ULONG),('attributes',W.ULONG),('reserved',W.ULONG)]
class Info(ctypes.Structure):
    _fields_=[('allocated',ctypes.c_longlong),('eof',ctypes.c_longlong),('links',W.DWORD),('deleted',ctypes.c_ubyte),('directory',ctypes.c_ubyte)]

def own_files():
    needed=W.ULONG();size=65536
    while True:
        if size>4*1024**2:raise ValueError('Unexpected own-handle inventory size')
        buffer=ctypes.create_string_buffer(size)
        status=N.NtQueryInformationProcess(K.GetCurrentProcess(),51,buffer,size,ctypes.byref(needed))
        if status==0:break
        if status not in [-1073741820,-1073741789]:raise OSError('Handle inventory NTSTATUS '+str(status))
        size=max(size*2,needed.value)
    count=ctypes.c_size_t.from_buffer(buffer).value
    if count>10000:raise ValueError('Unexpected own handle count')
    results=[];offset=2*ctypes.sizeof(ctypes.c_size_t)
    for index in range(count):
        e=Entry.from_buffer(buffer,offset+index*ctypes.sizeof(Entry));info=Info()
        if not K.GetFileInformationByHandleEx(e.handle,1,ctypes.byref(info),ctypes.sizeof(info)):continue
        name=ctypes.create_unicode_buffer(32768)
        if not K.GetFinalPathNameByHandleW(e.handle,name,len(name),0):continue
        results.append(dict(path=name.value,allocated=info.allocated,eof=info.eof,delete_pending=bool(info.deleted)))
    return results

def main():
    mode=sys.argv[1];root=Path(sys.argv[2]).resolve()
    if root.exists():raise ValueError('Named probe already exists; do not repeat')
    root.mkdir(parents=True);native=ctypes.create_unicode_buffer(32768)
    K.GetTempPathW(len(native),native)
    if Path(native.value).resolve()!=root.parent.resolve():raise ValueError('Fresh child TMP/TEMP mismatch')
    c=sqlite3.connect(root/'toy.sqlite');c.execute('PRAGMA cache_size=-64')
    c.execute('CREATE TABLE toy(ordinal INTEGER,row_json TEXT)')
    payload='x'*1024
    c.executemany('INSERT INTO toy VALUES(?,?)',((i,payload+str(i)) for i in range(16384,0,-1)));c.commit()
    mode_value=1 if mode=='FILE' else 2
    c.execute('PRAGMA temp_store='+str(mode_value))
    if mode=='MEMORY':
        cap=c.execute('PRAGMA hard_heap_limit=4194304').fetchone()[0]
        assert 0<cap<=4194304
    else:cap=c.execute('PRAGMA hard_heap_limit').fetchone()[0]
    seen={};callbacks=[0]
    def observe():
        callbacks[0]+=1
        for item in own_files():
            if 'etilqs' in item['path'].lower():
                previous=seen.get(item['path'])
                if previous is None or item['allocated']>previous['allocated']:seen[item['path']]=item
        return 0
    c.set_progress_handler(observe,2000);error=None;count=0
    try:
        for row in c.execute('SELECT * FROM toy ORDER BY ordinal'):count+=1
    except (MemoryError,sqlite3.Error) as e:error=type(e).__name__+': '+str(e)
    finally:c.set_progress_handler(None,0);c.close()
    report=dict(mode=mode,native_temp=native.value,sqlite=sqlite3.sqlite_version,hard_heap_limit=cap,
        rows_returned=count,error=error,sorter_handles=list(seen.values()),callbacks=callbacks[0],
        maximum_observed_sorter_allocated=sum(v['allocated'] for v in seen.values()),
        no_model_created=True,scope='16 MiB toy, own process handles only; observed file size is not a universal FILE-mode cap')
    (root/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report),flush=True)
    if mode=='FILE':assert count==16384 and seen and report['maximum_observed_sorter_allocated']>0
    else:assert error and not seen

if __name__=='__main__':main()
