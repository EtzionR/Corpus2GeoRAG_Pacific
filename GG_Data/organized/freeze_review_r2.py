"""Build the review handoff from code-only evidence; never open a real model."""
from pathlib import Path
import datetime,difflib,hashlib,json

ROOT=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(name,value):
    (ROOT/name).write_text(json.dumps(value,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')

pins=json.loads((ROOT/'R2_BASELINE_PINS.json').read_text())
source=Path(pins['source'])
changed=[]
for name,ref in pins['files'].items():
    assert sha(source/name)==ref['sha256'],('Reviewed r1 changed',name)
    if sha(ROOT/name)!=ref['sha256']:changed.append(name.replace('\\','/'))
assert sorted(changed)==sorted(['update_data_model.py','support/journal_v3.py','support/storage_json_v3.py'])
old=json.loads((ROOT/'STORAGE_BASELINE_PINS.json').read_text())
for name,ref in old['files'].items():
    assert sha(Path(old['source'])/name)==ref['sha256'],('Original changed',name)
patch=''
for name in changed+['tests/test_v3_review_r2.py']:
    before=(source/name).read_text(encoding='utf-8').splitlines(True) if (source/name).exists() else []
    after=(ROOT/name).read_text(encoding='utf-8').splitlines(True)
    patch+=''.join(difflib.unified_diff(before,after,fromfile='r1/'+name,tofile='r2/'+name))
(ROOT/'JOURNAL_V3_R2.patch').write_text(patch,encoding='utf-8')
save('TEST_RESULTS_R2.json',dict(
    tests=[dict(command='python -B -m pytest -q --tb=short -p no:cacheprovider tests/test_journal_v3.py tests/test_journal_authority.py tests/test_journal_recovery_v3.py tests/test_track_integration.py tests/test_storage_projection.py tests/test_default_edge_index.py tests/test_journal_v3_bounds_extra.py tests/test_v3_review_r2.py',exit_code=0,passed=86,seconds=44.74),
    dict(command="python -B -c \"import sys,pytest;sys.path.insert(0,'tests');raise SystemExit(pytest.main(['-q','--tb=short','-p','no:cacheprovider','C:/Users/User/Documents/Codex/2026-11-04/task/test_v3_independent.py','-k','not test_repro']))\"",exit_code=0,passed=10,deselected=2,seconds=10.92)],
    deselection_reason='The two original independent repros assert the OLD defects occur; r2 replaces them with fixed-behavior regressions in test_v3_review_r2.py.',
    red_phase='Initial BOM regression failed as expected before the patch. Four invalid-input assertions initially used the wrong exception base; corrected to include ijson JSONError, not changed parser behavior.',
    environment_note='Both successful commands printed preexisting pyreadline3 Console destructor WinError 0xc0000008 after pytest success; process exit codes were zero.',
    full_data_or_memory_test=False))

c=18982498304;d=16235679744;logical=11073379236;reserve=10*1024**3;margin=512*1024**2;policy=19931442760
save('RESOURCE_DECISION_R2.json',dict(
    scope='Reduced saved replay_0008 only; read-only code/storage assessment, no model write.',
    measured_free_bytes=dict(C=c,D=d,G=18033373184),
    measured_ram_bytes=dict(total=41552356*1024,available=26480076*1024),
    other_volumes=[dict(filesystem='NTFS',capacity=1109389312,free=83267584,drive_letter=None),dict(filesystem='FAT32',capacity=100663296,free=63817728,drive_letter=None)],
    other_volumes_admitted=False,G_admitted=False,
    explanation='Only C and D are usable local lettered data volumes. G is Google Drive, not verified local scratch. Small unlettered volumes are not data targets and were not opened or changed.',
    current_policy_required=policy,policy_shortfall_C=max(0,policy-c),
    first_success_logical_upper=logical,allocation_margin_illustrative=margin,system_reserve=reserve,
    first_success_reasoned_with_reserve=logical+margin+reserve,
    shortfall_C=logical+margin+reserve-c,shortfall_D=logical+margin+reserve-d,
    capacity_admitted=False,memory_admitted=False,guards_changed=False,
    single_failed_attempt_retained_upper=logical,
    clean_attempt_plus_one_retained_attempt_reasoned_upper=2*logical+margin+reserve,
    proposed_target_free_bytes=35_000_000_000,
    target_note='35 GB is a conservative planning target for a clean first attempt plus at most one complete retained failed-attempt footprint, not measured allocated usage or unconditional admission. Enumerate actual retry partials and NTFS allocation before any launch; never delete or ignore them.',
    existing_configuration='Writer accepts output_root; every working DB, snapshot, consumer JSON and commitment is beneath that root and snapshot staging stays on its volume. Runner run.py anchors runs/models/export to HERE and guards the runs volume. Code-only candidate on another local target can retain numeric thresholds and reference frozen C inputs without copying bulk assets; requires explicit target selection and review, not done.',
    unsupported_layout='C+D cannot be summed. Splitting output_root, snapshot staging and atomic rename across volumes is not supported. D alone fails the unchanged policy and current conservative budget with reserve. No safety threshold was lowered.',
    memory_limitations=['Available physical RAM is a current observation, not peak proof. Full object lists, copies, row strings and public export arrays remain.',
    'integration.export_model still retains snapshot and loaded bundle while calling create_file, and compares two whole JSON strings. A separate reviewed change can replace that comparison with canonical streaming hashes and release verification objects before reload; r2 intentionally fixes only the P2s and does not claim this optimization.',
    'Tiny previous fixture resource observations and the row-streaming size scan do not admit full write/read/export memory. A guarded real-size read-only preparation/export-sizing preflight remains necessary before DB population.'],
    minimal_owner_decision='Identify an existing local/external NTFS target with approximately 35 GB free (no purchase presumed), and authorize a code-only isolated candidate there plus resource preflight. If none is available, defer population or separately review a storage/memory redesign. No deletion or guard lowering is required by this recommendation.',
    source_budget=str(source/'STORAGE_BUDGET_V3.json')))

core=json.loads((source/'CODE_REVIEW_MANIFEST.json').read_text())['product_and_regression_sha256']
names=list(core)+['tests/test_journal_v3_bounds_extra.py','tests/test_v3_review_r2.py','JOURNAL_V3_R2.patch','TEST_RESULTS_R2.json','RESOURCE_DECISION_R2.json','REVIEW_HANDOFF_R2.md','freeze_review_r2.py']
save('CODE_REVIEW_MANIFEST_R2.json',dict(
    frozen_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),candidate=str(ROOT),
    predecessor=str(source),predecessor_files_verified_unchanged=len(pins['files']),original_files_verified_unchanged=len(old['files']),
    changed_product_files=changed,files={n:dict(bytes=(ROOT/n).stat().st_size,sha256=sha(ROOT/n)) for n in names},
    status='FROZEN_FOR_INDEPENDENT_REREVIEW_NOT_APPROVED_FOR_POPULATION',real_model_written=False,runtime_changed=False))
print(json.dumps(dict(status='FROZEN',predecessor_unchanged=len(pins['files']),original_unchanged=len(old['files']),changed=changed,manifest=str(ROOT/'CODE_REVIEW_MANIFEST_R2.json'))))
