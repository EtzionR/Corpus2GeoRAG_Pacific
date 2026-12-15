"""Fresh-source context evidence, never old frozen corrections or NER changes."""
from copy import deepcopy
from pathlib import Path
import importlib
import pytest

import fresh_cpu
from source_artifacts import artifact_ref, read_json, write_json
from support.artifact_io import content_hash
from test_source import unit_fixture


def context_module():
    path=Path(__file__).resolve().parents[1]/'support/fresh_context.py'
    assert path.exists(), 'Fresh source context stage is missing'
    return importlib.import_module('support.fresh_context')


def context_fixture(tmp_path, monkeypatch, *, raw='The Battle of Tarawa began.', surface='Battle of', typ='MISC', qid='Q2', protected=False, links=()):
    import audit_context_corrections as audit
    names={'Battle of Tarawa':{'Q1'}, 'Battle of Saipan':{'Q2'}, 'Battle of Guam':{'Q5','Q6'}}
    config=write_json(tmp_path,'context_config.json',dict(source_policy=write_json(tmp_path,'policy.json',{}),native_registry=write_json(tmp_path,'native.json',{})))
    cat=dict(items={q:dict(name=n) for n,qs in names.items() for q in qs},inputs=read_json(config),global_source_completeness=False)
    monkeypatch.setattr(audit,'catalog',lambda config:(names,cat))
    context=context_module().prepare_context(config,tmp_path/'context')
    unit,_=unit_fixture(tmp_path)
    path=tmp_path/'fresh_raw.txt';path.write_text(raw,encoding='utf8')
    rawref=artifact_ref(path);unit['manifest'].update(source_path=rawref['path'],source_sha256=rawref['sha256'])
    unit['shards'][0]['source_sha256']=rawref['sha256']
    a=raw.index(surface);row=unit['occurrences'][0]
    row.update(word=surface,entity_group=typ,Text=raw,start=a,end=a+len(surface),prepared_text=raw,
        processing_surface=surface,prepared_word=surface,processing_surface_start=a,processing_surface_end=a+len(surface),
        selected_raw_start=a,selected_raw_end=a+len(surface),processing_revision_sha256=rawref['sha256'])
    pending=write_json(tmp_path,'pending.json',unit)
    folder=tmp_path/'source'
    ledger=write_json(folder/'candidate_inputs_0001','ledger.json',dict(source_unit=unit['manifest'],all_raw_targets_with_inclusion_evidence=list(links)))
    oid=row['occurrence_id'];evidence=dict(method='VERIFIED_OCCURRENCE_WIKIPEDIA_LINK_EXACT')
    pool=dict(source_directory=str(folder),source_unit=unit['manifest'],source_sha256={ledger['path']:ledger['sha256']},
        groups=[dict(id='g',name=surface)],entities=[dict(id=qid,name=surface,aliases=[]),dict(id='Q99',name='unrelated',aliases=[])],
        complete=True,all_occurrence_mapping=[dict(occurrence_id=oid,group_id='g',route='PROTECTED_EXACT' if protected else 'ORDINARY_MODEL_INPUT',protected_exact_qid=qid if protected else None)],
        protected_exact=[dict(occurrence_id=oid,qid=qid,evidence=evidence)] if protected else [],occurrence_holds={})
    poolref=write_json(tmp_path,'pool.json',pool)
    value=fresh_cpu.evaluate_pool(pool,'organized')
    return context,pending,poolref,value


def test_visible_completion_runs_on_new_pool_without_rewriting_raw_ner(tmp_path,monkeypatch):
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch)
    before=deepcopy(read_json(pending));old=deepcopy(value)
    result,proof=context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')
    assert (result['results'][0]['status'],result['results'][0]['qid'])==('IDENTITY','Q1')
    assert result['patch']['decisions'][0]['evidence']['verified_visible_surface']['text']=='Battle of Tarawa'
    assert result['results'][0]['group_id']=='g'
    assert read_json(pending)==before and value==old
    evidence=read_json(proof)
    assert evidence['source_pending_unit']==pending and evidence['source_pool']==pool
    assert evidence['context']==context and evidence['raw_rows_unchanged'] is True


@pytest.mark.parametrize('raw,surface,expected',[
    ('Battle of unknown name.','Battle of','INCOMPLETE_OR_AMBIGUOUS_EVENT_SURFACE'),
    ('Battle of Guam began.','Battle of Guam','AMBIGUOUS_CANONICAL_EVENT_NAME'),
])
def test_ambiguous_source_remains_pending(tmp_path,monkeypatch,raw,surface,expected):
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch,raw=raw,surface=surface)
    result,_=context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')
    assert result['results'][0]['status']=='PENDING'
    assert expected in result['results'][0]['reason']
    assert not result['patch']['decisions']


