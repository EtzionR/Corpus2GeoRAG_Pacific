"""Occurrence-link exact must beat fuzzy matches without leaking between names."""
import copy
import hashlib
import importlib
import json
from pathlib import Path
import sys

import pytest
import matching

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'support' / 'legacy'))
bridge = importlib.import_module('pipeline.stages.source.base_bridge_cpu_pool')
from pipeline.shared.pilot.GG_Data.entity_resolution.hundred_page_pilot.collect_entities import raw_links


def fixture(raw='[[Chuuk Lagoon|Truk]] Truk', *, labels=None, typ='LOC'):
    digest = hashlib.sha256(raw.encode()).hexdigest()
    unit = dict(wiki_site='enwiki', page_id=342641, processing_revision_id=1381919641,
                support_revision_id=1381919641, source_sha256=digest, input_sha256='a'*64)
    links = raw_links(raw)
    targets = []
    for i, title in enumerate(dict.fromkeys(link['target_title'] for link in links)):
        qid = ['Q3593555', 'Q999'][i]
        targets.append(dict(target_title=title, included_from_relevant_component=True,
            source_links=[dict(link, component=dict(status='IN')) for link in links if link['target_title']==title],
            cached_title_assertions=[dict(cache_file='fixture-title-cache', assertion=dict(
                target_title=title, qid=qid, qid_status='CACHED_EXACT_ENWIKI_SITELINK',
                mapping_temporal_basis='CACHED_CURRENT_TITLE_RESOLUTION'))],
            candidate_qids=[qid], mapping_conflict=False))
    members = []
    pos = 0
    while (pos := raw.find('Truk', pos)) >= 0:
        members.append(dict(unit, processing_revision_sha256=digest, revision_id=unit['processing_revision_id'],
            selected_raw_start=pos, selected_raw_end=pos+4, source_position_role='VERIFIED_ORIGINAL_CONTAINING_PLACEMENT',
            occurrence_id='o'+str(len(members)), source_row_index=len(members), word='Truk', entity_group=typ,
            processing_surface_status='VERIFIED_ORIGINAL_SPAN_ONLY', Text=raw, start=pos, end=pos+4))
        pos += 4
    unit['retained_count'] = len(members)
    groups = [dict(group_id='g', key=dict(word='Truk', entity_group=typ), members=members)]
    labels = labels or {'Q3593555':'Chuuk Lagoon', 'Q999':'Another island', 'Q11613':'Truman'}
    ledger = dict(source_unit=copy.deepcopy(unit), all_raw_targets_with_inclusion_evidence=targets,
        active_cached_candidates=[dict(qid=q, cached_metadata=[dict(assertion=dict(label=name, aliases=[], native_types=[]))])
                                  for q, name in labels.items()], unresolved_relevant_targets=[])
    return dict(unit=unit, groups=groups, ledger=ledger, raw=raw.encode())


def prepare(tmp_path, data):
    source = tmp_path / 'source'
    source.mkdir()
    (source/'candidate_inputs_0001').mkdir()
    (source/'sealed_pending').mkdir()
    def write(name, value):
        path = source/name
        path.write_text(json.dumps(value), encoding='utf8')
        return hashlib.sha256(path.read_bytes()).hexdigest()
    write('unit.json', data['unit'])
    write('groups.json', dict(groups=data['groups']))
    write('source_members.json', data.get('source_members', [m for g in data['groups'] for m in g['members']]))
    write('sealed_pending/seal.json', {'fixture':'synthetic source-only seal'})
    (source/'sealed_pending/source.private.bin').write_bytes(data['raw'])
    outputs = {str(p.relative_to(source)):hashlib.sha256(p.read_bytes()).hexdigest()
               for p in source.rglob('*') if p.is_file()}
    write('receipt.json', dict(output_sha256=outputs))
    ledger_hash = write('candidate_inputs_0001/ledger.json', data['ledger'])
    write('candidate_inputs_0001/receipt.json', dict(ledger_sha256=ledger_hash))
    before = {str(p.relative_to(source)):p.read_bytes() for p in source.rglob('*') if p.is_file()}
    pool = bridge.prepare_pool(source, expected_builder_sha256=bridge.sha(bridge.BUILDER), metadata={})
    output = matching.match_pool(pool['groups'], pool['entities'], pool['all_occurrence_mapping'],
                                 pool['protected_exact'], pool['occurrence_holds'])
    assert before == {str(p.relative_to(source)):p.read_bytes() for p in source.rglob('*') if p.is_file()}
    return pool, {r['occurrence_id']:r for r in output['results']}


