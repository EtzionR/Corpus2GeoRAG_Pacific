"""Pin the isolated stop-only fix; never execute a real model or change policy."""
from pathlib import Path
import ast,datetime,difflib,hashlib,json
HERE=Path(__file__).resolve().parent
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(name,value):
    with (HERE/name).open('x',encoding='utf-8') as f:json.dump(value,f,indent=2)

pins=json.loads((HERE/'GUARD_FIX_BASELINE.json').read_text());source=Path(pins['source']);changed=[]
for n,ref in pins['files'].items():
    assert sha(source/n)==ref['sha256'],('Predecessor changed',n)
    if sha(HERE/n)!=ref['sha256']:changed.append(n)
assert changed==['two_volume_resume.py'],changed
previous=json.loads((source/'RESOURCE_GATE_CODE_MANIFEST.json').read_text())
for n,r in previous['files'].items():assert sha(source/n)==r['sha256'],('Frozen predecessor manifest differs',n)

# Existing admission/reserve/cap/root/memory policy definitions must be exactly
# the same AST. Only execute_saved_components monitor/stop handling may differ.
def definitions(p):
    nodes=ast.parse(p.read_text(encoding='utf-8')).body
    return {n.name:ast.dump(n,include_attributes=False) for n in nodes if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
a=definitions(source/'two_volume_resume.py');b=definitions(HERE/'two_volume_resume.py')
assert a.keys()==b.keys()
assert [n for n in a if a[n]!=b[n]]==['execute_saved_components']
def constants(p):
    return [ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text(encoding='utf-8')).body if isinstance(n,ast.Assign)]
assert constants(source/'two_volume_resume.py')==constants(HERE/'two_volume_resume.py')
def comparisons(p):
    return sorted(ast.dump(n,include_attributes=False) for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))) if isinstance(n,ast.Compare))
assert comparisons(source/'two_volume_resume.py')==comparisons(HERE/'two_volume_resume.py')

records=[]
for p in sorted((HERE/'guard_subprocess_evidence_0001').rglob('process_result.json')):
    value=json.loads(p.read_text());value['evidence']=str(p.relative_to(HERE));records.append(value)
assert len(records)==8
assert {v['mode'] for v in records}=={'log_raise','log_hang','sample_rss','sample_disk','sample_and_log','sync_limit','sync_sampling','healthy'}
for v in records:
    assert v['work_started']
    if v['mode']=='healthy':assert v['exit_code']==0 and v['success_returned'] and v['success_receipt']
    else:assert v['exit_code']==83 and not v['success_returned'] and not v['success_receipt']

patch=''
for n in ['two_volume_resume.py','tests/test_guard_process_stop.py']:
    before=(source/n).read_text(encoding='utf-8').splitlines(True) if (source/n).exists() else []
    patch+=''.join(difflib.unified_diff(before,(HERE/n).read_text(encoding='utf-8').splitlines(True),fromfile='previous/'+n,tofile='guard_stop_fix/'+n))
(HERE/'GUARD_STOP_FIX.patch').write_text(patch,encoding='utf-8')
save('GUARD_STOP_FIX_TEST_RESULTS.json',dict(
    red=dict(result='FAILED as expected before implementation',case='log_raise',actual_exit=0,unsafe_success_returned=True),
    focused=dict(command='python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_guard_process_stop.py',passed=8,seconds=12.81,exit_code=0),
    full_package=dict(command='python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_journal_v3.py tests/test_journal_authority.py tests/test_journal_recovery_v3.py tests/test_track_integration.py tests/test_storage_projection.py tests/test_default_edge_index.py tests/test_journal_v3_bounds_extra.py tests/test_v3_review_r2.py tests/test_export_memory_lifetime.py tests/test_resource_sqlite_gzip.py tests/test_two_volume_caller.py tests/test_guard_process_stop.py',passed=113,seconds=64.21,exit_code=0),
    durable_record_run='Final focused run used a new, previously nonexistent guard_subprocess_evidence_0001 basetemp. Never reuse that existing directory for a rerun.',
    durable_record_result=dict(passed=8,seconds=12.93,exit_code=0),
    subprocesses=records,
    environment_note='Preexisting pyreadline3 Console destructor WinError 0xc0000008 after pytest exit 0; real fault children exit via os._exit(83).',
    no_real_model=True,policy_changed=False))
files=['two_volume_resume.py','tests/test_guard_process_stop.py','GUARD_STOP_FIX_HANDOFF.md',
    'GUARD_STOP_FIX.patch','GUARD_STOP_FIX_TEST_RESULTS.json','GUARD_FIX_BASELINE.json','freeze_guard_stop_fix.py']+[v['evidence'] for v in records]
review=Path('C:/Users/User/Documents/Codex/2026-11-04/task')
save('GUARD_STOP_FIX_MANIFEST.json',dict(status='FROZEN_FOR_REREVIEW_ROUTE_NOT_APPROVED_FOR_REAL_EXECUTION',
    created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),candidate=str(HERE),predecessor=str(source),
    preserved_predecessor_files=len(pins['files']),preserved_predecessor_manifest_files=len(previous['files']),
    changed_product_files=changed,policy_AST_unchanged=True,
    files={n:dict(bytes=(HERE/n).stat().st_size,sha256=sha(HERE/n)) for n in files},
    independent_finding={n:dict(path=str(review/n),sha256=sha(review/n)) for n in ['test_resource_gate_independent.py','resource_gate_independent_output.txt']},
    old_run_guard_unchanged=sha(HERE/'run.py')==sha(source/'run.py'),
    policy_notice='New C/D route is a separate narrow alternative policy. Old run.py guard remains but is not invoked by this route. Explicit route approval required after P1 closure.',
    real_model_written=False,CPU_run=False,full_corpus_frozen=True,runtime_switched=False,deleted_files=[]))
print(json.dumps(dict(status='FROZEN_FOR_REREVIEW',candidate=str(HERE),changed=changed,
    source_files_verified=len(pins['files']),child_exit_codes={v['mode']:v['exit_code'] for v in records},manifest_sha256=sha(HERE/'GUARD_STOP_FIX_MANIFEST.json'))))