@pytest.mark.parametrize('typ',['LOC','PER','ORG','MISC'])
def test_protected_source_alias_survives_ner_type(tmp_path,monkeypatch,typ):
    import audit_context_corrections as audit
    raw='The [[Battle of Tarawa|Tarawa]] began.'
    link=audit.raw_links(raw)[0]
    target=dict(target_title=link['target_title'],candidate_qids=['Q1'],source_links=[dict(link,component=dict(status='IN'))])
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch,raw=raw,surface='Tarawa',qid='Q1',typ=typ,protected=True,links=[target])
    # Select the alias, not the title inside source markup.
    unit=read_json(pending);row=unit['occurrences'][0];a=raw.rindex('Tarawa')
    row.update(start=a,end=a+6,selected_raw_start=a,selected_raw_end=a+6,processing_surface_start=a,processing_surface_end=a+6)
    pending=write_json(tmp_path,'alias_pending.json',unit)
    result,_=context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')
    assert result==value
    assert read_json(pending)['occurrences'][0]['entity_group']==typ


def test_bad_candidate_ledger_hash_fails_closed(tmp_path,monkeypatch):
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch)
    ledger=Path(read_json(pool)['source_directory'])/'candidate_inputs_0001/ledger.json'
    ledger.write_text('{}',encoding='utf8')
    with pytest.raises(ValueError,match='changed'):
        context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')


def test_source_link_hold_cannot_be_overridden_by_visible_name(tmp_path,monkeypatch):
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch)
    data=read_json(pool);data['occurrence_holds']={'unchanged-id':['SOURCE_LINK_QID_CONFLICT']}
    pool=write_json(tmp_path,'held_pool.json',data);value=fresh_cpu.evaluate_pool(data,'organized')
    result,_=context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')
    assert result['results'][0]['status']=='PENDING'
    assert result['results'][0]['reason']==['SOURCE_LINK_QID_CONFLICT']


def test_context_mode_rejects_old_checkpoint_before_resource_or_source_work(tmp_path):
    with pytest.raises(ValueError,match='fresh|Fresh'):
        fresh_cpu.prepare_fresh({},tmp_path/'never_created',engine='organized',resume_ref={},context_config_ref={})
    assert not (tmp_path/'never_created').exists()


def test_native_registry_uses_new_counts_and_complete_same_qid_cache_only(tmp_path):
    mod=context_module()
    def node(qid,coverage='FULL'):
        return dict(record=dict(id=qid,claims={},labels={}),source=dict(provider='WIKIDATA',record_id=qid),coverage=coverage)
    registry=write_json(tmp_path,'old_registry.json',dict(correction={'old_decision_frontier':'must-not-propagate'},selected_references={'Q99':dict(envelope=dict(requested_qid='Q99',entity=node('Q99')['record']),provenance={})}))
    scope=write_json(tmp_path,'scope.json',{'Q1':node('Q1'),'Q2':node('Q2','PARTIAL'),'Q3':node('Q4')})
    empty=write_json(tmp_path,'empty.json',{})
    policy=write_json(tmp_path,'source_policy.json',dict(scope_sources=scope,membership_sources=empty,native_event_evidence=empty))
    config=write_json(tmp_path,'event_config.json',dict(native_registry=registry,source_policy=policy,event_discovery={'unchanged':True}))
    snap=write_json(tmp_path,'counts.json',dict(identity_counts=[dict(qid=q) for q in ['Q1','Q2','Q3']]))
    counts=write_json(tmp_path,'counts_receipt.json',dict(counts_snapshot=snap))
    current=read_json(mod.prepare_native_registry(counts,config,tmp_path/'native'))
    actual=read_json(current['native_registry'])
    assert set(actual['selected_references'])=={'Q1'}
    assert actual['requested_accepted_qids']==['Q1','Q2','Q3']
    assert set(actual['missing_qids'])=={'Q2','Q3'}
    assert actual['fresh_counts']==counts and current['event_discovery']=={'unchanged':True}
    assert 'correction' not in actual
    assert set(read_json(registry)['selected_references'])=={'Q99'}