def test_linked_truk_beats_truman_without_changing_unlinked_occurrence(tmp_path):
    data = fixture()
    pool, rows = prepare(tmp_path, data)
    assert (rows['o0']['status'], rows['o0']['qid']) == ('IDENTITY', 'Q3593555')
    assert rows['o0']['protected_exact'] is True
    assert rows['o1']['protected_exact'] is False
    assert rows['o1']['qid'] == 'Q11613'
    evidence = rows['o0']['evidence']
    assert evidence['method'] == 'VERIFIED_OCCURRENCE_WIKIPEDIA_LINK_EXACT'
    assert evidence['raw_span'] == [15,19]
    assert evidence['page_id'] == 342641 and evidence['processing_revision_id'] == 1381919641
    assert evidence['source_sha256'] == data['unit']['source_sha256']
    assert evidence['target_title'] == 'Chuuk Lagoon'
    assert evidence['title_assertions'][0]['assertion']['qid'] == 'Q3593555'


def test_same_text_distinct_links_resolve_independently(tmp_path):
    _, rows = prepare(tmp_path, fixture('[[Chuuk Lagoon|Truk]] [[Another island|Truk]] Truk'))
    assert [rows[k]['qid'] for k in ('o0','o1')] == ['Q3593555','Q999']
    assert rows['o2']['protected_exact'] is False


@pytest.mark.parametrize('change,reason', [
    ('conflicting_qids','SOURCE_LINK_QID_CONFLICT'),
    ('unverified_status','SOURCE_LINK_QID_UNVERIFIED'),
    ('wrong_assertion_title','SOURCE_LINK_TITLE_EVIDENCE_CONFLICT'),
    ('wrong_verified_qid','SOURCE_LINK_QID_CONFLICT'),
    ('excluded_component','SOURCE_LINK_COMPONENT_NOT_APPROVED'),
    ('missing_ledger_link','SOURCE_LINK_LEDGER_MISSING'),
    ('forged_anchor','SOURCE_LINK_LEDGER_CONFLICT'),
    ('wrong_page','SOURCE_LINK_SCOPE_MISMATCH'),
    ('wrong_revision','SOURCE_LINK_SCOPE_MISMATCH'),
    ('wrong_member_hash','SOURCE_LINK_SCOPE_MISMATCH'),
    ('wrong_ledger_revision','SOURCE_LINK_SCOPE_MISMATCH'),
    ('wrong_ledger_hash','SOURCE_LINK_SCOPE_MISMATCH'),
    ('wrong_source_hash','SOURCE_LINK_SOURCE_HASH_MISMATCH'),
    ('unknown_span','SOURCE_LINK_RAW_SPAN_UNVERIFIED'),
])
def test_uncertain_link_cannot_fall_through_to_fuzzy_or_literal_exact(tmp_path, change, reason):
    data = fixture(labels={'Q3593555':'Chuuk Lagoon','Q11613':'Truk'})
    target = data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    assertion = target['cached_title_assertions'][0]['assertion']
    member = data['groups'][0]['members'][0]
    if change=='no_qid':
        target['candidate_qids']=[]; target['cached_title_assertions']=[]
    elif change=='conflicting_qids':
        target['candidate_qids'].append('Q999')
        target['cached_title_assertions'].append(dict(cache_file='other',assertion=dict(assertion,qid='Q999')))
        target['mapping_conflict']=True
    elif change=='unverified_status': assertion['qid_status']='DISAMBIGUATION_PAGE_REVIEW'
    elif change=='wrong_assertion_title': assertion['target_title']='Different title'
    elif change=='wrong_verified_qid': assertion['verified_qid']='Q999'
    elif change=='excluded_component': target['source_links'][0]['component']['status']='OUT'
    elif change=='missing_ledger_link': target['source_links']=[]
    elif change=='forged_anchor': target['source_links'][0]['anchor_start']-=1
    elif change=='wrong_page': member['page_id']+=1
    elif change=='wrong_revision': member['processing_revision_id']+=1
    elif change=='wrong_member_hash': member['processing_revision_sha256']='0'*64
    elif change=='wrong_ledger_revision': data['ledger']['source_unit']['processing_revision_id']+=1
    elif change=='wrong_ledger_hash': data['ledger']['source_unit']['source_sha256']='0'*64
    elif change=='wrong_source_hash': data['raw']+=b'changed'
    elif change=='unknown_span': member['selected_raw_start']=None
    _, rows = prepare(tmp_path, data)
    assert (rows['o0']['status'],rows['o0']['qid']) == ('PENDING',None)
    assert reason in rows['o0']['reason']


