"""Exercise the actual D verifier against the frozen decision-version guard."""
import json
from pathlib import Path
import pytest
import complete_special_cases as api
from support.artifact_io import read, write
from test_special_cases import route_inputs, save, bound_matching


@pytest.mark.parametrize('version',['old-decision',None,1])
def test_actual_verifier_rejects_stale_or_missing_route_decision(tmp_path,version):
    frontier, receipt = route_inputs(tmp_path)
    receipt['decision_version'] = version
    route = save(tmp_path/'receipt.json',receipt)
    with pytest.raises(ValueError,match='decision version'):
        api.verify_special_case_receipts(frontier,[route],None,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_required_routes_are_derived_not_trusted_from_supplied_list(tmp_path):
    inputs, receipt = route_inputs(tmp_path)
    derived = read(inputs)
    derived['units'][0]['required_routes'] = {}
    tampered = write(tmp_path/'empty-requirements.json',derived)
    with pytest.raises(ValueError,match='Required route'):
        api.verify_special_case_receipts(tampered,[],None,tmp_path/'out')


def test_same_version_missing_execution_still_returns_not_run(tmp_path):
    inputs,_ = route_inputs(tmp_path)
    result = api.verify_special_case_receipts(inputs,[],None,tmp_path/'out')
    assert set(result) == {'path','sha256'}
    report = read(result)
    assert report['complete'] is False
    assert report['processor_execution_performed'] is False


def test_frozen_rule_derives_date_event_context_and_missing_stays_visible(tmp_path):
    source,_ = route_inputs(tmp_path)
    entry = read(source)['units'][0]
    unit = read(entry['unit'])
    unit['occurrences'].extend([dict(occurrence_id='event-one',entity_group='MISC'),dict(occurrence_id='context-one',entity_group='PER')])
    unit_ref = write(tmp_path/'all-routes-unit.json',unit)
    folder = tmp_path/'routing'; folder.mkdir()
    evidence = write(folder/'all_occurrence_decision_evidence.json',[
        dict(occurrence_id='date-one',reason=[]),
        dict(occurrence_id='event-one',reason=['EVENT_SEPARATE']),
        dict(occurrence_id='context-one',reason=['PENDING_NO_VERIFIED_CONTEXT'])])
    matching = bound_matching(folder/'matching.json',unit_ref,evidence)
    derived = api.prepare_special_case_inputs([unit_ref],[matching],tmp_path/'all-derived')
    assert read(derived)['units'][0]['required_routes'] == {'date_route':['date-one'],'event_route':['event-one'],'context_route':['context-one']}
    report = read(api.verify_special_case_receipts(derived,[],None,tmp_path/'missing'))
    assert report['complete'] is False
    assert {r['status'] for r in report['units'][0]['missing'].values()} == {'NOT_RUN'}


def test_changed_required_routing_evidence_is_rejected(tmp_path):
    inputs,_ = route_inputs(tmp_path)
    evidence = read(inputs)['units'][0]['routing_evidence']
    Path(evidence['path']).write_text('[] ')
    with pytest.raises(ValueError,match='HASH'):
        api.verify_special_case_receipts(inputs,[],None,tmp_path/'out')
