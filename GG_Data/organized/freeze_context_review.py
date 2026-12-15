"""Freeze current code and bounded evidence; never copy bulk data or run pipeline."""
import datetime,difflib,hashlib,json
from pathlib import Path

HERE=Path(__file__).resolve().parent
def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def ref(path):
    path=Path(path).resolve()
    with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    return dict(path=str(path),sha256=digest,bytes=path.stat().st_size)

def main():
    baseline=read(HERE/'CONTEXT_CORRECTION_BASELINE.json');source=Path(baseline['source'])
    inherited=baseline['files'];changes=[];unchanged=[]
    for name,pin in inherited.items():
        if ref(source/name)['sha256']!=pin['sha256']:raise ValueError('Frozen source changed: '+name)
        current=ref(HERE/name)
        (unchanged if current['sha256']==pin['sha256'] else changes).append(name)
    code=set(inherited)
    code.update(x.relative_to(HERE).as_posix() for directory in [HERE,HERE/'tests',HERE/'support'] for x in directory.glob('*.py'))
    added=sorted(code-set(inherited));patch=[]
    for name in sorted(changes+added):
        if not name.endswith('.py'):raise ValueError('Unexpected non-code baseline mutation')
        old=(source/name).read_text(encoding='utf8').splitlines(True) if name in inherited else []
        new=(HERE/name).read_text(encoding='utf8').splitlines(True)
        patch.extend(difflib.unified_diff(old,new,fromfile='a/'+name,tofile='b/'+name))
    with (HERE/'CONTEXT_CORRECTION.patch').open('x',encoding='utf8',newline='') as f:f.writelines(patch)
    report=read(HERE/'coverage_after/report.json');size=read(HERE/'CORRECTED_SIZE_MEASUREMENTS.json')
    resources=read(HERE/'CORRECTED_RESOURCE_BUDGET.json');result=read(HERE/'corrected_downstream_0003/RESULT.json')
    evidence=['CONTEXT_COMPLETION_HANDOFF.md','CONTEXT_CORRECTION_BASELINE.json','CONTEXT_CORRECTION.patch',
        'FOCUSED_CONTEXT_TEST_OUTPUT.txt','QUALITY_CORRECTION_READBACK.json','CONSERVATION_AND_FAILED_ATTEMPT.json',
        'CORRECTED_SIZE_MEASUREMENTS.json','CORRECTED_RESOURCE_BUDGET.json','coverage_after/report.json',
        'coverage_after/counts_and_pins.json','coverage_after/page_vectors.json','context_audit_0001/PLAN.json',
        'context_audit_0001/audit_processor_frozen.py','context_apply_0002/RESULT.json','context_references_0001/RESULT.json',
        'corrected_downstream_0003/RESULT.json','corrected_downstream_0003/run_binding.json']
    package=dict(status='FROZEN_FOR_INDEPENDENT_REVIEW_NOT_MODEL_DB_ADMISSION',utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        candidate=str(HERE),source=str(source),source_files_verified_unchanged=len(inherited),
        inherited_candidate_unchanged=len(unchanged),modified_inherited_files=changes,new_files=added,
        code={name:ref(HERE/name) for name in sorted(code)},evidence={name:ref(HERE/name) for name in evidence},
        components=result['components'],native=result['native'],event=result['event'],frontier=result['frontier'],
        post_insert_review=ref(HERE.parent/'geoai_postinsert_fix_20261104/POSTINSERT_FIX_REVIEW_MANIFEST.json'),
        tests=dict(passed=24,seconds=7.62,full_writer_package_repeated=False),
        rows={k:v['rows'] for k,v in size['tables'].items()},raw_rows=170508,source_holds=63655,
        corrected_rows=2653,original_groups_affected=1684,private_CPU_units_corrected=380,units_reused=141,
        shared_metrics=report['shared'],shared_intervals=report['shared_page_paired_bootstrap'],
        noninferiority_5pp_passed_whole=report['all_three_noninferior_whole'],
        noninferiority_5pp_passed_shared=report['all_three_noninferior_shared'],
        proposed_data_version='daniel_partof_20261103_native_completion_v1',proposed_batch_no=0,
        new_model_committed=False,full_corpus_processed=False,publication=False,active_runtime_switched=False,
        resource_admission=False,blocking_gates=resources['next_gates'],
        current_entrypoint='run_context_downstream_r3.py (completed; must not rerun on existing roots)',
        retained_noncurrent=['apply_context_corrections.py','run_context_downstream.py','run_context_downstream_r2.py'],
        no_mutation_authorized_by_handoff=True)
    with (HERE/'REVIEW_HANDOFF.json').open('x',encoding='utf8') as f:json.dump(package,f,indent=2)
    print(json.dumps(dict(handoff=ref(HERE/'REVIEW_HANDOFF.json'),source_unchanged=len(inherited),inherited_unchanged=len(unchanged),changed=len(changes),added=len(added))))

if __name__=='__main__':main()
