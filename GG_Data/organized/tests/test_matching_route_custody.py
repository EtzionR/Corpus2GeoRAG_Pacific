"""Matching evidence cannot suppress another active unit's required routes."""
import json
from pathlib import Path
import pytest
import complete_special_cases as api
from support.artifact_io import write,read,content_hash,pin


def unit_and_matching(folder,page,oid,reason,*,version='active-v2'):
    folder.mkdir()
    scope=dict(input_sha256='a'*64,wiki_site='enwiki',page_id=page,support_revision_id=17,
               source_sha256='b'*64,policy_version='fixture-policy')
    unit=dict(version=version,manifest=scope,occurrences=[dict(occurrence_id=oid,entity_group='MISC')])
    ref=write(folder/'unit.json',unit)
    evidence=write(folder/'all_occurrence_decision_evidence.json',[dict(occurrence_id=oid,reason=reason)])
    matching=write(folder/'matching.json',dict(unit_ref=ref,source_scope=scope,decision_version=version,
        input_occurrences_sha256=content_hash(unit['occurrences']),policy_verification=evidence))
    return ref,matching


def test_unrelated_matching_cannot_suppress_event_route(tmp_path):
    unit,correct=unit_and_matching(tmp_path/'correct',1,'event-required',['EVENT_REQUIRED'])
    _,wrong=unit_and_matching(tmp_path/'wrong',2,'another-unit',[])
    good=api.prepare_special_case_inputs([unit],[correct],tmp_path/'good')
    assert read(good)['units'][0]['required_routes']=={'event_route':['event-required']}
    with pytest.raises(ValueError,match='Matching'):
        api.prepare_special_case_inputs([unit],[wrong],tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('field,value',[('decision_version','stale-v1'),('decision_version',None),
    ('source_scope',{}),('input_occurrences_sha256','0'*64),('unit_ref',None)])
def test_matching_custody_must_bind_exact_active_unit(tmp_path,field,value):
    unit,matching=unit_and_matching(tmp_path/'source',1,'event-required',['EVENT_REQUIRED'])
    receipt=read(matching);receipt[field]=value
    matching=write(tmp_path/'changed-matching.json',receipt)
    with pytest.raises(ValueError,match='Matching'):
        api.prepare_special_case_inputs([unit],[matching],tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


def test_verifier_rechecks_custody_after_frontier_rehash(tmp_path):
    unit,correct=unit_and_matching(tmp_path/'correct',1,'event-required',['EVENT_REQUIRED'])
    _,wrong=unit_and_matching(tmp_path/'wrong',2,'another-unit',[])
    inputs=api.prepare_special_case_inputs([unit],[correct],tmp_path/'inputs')
    payload=read(inputs);entry=payload['units'][0]
    entry.update(matching=wrong,routing_evidence=read(wrong)['policy_verification'],required_routes={})
    inputs=write(tmp_path/'rehash-inputs.json',payload)
    with pytest.raises(ValueError,match='Matching'):
        api.verify_special_case_receipts(inputs,[],None,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('records',[[],[dict(occurrence_id='foreign',reason=[])],
    [dict(occurrence_id='event-required',reason='EVENT_REQUIRED')]])
def test_routing_rows_cannot_omit_members_or_hide_reason_type(tmp_path,records):
    unit,matching=unit_and_matching(tmp_path/'source',1,'event-required',['EVENT_REQUIRED'])
    payload=read(matching)
    original=payload['policy_verification']
    # Rehashing a self-consistent matching receipt is still subject to its exact
    # unit membership and routing-field contract.
    Path(original['path']).write_text(json.dumps(records))
    payload['policy_verification']=pin(original['path'])
    matching=write(tmp_path/'changed.json',payload)
    with pytest.raises(ValueError,match='Matching'):
        api.prepare_special_case_inputs([unit],[matching],tmp_path/'bad')
    assert not (tmp_path/'bad').exists()
