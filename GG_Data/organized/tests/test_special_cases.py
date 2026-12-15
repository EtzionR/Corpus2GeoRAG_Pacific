"""Missing execution must never become completion; unresolved can be terminal."""
import hashlib
import json
from pathlib import Path
import pytest
import complete_special_cases as api
from support.artifact_io import read,content_hash


def save(path, value):
    path.write_text(json.dumps(value, sort_keys=True, separators=(',', ':')), encoding='utf-8')
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def bound_matching(path, unit_ref, routing):
    """Synthetic admitted matching custody; production must supply verified refs."""
    unit=read(unit_ref)
    return save(path,dict(unit_ref=unit_ref,source_scope={key:unit['manifest'][key] for key in api.SCOPE_FIELDS},decision_version=unit['version'],
        input_occurrences_sha256=content_hash(sorted(unit['occurrences'],key=lambda row:row['occurrence_id'])),
        policy_verification=routing))


def route_inputs(tmp_path):
    scope = dict(input_sha256='input', wiki_site='enwiki', page_id=123, support_revision_id=456, source_sha256='raw', policy_version='policy')
    unit = dict(version='decision-v1', manifest=scope, occurrences=[dict(occurrence_id='date-one', entity_group='DATE')])
    unit_ref = save(tmp_path/'unit.json', unit)
    routing = save(tmp_path/'all_occurrence_decision_evidence.json', [dict(occurrence_id='date-one',reason=[])])
    matching = bound_matching(tmp_path/'matching.json',unit_ref,routing)
    frontier = api.prepare_special_case_inputs([unit_ref],[matching],tmp_path/'derived')
    processor = save(tmp_path/'processor.json', {'fixture': 'processor bytes'})
    artifact = save(tmp_path/'route-output.json', {'fixture': 'persisted output'})
    receipt = dict(route='date_route',decision_version='decision-v1', source_scope=scope,
        input_occurrences_sha256=hashlib.sha256(json.dumps(unit['occurrences'],sort_keys=True,separators=(',', ':')).encode()).hexdigest(),
        status='COMPLETED_UNRESOLVED', execution='EXECUTED', temporal_basis='STRUCTURED_QID_WIKIDATA',
        outcomes=[dict(occurrence_id='date-one',status='UNRESOLVED',method='structured_native_QID',reason='NO_SAME_SCOPE_QID')],
        processor=processor, artifacts=[artifact])
    return frontier, receipt


def test_completed_unresolved_is_terminal_and_not_run_is_not(tmp_path):
    frontier, receipt = route_inputs(tmp_path)
    missing = read(api.verify_special_case_receipts(frontier, [], None, tmp_path/'missing'))
    assert missing['complete'] is False
    assert missing['units'][0]['missing']['date_route']['status'] == 'NOT_RUN'
    route = save(tmp_path/'receipt.json', receipt)
    complete = read(api.verify_special_case_receipts(frontier, [route], None, tmp_path/'complete'))
    assert complete['complete'] is True
    assert complete['consumer_completion_admitted'] is False


@pytest.mark.parametrize('change', ['raw_date','scope','missing_outcome','missing_artifact','partial'])
def test_invalid_route_never_certifies_completion(tmp_path, change):
    frontier, receipt = route_inputs(tmp_path)
    if change == 'raw_date': receipt['temporal_basis'] = 'RAW_DATE_PARSER'
    if change == 'scope': receipt['source_scope']['page_id'] = 999
    if change == 'missing_outcome': receipt['outcomes'] = []
    if change == 'missing_artifact': receipt['artifacts'] = []
    if change == 'partial': receipt['does_not_certify_full_process_completion'] = True
    route = save(tmp_path/'receipt.json', receipt)
    if change in {'scope','missing_artifact'}:
        with pytest.raises(ValueError): api.verify_special_case_receipts(frontier, [route], None, tmp_path/'out')
    else:
        result = read(api.verify_special_case_receipts(frontier, [route], None, tmp_path/'out'))
        assert result['complete'] is False


def test_duplicate_receipts_are_not_silently_chosen(tmp_path):
    frontier, receipt = route_inputs(tmp_path)
    route = save(tmp_path/'receipt.json', receipt)
    with pytest.raises(ValueError, match='Duplicate'):
        api.verify_special_case_receipts(frontier, [route, route], None, tmp_path/'out')


def test_one_missing_route_does_not_borrow_another_units_receipt(tmp_path):
    frontier, receipt = route_inputs(tmp_path)
    first = json.loads(Path(frontier['path']).read_text())
    second_unit = json.loads(Path(first['units'][0]['unit']['path']).read_text())
    second_unit['manifest']['page_id'] = 999
    second_unit['occurrences'][0]['occurrence_id'] = 'date-two'
    second_ref = save(tmp_path/'second-unit.json',second_unit)
    second_folder=tmp_path/'second';second_folder.mkdir()
    routing=save(second_folder/'all_occurrence_decision_evidence.json',[dict(occurrence_id='date-two',reason=[])])
    matching=bound_matching(second_folder/'matching.json',second_ref,routing)
    first_entry=first['units'][0]
    frontier=api.prepare_special_case_inputs([first_entry['unit'],second_ref],[first_entry['matching'],matching],tmp_path/'two-derived')
    route = save(tmp_path/'receipt.json',receipt)
    result = read(api.verify_special_case_receipts(frontier,[route],None,tmp_path/'two-unit-out'))
    assert result['complete'] is False
    assert result['units'][0]['complete'] is True
    assert result['units'][1]['missing']['date_route']['status'] == 'NOT_RUN'