def test_partial_anchor_cannot_be_promoted(tmp_path):
    _, rows = prepare(tmp_path, fixture('[[Chuuk Lagoon|Truk Lagoon]]'))
    assert rows['o0']['status']=='PENDING'
    assert 'SOURCE_LINK_PARTIAL_OVERLAP' in rows['o0']['reason']


def test_conflicting_literal_exact_is_pending_with_both_evidence(tmp_path):
    pool, rows = prepare(tmp_path, fixture(labels={'Q3593555':'Chuuk Lagoon','Q11613':'Truk'}))
    assert rows['o0']['status']=='PENDING' and rows['o0']['qid'] is None
    assert 'SOURCE_LINK_LITERAL_EXACT_CONFLICT' in rows['o0']['reason']
    assert rows['o1']['protected_exact'] and rows['o1']['qid']=='Q11613'
    proof = pool['occurrence_link_evidence']['o0']
    assert proof['qid']=='Q3593555'
    assert proof['literal_exact_conflict']['qid']=='Q11613'


def test_same_qid_literal_and_link_exact_agree(tmp_path):
    _, rows = prepare(tmp_path, fixture(labels={'Q3593555':'Truk','Q11613':'Truman'}))
    assert rows['o0']['qid']=='Q3593555' and rows['o0']['protected_exact']
    assert rows['o1']['qid']=='Q3593555' and rows['o1']['protected_exact']


def test_date_link_preserves_required_date_route(tmp_path):
    pool, rows = prepare(tmp_path, fixture(typ='DATE'))
    assert (rows['o0']['status'], rows['o0']['qid']) == ('IDENTITY', 'Q3593555')
    assert rows['o0']['protected_exact'] is True
    assert rows['o0']['evidence']['enrichment_routes'] == ['DATE_DEFERRED']
    assert rows['o1']['status'] == 'PENDING' and 'DATE_DEFERRED' in rows['o1']['reason']
    assert pool['occurrence_link_evidence']['o0']['qid']=='Q3593555'
    from support.required_routes import required_routes
    assert required_routes(dict(occurrences=fixture(typ='DATE')['groups'][0]['members']))['date_route']==['o0','o1']


def test_event_qid_link_preserves_event_obligation_even_with_alias(tmp_path):
    data=fixture(labels={'Q362':'World War II','Q11613':'Truman'})
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids']=['Q362']
    target['cached_title_assertions'][0]['assertion']['qid']='Q362'
    pool, rows=prepare(tmp_path,data)
    assert (rows['o0']['status'], rows['o0']['qid']) == ('IDENTITY', 'Q362')
    assert rows['o0']['protected_exact'] is True
    assert rows['o0']['evidence']['enrichment_routes'] == ['EVENT_SEPARATE']
    assert any('o0' in group['occurrence_ids'] for group in pool['deferred_routes']['groups'])


@pytest.mark.parametrize('raw', [
    '[[Chuuk Lagoon#History|Truk]]',
    '[[#History|Truk]]',
    '[[Chuuk Lagoon&num;History|Truk]]',
    '[[Chuuk Lagoon&#35;History|Truk]]',
    '[[Chuuk Lagoon%23History|Truk]]',
])
def test_section_link_does_not_claim_article_identity(tmp_path, raw):
    _, rows=prepare(tmp_path,fixture(raw))
    assert rows['o0']['status']=='PENDING'
    assert 'SOURCE_LINK_SECTION_TARGET_REVIEW' in rows['o0']['reason']


