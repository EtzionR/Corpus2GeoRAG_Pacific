"""Read-only verification of the three frozen units; outputs stay in this workspace."""
import hashlib
import json
import sqlite3
import sys
import zlib
from collections import Counter
from pathlib import Path

from source import prepare_source, project_source_units
from source_artifacts import artifact_ref, read_bytes, read_json, write_json

HERE = Path(__file__).resolve().parent
SIDE = Path(r'C:\Users\User\Documents\Codex\2026-11-02\task-2\GeoAI_pipeline_sidecopy_20261102')
DATABASE = Path(r'D:\Projects\GeoAI-incremental-dev-20261101\orchestration_direct_20261101\cpu_trigram_full_5747_0001\three_unit_v3_0001\contributions.sqlite')
CONTRACT = Path(r'C:\Users\User\Documents\Codex\2026-11-02\task-2\geoai_integration\contracts\P05_FROZEN.json')
PAGE_INDEX = Path(r'D:\Projects\GeoAI-simplified-agent-20261030\Data\external\simplified_agent_20261030\page_acquisition\page_sources.json.gz')


def verify():
    contract = artifact_ref(CONTRACT)
    assert contract['sha256'] == '266a4a2c68ec6a80f9262aa321144864a678ecd64b1fbbf37f4c4a75674dea8b'
    database = artifact_ref(DATABASE)
    page_index = artifact_ref(PAGE_INDEX)
    generation = artifact_ref(HERE/'source.py')['sha256'][:12]+'-'+artifact_ref(HERE/'source_projection.py')['sha256'][:12]
    run = HERE/'runs'/('source-three-unit-'+generation)
    run.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DATABASE.as_uri()+'?mode=ro', uri=True) as connection:
        rows = connection.execute('SELECT c.scope,c.version,c.sha256,c.payload FROM active a JOIN contributions c ON c.seq=a.seq ORDER BY c.scope').fetchall()
    original, refs, pins = [], [], [database,contract,page_index]
    for scope, version, digest, compressed in rows:
        raw = zlib.decompress(compressed)
        assert hashlib.sha256(raw).hexdigest() == digest
        unit = json.loads(raw)
        assert unit['version'] == version
        assert json.loads(scope) == [unit['manifest'][key] for key in ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')]
        page = unit['manifest']['page_id']
        path = run/f'original-{page}.json'
        if path.exists(): assert path.read_bytes() == raw
        else: path.write_bytes(raw)
        ref = artifact_ref(path)
        refs.append(prepare_source(ref, run/f'source-{page}'))
        original.append(unit)
        pins.append(dict(path=unit['manifest']['source_path'],sha256=unit['manifest']['source_sha256']))
    projected = project_source_units(refs, run/'projection_with_pages', page_index_ref=page_index)
    value = read_json(projected)
    flat = [row for unit in original for row in unit['occurrences']]
    assert len(flat) == len(value['mentions']) == 347
    assert len(value['wiki_pages']) == 3
    assert [row['raw'] for row in value['mentions']] == flat
    assert [row['mention_id'] for row in value['mentions']] == [row['occurrence_id'] for row in flat]
    assert all(row['extraction_revision_id'] is None for row in flat)
    assert all('revision_id' not in page for page in value['wiki_pages'])
    assert all('title' in page and 'revision_timestamp' not in page for page in value['wiki_pages'])
    statuses = Counter('IDENTITY' if d['qid'] is not None else 'NONE' for unit in original for d in unit['decisions'])
    statuses['PENDING'] = sum(len(unit['pending_evidence']) for unit in original)
    assert dict(statuses) == dict(IDENTITY=131,NONE=80,PENDING=136)
    # Run original category policy read-only, then compare isolated helper outputs.
    sys.path.insert(0,str(SIDE))
    from pipeline.stages.source import narrow_source_policy as baseline
    from pipeline.stages.source.run_first_real_unit import processing_record as original_processing_record, group_mentions as original_group_mentions
    from clean_text import cleaning_view,prepare_text
    text_refs = []
    comparisons = []
    for unit, source_ref in zip(original,refs):
        assert read_json(source_ref)['groups'] == original_group_mentions([original_processing_record(row) for row in unit['occurrences']])
        raw = read_bytes(dict(path=unit['manifest']['source_path'],sha256=unit['manifest']['source_sha256'])).decode('utf8')
        old = baseline.build_view(raw)
        new = cleaning_view(raw)
        assert new == dict(cleaned_text=old['cleaned_text'],origins=[list(p) for p in old['origins']],
            origin_segments=baseline.origin_segments(old['origins']),codes=list(old['codes']),geo=old['geo'])
        page = unit['manifest']['page_id']
        text_refs.append(prepare_text(source_ref, run/f'text-{page}'))
        comparisons.append(dict(page_id=page,raw_chars=len(raw),cleaned_chars=len(new['cleaned_text']),
            exact_cleaned_text_origins_codes_geo_equal=True))
    for ref in pins: read_bytes(ref)
    report = dict(status='PASS_SOURCE_AND_CLEANING_SELECTED_THREE_UNITS',contract=contract,database=database,page_index=page_index,
        source_units=refs,projection=projected,cleaned_sources=text_refs,occurrences=347,physical_pages=3,
        original_members_preserved=True,original_ids_preserved=True,original_grouping_equal=True,statuses=dict(statuses),
        null_extraction_revisions_preserved=347,no_processing_to_extraction_cast=True,
        cleaning_comparisons=comparisons,coverage=value['coverage'],protected_inputs_unchanged=True,
        first_data_version=None,dataset_created=False,completion_admitted=False,
        limitations=['Selected 347 occurrence baseline only; full935 source projection not verified',
            'Six-table writer and typed entity-role mapping remain separate integration work',
            'Page title alone mapped from exact source/revision index join; other legacy page metadata remains unresolved'])
    result = write_json(HERE/'evidence','source_baseline_pages_v2.json',report)
    print('PASS: 347 exact raw rows/IDs, 3 physical pages;131 IDENTITY/80 NONE/136 PENDING;3 full-page cleaning comparisons')
    print('Evidence:',result['path'])


if __name__ == '__main__':
    verify()
