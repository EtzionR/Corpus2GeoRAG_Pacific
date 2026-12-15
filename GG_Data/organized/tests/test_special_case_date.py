"""Run the approved DATE decide kernel on synthetic source-pinned inputs."""
import pytest
import special_case_date as date
import complete_special_cases as routes
from support.artifact_io import read, write
from test_special_cases import bound_matching


@pytest.mark.parametrize('kind,reason',[('other','NO_SAME_PAGE_REVISION_RESOLVED_QID'),('missing','MISSING_NATIVE_RECORD_FOR_RESOLVED_QID'),('native','UNKNOWN_APPROVED_TEMPORAL_CLASSIFICATION'),('conflict','CONFLICTING_SAME_SCOPE_QID_DECISIONS')])
def test_actual_approved_date_kernel_keeps_qid_scope_and_never_parses_text(tmp_path,kind,reason):
    scope = dict(input_sha256='i',wiki_site='enwiki',page_id=1,support_revision_id=2,processing_revision_id=2,source_sha256='raw',policy_version='policy')
    row = dict(occurrence_id='DATE-A',entity_group='DATE',Text='1945 or never',page_id=1,processing_revision_id=2,processing_revision_sha256='raw')
    decisions = [dict(occurrence_id='OTHER' if kind=='other' else 'DATE-A',qid='Q1')]
    if kind=='conflict': decisions.append(dict(occurrence_id='DATE-A',qid='Q2'))
    unit = write(tmp_path/'unit.json',dict(version='decision-v2',manifest=scope,occurrences=[row],decisions=decisions))
    native = {'Q1':dict(envelope=dict(requested_qid='Q1',entity=dict(id='Q1',lastrevid=3,claims={})),provenance={'synthetic':True})} if kind=='native' else {}
    registry = write(tmp_path/'registry.json',dict(selected_references=native))
    receipt = date.run_date_receipt(unit,registry,tmp_path/'date')
    report = read(receipt)
    outcome = read(report['artifacts'][0])[0]
    assert outcome['reason'] == reason
    assert outcome['evidence']['raw_text_parsed'] is False
    assert report['decision_version'] == 'decision-v2'
    assert report['temporal_basis'] == 'STRUCTURED_QID_WIKIDATA'
    evidence = write(tmp_path/'all_occurrence_decision_evidence.json',[dict(occurrence_id='DATE-A',reason=[])])
    matching = bound_matching(tmp_path/'matching.json',unit,evidence)
    derived = routes.prepare_special_case_inputs([unit],[matching],tmp_path/'derived')
    proof = read(routes.verify_special_case_receipts(derived,[receipt],None,tmp_path/'verification'))
    assert proof['complete'] is True
    assert proof['processor_execution_performed'] is False


def test_native_identity_mismatch_rejects_actual_date_execution(tmp_path):
    scope = dict(input_sha256='i',wiki_site='enwiki',page_id=1,support_revision_id=2,processing_revision_id=2,source_sha256='raw',policy_version='policy')
    row = dict(occurrence_id='DATE-A',entity_group='DATE',page_id=1,processing_revision_id=2,processing_revision_sha256='raw')
    unit = write(tmp_path/'unit.json',dict(version='v2',manifest=scope,occurrences=[row],decisions=[dict(occurrence_id='DATE-A',qid='Q1')]))
    registry = write(tmp_path/'registry.json',dict(selected_references={'Q1':dict(envelope=dict(requested_qid='Q1',entity=dict(id='Q2')))}))
    with pytest.raises(ValueError,match='NATIVE_QID_MISMATCH'):
        date.run_date_receipt(unit,registry,tmp_path/'date')
    assert not (tmp_path/'date').exists()


def test_registry_decoded_once_but_warm_cache_still_rejects_changed_bytes(tmp_path,monkeypatch):
    import json
    from support.artifact_io import pin
    scope=dict(input_sha256='i',wiki_site='enwiki',page_id=1,support_revision_id=2,
        processing_revision_id=2,source_sha256='raw',policy_version='policy')
    row=dict(occurrence_id='DATE-A',entity_group='DATE',page_id=1,
        processing_revision_id=2,processing_revision_sha256='raw')
    unit=write(tmp_path/'unit.json',dict(version='v2',manifest=scope,occurrences=[row],
        decisions=[dict(occurrence_id='DATE-A',qid='Q1')]))
    value=dict(selected_references={'Q1':dict(envelope=dict(requested_qid='Q1',
        entity=dict(id='Q1',lastrevid=3,claims={})))})
    registry=write(tmp_path/'registry.json',value)
    original=date.read; reads=[]
    def counted(ref):
        if ref['path']==registry['path']:reads.append(ref)
        return original(ref)
    monkeypatch.setattr(date,'read',counted)
    first=read(read(date.run_date_receipt(unit,registry,tmp_path/'one'))['artifacts'][0])
    second=read(read(date.run_date_receipt(unit,registry,tmp_path/'two'))['artifacts'][0])
    assert first==second
    assert len(reads)==1
    value['selected_references']['Q1']['envelope']['entity']['lastrevid']=4
    (tmp_path/'registry.json').write_text(json.dumps(value),encoding='utf-8')
    with pytest.raises(ValueError):date.run_date_receipt(unit,registry,tmp_path/'changed')
    updated=pin(tmp_path/'registry.json')
    third=read(read(date.run_date_receipt(unit,updated,tmp_path/'three'))['artifacts'][0])
    assert third[0]['evidence']['native_revision']==4
    assert len(reads)==2