def test_valid_link_cannot_override_unapproved_surface_hold(tmp_path):
    data=fixture()
    data['groups'][0]['members'][0]['processing_surface_status']='UNVERIFIED'
    _, rows=prepare(tmp_path,data)
    assert rows['o0']['status']=='PENDING'
    assert 'UNAPPROVED_SOURCE_CONTEXT_SURFACE' in rows['o0']['reason']

def test_event_literal_conflict_keeps_event_obligation(tmp_path):
    data=fixture(labels={'Q362':'World War II','Q11613':'Truk'})
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids']=['Q362']
    target['cached_title_assertions'][0]['assertion']['qid']='Q362'
    pool,rows=prepare(tmp_path,data)
    assert rows['o0']['status']=='PENDING' and rows['o0']['qid'] is None
    assert 'SOURCE_LINK_LITERAL_EXACT_CONFLICT' in rows['o0']['reason']
    assert 'EVENT_SEPARATE' in rows['o0']['reason']
    assert any(g['route']=='EVENT_SEPARATE' and g['occurrence_ids']==['o0']
               for g in pool['deferred_routes']['groups'])


@pytest.mark.parametrize('change', ['assertion_null','qid_object','candidate_null','redirect_null'])
def test_malformed_target_mapping_is_reasoned_pending(tmp_path,change):
    data=fixture()
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    if change=='assertion_null': target['cached_title_assertions'][0]['assertion']=None
    elif change=='qid_object': target['cached_title_assertions'][0]['assertion']['qid']={'id':'Q3593555'}
    elif change=='candidate_null': target['candidate_qids']=None
    elif change=='redirect_null': target['cached_title_assertions'][0]['assertion']['redirect_chain']=[None]
    _,rows=prepare(tmp_path,data)
    assert rows['o0']['status']=='PENDING' and rows['o0']['qid'] is None
    assert 'SOURCE_LINK_QID_EVIDENCE_MALFORMED' in rows['o0']['reason']


def test_group_cannot_borrow_another_same_name_source_occurrence(tmp_path):
    data=fixture('[[Chuuk Lagoon|Truk]] [[Another island|Truk]] Truk')
    data['source_members']=copy.deepcopy(data['groups'][0]['members'])
    first,second=data['groups'][0]['members'][:2]
    second['selected_raw_start']=first['selected_raw_start']
    second['selected_raw_end']=first['selected_raw_end']
    pool,rows=prepare(tmp_path,data)
    assert rows['o0']['qid']=='Q3593555'
    assert rows['o1']['status']=='PENDING' and rows['o1']['qid'] is None
    assert 'SOURCE_LINK_OCCURRENCE_BINDING_CONFLICT' in rows['o1']['reason']

def saved_descriptor(tmp_path, pool, qid):
    source=Path(pool['source_directory'])
    prepared=tmp_path/'prepared'
    prepared.mkdir()
    decision=dict(occurrence_id='o0',qid=qid,evidence=dict(
        method='APPROVED_UNIQUE_LITERAL_EXACT',page_id=342641,processing_revision_id=1381919641,
        source_sha256=pool['source_unit']['source_sha256'],
        source_seal_sha256=bridge.sha(source/'sealed_pending/seal.json'),
        match=dict(group_id='g',name='Truk',qid=qid)))
    (prepared/'all_groups_and_members.json').write_bytes((source/'groups.json').read_bytes())
    (prepared/'exact_decision_patch.json').write_text(json.dumps(dict(decisions=[decision])),encoding='utf8')
    (prepared/'target_resolution_evidence.json').write_text('[]',encoding='utf8')
    manifest=dict(scope=dict(page_id=342641,processing_revision_id=1381919641,
        occurrences=pool['source_unit']['retained_count']),
        output_sha256={p.name:bridge.sha(p) for p in prepared.iterdir()},
        protected_source_sha256={str(source/'sealed_pending/seal.json'):bridge.sha(source/'sealed_pending/seal.json')})
    (prepared/'manifest.json').write_text(json.dumps(manifest),encoding='utf8')
    return dict(prepared_directory=str(prepared),manifest_sha256=bridge.sha(prepared/'manifest.json')),decision


