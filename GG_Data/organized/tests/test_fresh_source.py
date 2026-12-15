"""Fresh input admission retains exact raw rows and quarantines unproved source."""
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.append(r'D:\Projects\GeoAI-luke-pilot-20261028\.venv-template-pilot\Lib\site-packages')
from source_artifacts import artifact_ref, write_json


def test_exact_new_mentions_admitted_unknown_paragraph_preserved_pending(tmp_path):
    raw = tmp_path/'page.txt'
    raw.write_text('Tokyo and Osaka.', encoding='utf8')
    rows = [dict(entity_group='LOC',score=.9,word='Tokyo',start=0,end=5,Source='Q1',Index=0,Text='Tokyo and Osaka.',subtype=None),
            dict(entity_group='LOC',score=.8,word='London',start=0,end=6,Source='Q1',Index=1,Text='London is unbound.',subtype=None)]
    inp=tmp_path/'input.parquet';pq.write_table(pa.Table.from_pylist(rows),inp)
    corpus=tmp_path/'articles.parquet';pq.write_table(pa.Table.from_pylist([dict(qid='Q1',text='Tokyo and Osaka.\n\nLondon is unbound.',part_of=None)]),corpus)
    index=tmp_path/'pages.json.gz'
    with gzip.open(index,'wt',encoding='utf8') as f:json.dump([dict(source_subject_qid='Q1',wiki_page_id=4,revision_id=17,raw_path=str(raw),raw_sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),status='AVAILABLE')],f)
    config=write_json(tmp_path,'config.json',dict(input=artifact_ref(inp),received_corpus=artifact_ref(corpus),page_index=artifact_ref(index),source_ids=['Q1'],wiki_site='enwiki'))
    path=ROOT/'fresh_source.py'
    assert path.exists(), 'Fresh source preparation is not implemented'
    spec=importlib.util.spec_from_file_location('fresh_source',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    result=module.prepare_received(config,tmp_path/'out')
    retained=pq.read_table(result['retained']['path']).to_pylist()
    pending=[json.loads(s) for s in Path(result['quarantine']['path']).read_text().splitlines()]
    assert len(retained)==1 and retained[0]['word']=='Tokyo' and retained[0]['score']==.9
    assert retained[0]['source_row_index']==0 and retained[0]['input_sha256']==config_value(config)['input']['sha256']
    assert retained[0]['extraction_revision_id'] is None
    assert pending[0]['source_row_index']==1 and pending[0]['raw']==rows[1]
    assert pending[0]['status']=='PENDING_SOURCE_MAPPING' and pending[0]['none_decision'] is False
    assert result['input_rows']==2 and result['retained_rows']==1 and result['pending_rows']==1
    assert result['units'][0]['expected_row_indices']==[0]
    assert raw.read_text()=='Tokyo and Osaka.'


def config_value(ref):
    return json.loads(Path(ref['path']).read_text())
