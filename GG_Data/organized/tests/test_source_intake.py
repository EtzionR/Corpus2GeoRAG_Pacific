"""Intake may preserve or report evidence; it must never invent a CPU admission."""
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

ROOT = Path(__file__).resolve().parents[1]


def adapter():
    path = ROOT / 'source_intake.py'
    assert path.exists(), 'Corpus intake is not implemented'
    spec = importlib.util.spec_from_file_location('source_intake', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ref(path):
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def raw(qid, word='Tokyo', score=.875):
    return dict(entity_group='LOC', score=score, word=word, start=0, end=len(word),
                Source=qid, Index=3, Text=word, subtype=None)


def parquet(path, rows):
    pq.write_table(pa.Table.from_pylist(rows), path, row_group_size=2)
    return ref(path)


def prior(tmp_path, rows):
    text = tmp_path / 'source.txt'
    text.write_text('Tokyo', encoding='utf8')
    source = ref(text)
    bindings = []
    values = []
    for i, (value, page) in enumerate(rows):
        values.append(dict(value, source_row_index=i, input_sha256='a'*64,
                           wiki_site='enwiki', page_id=page, processing_revision_id=17,
                           processing_revision_sha256=source['sha256']))
        bindings.append(dict(input_sha256='a'*64, wiki_site='enwiki', page_id=page,
                             processing_revision_id=17, support_revision_id=17,
                             source_sha256=source['sha256'], source_path=source['path'],
                             policy_version='approved', expected_row_indices=[i],
                             seal_status='SEALED_DECLARED_RETAINED_SCOPE'))
    records = parquet(tmp_path / 'prior.parquet', values)
    units = tmp_path / 'units.jsonl.gz'
    with gzip.open(units, 'wt', encoding='utf8') as f:
        for value in bindings:
            f.write(json.dumps(value)+'\n')
    seal = tmp_path / 'seal.json'
    seal.write_text(json.dumps(dict(seal_status='SEALED_DECLARED_RETAINED_SCOPE',
        retained_parquet_sha256=records['sha256'], sealed_units_sha256=ref(units)['sha256'])))
    return dict(retained=records, units=ref(units), seal=ref(seal))


def test_sampling_preserves_physical_rows_and_never_labels_source_groups_cpu_units(tmp_path):
    rows = [raw('Q3'), raw('Q1'), raw('Q2'), raw('Q1', 'Osaka'), raw('Q3', 'Kyoto')]
    source = parquet(tmp_path / 'v3.parquet', rows)
    before = Path(source['path']).read_bytes()
    first = adapter().prepare_intake(source, tmp_path / 'one', source_count=2, seed='frozen')
    second = adapter().prepare_intake(source, tmp_path / 'two', source_count=2, seed='frozen')
    assert first['sample']['sources'] == second['sample']['sources']
    selected = first['sample']['sources']
    expected = [dict(row, source_row_index=i) for i, row in enumerate(rows) if row['Source'] in selected]
    assert pq.read_table(first['sample']['rows']['path']).to_pylist() == expected
    assert first['rows'] == 5 and first['source_groups'] == 3
    assert first['sample']['kind'] == 'SOURCE_GROUPS_NOT_CPU_UNITS'
    assert first['cpu_units_admitted'] == 0 and first['runner_plan_created'] is False
    assert first['mapping_counts']['NO_VERIFIED_PRIOR_RECORD'] == len(expected)
    assert Path(source['path']).read_bytes() == before


def test_wrong_input_hash_fails_without_creating_output(tmp_path):
    source = parquet(tmp_path / 'v3.parquet', [raw('Q1')])
    source['sha256'] = '0'*64
    with pytest.raises(ValueError, match='hash'):
        adapter().prepare_intake(source, tmp_path / 'out', source_count=1)
    assert not (tmp_path / 'out').exists()


def test_exact_prior_membership_distinguishes_unique_ambiguous_and_changed_ner(tmp_path):
    source = parquet(tmp_path / 'v3.parquet', [raw('Q1'), raw('Q2'), raw('Q3', score=.5)])
    evidence = prior(tmp_path, [(raw('Q1'), 10), (raw('Q2'), 20), (raw('Q2'), 21), (raw('Q3'), 30)])
    result = adapter().prepare_intake(source, tmp_path / 'out', source_count=3, prior=evidence)
    mappings = [json.loads(line) for line in Path(result['mapping']['path']).read_text().splitlines()]
    assert [row['status'] for row in mappings] == [
        'EXACT_PRIOR_PROCESSING_EVIDENCE', 'AMBIGUOUS_PRIOR_PROCESSING_EVIDENCE', 'NO_VERIFIED_PRIOR_RECORD']
    assert mappings[0]['candidate_scopes'][0]['page_id'] == 10
    assert mappings[0]['candidate_scopes'][0]['input_sha256'] == source['sha256']
    assert mappings[0]['prior_row_indices'] == [0]
    assert 'extraction_revision_id' not in mappings[0]['candidate_scopes'][0]
    assert result['cpu_units_admitted'] == 0 and result['runner_plan_created'] is False


def test_prior_table_must_match_its_seal(tmp_path):
    source = parquet(tmp_path / 'v3.parquet', [raw('Q1')])
    evidence = prior(tmp_path, [(raw('Q1'), 10)])
    evidence['retained'] = parquet(tmp_path / 'different.parquet', [raw('Q1')])
    with pytest.raises(ValueError, match='seal'):
        adapter().prepare_intake(source, tmp_path / 'out', source_count=1, prior=evidence)
    assert not (tmp_path / 'out').exists()


def test_boolean_membership_index_cannot_impersonate_original_row_zero(tmp_path):
    source = parquet(tmp_path / 'v3.parquet', [raw('Q1')])
    evidence = prior(tmp_path, [(raw('Q1'), 10)])
    path = Path(evidence['units']['path'])
    with gzip.open(path, 'rt') as stream:
        unit = json.loads(next(stream))
    unit['expected_row_indices'] = [False]
    with gzip.open(path, 'wt') as stream:
        stream.write(json.dumps(unit)+'\n')
    evidence['units'] = ref(path)
    seal_path = Path(evidence['seal']['path'])
    seal = json.loads(seal_path.read_text())
    seal['sealed_units_sha256'] = evidence['units']['sha256']
    seal_path.write_text(json.dumps(seal))
    evidence['seal'] = ref(seal_path)
    with pytest.raises(ValueError, match='index'):
        adapter().prepare_intake(source, tmp_path / 'out', source_count=1, prior=evidence)
    assert not (tmp_path / 'out').exists()