def prepared_generation(tmp_path,monkeypatch):
    # Substitute only expensive source/store boundaries, not CPU/context logic.
    import sqlite3
    from types import SimpleNamespace
    context,pending,pool,base=context_fixture(tmp_path,monkeypatch)
    config=read_json(context)['config'];pending_value=read_json(pending);pool_value=read_json(pool)
    monkeypatch.setattr(fresh_cpu.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*1024**3))
    modules=fresh_cpu.configure(tmp_path/'binding')
    class Store:
        def __init__(self,path):self.db=sqlite3.connect(':memory:');self.applied=[]
        def apply(self,unit,raw):self.applied.append(unit)
        def stats(self):return {'contributions':len(self.applied)}
        def close(self):self.db.close()
    monkeypatch.setattr(modules['store'],'ContributionStore',Store)
    builder=importlib.import_module('pipeline.stages.source.prepare_unit')
    pools=importlib.import_module('pipeline.stages.source.base_bridge_cpu_pool')
    def build(manifest,out,**kwargs):write_json(out/'sealed_pending','unit.private.json',pending_value)
    monkeypatch.setattr(builder,'prepare_source',build)
    monkeypatch.setattr(builder,'local_metadata',lambda:{})
    monkeypatch.setattr(pools,'prepare_pool',lambda *a,**kw:pool_value)
    def received(configref,out):
        out.mkdir(parents=True)
        return dict(units=[pending_value['manifest']],retained=write_json(out,'retained.json',{}),seal=write_json(out,'seal.json',{}))
    monkeypatch.setattr(fresh_cpu,'prepare_received',received)
    result=fresh_cpu.prepare_fresh(config,tmp_path/'generation',engine='organized',context_config_ref=config)
    unit=read_json(result['units'][0]);match=read_json(result['matches'][0]);receipt=read_json(match['fresh_cpu_receipt'])
    assert unit['decisions'][0]['qid']=='Q1', 'Fresh CPU did not execute context before sealing'
    assert result['fresh_context']==read_json(receipt['fresh_context'])['context']
    assert context_module().verify_fresh_matching(result['units'][0],result['matches'][0],result['fresh_context'])
    assert unit['occurrences']==pending_value['occurrences']
    return result


def test_rehashed_unit_and_context_proposals_cannot_override_source(tmp_path,monkeypatch):
    result=prepared_generation(tmp_path,monkeypatch)
    mod=context_module();unitref=result['units'][0];matchref=result['matches'][0];context=result['fresh_context']
    unit=read_json(unitref);unit['decisions'][0]['qid']='Q99'
    forged_unit=write_json(tmp_path,'forged_unit.json',unit)
    match=read_json(matchref);match['unit_ref']=forged_unit
    forged_match=write_json(tmp_path,'forged_matching.json',match)
    with pytest.raises(ValueError,match='reproduce|unit'):
        mod.verify_fresh_matching(forged_unit,forged_match,context)
    match=read_json(matchref);proof=read_json(match['fresh_context']);proof['proposals'][0]['after']['qid']='Q99'
    forged=write_json(tmp_path,'forged_proof.json',proof)
    receipt=read_json(match['fresh_cpu_receipt']);receipt['fresh_context']=forged
    match.update(fresh_context=forged,fresh_cpu_receipt=write_json(tmp_path,'forged_receipt.json',receipt))
    match['original_cpu_receipt']=match['fresh_cpu_receipt']
    forged_match=write_json(tmp_path,'forged_proposal_matching.json',match)
    with pytest.raises(ValueError,match='reproduce'):
        mod.verify_fresh_matching(unitref,forged_match,context)


def test_irrelevant_unlisted_link_does_not_block_visible_context(tmp_path,monkeypatch):
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch,raw='Battle of Tarawa followed [[Unknown page]].')
    result,_=context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')
    assert result['results'][0]['qid']=='Q1'


def test_relevant_unlisted_link_cannot_authorize_visible_context(tmp_path,monkeypatch):
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch,raw='[[Battle of Tarawa]] began.')
    result,_=context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')
    assert result['results'][0]['status']=='PENDING'
    assert result['results'][0]['reason']==['UNRESOLVED_SOURCE_TARGET']


def test_prepare_fresh_integrates_context_before_seal_and_binds_receipts(tmp_path,monkeypatch):
    prepared_generation(tmp_path,monkeypatch)