@pytest.mark.parametrize('kind',['conflict','missing_qid','agrees'])
def test_adopter_cannot_repromote_saved_literal_over_link_evidence(tmp_path,kind):
    from pipeline.stages.source.adopt_source_evidence import adopt_source_evidence
    labels={'Q3593555':'Truk','Q11613':'Truman'} if kind=='agrees' else {'Q3593555':'Chuuk Lagoon','Q11613':'Truk'}
    data=fixture(labels=labels)
    if kind=='missing_qid':
        target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
        target['candidate_qids']=[];target['cached_title_assertions']=[]
    pool,_=prepare(tmp_path,data)
    descriptor,prior=saved_descriptor(tmp_path,pool,'Q3593555' if kind=='agrees' else 'Q11613')
    before=copy.deepcopy(pool)
    adopted=adopt_source_evidence(pool,descriptor)
    output=matching.match_pool(adopted['groups'],adopted['entities'],adopted['all_occurrence_mapping'],
        adopted['protected_exact'],adopted['occurrence_holds'])
    row=next(r for r in output['results'] if r['occurrence_id']=='o0')
    assert pool==before
    if kind=='missing_qid':
        assert (row['status'],row['qid'])==('IDENTITY','Q11613')
        assert row['evidence']['method']=='APPROVED_UNIQUE_LITERAL_EXACT'
    elif kind=='agrees':
        assert row['qid']=='Q3593555'
        assert row['evidence']['method']=='VERIFIED_OCCURRENCE_WIKIPEDIA_LINK_EXACT'
    else:
        assert row['status']=='PENDING' and row['qid'] is None
    assert adopted['prior_exact_evidence']['o0']==[prior]


def test_current_redirect_without_chain_proof_is_pending(tmp_path):
    data=fixture('[[Carrier raid|Truk]]')
    assertion=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]['cached_title_assertions'][0]['assertion']
    assertion.update(qid_status='CURRENT_EXPLICIT_WIKIPEDIA_QID',canonical_target_title='Chuuk Lagoon')
    _,rows=prepare(tmp_path,data)
    assert rows['o0']['status']=='PENDING'
    assert 'SOURCE_LINK_REDIRECT_EVIDENCE_MISSING' in rows['o0']['reason']


def test_adopter_disagreeing_prior_exact_is_preserved_as_conflict(tmp_path):
    from pipeline.stages.source.adopt_source_evidence import adopt_source_evidence
    pool,_=prepare(tmp_path,fixture('[[Chuuk Lagoon|Truk]]'))
    descriptor,prior=saved_descriptor(tmp_path,pool,'Q11613')
    value=adopt_source_evidence(pool,descriptor)
    row=matching.match_pool(value['groups'],value['entities'],value['all_occurrence_mapping'],
        value['protected_exact'],value['occurrence_holds'])['results'][0]
    assert row['status']=='PENDING' and row['qid'] is None
    assert 'SOURCE_LINK_SAVED_EXACT_CONFLICT' in row['reason']
    assert value['prior_exact_evidence']['o0']==[prior]
    assert value['groups']==[dict(id='g',name='Truk')]


def test_adopter_source_hold_cannot_be_bypassed_by_new_link_exact(tmp_path):
    from pipeline.stages.source.adopt_source_evidence import adopt_source_evidence
    pool,_=prepare(tmp_path,fixture('[[Chuuk Lagoon|Truk]]'))
    groups=Path(pool['source_directory'])/'groups.json'
    path=tmp_path/'holds.json'
    path.write_text(json.dumps([dict(occurrence_id='o0',evidence=dict(
        page_id=342641,processing_revision_id=1381919641,group_id='g',source_occurrence_ids=['o0'],
        scope_hold_reasons=['KNOWN_SOURCE_UNCERTAINTY']))]),encoding='utf8')
    receipt=tmp_path/'hold_receipt.json'
    receipt.write_text(json.dumps(dict(evidence_sha256=bridge.sha(path),
        protected_source_sha256={str(groups):bridge.sha(groups)})),encoding='utf8')
    descriptor=dict(source_hold_file=str(path),source_hold_receipt=str(receipt),
        source_hold_receipt_sha256=bridge.sha(receipt),source_hold_groups=str(groups))
    value=adopt_source_evidence(pool,descriptor)
    row=matching.match_pool(value['groups'],value['entities'],value['all_occurrence_mapping'],
        value['protected_exact'],value['occurrence_holds'])['results'][0]
    assert row['status']=='PENDING' and row['qid'] is None
    assert 'KNOWN_SOURCE_UNCERTAINTY' in row['reason']
    assert value['groups']==[dict(id='g',name='Truk')]

