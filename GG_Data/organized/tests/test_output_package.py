import json
import pytest
import create_file as api
from support.artifact_io import read, write


def test_no_private_paths_and_all_required_consumer_files(model,tmp_path):
    api.create_file(model,tmp_path/'out')
    files = api.local_export_files(tmp_path/'out')
    assert {p.relative_to(tmp_path/'out').as_posix() for p in files} == {
        'graph.json','model/entities.json.gz','model/events.json.gz','model/relations.json.gz',
        'model/geography.json.gz','model/cooccurrence_support.json.gz','model/geometries.parquet','model/manifest.json'}
    assert not any('private' in p.parts for p in files)
    assert api.qa_local_export(tmp_path/'out')['files'] == 8


def test_path_leak_and_unexpected_public_file_rejected(model,tmp_path):
    api.create_file(model,tmp_path/'out')
    (tmp_path/'out/model/not-approved.json').write_text('{}')
    with pytest.raises(ValueError,match='allowlist'): api.qa_local_export(tmp_path/'out')
    (tmp_path/'out/model/not-approved.json').unlink()
    graph = json.loads((tmp_path/'out/graph.json').read_text())
    graph['nodes'][0]['private_source'] = r'C:\Users\User\private\source.txt'
    (tmp_path/'out/graph.json').write_text(json.dumps(graph))
    with pytest.raises(ValueError,match='path'): api.qa_local_export(tmp_path/'out')


def test_missing_public_file_rejected(model,tmp_path):
    api.create_file(model,tmp_path/'out')
    (tmp_path/'out/model/events.json.gz').unlink()
    with pytest.raises(ValueError): api.qa_local_export(tmp_path/'out')