@pytest.mark.parametrize('with_context',[True,False])
def test_runner_context_is_opt_in_and_refreshes_registry_between_counts_and_event(tmp_path,monkeypatch,with_context):
    from types import SimpleNamespace
    import run
    import source
    import support.fresh_context as context_stage
    from support.backend import ROOT
    # The one-unit generation exercises real refinement/proof replay above.
    fresh=prepared_generation(tmp_path,monkeypatch)
    context_config=read_json(fresh['fresh_context'])['config']
    original_event=read_json(context_config)
    empty=write_json(tmp_path,'registry_empty.json',{})
    registry=write_json(tmp_path,'registry_base.json',dict(selected_references={}))
    policy=write_json(tmp_path,'registry_policy.json',dict(scope_sources=empty,membership_sources=empty,native_event_evidence=empty))
    catalog_mapping=write_json(tmp_path,'selected_mapping.json',dict(version='new-selected-catalog'))
    catalog_directions=write_json(tmp_path,'selected_directions.json',dict(version='new-selected-directions'))
    catalog=write_json(tmp_path,'selected_catalog.json',dict(mapping=catalog_mapping,directions=catalog_directions))
    event_config=write_json(tmp_path,'event_config.json',dict(native_registry=registry,source_policy=policy,event_discovery=dict(marker='preserved'),native_catalog=catalog))
    home=tmp_path/'runner';home.mkdir();monkeypatch.setattr(run,'HERE',home)
    monkeypatch.setattr(run.shutil,'disk_usage',lambda path:SimpleNamespace(free=20*1024**3))
    calls=[]
    def fresh_action(config,out,**kwargs):
        assert kwargs.get('context_config_ref')==(context_config if with_context else None)
        calls.append('fresh_cpu');return fresh
    monkeypatch.setattr(fresh_cpu,'prepare_fresh',fresh_action)
    original_verify=context_stage.verify_fresh_generation
    def verify(value,config):calls.append('verify_context');return original_verify(value,config)
    monkeypatch.setattr(context_stage,'verify_fresh_generation',verify)
    def generic(name):
        def action(*args,**kwargs):
            calls.append(name);return write_json(args[-1],name+'.json',dict(stage=name))
        return action
    monkeypatch.setattr(source,'prepare_source',generic('source'))
    monkeypatch.setattr(source,'project_source_units',generic('source_tables'))
    monkeypatch.setattr(run.producers,'prepare_snapshot',generic('snapshot'))
    count_holder={}
    def counts(cpu,out):
        calls.append('counts');snap=write_json(out,'snapshot.json',dict(identity_counts=[dict(qid='Q1')]))
        count_holder['ref']=write_json(out,'receipt.json',dict(counts_snapshot=snap));return count_holder['ref']
    monkeypatch.setattr(run.producers,'prepare_counts',counts)
    def event(cpu,counts,matches,config,out):
        calls.append('event');value=read_json(config)
        if with_context:
            assert config!=event_config, 'Runner did not rebuild native registry after fresh counts'
            current=read_json(value['native_registry'])
            assert current['fresh_counts']==counts and current['requested_accepted_qids']==['Q1']
            assert value['event_discovery']==dict(marker='preserved')
        else:assert config==event_config
        return write_json(out,'event.json',dict(stage='event'))
    monkeypatch.setattr(run.producers,'prepare_events',event)
    for method,name in [('prepare_ordinary','ordinary'),('prepare_geometry','geometry'),('prepare_native_model','native_model')]:
        monkeypatch.setattr(run.producers,method,generic(name))
    monkeypatch.setattr(run.complete_special_cases,'complete_cases',generic('special_cases'))
    plan=dict(schema='geoai-organized-run-v1',run_id='fixture_fresh_run',data_version='fixture_fresh_version',
        received_input=context_config,cpu_engine='organized',event_config=event_config,geometry_resources={},request_id='fresh-fixture',
        route_registry=empty,mapping=empty,directions=empty,policy_hashes={},reference_only=True)
    if with_context:plan['context_config']=context_config
    result=read_json(run.run_pipeline(write_json(tmp_path,'plan.json',plan)))
    assert calls.index('counts')<calls.index('event')<calls.index('geometry')
    assert ('verify_context' in calls)==with_context
    assert result['source_units']==1 and result['publication'] is False
    job=home/'runs/jobs/fixture_fresh_run'
    model_frontier=read_json(artifact_ref(job/'model_frontier-1/frontier.json'))
    if with_context:
        selected=read_json(artifact_ref(job/'native_registry-1/event_config.json'))
        assert model_frontier['route_registry']==selected['native_registry']
        assert model_frontier['mapping']==catalog_mapping and model_frontier['directions']==catalog_directions
    else:
        assert model_frontier['route_registry']==empty
        assert model_frontier['mapping']==empty and model_frontier['directions']==empty