def test_adopter_is_idempotent_with_retained_prior_exact(tmp_path):
    from pipeline.stages.source.adopt_source_evidence import adopt_source_evidence
    pool,_=prepare(tmp_path,fixture(labels={'Q3593555':'Truk','Q11613':'Truman'}))
    descriptor,_=saved_descriptor(tmp_path,pool,'Q3593555')
    first=adopt_source_evidence(pool,descriptor)
    assert adopt_source_evidence(first,descriptor)==first


@pytest.mark.parametrize('missing', ['empty', 'null_claim', 'no_candidate', 'no_assertion'])
def test_missing_link_qid_uses_existing_fuzzy_with_target_provenance(tmp_path, missing):
    data=fixture()
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    if missing=='empty':
        target['candidate_qids']=[]; target['cached_title_assertions']=[]
    elif missing=='null_claim':
        target['candidate_qids']=[]; target['cached_title_assertions'][0]['assertion']['qid']=None
    elif missing=='no_candidate': target['candidate_qids']=[]
    elif missing=='no_assertion': target['cached_title_assertions']=[]
    data['ledger']['unresolved_relevant_targets']=['Chuuk Lagoon']
    pool,rows=prepare(tmp_path,data)
    assert (rows['o0']['status'],rows['o0']['qid'])==('IDENTITY','Q11613')
    assert rows['o0']['protected_exact'] is False
    assert rows['o1']['qid']=='Q11613' and not rows['o1']['protected_exact']
    proof=pool['occurrence_link_evidence']['o0']
    assert proof['status']=='FALLBACK' and proof['qid'] is None
    assert proof['reasons']==['SOURCE_LINK_QID_MISSING']
    assert proof['evidence']['target_title']=='Chuuk Lagoon'
    assert proof['evidence']['raw_span']==[15,19]
    assert proof['evidence']['source_sha256']==data['unit']['source_sha256']
    assert pool['unresolved_targets']==['Chuuk Lagoon']
    assert 'o0' not in pool['occurrence_holds']


def test_missing_qid_preserves_existing_literal_name_match(tmp_path):
    data=fixture(labels={'Q3593555':'Chuuk Lagoon','Q11613':'Truk'})
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids']=[]; target['cached_title_assertions']=[]
    pool,rows=prepare(tmp_path,data)
    assert (rows['o0']['status'],rows['o0']['qid'])==('IDENTITY','Q11613')
    assert rows['o0']['evidence']['method']=='APPROVED_UNIQUE_LITERAL_EXACT'
    assert pool['occurrence_link_evidence']['o0']['evidence']['raw_link']=='[[Chuuk Lagoon|Truk]]'


@pytest.mark.parametrize('condition,reason',[('date','DATE_DEFERRED'),('event','EVENT_SEPARATE'),
    ('source_hold','UNAPPROVED_SOURCE_CONTEXT_SURFACE')])
def test_missing_qid_does_not_bypass_existing_obligations(tmp_path,condition,reason):
    data=fixture(typ='DATE' if condition=='date' else 'LOC',
        labels={'Q362':'Truk','Q11613':'Truman'} if condition=='event' else None)
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids']=[]; target['cached_title_assertions']=[]
    if condition=='source_hold':data['groups'][0]['members'][0]['processing_surface_status']='UNVERIFIED'
    _,rows=prepare(tmp_path,data)
    assert rows['o0']['status']=='PENDING' and rows['o0']['qid'] is None
    assert reason in rows['o0']['reason']
    assert 'SOURCE_LINK_QID_MISSING' not in rows['o0']['reason']


