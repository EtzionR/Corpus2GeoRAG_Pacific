"""Freeze code and small evidence; never launch or populate the real model."""
from pathlib import Path
import datetime,difflib,hashlib,json,shutil
HERE=Path(__file__).resolve().parent
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(name,value):
    p=HERE/name
    with p.open('x',encoding='utf-8') as f:json.dump(value,f,indent=2)
def verify_source(pins):
    source=Path(pins['source'])
    for n,ref in pins['files'].items():assert sha(source/n)==ref['sha256'],('Predecessor changed',source,n)
    return source,len(pins['files'])

pins=json.loads((HERE/'RESOURCE_GATE_BASELINE.json').read_text())
source,count=verify_source(pins)
r2,count2=verify_source(json.loads((source/'TWO_VOLUME_CODE_BASELINE.json').read_text()))
original,count3=verify_source(json.loads((r2/'STORAGE_BASELINE_PINS.json').read_text()))
changed=[n for n,r in pins['files'].items() if sha(HERE/n)!=r['sha256']]
assert set(changed)=={'create_file.py','update_data_model.py'},changed
runtime=json.loads((HERE/'full_ram_evidence_0001/runtime_pins.json').read_text())
for n,r in runtime['code'].items():assert sha(HERE/n)==r['sha256'],('Measured runtime changed',n)

new_code=['two_volume_resume.py','tests/test_resource_sqlite_gzip.py','tests/test_two_volume_caller.py']
patch=''
for n in changed+new_code:
    before=(source/n).read_text(encoding='utf-8').splitlines(True) if (source/n).exists() else []
    patch+=''.join(difflib.unified_diff(before,(HERE/n).read_text(encoding='utf-8').splitlines(True),fromfile='previous/'+n,tofile='resource_gate/'+n))
(HERE/'RESOURCE_GATE.patch').write_text(patch,encoding='utf-8')
save('RESOURCE_GATE_TEST_RESULTS.json',dict(
    full_package_command='python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_journal_v3.py tests/test_journal_authority.py tests/test_journal_recovery_v3.py tests/test_track_integration.py tests/test_storage_projection.py tests/test_default_edge_index.py tests/test_journal_v3_bounds_extra.py tests/test_v3_review_r2.py tests/test_export_memory_lifetime.py tests/test_resource_sqlite_gzip.py tests/test_two_volume_caller.py',
    full_package=dict(passed=105,seconds=52.78,exit_code=0),
    final_caller_command='python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_two_volume_caller.py',
    final_caller=dict(passed=8,seconds=1.78,exit_code=0),
    final_caller_note='Repeated after adding the additional pre-write root recheck.',
    synthetic_evidence=['caller_fixture_0002/result.json','heap_recovery_0001/result.json','spill_evidence_0001/FILE/result.json','spill_evidence_0001/MEMORY/result.json'],
    RAM_evidence='full_ram_evidence_0001/RAM_ADMISSION_BINDING.json',
    environment_warning='Preexisting pyreadline3 Console destructor WinError 0xc0000008 printed after pytest success; both exits zero.',
    real_model_written=False,old_guard_changed=False))

import two_volume_resume as caller
plan=json.loads((HERE/'REAL_PREFLIGHT_PLAN.json').read_text())
latest=dict(layout=caller.preflight(plan),memory=caller.verify_memory_preflight(plan),
    created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    status='FROZEN_REVIEW_REQUIRED_NOT_REAL_EXECUTION_APPROVAL')
save('FINAL_RESOURCE_PREFLIGHT.json',latest)
code=['update_data_model.py','create_file.py','integration.py','model_schema.sql','model_schema_v3.sql',
    'support/journal_v3.py','support/storage_json_v3.py']+new_code
evidence=['RESOURCE_GATE_PLAN.md','RESOURCE_GATE_HANDOFF.md','RESOURCE_GATE.patch','RESOURCE_GATE_TEST_RESULTS.json',
    'REAL_PREFLIGHT_PLAN.json','REAL_PREFLIGHT_REPORT.json','FINAL_RESOURCE_PREFLIGHT.json',
    'readonly_full_ram.py','sqlite_spill_probe.py','heap_recovery_fixture.py','caller_fixture.py','freeze_resource_gate.py',
    'spill_evidence_0001/FILE/result.json','spill_evidence_0001/MEMORY/result.json',
    'heap_recovery_0001/result.json','caller_fixture_0001/result.json','caller_fixture_0002/result.json',
    'full_ram_evidence_0001/result.json','full_ram_evidence_0001/runtime_pins.json','full_ram_evidence_0001/RAM_ADMISSION_BINDING.json']
save('RESOURCE_GATE_CODE_MANIFEST.json',dict(
    status='FROZEN_FOR_INDEPENDENT_REVIEW_NO_REAL_DB_PERMISSION',created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    candidate=str(HERE),changed_inherited_product_files=changed,new_caller='two_volume_resume.py',
    preserved_predecessors={str(source):count,str(r2):count2,str(original):count3},
    files={n:dict(bytes=(HERE/n).stat().st_size,sha256=sha(HERE/n)) for n in code+evidence},
    frozen_old_runner_sha256=sha(HERE/'run.py'),source_old_runner_sha256=sha(source/'run.py'),
    synthetic_only_written=True,real_model_written=False,full_corpus_frozen=True,deleted_files=[],runtime_switched=False))
print(json.dumps(dict(status='FROZEN_FOR_REVIEW',candidate=str(HERE),preserved_files=count+count2+count3,
    free_bytes={v:shutil.disk_usage(v+':/').free for v in ['C','D']},
    manifest_sha256=sha(HERE/'RESOURCE_GATE_CODE_MANIFEST.json'))))
