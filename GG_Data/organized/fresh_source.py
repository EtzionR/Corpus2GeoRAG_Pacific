"""Fresh nine-field NER intake using the existing approved source eligibility rule.

Only exact supported visible context is admitted. Other original rows stay in a
private PENDING ledger, never an implicit NONE or a fabricated Wiki revision.
"""
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import shutil

import pyarrow as pa
import pyarrow.parquet as pq

from clean_text import _policy
from source_artifacts import artifact_ref, read_bytes, read_json, write_json
from source_intake import RAW_FIELDS, verify

POLICY = 'approved-category-source-v2'


def mention_id(input_sha, index):
    """The retained original pipeline's dataset/physical-row identity."""
    return 'mention-'+hashlib.sha256(f'{input_sha}:{index}'.encode('utf8')).hexdigest()


def prepare_received(config_ref, output):
    """Recompute admission independently; keep all original input and quarantine.

    A paragraph equal to one approved visible fragment receives its exact source
    character map. A missing/repeated fragment stays pending, with raw fields.
    """
    config = read_json(config_ref)
    output = Path(output)
    if output.exists():raise ValueError('Fresh source preparation requires a new directory')
    if shutil.disk_usage(output.resolve().anchor).free < 11*1024**3:
        raise ValueError('Insufficient preparation space and system reserve')
    for name in ['input','received_corpus','page_index']:verify(config[name])
    articles = pq.read_table(config['received_corpus']['path']).to_pylist()
    article_by_id = {r['qid']:r['text'] for r in articles}
    if len(article_by_id) != len(articles):raise ValueError('Duplicate received article identifier')
    raw = read_bytes(config['page_index'])
    index = json.loads(gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw)
    pages = defaultdict(list)
    for row in index:pages[row.get('source_subject_qid')].append(row)
    selected = config['source_ids']
    if len(set(selected)) != len(selected):raise ValueError('Duplicate selected Source')
    policy = _policy()
    grouped = defaultdict(list)
    file = pq.ParquetFile(config['input']['path'])
    if tuple(file.schema_arrow.names) != RAW_FIELDS:raise ValueError('Nine original NER fields required')
    offset = 0
    for batch in file.iter_batches(batch_size=8192,use_threads=False):
        for i,row in enumerate(batch.to_pylist(),offset):
            if row['Source'] in selected:grouped[row['Source']].append((i,row))
        offset += batch.num_rows
    retained, pending, units, source_pins = [], [], [], []
    for qid in selected:
        if qid not in grouped or qid not in article_by_id or len(pages[qid]) != 1:
            raise ValueError('Missing/ambiguous received or auxiliary source: '+qid)
        page = pages[qid][0]
        if (page.get('status') != 'AVAILABLE' or type(page['wiki_page_id']) is not int
                or type(page['revision_id']) is not int or min(page['wiki_page_id'],page['revision_id']) <= 0):
            raise ValueError('Invalid auxiliary page/revision metadata: '+qid)
        source_ref = dict(path=page['raw_path'],sha256=page['raw_sha256'])
        source_bytes = read_bytes(source_ref);source_pins.append(source_ref)
        view = policy.build_view(source_bytes.decode('utf8'))
        members = []
        paragraph_maps = {}
        for i,original in grouped[qid]:
            text,word,a,b = (original[k] for k in ['Text','word','start','end'])
            if (not isinstance(text,str) or type(a) is not int or type(b) is not int
                    or not 0 <= a < b <= len(text) or text[a:b] != word or text not in article_by_id[qid]):
                raise ValueError('NER span differs from exact received source: '+str(i))
            if text not in paragraph_maps:
                at = view['cleaned_text'].find(text)
                unique = at >= 0 and view['cleaned_text'].find(text,at+1) < 0
                paragraph_maps[text] = view['origins'][at:at+len(text)] if unique else None
            origins = paragraph_maps[text]
            if origins is None:
                pending.append(dict(source_row_index=i,Source=qid,status='PENDING_SOURCE_MAPPING',
                    none_decision=False,reason='NO_UNIQUE_APPROVED_VISIBLE_CONTEXT',raw=original))
                continue
            points = origins[a:b]
            left,right = min(x for x,y in points),max(y for x,y in points)
            row = dict(original,source_row_index=i,input_sha256=config['input']['sha256'],
                occurrence_id=mention_id(config['input']['sha256'],i),wiki_site=config['wiki_site'],
                page_id=page['wiki_page_id'],revision_id=page['revision_id'],
                revision_role='VERIFIED_CONTAINING_PROCESSING_REVISION',
                processing_revision_id=page['revision_id'],processing_revision_sha256=page['raw_sha256'],
                extraction_revision_id=None,prepared_word=word,prepared_text=text,prepared_start=a,prepared_end=b,
                prepared_provenance_json=json.dumps(policy.origin_segments(origins),separators=(',',':')),
                prepared_provenance_kind='REVISION_CHARACTER_SEGMENTS',prepared_context_scope='ORIGINAL_FRAGMENT_ONLY',
                processing_surface=word,processing_surface_start=a,processing_surface_end=b,
                processing_surface_status='VERIFIED_ORIGINAL_SPAN_ONLY',
                source_position_role='VERIFIED_ORIGINAL_CONTAINING_PLACEMENT',
                selected_raw_start=left,selected_raw_end=right,first_run_scope_member=True,
                received_source_sha256=config['received_corpus']['sha256'])
            retained.append(row);members.append(i)
        units.append(dict(input_sha256=config['input']['sha256'],wiki_site=config['wiki_site'],
            page_id=page['wiki_page_id'],support_revision_id=page['revision_id'],processing_revision_id=page['revision_id'],
            source_sha256=page['raw_sha256'],source_path=page['raw_path'],policy_version=POLICY,
            expected_row_indices=members,retained_count=len(members),Source=qid,
            coverage_scope='VERIFIED_ADMITTED_ROWS_ONLY_PENDING_LEDGER_PRESERVED',
            seal_status='SEALED_DECLARED_RETAINED_SCOPE',membership_complete=True,source_bytes_verified=True))
    if not retained:raise ValueError('No admitted rows; all received source remains pending')
    retained.sort(key=lambda r:r['source_row_index']);pending.sort(key=lambda r:r['source_row_index'])
    for name in ['input','received_corpus','page_index']:verify(config[name])
    read_bytes(config_ref);_policy()
    output.mkdir(parents=True)
    table = output/'retained_mentions.parquet'
    with table.open('xb') as f:pq.write_table(pa.Table.from_pylist(retained),f)
    unit_path = output/'sealed_units.jsonl.gz'
    with unit_path.open('xb') as f:
        with gzip.GzipFile(fileobj=f,filename='',mode='wb',mtime=0) as z:
            for unit in units:z.write((json.dumps(unit,sort_keys=True,separators=(',',':'))+'\n').encode('utf8'))
    quarantine = output/'quarantine.jsonl'
    with quarantine.open('x',encoding='utf8') as f:
        for row in pending:f.write(json.dumps(row,ensure_ascii=False,sort_keys=True)+'\n')
    seal = write_json(output,'seal.json',dict(seal_status='SEALED_DECLARED_RETAINED_SCOPE',
        retained_parquet_sha256=artifact_ref(table)['sha256'],sealed_units_sha256=artifact_ref(unit_path)['sha256'],
        input=config['input'],received_corpus=config['received_corpus'],page_index=config['page_index'],
        quarantine_sha256=artifact_ref(quarantine)['sha256'],policy_version=POLICY,
        cleaner_manifest=artifact_ref(Path(__file__).parent/'support/cleaning/source_manifest.json'),
        source_pins=source_pins,extraction_revision_inferred=False))
    result=dict(input_rows=len(retained)+len(pending),retained_rows=len(retained),pending_rows=len(pending),
        retained=artifact_ref(table),quarantine=artifact_ref(quarantine),seal=seal,units=units,
        no_input_rows_dropped=True,publication=False)
    write_json(output,'preparation.json',result)
    return result
