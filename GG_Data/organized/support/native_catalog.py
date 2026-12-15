"""Offline property labels from exact pinned historical BigQuery cache files."""
import gzip
import hashlib
import json
from pathlib import Path


def saved_property_metadata(properties, sources):
    """Keep native IDs; reject ambiguous names, changed bytes or missing evidence."""
    result = {}
    for ref in sources:
        path = Path(ref['path'])
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != ref['sha256']:
                raise ValueError('Property source hash differs')
        with gzip.open(path, 'rt', encoding='utf-8') as stream:
            rows = json.load(stream)['rows']
        for row in rows:
            prop = row.get('id')
            if prop not in properties:
                continue
            entity = json.loads(row['item'].rstrip(',\n\r '))
            if entity.get('id') != prop:
                raise ValueError('Property source identity differs')
            label = entity.get('labels', {}).get('en', {}).get('value')
            if not label:
                continue
            metadata = dict(label=label, description=entity.get('descriptions', {}).get('en', {}).get('value', ''))
            if prop in result:
                if result[prop]['label'] != label:
                    raise ValueError('Conflicting saved native property labels: '+prop)
                result[prop]['sources'].append(ref)
            else:
                result[prop] = dict(**metadata, sources=[ref])
    if properties - result.keys():
        raise ValueError('Missing saved property metadata: '+str(sorted(properties-result.keys())))
    return result


def prepare_native_catalog(counts_ref, registry_ref, output):
    """Create one coherent historical extension for Event and ordinary producers."""
    from support.backend import configure
    from source_artifacts import read_json, artifact_ref, write_json
    module = configure(Path(output).parent)['ordinary']
    from pipeline.shared.main.GG_Data.pipeline.relations import extend_mapping, read_csv, OUT
    counts = read_json(counts_ref)
    counts = read_json(counts['consumer_inputs']['count_receipt'])['projection']
    registry = read_json(registry_ref)
    available = {r['qid'] for r in counts['identity_counts']} & registry['selected_references'].keys()
    entities = []; usable = set(); quarantine = []
    for row in counts['typed_counts']:
        q = row['qid']
        if q not in available: continue
        selected = registry['selected_references'][q]; raw = selected['envelope']['entity']
        if raw.get('id') != q: raise ValueError('Catalog source identity differs')
        try: name = module.choose_name(q, raw, {}, [])['value']
        except ValueError:
            quarantine.append(q); continue
        usable.add(q)
        entities.append(dict(entity_id=q,type=row['entity_group'],name=name,aliases=[],
            raw_reference=dict(full=selected['envelope']),sources=[selected['provenance']]))
    mapping = OUT/'RELATION_MAPPING_TABLE_v2.1.1.csv'
    directions = OUT/'RELATION_DIRECTION_LOOKUP_v2.1.1.csv'
    prior = {(r['source'], r['source_predicate']):r for r in read_csv(mapping)}
    retained, excluded, scan_counts = module.scan(entities, usable, prior)
    missing = {r['source_predicate'] for r in retained if ('Wikidata',r['source_predicate']) not in prior}
    needed = {p.removeprefix('wd:') for p in missing if not any(r['level2_relation_id']==p and r['level2_relation_label'] for r in prior.values())}
    sources = [artifact_ref(p) for p in sorted((OUT.parent/'pipeline/outputs/wikidata_property_cache').glob('*.json.gz'))] if needed else []
    metadata = saved_property_metadata(needed, sources)
    Path(output).mkdir(parents=True, exist_ok=True)
    rules, directory, version, evidence = extend_mapping(retained, prior, Path(output), {}, saved_metadata=metadata)
    if missing:
        mapping = directory/'RELATION_MAPPING_TABLE_v2.1.2.csv'
        directions = directory/'RELATION_DIRECTION_LOOKUP_v2.1.2.csv'
    result = dict(mapping=artifact_ref(mapping),directions=artifact_ref(directions),
        saved_property_sources=sources,extension_version=version,
        missing_source_keys_added=sorted(missing),covered_qids=len(usable),
        scan_counts=dict(scan_counts),excluded_statements=len(excluded),name_quarantine=sorted(set(quarantine)),
        prior_mapping=artifact_ref(OUT/'RELATION_MAPPING_TABLE_v2.1.1.csv'),
        historical_policy='S2T8_NATIVE_IDENTIFIER_PRESERVATION_NO_LEVEL1_INFERENCE',network_requests=0)
    if missing: result['evidence'] = artifact_ref(directory/'native_mapping_evidence.json')
    return write_json(output, 'catalog.json', result)
