"""Source custody and table-boundary projections; no source facts are guessed."""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def adapter():
    assert (ROOT / 'source.py').is_file(), 'Source adapter is not implemented'
    spec = importlib.util.spec_from_file_location('candidate_source', ROOT / 'source.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_ref(path, value):
    import hashlib
    data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode('utf8')
    path.write_bytes(data)
    return dict(path=str(path), sha256=hashlib.sha256(data).hexdigest())


def read_ref(ref):
    return json.loads(Path(ref['path']).read_text(encoding='utf8'))


def unit_fixture(tmp_path, *, revision=17, oid='unchanged-id', original_index=9):
    raw = write_ref(tmp_path / f'raw-{revision}.txt', b'Original [[Tokyo]] text')
    manifest = dict(input_sha256='a'*64, wiki_site='enwiki', page_id=4, support_revision_id=revision,
        processing_revision_id=revision, source_sha256=raw['sha256'], source_path=raw['path'], policy_version='approved',
        expected_row_indices=[original_index], retained_count=1)
    row = dict(occurrence_id=oid, source_row_index=original_index, original_row_index=original_index,
        wiki_site='enwiki', page_id=4, input_sha256='a'*64, processing_revision_id=revision,
        processing_revision_sha256=raw['sha256'], extraction_revision_id=None, revision_id=revision,
        word='Tokyo', entity_group='LOC', subtype=None, Text='raw Tokyo', start=4, end=9,
        score=.875, Index=10, Source='Q123', processing_surface='Tokyo', prepared_word='Tokyo',
        prepared_text='Tokyo', processing_surface_start=0, processing_surface_end=5)
    shard = {k: manifest[k] for k in ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')}
    shard['row_indices'] = [original_index]
    unit = dict(manifest=manifest, shards=[shard], occurrences=[row], decisions=[],
        pending_evidence=[dict(occurrence_id=oid, status='PENDING_MATCHING_NOT_RUN', none_decision=False)],
        version=f'original-decision-{revision}', prior_version=None)
    return unit, write_ref(tmp_path / f'unit-{revision}.json', unit)


def test_original_members_and_revision_evidence_unchanged(tmp_path):
    unit, ref = unit_fixture(tmp_path)
    before = copy.deepcopy(unit)
    prepared = adapter().prepare_source(ref, tmp_path / 'source')
    data = read_ref(prepared)
    assert data['unit'] == before
    assert data['groups']['groups'][0]['members'][0]['word_original'] == 'Tokyo'
    assert data['unit']['occurrences'][0]['extraction_revision_id'] is None
    assert read_ref(ref) == before
    assert adapter().prepare_source(ref, tmp_path / 'source') == prepared


@pytest.mark.parametrize('change', ['hash','source','missing_row','duplicate','revision','shard','surface','decisions'])
def test_rejects_changed_or_inconsistent_custody(tmp_path, change):
    unit, ref = unit_fixture(tmp_path)
    if change == 'hash':
        ref['sha256'] = '0'*64
    elif change == 'source':
        Path(unit['manifest']['source_path']).write_bytes(b'changed')
    else:
        if change == 'missing_row': unit['occurrences'] = []
        if change == 'duplicate': unit['occurrences'].append(unit['occurrences'][0])
        if change == 'revision': unit['occurrences'][0]['processing_revision_id'] = 99
        if change == 'shard': unit['shards'][0]['support_revision_id'] = 99
        if change == 'surface': unit['occurrences'][0]['processing_surface'] = 'invented'
        if change == 'decisions': unit['decisions'] = [dict(occurrence_id='not-a-member', qid='Q1')]
        ref = write_ref(Path(ref['path']), unit)
    with pytest.raises(ValueError):
        adapter().prepare_source(ref, tmp_path / 'bad')
    assert not (tmp_path / 'bad').exists()


def test_projection_preserves_raw_fields_and_does_not_infer_entity_role(tmp_path):
    unit, ref = unit_fixture(tmp_path)
    unit['decisions'] = [dict(occurrence_id='unchanged-id', qid='Q99', evidence=dict(method='PROTECTED', match_score=.4))]
    unit['pending_evidence'] = []
    ref = write_ref(Path(ref['path']), unit)
    source = adapter().prepare_source(ref, tmp_path / 'source')
    value = read_ref(adapter().project_source_units([source], tmp_path / 'projection'))
    row = value['mentions'][0]
    assert row['mention_id'] == 'unchanged-id' and row['input_row_number'] == 9
    assert row['ner_score'] == .875 and row['raw'] == unit['occurrences'][0]
    assert row['Text'] == 'raw Tokyo' and row['start'] == 4 and row['end'] == 9
    assert 'entity_id' not in row and 'entity_type' not in row
    assert row['resolution_evidence']['decisions'] == unit['decisions']
    assert 'match_score' not in row
    page = value['wiki_pages'][0]
    assert page['wiki_site'] == 'enwiki' and type(page['wiki_page_id']) is int and page['wiki_page_id'] == 4
    assert 'revision_id' not in page and 'language' not in page and 'title' not in page
    assert value['coverage']['all_fields_populated'] is False


def test_physical_page_dedup_retains_every_processing_revision(tmp_path):
    _, first = unit_fixture(tmp_path)
    _, second = unit_fixture(tmp_path, revision=18, oid='second-original', original_index=10)
    refs = [adapter().prepare_source(first, tmp_path / 'a'), adapter().prepare_source(second, tmp_path / 'b')]
    value = read_ref(adapter().project_source_units(refs, tmp_path / 'projection'))
    assert len(value['mentions']) == 2 and len(value['wiki_pages']) == 1
    assert [x['manifest']['processing_revision_id'] for x in value['wiki_pages'][0]['reference_payload']] == [17,18]
    assert all('revision_id' not in page for page in value['wiki_pages'])


def test_duplicate_occurrence_across_units_is_not_silently_deduplicated(tmp_path):
    _, first = unit_fixture(tmp_path)
    _, second = unit_fixture(tmp_path, revision=18)
    refs = [adapter().prepare_source(first, tmp_path / 'a'), adapter().prepare_source(second, tmp_path / 'b')]
    with pytest.raises(ValueError, match='Duplicate occurrence'):
        adapter().project_source_units(refs, tmp_path / 'projection')


def test_no_unproven_half_entity_fk_is_admitted(tmp_path):
    unit, ref = unit_fixture(tmp_path)
    unit['occurrences'][0]['entity_id'] = 'Q9'
    ref = write_ref(Path(ref['path']), unit)
    prepared = adapter().prepare_source(ref, tmp_path / 'source')
    with pytest.raises(ValueError, match='entity composite'):
        adapter().project_source_units([prepared], tmp_path / 'projection')


def test_projection_rechecks_manifest_source_binding(tmp_path):
    _,ref=unit_fixture(tmp_path)
    prepared=adapter().prepare_source(ref,tmp_path/'source')
    data=read_ref(prepared)
    data['source']=write_ref(tmp_path/'unrelated.txt',b'unrelated source')
    changed=write_ref(tmp_path/'changed-source.json',data)
    with pytest.raises(ValueError,match='source binding'):
        adapter().project_source_units([changed],tmp_path/'projection')


@pytest.mark.parametrize('field,value',[('original_row_index',True),('source_row_index',True),('processing_revision_id',17.0)])
def test_numeric_bindings_do_not_equate_bool_float_and_int(tmp_path,field,value):
    unit,ref=unit_fixture(tmp_path,original_index=1)
    unit['occurrences'][0][field]=value
    ref=write_ref(Path(ref['path']),unit)
    with pytest.raises(ValueError):
        adapter().prepare_source(ref,tmp_path/'source')


def test_page_title_requires_exact_saved_page_revision_and_source_join(tmp_path):
    unit,ref=unit_fixture(tmp_path)
    prepared=adapter().prepare_source(ref,tmp_path/'source')
    manifest=unit['manifest']
    index=write_ref(tmp_path/'pages.json',[dict(wiki_page_id=4,revision_id=17,
        raw_sha256=manifest['source_sha256'],raw_path=manifest['source_path'],title='Saved title',revision_timestamp='processing-time')])
    result=read_ref(adapter().project_source_units([prepared],tmp_path/'projection',page_index_ref=index))
    page=result['wiki_pages'][0]
    assert page['title']=='Saved title'
    assert 'revision_id' not in page and 'revision_timestamp' not in page
    assert page['reference_payload'][-1]['page_index_record']['revision_timestamp']=='processing-time'
    assert 'language' not in page


def test_page_index_cannot_borrow_another_revision_or_choose_conflicting_titles(tmp_path):
    unit,ref=unit_fixture(tmp_path)
    prepared=adapter().prepare_source(ref,tmp_path/'source')
    manifest=unit['manifest']
    row=dict(wiki_page_id=4,revision_id=18,raw_sha256=manifest['source_sha256'],raw_path=manifest['source_path'],title='Wrong revision')
    index=write_ref(tmp_path/'wrong-pages.json',[row])
    with pytest.raises(ValueError,match='page index'):
        adapter().project_source_units([prepared],tmp_path/'wrong',page_index_ref=index)
    row['revision_id']=17
    index=write_ref(tmp_path/'conflict-pages.json',[row,dict(row,title='Conflicting title')])
    with pytest.raises(ValueError,match='page index'):
        adapter().project_source_units([prepared],tmp_path/'conflict',page_index_ref=index)


def test_source_outputs_pin_the_actual_generating_code(tmp_path):
    import hashlib
    _,ref=unit_fixture(tmp_path)
    prepared=adapter().prepare_source(ref,tmp_path/'source')
    expected=hashlib.sha256((ROOT/'source.py').read_bytes()).hexdigest()
    assert read_ref(prepared).get('adapter',{}).get('sha256')==expected
    result=read_ref(adapter().project_source_units([prepared],tmp_path/'projection'))
    assert result.get('adapters',{}).get('source',{}).get('sha256')==expected


@pytest.mark.parametrize('field',['raw_score','manifest_count','decision_evidence'])
def test_source_projection_rejects_rehashed_python_equal_type_drift(tmp_path,field):
    from support.artifact_io import content_hash
    unit,ref=unit_fixture(tmp_path,original_index=1)
    unit['occurrences'][0]['score']=1.0
    unit['decisions']=[dict(occurrence_id='unchanged-id',qid='Q9',evidence=dict(confidence=1.0))]
    unit['pending_evidence']=[]
    ref=write_ref(Path(ref['path']),unit)
    prepared=adapter().prepare_source(ref,tmp_path/'source')
    data=read_ref(prepared)
    if field=='raw_score':data['unit']['occurrences'][0]['score']=True
    elif field=='manifest_count':data['unit']['manifest']['retained_count']=True
    else:data['unit']['decisions'][0]['evidence']['confidence']=True
    assert data['unit']==unit and content_hash(data['unit'])!=content_hash(unit)
    forged=write_ref(tmp_path/'rehashed-source.json',data)
    with pytest.raises(ValueError,match='original'):
        adapter().project_source_units([forged],tmp_path/'projection')
    assert not (tmp_path/'projection').exists()
