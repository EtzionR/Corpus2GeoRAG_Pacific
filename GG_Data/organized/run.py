"""Run the organized copy from explicitly admitted sealed CPU units.

Usage: python -B run.py plan.json. All generated files stay under this copy/runs.
No extraction, public source acquisition, live CPU mutation or publication.
"""
import argparse
import os
from pathlib import Path
import sqlite3
import shutil

import source
import matching
import producers
import complete_special_cases
import update_data_model
from integration import export_model
from source_artifacts import artifact_ref,read_bytes,read_json,write_json
from state import RunState,verify_refs
from support.model_inputs import prepare_components

HERE=Path(__file__).resolve().parent


def code_manifest(root):
    """Pin source/config trees, never generated runs, test roots or old snapshots.

    Top-level JSON reports are historical evidence, not executable source.
    Explicit run inputs are separately pinned by the plan and stage bindings.
    """
    root=Path(root);code={}
    for directory,children,names in os.walk(root):
        children[:]=[name for name in children if name not in {'.git','runs','tests','__pycache__','.pytest_cache','.ruff_cache'}
            and not name.startswith('test_tmp')
            and (Path(directory)!=root or name in {'support','fixtures','contracts'})]
        for name in names:
            path=Path(directory)/name
            if path.suffix in {'.py','.sql','.csv','.geojson'} or (path.suffix=='.json' and path.parent!=root):
                code[str(path.relative_to(root))]=artifact_ref(path)['sha256']
    return code