def test_adopter_missing_target_gap_is_evidence_not_fallback_veto(tmp_path):
    from pipeline.stages.source.adopt_source_evidence import adopt_source_evidence
    data=fixture()
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids']=[];target['cached_title_assertions']=[]
    pool,_=prepare(tmp_path,data)
    groups=Path(pool['source_directory'])/'groups.json'
    path=tmp_path/'holds.json'
    gap='VERIFIED_OCCURRENCE_IN_UNRESOLVED_SOURCE_TARGET:Chuuk Lagoon'
    path.write_text(json.dumps([dict(occurrence_id='o0',evidence=dict(
        page_id=342641,processing_revision_id=1381919641,group_id='g',source_occurrence_ids=['o0','o1'],
        scope_hold_reasons=[gap]))]),encoding='utf8')
    receipt=tmp_path/'hold_receipt.json'
    receipt.write_text(json.dumps(dict(evidence_sha256=bridge.sha(path),
        protected_source_sha256={str(groups):bridge.sha(groups)})),encoding='utf8')
    descriptor=dict(source_hold_file=str(path),source_hold_receipt=str(receipt),
        source_hold_receipt_sha256=bridge.sha(receipt),source_hold_groups=str(groups))
    value=adopt_source_evidence(pool,descriptor)
    row=matching.match_pool(value['groups'],value['entities'],value['all_occurrence_mapping'],
        value['protected_exact'],value['occurrence_holds'])['results'][0]
    assert (row['status'],row['qid'])==('IDENTITY','Q11613')
    assert not row['protected_exact']
    assert value['occurrence_link_evidence']['o0']==pool['occurrence_link_evidence']['o0']
    assert value['source_evidence_descriptor']==descriptor


@pytest.mark.parametrize('condition,reason',[
    ('disambiguation','SOURCE_LINK_QID_UNVERIFIED'),
    ('unknown_status','SOURCE_LINK_QID_UNVERIFIED'),
    ('invalid_qid','SOURCE_LINK_QID_UNVERIFIED'),
    ('section_redirect','SOURCE_LINK_QID_UNVERIFIED'),
    ('redirect_without_proof','SOURCE_LINK_REDIRECT_EVIDENCE_MISSING'),
    ('native_disambiguation','SOURCE_LINK_DISAMBIGUATION_REVIEW'),
])
def test_missing_candidates_cannot_hide_nonmissing_mapping_problem(tmp_path,condition,reason):
    data=fixture()
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids']=[]
    assertion=target['cached_title_assertions'][0]['assertion']
    if condition=='disambiguation':assertion.update(qid=None,qid_status='DISAMBIGUATION_PAGE_REVIEW')
    elif condition=='unknown_status':assertion.update(qid=None,qid_status='UNKNOWN_MAPPING')
    elif condition=='invalid_qid':assertion['qid']='Q0'
    elif condition=='section_redirect':assertion['redirect_chain']=[dict(tofragment='History')]
    elif condition=='redirect_without_proof':assertion['canonical_target_title']='Another island'
    elif condition=='native_disambiguation':data['ledger']['active_cached_candidates'][0]['cached_metadata'][0]['assertion']['native_types']=['Q4167410']
    _,rows=prepare(tmp_path,data)
    assert rows['o0']['status']=='PENDING' and rows['o0']['qid'] is None
    assert reason in rows['o0']['reason']


@pytest.mark.parametrize('status',['NO_QID','QID_LOOKUP_UNAVAILABLE','MISSING_OR_INVALID_PAGE'])
def test_explicit_missing_qid_status_continues_name_matching(tmp_path,status):
    data=fixture()
    target=data['ledger']['all_raw_targets_with_inclusion_evidence'][0]
    target['candidate_qids']=[]
    target['cached_title_assertions'][0]['assertion'].update(qid=None,qid_status=status)
    _,rows=prepare(tmp_path,data)
    assert (rows['o0']['status'],rows['o0']['qid'])==('IDENTITY','Q11613')
