"""Reviewed stage boundaries; no runner, new policies or completion admission.

For example, a verified source projection becomes two canonical model tables;
its untouched raw occurrences and missing-field report travel with the batch.
"""
import csv
import gzip
import json
from copy import deepcopy
from pathlib import Path

import source
import source_projection
import create_file
import update_data_model
from support.storage_json_v3 import digest as stream_digest
from source_artifacts import artifact_ref, read_bytes, read_json, write_json

HERE = Path(__file__).resolve().parent


def _encoded(value):
    """Compare JSON values with original bool/int/float and null/presence intact."""
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def bind_source_units(projection_ref, frontier_ref, output_dir):
    """Bind exact sealed frontier members to verified unchanged source tables.

    The frontier explicitly supplies source_unit_refs in their declared order.
    This is closure of that frontier only, never coverage of the whole corpus.
    Recompute only the small table projection, not cleaning, NER or matching.
    """
    projection, frontier = read_json(projection_ref), read_json(frontier_ref)
    expected = frontier.get('source_unit_refs')
    if not isinstance(expected,list) or len({_encoded(ref) for ref in expected}) != len(expected):
        raise ValueError('Explicit unique source_unit_refs required in frontier')
    refs = projection['source_units']
    sources = [read_json(ref) for ref in refs]
    if _encoded([value['unit_ref'] for value in sources]) != _encoded(expected):
        raise ValueError('Source projection differs from exact frontier membership')
    for value in sources:
        source.validate_unit(value['unit'])
        if _encoded(read_json(value['unit_ref'])) != _encoded(value['unit']):
            raise ValueError('Prepared source differs from pinned unit')
        manifest = value['unit']['manifest']
        if value['source'] != dict(path=manifest['source_path'],sha256=manifest['source_sha256']):
            raise ValueError('Prepared source scope differs')
        read_bytes(value['source'])
    adapters = dict(source=artifact_ref(HERE/'source.py'),projection=artifact_ref(HERE/'source_projection.py'),
                    artifacts=artifact_ref(HERE/'source_artifacts.py'))
    supplied = projection.get('adapters')
    if (not isinstance(supplied,dict) or set(supplied) != set(adapters)
            or any(supplied[name].get('sha256') != ref['sha256'] for name,ref in adapters.items())):
        raise ValueError('Unverified source projection adapter generation')
    for ref in supplied.values():
        read_bytes(ref)
    # An optional saved-index title must retain its exact source/revision join.
    indexes = {_encoded(item['page_index']):item['page_index'] for page in projection['wiki_pages']
               for item in page['reference_payload'] if 'page_index' in item}
    if len(indexes) > 1:
        raise ValueError('One exact saved page-index generation required')
    index_ref = next(iter(indexes.values()),None)
    page_rows = None
    if index_ref is not None:
        raw = read_bytes(index_ref)
        page_rows = json.loads((gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw).decode('utf-8-sig'))
    derived = source_projection.project_units(sources,refs,page_rows,index_ref)
    if _encoded(derived) != _encoded({k:v for k,v in projection.items() if k!='adapters'}):
        raise ValueError('Source projection rows or coverage differ from pinned evidence')
    tables = {'Mentions':deepcopy(projection['mentions']),'Wiki Pages':deepcopy(projection['wiki_pages'])}
    gaps = []
    with (HERE/'model_field_coverage.csv').open(encoding='utf-8-sig',newline='') as stream:
        for field in csv.DictReader(stream):
            if field['table'] not in tables:
                continue
            missing = sum(field['field'] not in row for row in tables[field['table']])
            if missing:
                gaps.append(dict(table=field['table'],field=field['field'],missing_count=missing,
                                 status='UNPOPULATED_SELECTED_SHAPE_NO_DEFAULT'))
    coverage = dict(source_scope_complete=True,scope='EXACT_DECLARED_FRONTIER_ONLY',
                    all132_fields_populated=False,field_gaps=gaps,
                    original_projection_coverage=deepcopy(projection['coverage']))
    # Recheck all inputs before writing a component admitted only to storage.
    for ref in [projection_ref,frontier_ref,*expected,*refs,*supplied.values()]:
        read_bytes(ref)
    for value in sources:
        read_bytes(value['source'])
    if index_ref is not None:
        read_bytes(index_ref)
    return write_json(output_dir,'source_units.json',dict(frontier_sha256=frontier_ref['sha256'],
        tables=tables,coverage=coverage,source_projection=projection_ref,source_units=refs,
        integration_adapter=artifact_ref(__file__),pipeline_complete=False))


def export_model(model_ref, output_dir):
    """Export only a linked committed SQLite snapshot with identical raw tables.

    D's synthetic fixture seam alone permits a JSON database placeholder. Real
    integration first verifies C's actual SQLite identity and manifest linkage.
    Rich source rows stay private; the explicit consumer projection stays intact.
    """
    snapshot = update_data_model.read_model_snapshot(model_ref)
    bundle = create_file.load_model(model_ref)
    expected = {update_data_model.TABLE_NAMES[name]:rows for name,rows in snapshot['tables'].items()}
    if stream_digest(bundle['tables']) != stream_digest(expected):
        raise ValueError('Consumer raw tables differ from committed SQLite snapshot')
    # Validation finishes before create_file loads its own model. Retaining these
    # roots would keep two complete models alive throughout export and readback.
    del snapshot,bundle,expected
    return create_file.create_file(model_ref,output_dir)
