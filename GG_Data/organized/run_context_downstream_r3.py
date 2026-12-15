"""Connect corrected reduced-input producers and prepare review inputs; no model DB."""
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import threading
import time

import psutil
import complete_special_cases
import producers
import source
from audit_context_corrections import BASE_CONFIG
from source_artifacts import artifact_ref,read_bytes,read_json,write_json
from state import RunState
from support.model_inputs import prepare_components

HERE=Path(__file__).resolve().parent
TASK=HERE.parent
JOB=TASK/'geoai_integration/candidate_p05/runs/jobs/partof521_organized_resume1'
ROOT=HERE/'corrected_downstream_0003'
GiB=1024**3


def old_stage(name):return read_json(artifact_ref(JOB/(name+'-1')/'stage_result.json'))['result']


def main():
    corrected_ref=artifact_ref(HERE/'context_references_0001/RESULT.json');corrected=read_json(corrected_ref)
    config=read_json(artifact_ref(BASE_CONFIG));frontier=corrected['frontier']
    if corrected['raw_input_rows']!=170508 or corrected['retained_rows']!=106853 or len(corrected['units'])!=521:raise ValueError('Reduced scope changed')
    if shutil.disk_usage(HERE).free<14*GiB or psutil.virtual_memory().available<12*GiB:raise ValueError('Starting resources insufficient')
    # Same stop semantics as the reviewed resource gate: sampling/logger failure
    # cannot clear a violation, diagnostics are best effort, termination mandatory.
    done=threading.Event();failed=threading.Event();phase=['starting'];process=psutil.Process()
    observed=dict(peak_rss=0,min_C_free=shutil.disk_usage('C:/').free,min_D_free=shutil.disk_usage('D:/').free,min_available=psutil.virtual_memory().available)
    def stop(state):
        failed.set()
        def diagnose():
            try:(ROOT/'resource_stop.json').write_text(json.dumps(state),encoding='utf8')
            except BaseException:pass
        try:
            logger=threading.Thread(target=diagnose,daemon=True);logger.start();logger.join(.02)
        except BaseException:pass
        finally:os._exit(83)
    def check():
        if failed.is_set():stop(dict(reason='PREVIOUS_RESOURCE_FAILURE'))
        try:
            s=dict(phase=phase[0],rss=process.memory_info().rss,C_free=shutil.disk_usage('C:/').free,D_free=shutil.disk_usage('D:/').free,available=psutil.virtual_memory().available)
            observed['peak_rss']=max(observed['peak_rss'],s['rss'])
            for key,field in [('min_C_free','C_free'),('min_D_free','D_free'),('min_available','available')]:observed[key]=min(observed[key],s[field])
            exceeded=s['rss']>12*GiB or s['available']<8*GiB or s['C_free']<10*GiB or s['D_free']<2*GiB
        except BaseException as error:stop(dict(phase=phase[0],reason='RESOURCE_SAMPLE_FAILED',type=type(error).__name__));return
        if exceeded:stop(s)
    def watch():
        try:
            while not done.wait(.1):check()
        except BaseException as error:stop(dict(reason='RESOURCE_WATCHER_FAILED',type=type(error).__name__))
    # No acquisition path is allowed in this saved-artifact continuation.
    sys.addaudithook(lambda event,args: (_ for _ in ()).throw(RuntimeError('Offline reduced continuation')) if event=='socket.connect' else None)
    code={}
    baseline=read_json(artifact_ref(HERE/'CONTEXT_CORRECTION_BASELINE.json'))
    for name in list(baseline['files'])+['correct_identities.py','audit_context_corrections.py','apply_context_corrections_r2.py','support/context_admission.py','normalize_context_references.py',Path(__file__).name]:
        if name.endswith(('.py','.sql','.csv','.geojson')):code[name]=artifact_ref(HERE/name)['sha256']
    binding=dict(corrected=corrected_ref,code=code,scope='REDUCED_PARTOF_ONLY_NO_MODEL_DB')
    with RunState(ROOT,binding) as state:
        thread=threading.Thread(target=watch,daemon=True);thread.start()
        try:
            def stage(name,inputs,action):
                phase[0]=name;check()
                if shutil.disk_usage(HERE).free<12*GiB:raise ValueError('Unchanged stage reserve unavailable')
                result=state.stage(name,inputs,action);gc.collect();check()
                write_json(ROOT,name+'_resources.json',dict(phase=name,**observed))
                print(json.dumps(dict(stage=name,resources=observed)),flush=True);return result
            def admit(out):
                for i,ref in enumerate(corrected['matches']):
                    matched=read_json(ref);unit=read_json(matched['unit_ref'])
                    complete_special_cases._checked_matching(matched['unit_ref'],unit,ref)
                    if i%100==0:print(json.dumps(dict(stage='ADMITTING_CORRECTIONS',units=i+1)),flush=True)
                return write_json(out,'admitted.json',dict(corrected=corrected_ref,units=521,source_rows_unchanged=True))
            def reused_admission(out):
                prior=read_json(artifact_ref(HERE/'corrected_downstream_0002/admit_context-1/stage_result.json'))
                admitted=read_json(prior['result'])
                if admitted['corrected']!=corrected_ref or admitted['units']!=521:raise ValueError('Cannot reuse admission for another corrected source')
                return write_json(out,'admitted.json',dict(admitted,reused_from=artifact_ref(HERE/'corrected_downstream_0002/admit_context-1/stage_result.json')))
            stage('admit_context',dict(corrected=corrected_ref),reused_admission)
            frontier=stage('snapshot',dict(units=corrected['units'],admitted_frontier=frontier),
                lambda out:producers.prepare_snapshot(corrected['units'],corrected['frontier'],ROOT/'cpu_working',out))
            counts=stage('counts',dict(frontier=frontier),lambda out:producers.prepare_counts(frontier,out))
            def registry_action(out):
                previous=read_json(config['native_registry']);count=read_json(read_json(counts)['counts_snapshot'])
                wanted={r['qid'] for r in count['identity_counts']}
                policy=read_json(config['source_policy']);records=read_json(policy['scope_sources'])
                for q,n in read_json(policy['membership_sources']).items():records.setdefault(q,n)
                for q,n in read_json(policy['native_event_evidence']).items():
                    records.setdefault(q,dict(record=n['raw_record'],source=dict(provider='WIKIDATA',file=n['source']['path'],sha256=n['source']['sha256'],line=n['source']['line'],record_id=q,revision=n['revision'],modified=n['modified']),coverage='FULL'))
                selected={q:r for q,r in previous['selected_references'].items() if q in wanted}
                for q in sorted(wanted-set(selected)):
                    n=records.get(q)
                    if n and n.get('coverage','FULL')=='FULL' and n['record'].get('id')==q:
                        selected[q]=dict(envelope=dict(requested_qid=q,entity=n['record']),provenance=n['source'])
                value=dict(previous,selected_references=selected,requested_accepted_qids=sorted(wanted),
                    missing_qids={q:'NO_COMPLETE_SAME_ID_SOURCE_WITHIN_DECLARED_SCOPE' for q in sorted(wanted-set(selected))},
                    context_base_registry=config['native_registry'],correction=corrected_ref)
                return write_json(out,'registry.json',value)
            registry=stage('native_registry',dict(counts=counts,base=config['native_registry']),registry_action)
            event_config=dict(config,native_registry=registry,scope_artifact_compression='gzip-v1',
                event_discovery=read_json(artifact_ref(TASK/'geoai_event_completion_v2_20261104/event_expansion_0003/config.json'))['event_discovery'])
            event_config_ref=write_json(ROOT,'event_config.json',event_config)
            event=stage('event',dict(frontier=frontier,counts=counts,matching=corrected['matches'],config=event_config_ref),
                lambda out:producers.prepare_events(frontier,counts,corrected['matches'],event_config_ref,out))
            ordinary=stage('ordinary',dict(frontier=frontier,event=event),lambda out:producers.prepare_ordinary(frontier,event,out))
            geometry_resources=read_json(old_stage('geometry'))['request']['resources']
            geometry=stage('geometry',dict(frontier=frontier,counts=counts,resources=geometry_resources),lambda out:producers.prepare_geometry(frontier,counts,geometry_resources,out))
            native=stage('native_model',dict(counts=counts,event=event,ordinary=ordinary,geometry=geometry),lambda out:producers.prepare_native_model(counts,event,ordinary,geometry,out))
            def prepare_sources(out):
                old_sources=old_stage('source');refs=[]
                if len(old_sources)!=521:raise ValueError('Original source view membership differs')
                for i,(unit_ref,match_ref) in enumerate(zip(corrected['units'],corrected['matches'])):
                    matching=read_json(match_ref)
                    if matching.get('context_correction'):refs.append(source.prepare_source(unit_ref,out/str(i)))
                    else:
                        original=read_json(old_sources[i])
                        if original['unit_ref']!=unit_ref:raise ValueError('Unchanged source view differs')
                        refs.append(old_sources[i])
                return refs
            sources=stage('source',dict(units=corrected['units']),prepare_sources)
            projected=stage('source_tables',sources,lambda out:source.project_source_units(sources,out))
            old_frontier=read_json(artifact_ref(TASK/'geoai_reduced_official_completion_20261104/reduced_outputs/replay_0008/model_frontier-1/frontier.json'))
            model_value=dict(old_frontier,request_id='daniel-partof-native-context-completion-20261104-v2',cpu_frontier=frontier,
                corpus_frontier=frontier,source_unit_refs=corrected['units'],code_hashes=code,context_correction=corrected_ref)
            model_frontier=stage('model_frontier',dict(value=model_value),lambda out:write_json(out,'frontier.json',model_value))
            cases=stage('special_cases',dict(frontier=model_frontier,matches=corrected['matches'],event=event),lambda out:complete_special_cases.complete_cases(model_frontier,corrected['matches'],event,out))
            components=stage('model_inputs',dict(frontier=model_frontier,source=projected,native=native,event=event,ordinary=ordinary,cases=cases),lambda out:prepare_components(model_frontier,projected,native,event,ordinary,cases,out))
            result=dict(status='CORRECTED_REDUCED_COMPONENTS_READY_FOR_REVIEW_NO_MODEL_DB',corrected_cpu=corrected_ref,
                counts=counts,event=event,ordinary=ordinary,geometry=geometry,native=native,source_projection=projected,
                frontier=model_frontier,components=components,special_cases=cases,raw_input_rows=170508,retained_mentions=106853,
                source_holds=63655,resources=observed,model_DB_written=False,publication=False,full_corpus_processed=False)
            phase[0]='success_check';check();done.set();thread.join(2)
            if thread.is_alive() or failed.is_set():stop(dict(reason='RESOURCE_WATCHER_NOT_HEALTHY'))
            check();ref=write_json(ROOT,'RESULT.json',result);print(json.dumps(dict(result=ref,status=result['status'],resources=observed)),flush=True)
        finally:done.set();thread.join(2)


if __name__=='__main__':main()
