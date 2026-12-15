"""Verify one existing sealed unit and expose its authoritative source view.

This adapter does not ingest a new dataset, run matching, allocate a batch, or
admit completion. Original records and decision evidence remain unchanged.
"""
import copy
import hashlib
import json
from pathlib import Path

from source_artifacts import artifact_ref, read_bytes, read_json, write_json
from support.artifact_io import content_hash

SCOPE_FIELDS = ('input_sha256', 'wiki_site', 'page_id', 'support_revision_id', 'source_sha256', 'policy_version')
GROUP_FIELDS = ('wiki_site', 'page_id', 'revision_id', 'word', 'entity_group')


def processing_record(row):
    """Existing grouping view: China -> approved full surface; raw row stays raw."""
    surface = row['processing_surface']
    start, end = row['processing_surface_start'], row['processing_surface_end']
    if row['prepared_word'] != surface or not 0 <= start < end <= len(row['prepared_text']) or row['prepared_text'][start:end] != surface:
        raise ValueError('Authoritative prepared surface differs')
    return dict(row, word_original=row['word'], word=surface)


def group_mentions(mentions):
    """Retain the original exact-key group IDs, input order and all members."""
    groups, unresolved = {}, []
    for mention in mentions:
        member = dict(mention)
        missing = [field for field in GROUP_FIELDS[:3] if member.get(field) in (None, '')]
        if missing:
            unresolved.append(dict(member=member, missing_fields=missing))
            continue
        key = tuple(member[field] for field in GROUP_FIELDS)
        if key not in groups:
            encoded = json.dumps(key, ensure_ascii=False, separators=(',', ':')).encode('utf8')
            groups[key] = dict(group_id='group_'+hashlib.sha256(encoded).hexdigest(), key=dict(zip(GROUP_FIELDS, key)), members=[])
        groups[key]['members'].append(member)
    return dict(groups=list(groups.values()), unresolved=unresolved)


def validate_unit(unit):
    """Check declared six-field membership, revisions and occurrence evidence only."""
    manifest = unit['manifest']
    expected = manifest['expected_row_indices']
    if any(type(i) is not int or i < 0 for i in expected) or len(set(expected)) != len(expected):
        raise ValueError('Expected row indices must be unique nonnegative integers')
    if type(manifest['support_revision_id']) is not int or manifest['support_revision_id'] <= 0:
        raise ValueError('Explicit positive support revision required')
    received = set()
    for shard in unit['shards']:
        if any(type(shard[k]) is not type(manifest[k]) or shard[k] != manifest[k] for k in SCOPE_FIELDS):
            raise ValueError('Shard input/source/page/revision/policy binding differs')
        if any(type(i) is not int or i < 0 for i in shard['row_indices']) or not set(shard['row_indices']) <= set(expected):
            raise ValueError('Shard contains undeclared occurrence indices')
        received.update(shard['row_indices'])
    rows = unit['occurrences']
    indices = [row['original_row_index'] for row in rows]
    ids = [row['occurrence_id'] for row in rows]
    if received != set(expected) or len(indices) != len(set(indices)) or set(indices) != set(expected) or len(ids) != len(set(ids)):
        raise ValueError('Original occurrence membership differs')
    if 'retained_count' in manifest and manifest['retained_count'] != len(rows):
        raise ValueError('Retained occurrence count differs')
    for row in rows:
        if type(row['original_row_index']) is not int or type(row['source_row_index']) is not int:
            raise ValueError('Member row index must remain an integer')
        for key in ('input_sha256', 'wiki_site', 'page_id'):
            if type(row[key]) is not type(manifest[key]) or row[key] != manifest[key]:
                raise ValueError('Member source scope differs')
        if row['source_row_index'] != row['original_row_index'] or row['processing_revision_sha256'] != manifest['source_sha256']:
            raise ValueError('Member source row/hash differs')
        if 'processing_revision_id' in manifest and (type(row['processing_revision_id']) is not type(manifest['processing_revision_id']) or row['processing_revision_id'] != manifest['processing_revision_id']):
            raise ValueError('Member processing revision differs')
    seen = set()
    for name in ('decisions', 'pending_evidence'):
        for evidence in unit[name]:
            oid = evidence['occurrence_id']
            if oid not in ids or oid in seen:
                raise ValueError('Decision/pending occurrence membership differs')
            seen.add(oid)
    if seen != set(ids):
        raise ValueError('Decision/pending inventory is incomplete')


def prepare_source(unit_ref, output_dir):
    """Adapt a pinned existing sealed-unit JSON to a source ArtifactRef (P05)."""
    unit = read_json(unit_ref)
    validate_unit(unit)
    manifest = unit['manifest']
    source = dict(path=manifest['source_path'], sha256=manifest['source_sha256'])
    read_bytes(source)
    groups = group_mentions([processing_record(row) for row in unit['occurrences']])
    if groups['unresolved']:
        raise ValueError('Source grouping attribution unresolved')
    value = dict(stage='verified_existing_source_unit', unit_ref=copy.deepcopy(unit_ref), source=source,
        unit=unit, groups=groups, adapter=artifact_ref(Path(__file__)), source_scope='DECLARED_UNIT_ONLY', completion_admitted=False)
    # Detect concurrent changes after the complete validation pass, before writing.
    read_bytes(unit_ref)
    read_bytes(source)
    return write_json(output_dir, 'source.json', value)


def project_source_units(source_refs, output_dir, *, page_index_ref=None):
    """Return pinned Mentions/Wiki Pages projections; writer/state remain elsewhere."""
    from source_projection import project_units
    import gzip
    sources = [read_json(ref) for ref in source_refs]
    for value in sources:
        validate_unit(value['unit'])
        # Preserve raw numeric/boolean types: Python equates1.0 withTrue.
        if content_hash(read_json(value['unit_ref'])) != content_hash(value['unit']):
            raise ValueError('Prepared unit payload differs from original')
        manifest = value['unit']['manifest']
        if value['source'] != dict(path=manifest['source_path'], sha256=manifest['source_sha256']):
            raise ValueError('Prepared source binding differs')
        read_bytes(value['source'])
    page_rows = None
    if page_index_ref is not None:
        raw = read_bytes(page_index_ref)
        page_rows = json.loads((gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw).decode('utf-8-sig'))
        if not isinstance(page_rows, list):
            raise ValueError('Explicit saved page index list required')
    value = project_units(sources, source_refs, page_rows, page_index_ref)
    value['adapters'] = dict(source=artifact_ref(Path(__file__)), projection=artifact_ref(Path(project_units.__code__.co_filename)),
        artifacts=artifact_ref(Path(__file__).with_name('source_artifacts.py')))
    for ref, source in zip(source_refs, sources):
        read_bytes(ref)
        read_bytes(source['unit_ref'])
        read_bytes(source['source'])
    if page_index_ref is not None:
        read_bytes(page_index_ref)
    return write_json(output_dir, 'source_units.json', value)
