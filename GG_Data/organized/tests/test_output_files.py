import copy
import gzip
import json
import pytest
import create_file as api
from support.artifact_io import read, write


def test_all_files_use_one_version_batch_and_geometry_hash(model, tmp_path):
    receipt = read(api.create_file(model, tmp_path/'out'))
    manifest = read(receipt['manifest'])
    assert manifest['data_version'] == model['data_version']
    assert manifest['batch_no'] == 0
    assert manifest['outputs']['geometries.parquet'] == model['geometry']['sha256']
    with gzip.open(tmp_path/'out/model/entities.json.gz','rt') as stream:
        rows = json.load(stream)
    assert [r['entity_id'] for r in rows] == ['Q1','Q1','Q2','Q3','Q4']
    assert read(receipt['private_tables'])['mentions'][0]['mention_id'] == 'saved-id'


def test_export_retry_returns_same_batch_without_mutation(model,tmp_path):
    first = read(api.create_file(model,tmp_path/'out'))
    second = read(api.create_file(model,tmp_path/'out'))
    assert first == second
    assert second['batch_no'] == 0
    changed = copy.deepcopy(model); changed['batch_no'] = 1
    with pytest.raises(ValueError): api.create_file(changed,tmp_path/'out')


def test_hash_mismatch_and_incomplete_special_cases_block_output(model,tmp_path):
    changed = copy.deepcopy(model); changed['geometry']['sha256'] = '0'*64
    with pytest.raises(ValueError,match='HASH'): api.create_file(changed,tmp_path/'bad-pin')
    assert not (tmp_path/'bad-pin').exists()
    manifest = read(model['manifest']); bundle = read(manifest['consumer_export'])
    bundle['special_cases'] = write(tmp_path/'incomplete.json',dict(complete=False))
    manifest['consumer_export'] = write(tmp_path/'changed-bundle.json',bundle)
    changed = copy.deepcopy(model); changed['manifest'] = write(tmp_path/'changed-manifest.json',manifest)
    with pytest.raises(ValueError,match='special'): api.create_file(changed,tmp_path/'not-run')
    assert not (tmp_path/'not-run').exists()


def test_tampered_replay_file_is_rejected(model,tmp_path):
    api.create_file(model,tmp_path/'out')
    (tmp_path/'out/graph.json').write_text('{}')
    with pytest.raises(ValueError,match='HASH'): api.create_file(model,tmp_path/'out')


def test_failed_readback_has_no_ready_output_and_retry_keeps_batch(model,tmp_path,monkeypatch):
    original = api.qa_created_files
    def fail(*args):
        raise OSError('injected readback interruption')
    monkeypatch.setattr(api,'qa_created_files',fail)
    with pytest.raises(OSError): api.create_file(model,tmp_path/'out')
    assert not (tmp_path/'out').exists()
    monkeypatch.setattr(api,'qa_created_files',original)
    receipt = read(api.create_file(model,tmp_path/'out'))
    assert receipt['batch_no'] == 0
    assert receipt['readback_verified'] is True


def test_replay_checks_public_allowlist_again(model,tmp_path):
    api.create_file(model,tmp_path/'out')
    (tmp_path/'out/model/leak.json').write_text('{}')
    with pytest.raises(ValueError,match='allowlist'): api.create_file(model,tmp_path/'out')


def test_inactive_native_assertions_are_private_only(model,tmp_path):
    manifest = read(model['manifest']); bundle = read(manifest['consumer_export'])
    bundle['tables']['relations'].append(dict(bundle['tables']['relations'][0],observation_id='outside',subject_entity_id='Q5'))
    manifest['consumer_export'] = write(tmp_path/'raw-outside-bundle.json',bundle)
    model['manifest'] = write(tmp_path/'raw-outside-manifest.json',manifest)
    receipt = read(api.create_file(model,tmp_path/'out'))
    with gzip.open(tmp_path/'out/model/relations.json.gz','rt') as stream: rows = json.load(stream)
    assert [r['observation_id'] for r in rows] == ['native-one']
    assert len(read(receipt['private_tables'])['relations']) == 2


def test_cooccurrence_sidecar_keeps_current_consumer_support(model,tmp_path):
    api.create_file(model,tmp_path/'out')
    with gzip.open(tmp_path/'out/model/cooccurrence_support.json.gz','rt') as stream:
        rows = json.load(stream)
    assert [r['id'] for r in rows] == ['co-a','co-b']
    assert [r['directional_strength'] for r in rows] == [0.5,1.0]
