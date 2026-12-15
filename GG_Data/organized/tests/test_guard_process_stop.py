"""Actual child exit is the assertion; never replace os._exit with a mock."""
import json,subprocess,sys
from pathlib import Path
import pytest

PROGRAM=r'''
import json,sys,threading,time
from pathlib import Path
from types import SimpleNamespace
import two_volume_resume as caller
root=Path(sys.argv[1]);mode=sys.argv[2]
roots={k:root/k for k in ['model_root','export_root','temp_root']}
plan=dict(data_version='synthetic_guard_fault',frontier_ref={},component_refs={})
caller.preflight=lambda p:dict(status='LAYOUT_PREFLIGHT_PASSED_REVIEW_STILL_REQUIRED',roots={k:str(v) for k,v in roots.items()})
caller.inspect_roots=lambda p:roots
caller.capacity=lambda free:dict(fits=True)
caller.enable_sqlite_memory_policy=lambda:caller.SQLITE_HEAP_BYTES
def native_temp(size,buf):buf.value=str(roots['temp_root']);return len(buf.value)
caller.ctypes.windll.kernel32.GetTempPathW=native_temp
triggered=threading.Event();active=threading.Event();main_reads=[0]
class Process:
 def memory_info(self):
  main=threading.current_thread() is threading.main_thread()
  if main:main_reads[0]+=1
  if mode in ['sync_limit','sync_sampling'] and main and main_reads[0]>=2:
   if mode=='sync_sampling':raise OSError('synthetic final sample unavailable')
   return SimpleNamespace(rss=13*caller.GiB)
  if active.is_set() and not main and mode not in ['sync_limit','sync_sampling','healthy','sample_disk']:
   triggered.set()
   if mode in ['sample_rss','sample_and_log']:raise OSError('synthetic RSS sample unavailable')
   return SimpleNamespace(rss=13*caller.GiB)
  return SimpleNamespace(rss=1)
caller.psutil.Process=Process
caller.psutil.virtual_memory=lambda:SimpleNamespace(available=100*caller.GiB)
def disk(path):
 if active.is_set() and threading.current_thread() is not threading.main_thread() and mode=='sample_disk':
  triggered.set();raise OSError('synthetic disk sample unavailable')
 return SimpleNamespace(free=100*caller.GiB)
caller.shutil.disk_usage=disk
original=Path.write_text
def diagnostic(path,*args,**kwargs):
 if path.name=='guard_stop.json':
  if mode in ['log_raise','sample_and_log']:raise OSError('synthetic diagnostic write unavailable')
  if mode=='log_hang':time.sleep(10)
 return original(path,*args,**kwargs)
Path.write_text=diagnostic
def model(*args,**kwargs):
 with (root/'WORK_STARTED').open('x') as f:f.write('synthetic')
 active.set()
 if mode in ['sync_limit','sync_sampling','healthy']:return {'fixture':'model'}
 if not triggered.wait(3):raise AssertionError('Fault was not sampled')
 # Allow a broken observer to die, then attempt to finish. This is exactly the
 # unsafe behavior the old implementation allowed; the fixed child must exit.
 time.sleep(.15)
 return {'fixture':'model'}
caller.writer.update_data_model=model
caller.export_model=lambda *args,**kwargs:{'fixture':'export'}
result=caller.execute_saved_components(plan)
with (root/'SUCCESS_RETURNED').open('x') as f:json.dump(result,f)
print('SUCCESS_RETURNED',flush=True)
'''

@pytest.mark.parametrize('mode',['log_raise','log_hang','sample_rss','sample_disk','sample_and_log','sync_limit','sync_sampling'])
def test_fault_exits_the_whole_child_not_only_watcher(tmp_path,mode):
    child=subprocess.run([sys.executable,'-B','-c',PROGRAM,str(tmp_path),mode],capture_output=True,text=True,timeout=15)
    (tmp_path/'process_result.json').write_text(json.dumps(dict(mode=mode,exit_code=child.returncode,
        work_started=(tmp_path/'WORK_STARTED').exists(),success_returned=(tmp_path/'SUCCESS_RETURNED').exists(),
        success_receipt=(tmp_path/'export_root.run_result.json').exists(),stdout=child.stdout,stderr=child.stderr),indent=2),encoding='utf-8')
    assert child.returncode==83,(mode,child.returncode,child.stdout,child.stderr)
    assert (tmp_path/'WORK_STARTED').exists()
    assert not (tmp_path/'SUCCESS_RETURNED').exists()
    assert not (tmp_path/'export_root.run_result.json').exists()

def test_healthy_short_child_can_finish(tmp_path):
    child=subprocess.run([sys.executable,'-B','-c',PROGRAM,str(tmp_path),'healthy'],capture_output=True,text=True,timeout=15)
    (tmp_path/'process_result.json').write_text(json.dumps(dict(mode='healthy',exit_code=child.returncode,
        work_started=(tmp_path/'WORK_STARTED').exists(),success_returned=(tmp_path/'SUCCESS_RETURNED').exists(),
        success_receipt=(tmp_path/'export_root.run_result.json').exists(),stdout=child.stdout,stderr=child.stderr),indent=2),encoding='utf-8')
    assert child.returncode==0,(child.stdout,child.stderr)
    assert (tmp_path/'SUCCESS_RETURNED').exists()
