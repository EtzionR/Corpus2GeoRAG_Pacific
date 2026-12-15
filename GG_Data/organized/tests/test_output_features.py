import copy
import json
import geopandas as gpd
import pytest
from shapely.geometry import shape
import create_file as api
from support.citations import source_for, deduplicate, attach_sources


def evidence():
    manifest = dict(page_id=123,wiki_site='enwiki',processing_revision_id=456,source_sha256='abc')
    row = dict(occurrence_id='one',page_id=123,wiki_site='enwiki',processing_revision_id=456,processing_revision_sha256='abc',extraction_revision_id=None,Text='Alpha visited Beta.',start=0,end=5,processing_surface='Alpha',selected_raw_start=0,selected_raw_end=5,source_position_role='VERIFIED_ORIGINAL_CONTAINING_PLACEMENT')
    return row, manifest, 'Alpha visited Beta.'


def test_citations_preserved_and_inline_wkb_equals_parquet(model, tmp_path):
    receipt = read(api.create_file(model, tmp_path/'out'))
    graph = json.loads((tmp_path/'out/graph.json').read_text())
    frame = gpd.read_parquet(tmp_path/'out/model/geometries.parquet')
    node = next(n for n in graph['nodes'] if n['type'] == 'location')
    assert shape(node['geometry']).wkb == frame.geometry.iloc[0].wkb
    assert receipt['readback_verified'] is True


def test_unknown_extraction_revision_is_not_inferred():
    row, manifest, raw = evidence()
    source = source_for(row,manifest,raw)
    assert source['extraction_revision_id'] is None
    assert source['text'] == row['Text']
    assert source['position']['original_extraction_position_proven'] is False
    assert source['position']['retained_text_raw_span'] == [0,len(raw)]


def test_representative_and_unmapped_quote_stay_explicit():
    row, manifest, raw = evidence()
    row['source_position_role'] = 'DETERMINISTIC_REPRESENTATIVE_NOT_PROVEN_ORIGINAL'
    row['Text'] = 'Retained old wording'
    source = source_for(row,manifest,raw)
    assert source['position']['representative'] is True
    assert source['position']['retained_text_raw_span'] is None
    assert not source['position']['original_extraction_position_proven']


def test_distinct_positions_and_all_occurrences_survive_deduplication():
    row, manifest, raw = evidence()
    first = source_for(row,manifest,raw)
    second = copy.deepcopy(first); second['occurrence_id'] = 'two'
    third = copy.deepcopy(first); third['occurrence_id'] = 'three'; third['position']['raw_anchor_span'] = [20,25]
    result = deduplicate([first,second,third])
    assert len(result) == 2
    assert result[0]['occurrence_ids'] == ['one','two']


def test_citations_are_additive_and_input_unchanged(bundle):
    graph = api.project_model(bundle); before = copy.deepcopy(graph)
    row, manifest, raw = evidence(); source = source_for(row,manifest,raw)
    enriched = attach_sources(graph,{'Q1::LOC':[source]})
    assert graph == before
    assert enriched['edges'] == graph['edges']
    assert enriched['nodes'][0]['sources'][0]['text'] == raw


@pytest.mark.parametrize('key,value',[('page_id',999),('processing_revision_id',999),('wiki_site','bad')])
def test_citation_scope_mismatch_is_rejected(key,value):
    row, manifest, raw = evidence(); row[key] = value
    with pytest.raises(ValueError): source_for(row,manifest,raw)

from support.artifact_io import read