def run_pipeline(plan_ref):
    """One synchronous version owner; each successful stage is an exact checkpoint.

    A plan selects a real literal version or an explicitly named review fixture.
    Model batch allocation/replay and correction approval stay in the writer.
    """
    plan=read_json(plan_ref)
    if plan.get('schema')!='geoai-organized-run-v1':raise ValueError('Explicit organized run plan required')
    if plan.get('reference_only') is True and plan.get('components_only') is True:
        raise ValueError('Choose one checkpoint mode, not both')
    if 'context_config' in plan and ('received_input' not in plan or plan.get('cpu_engine')!='organized'
            or 'prior_cpu' in plan or 'resume_cpu' in plan):
        raise ValueError('Fresh context requires new organized source processing without prior CPU decisions')
    for name in ['run_id','data_version']:update_data_model._version_name(plan[name])
    verify_refs(plan)
    root=(HERE/'runs').resolve();version=(root/'versions'/plan['data_version']).resolve()
    job=(root/'jobs'/plan['run_id']).resolve()
    if not root.is_relative_to(HERE) or any(not p.is_relative_to(root) for p in [version,job,(root/'models').resolve()]):
        raise ValueError('Runner output leaves this isolated copy')
    version.mkdir(parents=True,exist_ok=True)
    owner=sqlite3.connect(version/'runner_owner.sqlite',timeout=0,isolation_level=None)
    try:
        owner.execute('BEGIN EXCLUSIVE')
        code=code_manifest(HERE)
        binding=dict(plan=plan_ref,code_sha256=code)
        with RunState(job,binding) as state:
            common=dict(plan=plan_ref,code_sha256=code)
            def stage(name,inputs,action):
                reserve=10*1024**3
                headroom=2*1024**3
                if name=='update_data_model':
                    headroom=max(headroom,8*sum(Path(ref['path']).stat().st_size for ref in inputs['components'].values())+256*1024**2)
                if shutil.disk_usage(root).free<reserve+headroom:
                    raise ValueError('Insufficient measured free space before stage '+name)
                value=state.stage(name,dict(common,inputs=inputs),action)
                if shutil.disk_usage(root).free<reserve:raise ValueError('System disk reserve reached after '+name)
                print(dict(stage=name,status='COMPLETE',free_GiB=round(shutil.disk_usage(root).free/1024**3,2)),flush=True)
                return value
            fresh=None
            if 'received_input' in plan:
                from fresh_cpu import prepare_fresh,prepare_extension
                inputs=dict(config=plan['received_input'],engine=plan['cpu_engine'])
                if 'context_config' in plan:inputs['context_config']=plan['context_config']
                if 'prior_cpu' in plan:
                    if plan['cpu_engine']!='organized':raise ValueError('Corpus continuation uses only the organized engine')
                    inputs['prior_cpu']=plan['prior_cpu']
                    if 'resume_cpu' in plan:inputs['resume_cpu']=plan['resume_cpu']
                    fresh=stage('fresh_cpu',inputs,lambda out:prepare_extension(plan['received_input'],plan['prior_cpu'],out/'generation',resume_ref=plan.get('resume_cpu')))
                else:
                    fresh=stage('fresh_cpu',inputs,lambda out:prepare_fresh(plan['received_input'],out/'generation',engine=plan['cpu_engine'],
                        **(dict(context_config_ref=plan['context_config']) if 'context_config' in plan else {})))
                if 'context_config' in plan:
                    from support.fresh_context import verify_fresh_generation
                    verify_fresh_generation(fresh,plan['context_config'])
                units=fresh['units'];matches=fresh['matches'];original_frontier=fresh['frontier']
            else:
                units=[item['unit'] for item in plan['units']]
                original_frontier=plan['original_frontier']
                matches=stage('matching',plan['units'],lambda out:[matching.prepare_c2_matching(item['commit'],original_frontier,out/str(i)) for i,item in enumerate(plan['units'])])
            prepared=stage('source',units,lambda out:[source.prepare_source(ref,out/str(i)) for i,ref in enumerate(units)])
            if [read_json(ref)['unit_ref'] for ref in matches]!=units:raise ValueError('Matching admitted units differ from explicit run plan')
            cpu=stage('snapshot',dict(units=units,matches=matches),lambda out:producers.prepare_snapshot(units,original_frontier,version,out))
            counts=stage('counts',cpu,lambda out:producers.prepare_counts(cpu,out))
            event_config=plan['event_config']
            if 'context_config' in plan:
                from support.fresh_context import prepare_native_registry
                event_config=stage('native_registry',dict(counts=counts,config=event_config),
                    lambda out:prepare_native_registry(counts,plan['event_config'],out))
            event=stage('event',dict(cpu=cpu,counts=counts,matches=matches,config=event_config),lambda out:producers.prepare_events(cpu,counts,matches,event_config,out))
            ordinary=stage('ordinary',dict(cpu=cpu,event=event),lambda out:producers.prepare_ordinary(cpu,event,out))
            geometry=stage('geometry',dict(cpu=cpu,counts=counts),lambda out:producers.prepare_geometry(cpu,counts,plan['geometry_resources'],out))
            native=stage('native_model',dict(counts=counts,event=event,ordinary=ordinary,geometry=geometry),lambda out:producers.prepare_native_model(counts,event,ordinary,geometry,out))
            projected=stage('source_tables',prepared,lambda out:source.project_source_units(prepared,out))
            frontier_sources={key:plan[key] for key in ('route_registry','mapping','directions')}
            if 'context_config' in plan:
                selected_config=read_json(event_config)
                frontier_sources['route_registry']=selected_config['native_registry']
                if selected_config.get('native_catalog'):
                    catalog=read_json(selected_config['native_catalog'])
                    frontier_sources.update({key:catalog[key] for key in ('mapping','directions')})
            def model_frontier(out):
                value=dict(request_id=plan['request_id'],cpu_frontier=cpu,source_unit_refs=units,
                    **frontier_sources,
                    policy_hashes=plan['policy_hashes'],code_hashes=code,corpus_frontier=original_frontier)
                if 'correction' in plan:value['correction']=plan['correction']
                return write_json(out,'frontier.json',value)
            frontier=stage('model_frontier',dict(cpu=cpu,event_config=event_config,**frontier_sources),model_frontier)
            cases=stage('special_cases',dict(frontier=frontier,matches=matches,event=event),lambda out:complete_special_cases.complete_cases(frontier,matches,event,out))
            if plan.get('reference_only') is True:
                result=dict(status='ISOLATED_REFERENCE_PRODUCED',native_reference=native,cpu_frontier=cpu,
                    source_projection=projected,special_cases=cases,source_units=len(units),fresh_cpu=fresh,
                    consumer_completion_admitted=False,publication=False)
                return write_json(state.root,'result.json',result)
            components=stage('model_inputs',dict(frontier=frontier,source=projected,native=native,cases=cases),
                lambda out:prepare_components(frontier,projected,native,event,ordinary,cases,out))
            if plan.get('components_only') is True:
                # The resource-admitted two-volume caller owns model/export work.
                # This receipt alone is not RAM, journal or disk admission.
                result=dict(status='COMPONENTS_READY_NOT_MODEL_WRITTEN',plan=plan_ref,
                    data_version=plan['data_version'],parent_batch_no=plan['parent_batch_no'],
                    components=components,frontier=frontier,code_sha256=code,
                    native_reference=native,cpu_frontier=cpu,special_cases=cases,
                    source_units=len(units),fresh_cpu=fresh,requires_resource_admission=True,
                    model_written=False,consumer_completion_admitted=False,publication=False)
                read_bytes(plan_ref)
                return write_json(state.root,'result.json',result)
            model=stage('update_data_model',dict(frontier=frontier,components=components),lambda out:update_data_model.update_data_model(
                plan['data_version'],plan['parent_batch_no'],frontier,components,root/'models'))
            consumer=stage('create_file',model,lambda out:export_model(model,out/'consumer'))
            result=dict(status='ISOLATED_PIPELINE_EXPORTED',data_version=plan['data_version'],batch_no=model['batch_no'],
                model=model,consumer=consumer,native_reference=native,cpu_frontier=cpu,special_cases=cases,
                source_units=len(units),consumer_completion_admitted=False,publication=False,
                review_fixture=plan.get('review_fixture') is True,fresh_cpu=fresh)
            read_bytes(plan_ref)
            return write_json(state.root,'result.json',result)
    finally:owner.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('plan',type=Path)
    args=parser.parse_args();print(run_pipeline(artifact_ref(args.plan)))
