"""Golden equality never ignores scores, citations, geometry or semantic metadata."""
import copy
import hashlib
import json
from pathlib import Path
import pytest
import create_file as api

FIXTURES = Path(__file__).resolve().parents[1]/'fixtures'
# Only these technical keys are normalized, at this exact location.
TECHNICAL_GRAPH_METADATA = {'code_sha256','export_created_at'}


def semantic_graph(graph):
    result = copy.deepcopy(graph)
    for name in TECHNICAL_GRAPH_METADATA:
        result['metadata'].pop(name,None)
    return result


def test_only_predeclared_technical_metadata_may_differ(bundle):
    expected = json.loads((FIXTURES/'consumer_expected.json').read_text())
    actual = api.project_model(bundle)
    assert actual == expected
    actual['metadata']['export_created_at'] = 'technical timestamp'
    assert semantic_graph(actual) == semantic_graph(expected)
    actual['edges'][0]['strength'] = 1.0
    assert semantic_graph(actual) != semantic_graph(expected)
    actual = copy.deepcopy(expected); actual['metadata']['scope'] = 'another source population'
    assert semantic_graph(actual) != semantic_graph(expected)


def test_frozen_hashes_and_no_runtime_original_import_fallback():
    index = json.loads((FIXTURES/'index.json').read_text())
    root = FIXTURES.parent
    for record in index['sources']:
        path = root/record['copy']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == record['copy_sha256']
        assert 'pipeline.paths' not in path.read_text()
        assert 'sys.path' not in path.read_text()
    for record in index['fixtures']:
        for key, hash_key in [('path','source_sha256'),('expected','expected_sha256')]:
            assert hashlib.sha256((FIXTURES/record[key]).read_bytes()).hexdigest() == record[hash_key]
