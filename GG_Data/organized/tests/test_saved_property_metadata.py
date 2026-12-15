"""Missing catalog keys must use pinned saved evidence, never network guesses."""
import gzip
import hashlib
import json
import pytest
from support.native_catalog import saved_property_metadata


def cache(tmp_path, label='has boundary', entity_id='P4777'):
    path = tmp_path/(label.replace(' ', '_')+'.json.gz')
    with gzip.open(path, 'wt', encoding='utf-8') as stream:
        json.dump({'rows': [{'id': 'P4777', 'item': json.dumps({'id': entity_id,
            'labels': {'en': {'language': 'en', 'value': label}}})}]}, stream)
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def test_reads_exact_saved_property_and_keeps_source_pin(tmp_path):
    ref = cache(tmp_path)
    result = saved_property_metadata({'P4777'}, [ref])
    assert result['P4777']['label'] == 'has boundary'
    assert result['P4777']['sources'] == [ref]


def test_rejects_changed_source_bytes(tmp_path):
    ref = cache(tmp_path)
    ref['sha256'] = '0'*64
    with pytest.raises(ValueError, match='hash'):
        saved_property_metadata({'P4777'}, [ref])


def test_rejects_wrong_identity_and_conflicting_labels(tmp_path):
    with pytest.raises(ValueError, match='identity'):
        saved_property_metadata({'P4777'}, [cache(tmp_path, entity_id='P1')])
    with pytest.raises(ValueError, match='Conflicting'):
        saved_property_metadata({'P4777'}, [cache(tmp_path), cache(tmp_path, 'different')])


def test_missing_metadata_stops_instead_of_querying(tmp_path):
    with pytest.raises(ValueError, match='Missing saved'):
        saved_property_metadata({'P999'}, [cache(tmp_path)])


def test_historical_extension_keeps_existing_decisions_and_one_catalog_version(tmp_path, monkeypatch):
    import importlib
    from support.backend import configure
    configure(tmp_path/'backend')
    module = importlib.import_module('pipeline.shared.main.GG_Data.pipeline.relations')
    rows = module.read_csv(module.OUT/'RELATION_MAPPING_TABLE_v2.1.1.csv')
    prior = {(r['source'], r['source_predicate']): r for r in rows}
    monkeypatch.setattr(module, 'acquire_missing', lambda *a,**kw: pytest.fail('Network/query path called'))
    target = tmp_path/'extension'; target.mkdir()
    cases=[{'source_predicate':'wd:P4777','source_record_id':'Q1$example'},
           {'source_predicate':'wd:P5832','source_record_id':'Q2$example'}]
    result, directory, version, evidence = module.extend_mapping(cases, prior, target, {},
        saved_metadata={'P4777': {'label':'has boundary','sources':[cache(tmp_path)]}})
    for key, old in prior.items():
        assert all(result[key][field] == value for field,value in old.items()
            if field not in {'relation_map_version','prior_v2_reverse_policy'})
    assert {r['relation_map_version'] for r in result.values()} == {version}
    for prop in ['wd:P4777','wd:P5832']:
        added = result['Wikidata', prop]
        assert added['level2_relation_id'] == prop
        assert added['direction_to_level2'] == 'same'
        assert added['level1_family'] == 'UNRESOLVED'
    saved = {(r['source'],r['source_predicate']):r for r in module.read_csv(directory/'RELATION_MAPPING_TABLE_v2.1.2.csv')}
    assert saved == result


def test_catalog_reads_actual_count_receipt_shape(tmp_path):
    from source_artifacts import write_json, read_json
    from support.native_catalog import prepare_native_catalog
    receipt = write_json(tmp_path, 'count_receipt.json', {'projection': {'identity_counts':[], 'typed_counts':[]}})
    counts = write_json(tmp_path, 'counts.json', {'consumer_inputs': {'count_receipt':receipt}})
    registry = write_json(tmp_path, 'registry.json', {'selected_references':{}})
    result = read_json(prepare_native_catalog(counts, registry, tmp_path/'output'))
    assert result['covered_qids'] == 0
    assert result['missing_source_keys_added'] == []
