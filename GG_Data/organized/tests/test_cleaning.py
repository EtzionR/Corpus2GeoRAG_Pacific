"""Baseline category/offset equality using only isolated runtime dependencies."""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def adapter():
    assert (ROOT/'clean_text.py').is_file(), 'Cleaning adapter is not implemented'
    spec = importlib.util.spec_from_file_location('candidate_clean_text',ROOT/'clean_text.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_category_examples_offsets_and_raw_preservation():
    fixture = json.loads((ROOT/'tests/fixtures/cleaning_examples.json').read_text(encoding='utf8'))
    for case in fixture['cases']:
        value = adapter().cleaning_view(case['raw'])
        assert {key:value[key] for key in case['expected']} == case['expected']
        assert adapter().classify_span(case['raw'],case['probe']['start'],case['probe']['end']) == case['probe']['classification']
        assert len(value['cleaned_text']) == len(value['origins'])
        assert all(0 <= left <= right <= len(case['raw']) for left,right in value['origins'])


def test_frozen_helpers_have_no_original_checkout_import_fallback():
    import ast
    records=json.loads((ROOT/'support/cleaning/source_manifest.json').read_text(encoding='utf8'))
    for record in records:
        path=ROOT/record['output']
        assert hashlib.sha256(path.read_bytes()).hexdigest()==record['output_sha256']
        for node in ast.walk(ast.parse(path.read_text(encoding='utf8'))):
            if isinstance(node,ast.ImportFrom):
                assert not (node.module or '').startswith('pipeline')
            if isinstance(node,ast.Import):
                assert all(not alias.name.startswith('pipeline') for alias in node.names)


def test_prepared_text_is_pinned_and_keeps_the_original_unit(tmp_path):
    from test_source import unit_fixture,read_ref
    import source
    unit,ref=unit_fixture(tmp_path)
    prepared=source.prepare_source(ref,tmp_path/'source')
    result=adapter().prepare_text(prepared,tmp_path/'text')
    value=read_ref(result)
    assert value['source_unit']==prepared
    assert read_ref(prepared)['unit']==unit
    assert value['raw_sha256']==unit['manifest']['source_sha256']
    assert value['completion_admitted'] is False
    assert adapter().prepare_text(prepared,tmp_path/'text')==result


def test_changed_prepared_source_fails_before_output(tmp_path):
    from test_source import unit_fixture
    import source
    _,ref=unit_fixture(tmp_path)
    prepared=source.prepare_source(ref,tmp_path/'source')
    Path(prepared['path']).write_bytes(b'{}')
    with pytest.raises(ValueError,match='changed'):
        adapter().prepare_text(prepared,tmp_path/'text')
    assert not (tmp_path/'text').exists()