@pytest.mark.parametrize('changed',[
    {'prior_cpu':{}},{'resume_cpu':{}},{'cpu_engine':'original'},{'received_input':None},
])
def test_runner_rejects_nonfresh_context_plan_before_outputs(tmp_path,monkeypatch,changed):
    import run
    monkeypatch.setattr(run,'HERE',tmp_path)
    plan=dict(schema='geoai-organized-run-v1',run_id='fixture_invalid',data_version='fixture_invalid',context_config={},received_input={},cpu_engine='organized')
    plan.update(changed)
    if plan.get('received_input') is None:plan.pop('received_input')
    with pytest.raises(ValueError,match='fresh|Fresh'):
        run.run_pipeline(write_json(tmp_path,'invalid.json',plan))
    assert not (tmp_path/'runs').exists()


def test_event_enrichment_flag_does_not_hide_conflicting_protected_source(tmp_path,monkeypatch):
    import audit_context_corrections as audit
    raw='[[Battle of Saipan|Battle of Tarawa]] began.'
    link=audit.raw_links(raw)[0]
    target=dict(target_title=link['target_title'],candidate_qids=['Q2'],source_links=[dict(link,component=dict(status='IN'))])
    context,pending,pool,value=context_fixture(tmp_path,monkeypatch,raw=raw,surface='Battle of Tarawa',qid='Q2',protected=True,links=[target])
    data=read_json(pool);data['protected_exact'][0]['evidence']['enrichment_routes']=['EVENT_SEPARATE']
    pool=write_json(tmp_path,'enriched_pool.json',data);value=fresh_cpu.evaluate_pool(data,'organized')
    result,_=context_module().refine_fresh(pending,pool,value,context,tmp_path/'refined')
    assert result['results'][0]['status']=='PENDING'
    assert 'SOURCE_TARGET_AND_VISIBLE_NAME_DISAGREE' in result['results'][0]['reason']


@pytest.mark.parametrize('bad',['no_claims','missing_record','partial'])
def test_registry_does_not_relabel_incomplete_prior_record_as_full(tmp_path,bad):
    mod=context_module();entity=dict(id='Q1',claims={})
    if bad=='no_claims':entity.pop('claims')
    if bad=='missing_record':entity['missing']=''
    entry=dict(envelope=dict(requested_qid='Q1',entity=entity),provenance=dict(provider='WIKIDATA',record_id='Q1'))
    if bad=='partial':entry['coverage']='PARTIAL'
    registry=write_json(tmp_path,'registry.json',dict(selected_references={'Q1':entry}))
    empty=write_json(tmp_path,'empty.json',{})
    policy=write_json(tmp_path,'policy.json',dict(scope_sources=empty,membership_sources=empty,native_event_evidence=empty))
    config=write_json(tmp_path,'config.json',dict(native_registry=registry,source_policy=policy))
    snap=write_json(tmp_path,'snapshot.json',dict(identity_counts=[dict(qid='Q1')]))
    counts=write_json(tmp_path,'counts.json',dict(counts_snapshot=snap))
    current=read_json(mod.prepare_native_registry(counts,config,tmp_path/'selected'))
    registry=read_json(current['native_registry'])
    assert registry['selected_references']=={} and 'Q1' in registry['missing_qids']


def test_same_process_reverification_checks_bytes_without_third_kernel_pass(tmp_path,monkeypatch):
    result=prepared_generation(tmp_path,monkeypatch)
    mod=context_module()
    def redundant(*args,**kwargs):raise AssertionError('Redundant kernel replay for unchanged verified artifacts')
    monkeypatch.setattr(fresh_cpu,'evaluate_pool',redundant)
    config=read_json(result['fresh_context'])['config']
    assert mod.verify_fresh_generation(result,config)
    # An unchanged wrapper/ref cannot hide edited underlying source bytes.
    unit=read_json(result['units'][0]);Path(unit['manifest']['source_path']).write_text('changed source',encoding='utf8')
    with pytest.raises(ValueError,match='changed'):
        mod.verify_fresh_generation(result,config)


def test_code_manifest_excludes_generated_snapshots_and_test_caches(tmp_path):
    import run
    assert hasattr(run,'code_manifest'), 'Runner needs a source-only code manifest'
    paths=['run.py','model_schema.sql','source_fields.csv','APPROVED_SOURCE_BASELINE.json',
        'support/worker.py','support/config/policy.json','fixtures/consumer.json','contracts/mapping.json',
        'test_tmp_green/stale.py','test_tmp_green/snapshot.json','native_small_0001/stage/config.json',
        'runs/versions/old/unit.json','tests/test_new.py','.pytest_cache/old.json','__pycache__/old.py']
    for relative in paths:
        path=tmp_path/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('{}',encoding='utf8')
    actual=run.code_manifest(tmp_path)
    assert {Path(p).as_posix() for p in actual}=={'run.py','model_schema.sql','source_fields.csv','support/worker.py','support/config/policy.json','fixtures/consumer.json','contracts/mapping.json'}
