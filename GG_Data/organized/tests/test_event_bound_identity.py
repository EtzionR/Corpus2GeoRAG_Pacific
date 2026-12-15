"""Event enrichment consumes accepted source identity without rematching it."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'support/legacy'))
from pipeline.stages.relations import current_event_refresh as event
from support.artifact_io import write


def configuration(tmp_path, *, surface='the conflict', corrected=False, change=None, qid='Q362'):
    scope = dict(input_sha256='a'*64, wiki_site='enwiki', page_id=1,
                 support_revision_id=2, processing_revision_id=2,
                 source_sha256='b'*64, policy_version='fixture')
    text = 'World War II began.' if corrected else surface
    word = 'World War' if corrected else surface
    occurrence = dict(occurrence_id='o0', source_row_index=0, entity_group='LOC',
        word=word, prepared_text=text, processing_surface=word,
        processing_surface_start=0, processing_surface_end=len(word),
        selected_raw_start=0, selected_raw_end=len(word),
        processing_revision_sha256=scope['source_sha256'],
        **{k:scope[k] for k in ['wiki_site','page_id','processing_revision_id']})
    evidence = dict(method='VERIFIED_OCCURRENCE_WIKIPEDIA_LINK_EXACT', occurrence_id='o0',
        source_row_index=0, raw_span=[0,len(word)], candidate_qids=[qid],
        **{k:scope[k] for k in ['wiki_site','page_id','processing_revision_id','source_sha256']})
    outcome = dict(occurrence_id='o0', status='IDENTITY', qid=qid, protected_exact=True,
                   reason=['PROTECTED_EXACT_UNCHANGED','EVENT_SEPARATE'], evidence=evidence)
    if corrected:
        from support.fresh_context import _processors
        context=write(tmp_path/'context.json',dict(schema='geoai-fresh-source-context-v1',processors=_processors()))
        proof=write(tmp_path/'correction.json',dict(schema='geoai-fresh-context-proof-v1',context=context,proposals=[dict(
            occurrence_id='o0',changed=True,after=dict(status='IDENTITY',qid=qid,surface='World War II',start=0,end=12,raw_span=[0,12]))]))
        evidence = dict(method='native-event-visible-context-correction-v1',
            source_route='SOURCE_CONTEXT_CORRECTION', reason='PROVEN_SOURCE_CANONICAL_EVENT_NAME',
            verified_visible_surface=dict(text='World War II',local_span=[0,12],raw_span=[0,12]),
            correction=proof)
        outcome.update(protected_exact=False, reason=['PROVEN_SOURCE_CANONICAL_EVENT_NAME',
            'EVENT_SOURCE_CONTEXT_CORRECTED'], evidence=evidence)
    if change:change(occurrence,outcome)
    unit = dict(manifest=scope, version='fixture-v1', occurrences=[occurrence],
        decisions=[dict(occurrence_id='o0',qid=outcome['qid'],evidence=outcome['evidence'])]
                  if outcome['status']=='IDENTITY' else [], pending_evidence=[])
    unit_ref = write(tmp_path/'unit.json',unit)
    outcomes_ref = write(tmp_path/'outcomes.json',[outcome])
    frontier = [dict(scope=scope,decision_version=unit['version'],contribution_sha256=event.content_hash(unit))]
    counts = dict(frontier=frontier,frontier_sha256=event.content_hash(frontier),unique_occurrences=1,
        identity_counts=[dict(qid=qid,mention_count=1,page_count=1)] if unit['decisions'] else [],
        typed_counts=[dict(qid=qid,entity_group='LOC',mention_count=1,page_count=1)] if unit['decisions'] else [],
        physical_pages=1,pending_occurrences=0,explicit_unmatched_occurrences=0,conflicted_occurrences=0)
    record = dict(id=qid, labels=dict(en=dict(value='World War II')), aliases={}, claims={})
    node = dict(record=record,source=dict(provider='WIKIDATA',record_id=qid,sha256='c'*64),coverage='FULL')
    native = {qid:dict(raw_record=record,source=dict(path='fixture',sha256='c'*64,line=1),revision=1,modified='fixture')}
    policy = dict(processors={},membership_version=event.RULE_VERSION,hop_version=event.HOP_VERSION,
        scope_sources=write(tmp_path/'records.json',{qid:node}),
        membership_sources=write(tmp_path/'membership.json',{}),
        native_event_evidence=write(tmp_path/'native.json',native))
    config = dict(counts_snapshot=write(tmp_path/'counts.json',counts),
        active_units=write(tmp_path/'inventory.json',dict(units=[dict(unit=unit_ref,outcomes=outcomes_ref)])),
        source_policy=write(tmp_path/'policy.json',policy),
        native_registry=write(tmp_path/'registry.json',dict(selected_references={})))
    return config


def test_link_alias_absent_from_native_names_keeps_exact_event_identity(tmp_path):
    config = configuration(tmp_path)
    before = deepcopy(config)
    result = event.compute(config)
    row = result['candidate_evidence'][0]
    assert row['candidate_qids'] == ['Q362']
    assert row['accepted_event_qids'] == ['Q362'] and row['status'] == 'RESOLVED'
    assert result['per_unit'][0]['outcomes'][0]['accepted_event_qids'] == ['Q362']
    assert config == before


def test_proven_context_completion_is_routed_with_its_full_visible_name(tmp_path):
    result = event.compute(configuration(tmp_path, corrected=True))
    assert len(result['candidate_evidence']) == 1
    row = result['candidate_evidence'][0]
    assert row['candidate_qids'] == ['Q362'] and row['accepted_event_qids'] == ['Q362']
    assert row['occurrence']['word'] == 'World War' and row['occurrence']['entity_group'] == 'LOC'


@pytest.mark.parametrize('problem', ['unprotected','wrong_method','wrong_occurrence','wrong_page',
    'wrong_revision','wrong_hash','wrong_span','conflicting_qid','missing_qid'])
def test_link_shortcut_requires_bound_protected_identity(tmp_path,problem):
    def change(member,row):
        if problem=='unprotected':row['protected_exact']=False
        elif problem=='wrong_method':row['evidence']['method']='UNVERIFIED'
        elif problem=='wrong_occurrence':row['evidence']['occurrence_id']='other'
        elif problem=='wrong_page':row['evidence']['page_id']=999
        elif problem=='wrong_revision':row['evidence']['processing_revision_id']=999
        elif problem=='wrong_hash':row['evidence']['source_sha256']='z'*64
        elif problem=='wrong_span':row['evidence']['raw_span']=[1,4]
        elif problem=='conflicting_qid':row['evidence']['candidate_qids']=['Q2']
        elif problem=='missing_qid':row['qid']=None
    row = event.compute(configuration(tmp_path,change=change))['candidate_evidence'][0]
    assert row['candidate_qids'] == [] and row['status']=='UNRESOLVED'


def test_name_match_cannot_enrich_a_different_accepted_identity(tmp_path):
    def change(member,row):
        row.update(qid='Q2',protected_exact=False,evidence={})
    row = event.compute(configuration(tmp_path,surface='World War II',change=change))['candidate_evidence'][0]
    assert row['candidate_qids'] == [] and row['status']=='UNRESOLVED'

@pytest.mark.parametrize('problem',['wrong_method','wrong_local_span','wrong_raw_span','wrong_visible_text'])
def test_context_marker_cannot_replace_visible_source_proof(tmp_path,problem):
    def change(member,row):
        evidence=row['evidence']
        if problem=='wrong_method':evidence['method']='UNVERIFIED'
        elif problem=='wrong_local_span':evidence['verified_visible_surface']['local_span']=[1,13]
        elif problem=='wrong_raw_span':evidence['verified_visible_surface']['raw_span']=[1,13]
        elif problem=='wrong_visible_text':evidence['verified_visible_surface']['text']='Different event'
    rows=event.compute(configuration(tmp_path,corrected=True,change=change))['candidate_evidence']
    assert len(rows)==1 and rows[0]['candidate_qids']==[] and rows[0]['status']=='UNRESOLVED'


def test_exact_link_does_not_bypass_wwii_membership(tmp_path):
    row=event.compute(configuration(tmp_path,qid='Q2'))['candidate_evidence'][0]
    assert row['candidate_qids']==['Q2']
    assert row['accepted_event_qids']==[] and row['status']=='UNRESOLVED'


def test_exact_link_does_not_bypass_full_record_coverage(tmp_path):
    config=configuration(tmp_path)
    policy=event.pin(config['source_policy']);records=event.pin(policy['scope_sources'])
    records['Q362']['coverage']='PARTIAL'
    policy['scope_sources']=write(tmp_path/'partial_records.json',records)
    config['source_policy']=write(tmp_path/'partial_policy.json',policy)
    row=event.compute(config)['candidate_evidence'][0]
    assert row['candidate_qids']==['Q362']
    assert row['accepted_event_qids']==[] and row['status']=='UNRESOLVED'


def test_generic_event_reason_does_not_create_an_enrichment_route(tmp_path):
    def change(member,row):row['reason']=['EVENT_UNVERIFIED_CONTEXT']
    assert event.compute(configuration(tmp_path,change=change))['candidate_evidence']==[]


def test_corrected_event_outside_native_list_requires_approved_discovery(tmp_path):
    import hashlib
    config=configuration(tmp_path,corrected=True)
    policy=event.pin(config['source_policy']);records=event.pin(policy['scope_sources'])
    records['Q362']['record']['claims']['P31']=[dict(rank='normal',mainsnak=dict(
        snaktype='value',property='P31',datavalue=dict(value=dict(id='Q178561'))))]
    policy['scope_sources']=write(tmp_path/'discovery_records.json',records)
    policy['native_event_evidence']=write(tmp_path/'empty_native.json',{})
    config['source_policy']=write(tmp_path/'discovery_policy.json',policy)
    before=event.compute(config)['candidate_evidence']
    assert len(before)==1 and before[0]['accepted_event_qids']==[]
    types=tmp_path/'types.csv';types.write_text('root_qid,subtype_qid\nQ1190554,Q178561\n',encoding='utf8')
    config['event_discovery']=dict(types=event.desc(types),approval=write(tmp_path/'approval.json',dict(
        status='RECOGNITION_RULE_ACCEPTED',root_qid='Q1190554',parameter_hashes={'event_types.csv':hashlib.sha256(types.read_bytes()).hexdigest()})))
    row=event.compute(config)['candidate_evidence'][0]
    assert row['candidate_qids']==['Q362'] and row['accepted_event_qids']==['Q362']


def test_ordinary_pending_name_route_still_resolves(tmp_path):
    def change(member,row):row.update(status='PENDING',qid=None,protected_exact=False,reason=['EVENT_SEPARATE'],
        evidence=dict(source_route='EVENT_SEPARATE',scope_hold_reasons=['EVENT_SEPARATE']))
    row=event.compute(configuration(tmp_path,surface='World War II',change=change))['candidate_evidence'][0]
    assert row['candidate_qids']==['Q362'] and row['accepted_event_qids']==['Q362']


def test_link_exact_does_not_expand_native_event_inventory(tmp_path):
    config=configuration(tmp_path)
    policy=event.pin(config['source_policy'])
    policy['native_event_evidence']=write(tmp_path/'empty_native.json',{})
    config['source_policy']=write(tmp_path/'no_native_policy.json',policy)
    row=event.compute(config)['candidate_evidence'][0]
    assert row['candidate_qids']==[] and row['status']=='UNRESOLVED'


@pytest.mark.parametrize('tamper',['proof_bytes','processor_binding','proposal_identity'])
def test_context_proof_and_processor_hashes_remain_bound(tmp_path,tamper):
    config=configuration(tmp_path,corrected=True)
    entry=event.pin(config['active_units'])['units'][0]
    candidate=dict(occurrence=event.pin(entry['unit'])['occurrences'][0],policy_outcome=event.pin(entry['outcomes'])[0])
    evidence=candidate['policy_outcome']['evidence'];proof=event.pin(evidence['correction'])
    records=event.pin(event.pin(config['source_policy'])['scope_sources'])
    if tamper=='proof_bytes':
        Path(evidence['correction']['path']).write_text('{}',encoding='utf8')
    elif tamper=='processor_binding':
        context=event.pin(proof['context']);context['processors']['refinement']['sha256']='0'*64
        proof['context']=write(tmp_path/'altered_context.json',context)
        evidence['correction']=write(tmp_path/'altered_proof.json',proof)
    else:
        proof['proposals'][0]['after']['qid']='Q2'
        evidence['correction']=write(tmp_path/'altered_proof.json',proof)
    if tamper=='proposal_identity':
        assert event.event_candidate_qids(candidate,{'Q362':{'world war ii'}},records,{}, {})==[]
    else:
        with pytest.raises(ValueError,match='differs'):
            event.event_candidate_qids(candidate,{'Q362':{'world war ii'}},records,{}, {})


def test_context_source_conflict_stays_unresolved_through_event_compute(tmp_path,monkeypatch):
    import audit_context_corrections as audit
    import fresh_cpu
    from source_artifacts import read_json,write_json
    from test_fresh_context import context_fixture,context_module
    source_dir=tmp_path/'source_stage';source_dir.mkdir()
    raw='[[Battle of Saipan|Battle of Tarawa]] began.'
    link=audit.raw_links(raw)[0]
    target=dict(target_title=link['target_title'],candidate_qids=['Q2'],
        source_links=[dict(link,component=dict(status='IN'))])
    context,pending,pool,value=context_fixture(source_dir,monkeypatch,raw=raw,
        surface='Battle of Tarawa',qid='Q2',protected=True,links=[target])
    data=read_json(pool);data['protected_exact'][0]['evidence']['enrichment_routes']=['EVENT_SEPARATE']
    pool=write_json(source_dir,'enriched_pool.json',data)
    result,_=context_module().refine_fresh(pending,pool,fresh_cpu.evaluate_pool(data,'organized'),context,source_dir/'refined')
    outcome=result['results'][0]
    assert outcome['status']=='PENDING' and 'SOURCE_TARGET_AND_VISIBLE_NAME_DISAGREE' in outcome['reason']
    assert 'EVENT_SEPARATE' in outcome['reason']
    original=read_json(pending);unit=deepcopy(original)
    unit.update(version='conflict-v1',decisions=result['patch']['decisions'])
    event_dir=tmp_path/'event_stage';event_dir.mkdir();config=configuration(event_dir,qid='Q1')
    unit_ref=write(event_dir/'conflict_unit.json',unit)
    outcomes=write(event_dir/'conflict_outcomes.json',result['results'])
    config['active_units']=write(event_dir/'conflict_inventory.json',dict(units=[dict(unit=unit_ref,outcomes=outcomes)]))
    counts=event.pin(config['counts_snapshot'])
    frontier=[dict(scope=unit['manifest'],decision_version=unit['version'],contribution_sha256=event.content_hash(unit))]
    counts.update(frontier=frontier,frontier_sha256=event.content_hash(frontier),identity_counts=[],typed_counts=[],pending_occurrences=1)
    config['counts_snapshot']=write(event_dir/'conflict_counts.json',counts)
    policy=event.pin(config['source_policy']);records=event.pin(policy['scope_sources']);native=event.pin(policy['native_event_evidence'])
    record=records['Q1']['record'];record['labels']['en']['value']='Battle of Tarawa'
    record['claims']['P361']=[dict(id='Q1$fixture',rank='normal',type='statement',mainsnak=dict(snaktype='value',
        property='P361',datatype='wikibase-item',datavalue=dict(type='wikibase-entityid',value=dict(id='Q362',**{'entity-type':'item','numeric-id':362}))))]
    native['Q1']['raw_record']=record
    policy['scope_sources']=write(event_dir/'conflict_records.json',records)
    policy['native_event_evidence']=write(event_dir/'conflict_native.json',native)
    config['source_policy']=write(event_dir/'conflict_policy.json',policy)
    downstream=event.compute(config);row=downstream['candidate_evidence'][0]
    assert (row['candidate_qids'],row['accepted_event_qids'],row['status']) == ([],[],'UNRESOLVED')
    assert downstream['per_unit'][0]['outcomes'][0]['status']=='UNRESOLVED'
    assert downstream['events']==[] and read_json(pending)==original


@pytest.mark.parametrize('hold',['SOURCE_LINK_QID_CONFLICT','SOURCE_LINK_SOURCE_HASH_MISMATCH',
    'SOURCE_LINK_OCCURRENCE_BINDING_CONFLICT','UNAPPROVED_SOURCE_CONTEXT_SURFACE'])
def test_pending_source_hold_cannot_reenter_event_name_matching(tmp_path,hold):
    def change(member,row):row.update(status='PENDING',qid=None,protected_exact=False,
        reason=['EVENT_SEPARATE',hold],evidence=dict(source_route='EVENT_SEPARATE',scope_hold_reasons=['EVENT_SEPARATE',hold]))
    row=event.compute(configuration(tmp_path,surface='World War II',change=change))['candidate_evidence'][0]
    assert row['candidate_qids']==[] and row['accepted_event_qids']==[] and row['status']=='UNRESOLVED'
