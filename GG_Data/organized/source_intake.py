"""Preserve NER corpus rows, select reproducible groups, and report proven mappings.

This preparation boundary creates no CPU unit, decision, runner plan or dataset.
Source QIDs and paragraph Index values are never treated as page/revision IDs.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil

import pyarrow as pa
import pyarrow.parquet as pq

from source_artifacts import artifact_ref, read_json, write_json

RAW_FIELDS = ('entity_group', 'score', 'word', 'start', 'end', 'Source', 'Index', 'Text', 'subtype')
SEED = 'geoai-corpus-equivalence-100-v1'
RESERVE = 10 * 1024**3


def verify(ref):
    """Stream exact-byte pins without loading the large prior Parquet into RAM."""
    if not isinstance(ref, dict) or not isinstance(ref.get('path'), str) or not re.fullmatch('[0-9a-f]{64}', ref.get('sha256', '')):
        raise ValueError('Exact path and lowercase hash required')
    with Path(ref['path']).open('rb') as f:
        actual = hashlib.file_digest(f, 'sha256').hexdigest()
    if actual != ref['sha256']:
        raise ValueError('Artifact hash differs: '+ref['path'])


def fingerprint(row):
    """All nine raw fields, exact numeric values and nulls; no fuzzy text join."""
    value = json.dumps([row[k] for k in RAW_FIELDS], ensure_ascii=False,
                       separators=(',', ':'), allow_nan=False).encode('utf8')
    return hashlib.sha256(value).hexdigest()


def prior_processing(prior, sources):
    """Join exact raw records to sealed old membership, not old decisions.

    Multiple identical records remain ambiguous. Processing/support revisions
    describe the retained source evidence; they never establish a NER extraction
    revision. No prepared span or cleaning decision is copied by this join.
    """
    for ref in prior.values():
        verify(ref)
    seal = read_json(prior['seal'])
    if (seal.get('seal_status') != 'SEALED_DECLARED_RETAINED_SCOPE'
            or seal['retained_parquet_sha256'] != prior['retained']['sha256']
            or seal['sealed_units_sha256'] != prior['units']['sha256']):
        raise ValueError('Prior table/units differ from authoritative seal')
    rows = pq.read_table(prior['retained']['path'], filters=[('Source', 'in', sources)],
                         use_threads=False).to_pylist()
    by_index = {}
    for row in rows:
        index = row['source_row_index']
        if type(index) is not int or index < 0 or index in by_index:
            raise ValueError('Prior occurrence index is not unique/nonnegative')
        by_index[index] = row
    evidence = defaultdict(list)
    covered, checked_sources = set(), set()
    with gzip.open(prior['units']['path'], 'rt', encoding='utf8') as stream:
        for line in stream:
            unit = json.loads(line)
            expected_indices = unit['expected_row_indices']
            if (any(type(i) is not int or i < 0 for i in expected_indices)
                    or len(set(expected_indices)) != len(expected_indices)):
                raise ValueError('Prior membership index must be a unique nonnegative integer')
            indices = set(unit['expected_row_indices']) & by_index.keys()
            if not indices:
                continue
            if covered & indices:
                raise ValueError('Prior row has multiple sealed owners')
            if (unit['seal_status'] != 'SEALED_DECLARED_RETAINED_SCOPE'
                    or type(unit['page_id']) is not int or unit['page_id'] <= 0
                    or type(unit['support_revision_id']) is not int or unit['support_revision_id'] <= 0
                    or type(unit['processing_revision_id']) is not int or unit['processing_revision_id'] <= 0):
                raise ValueError('Invalid prior page/revision scope')
            source = dict(path=unit['source_path'], sha256=unit['source_sha256'])
            key = (source['path'], source['sha256'])
            if key not in checked_sources:
                verify(source)
                checked_sources.add(key)
            for index in sorted(indices):
                row = by_index[index]
                expected = dict(input_sha256=unit['input_sha256'], wiki_site=unit['wiki_site'],
                    page_id=unit['page_id'], processing_revision_id=unit['processing_revision_id'],
                    processing_revision_sha256=unit['source_sha256'])
                if any(type(row.get(k)) is not type(v) or row[k] != v for k, v in expected.items()):
                    raise ValueError('Prior record differs from sealed page/revision membership')
                scope = {k: unit[k] for k in ('wiki_site', 'page_id', 'support_revision_id',
                                              'source_sha256', 'policy_version')}
                scope.update(processing_revision_id=unit['processing_revision_id'], source_path=unit['source_path'])
                evidence[fingerprint(row)].append(dict(prior_row_index=index, scope=scope))
            covered.update(indices)
    if covered != by_index.keys():
        raise ValueError('Prior record lacks sealed membership')
    for ref in prior.values():
        verify(ref)
    return evidence


def prepare_intake(input_ref, output, *, source_count=100, seed=SEED, prior=None):
    """Make one immutable preparation, retaining every row of selected QID groups.

    Example: Index=3 from two Sources remains two distinct original rows. A
    duplicate prior record cannot choose a page revision by list position.
    """
    output = Path(output)
    adapter = artifact_ref(Path(__file__))
    if output.exists():
        raise ValueError('Use a fresh intake directory; existing evidence is preserved')
    if type(source_count) is not int or source_count <= 0 or not isinstance(seed, str) or not seed:
        raise ValueError('Positive source count and explicit nonempty seed required')
    verify(input_ref)
    source_path = Path(input_ref['path'])
    free = shutil.disk_usage(output.resolve().anchor).free
    if free < RESERVE + max(512*1024**2, source_path.stat().st_size*4):
        raise ValueError('Insufficient space for preparation and system reserve')
    file = pq.ParquetFile(source_path)
    if tuple(file.schema_arrow.names) != RAW_FIELDS:
        raise ValueError('Expected the observed nine-field NER schema')
    groups = defaultdict(list)
    offset = 0
    for batch in file.iter_batches(columns=['Source'], batch_size=32768, use_threads=False):
        for i, qid in enumerate(batch.column(0).to_pylist(), offset):
            if not isinstance(qid, str) or not re.fullmatch('Q[1-9][0-9]*', qid):
                raise ValueError('Source must retain an explicit QID; do not infer it')
            groups[qid].append(i)
        offset += batch.num_rows
    if source_count > len(groups):
        raise ValueError('Requested sample exceeds available source groups')
    def rank(qid):
        raw = json.dumps([seed, input_ref['sha256'], qid], separators=(',', ':')).encode('utf8')
        return hashlib.sha256(raw).hexdigest(), qid
    selected = sorted(groups, key=rank)[:source_count]
    indices = sorted(i for qid in selected for i in groups[qid])
    wanted, pieces, offset = set(indices), [], 0
    for number in range(file.num_row_groups):
        length = file.metadata.row_group(number).num_rows
        local = [i for i in range(offset, offset+length) if i in wanted]
        if local:
            table = file.read_row_group(number, use_threads=False).take(pa.array([i-offset for i in local]))
            pieces.append(table.append_column('source_row_index', pa.array(local, type=pa.int64())))
        offset += length
    sample = pa.concat_tables(pieces)
    evidence = prior_processing(prior, selected) if prior else {}
    mapping, counts = [], Counter()
    for row in sample.to_pylist():
        candidates = evidence.get(fingerprint(row), [])
        status = ('NO_VERIFIED_PRIOR_RECORD' if not candidates else 'EXACT_PRIOR_PROCESSING_EVIDENCE'
                  if len(candidates) == 1 else 'AMBIGUOUS_PRIOR_PROCESSING_EVIDENCE')
        scopes = [dict(value['scope'], input_sha256=input_ref['sha256']) for value in candidates]
        mapping.append(dict(source_row_index=row['source_row_index'], Source=row['Source'], status=status,
            raw_record_sha256=fingerprint(row), prior_row_indices=[v['prior_row_index'] for v in candidates],
            candidate_scopes=scopes, evidence_scope='PROCESSING_METADATA_ONLY_NOT_PREPARED_SPAN_OR_DECISION'))
        counts[status] += 1
    verify(input_ref)
    verify(adapter)
    output.mkdir(parents=True)
    sample_path = output/'sample_rows.parquet'
    with sample_path.open('xb') as stream:
        pq.write_table(sample, stream)
    mapping_path = output/'row_mapping.jsonl'
    with mapping_path.open('x', encoding='utf8') as stream:
        for row in mapping:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False)+'\n')
    inventory = write_json(output, 'source_groups.json', [dict(Source=qid, row_indices=groups[qid]) for qid in sorted(groups)])
    result = dict(schema='geoai-ner-intake-v1', status='PREPARED_CPU_ADMISSION_BLOCKED', input=input_ref,
        adapter=adapter,
        rows=file.metadata.num_rows, source_groups=len(groups), inventory=inventory,
        sample=dict(kind='SOURCE_GROUPS_NOT_CPU_UNITS', seed=seed, ranking='sha256(json([seed,input_sha256,Source]))',
                    sources=selected, row_count=sample.num_rows, rows=artifact_ref(sample_path)),
        mapping=artifact_ref(mapping_path), mapping_counts=dict(counts), prior=prior,
        cpu_units_admitted=0, runner_plan_created=False, extraction_revision_inferred=False,
        blocks=['Unit partition requires verified page/revision custody for every sampled row',
                'Fresh source-span/cleaning and C2 candidate admission required; old decisions are not reused',
                'Source-group sample is provisional until physical CPU unit mapping is complete',
                'Separate free-space gate required before either pipeline run'],
        preparation_free_bytes=free, system_reserve_bytes=RESERVE, publication=False)
    write_json(output, 'intake.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path, help='Explicit pinned input/output and optional prior evidence refs')
    args = parser.parse_args()
    config = read_json(artifact_ref(args.config))
    destination = Path(config['output']).resolve()
    if not destination.is_relative_to(Path(__file__).resolve().parent/'runs'):
        raise ValueError('CLI preparation must remain inside isolated runs/')
    print(json.dumps(prepare_intake(config['input'], destination,
        source_count=config.get('source_count', 100), seed=config.get('seed', SEED), prior=config.get('prior'))))
