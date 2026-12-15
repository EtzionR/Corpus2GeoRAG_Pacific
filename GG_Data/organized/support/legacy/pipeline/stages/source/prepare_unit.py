"""One callable preparation step per sealed ordered unit. CPU only;no new policy."""
from pipeline.paths import code_path, config_path, consumer_path, resource_path
import os,sys,json,gzip,copy,hashlib,importlib.util,urllib.request,urllib.parse,html
from pathlib import Path
from datetime import datetime,timezone
from collections import defaultdict,Counter
from functools import lru_cache
BUILDER_ROOT=resource_path('incremental', 'runtime_model_inputs_direct_20261101/per_unit_builder_v1')
PROJECT=resource_path('incremental', '.')
PILOT=resource_path('pilot', '.')
SOURCE_ROOT=PROJECT/'review_treatments/first_run_input_20261101_v1'
PINNED_SEAL='03cd6fd90d609815c431ea234d9c32f0c10e98287b60d515439f15305b5e4089'
sys.dont_write_bytecode=True
pass
def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def digest(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as stream:
  for block in iter(lambda:stream.read(1048576),b''):h.update(block)
 return h.hexdigest()
@lru_cache(None)
def load_cached(name,path):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
@lru_cache(None)
def local_metadata():
 with gzip.open(resource_path('cache', 'geoai_bigquery_20261018/entity_metadata.json.gz'),'rt',encoding='utf8') as stream:return json.load(stream)
@lru_cache(None)
def ordered_units():
 seal=read(SOURCE_ROOT/'seal.json');assert digest(SOURCE_ROOT/'seal.json')==PINNED_SEAL
 assert digest(SOURCE_ROOT/'sealed_units.jsonl.gz')==seal['sealed_units_sha256']
 assert digest(SOURCE_ROOT/'retained_mentions.parquet')==seal['retained_parquet_sha256']
 with gzip.open(SOURCE_ROOT/'sealed_units.jsonl.gz','rt',encoding='utf8') as stream:return [json.loads(line) for line in stream]

def prepare_source(unit,output,*,source_root=None,input_seal_sha256=None,policy_code_sha256=None):
 import pyarrow.parquet as pq
 from pipeline.stages.source.run_first_real_unit import processing_record, mention_id, group_mentions
 from pipeline.stages.state.durable_unit import seal_unit, recover, sha, encoded
 from pipeline.stages.source.build_unit_candidate_ledger import raw_links, template_targets, policy, decision, POLICY
 source_root=Path(source_root) if source_root is not None else SOURCE_ROOT
 seal_sha=input_seal_sha256 or PINNED_SEAL
 if digest(source_root/'seal.json')!=seal_sha:raise ValueError('Explicit source-input seal differs')
 seal=read(source_root/'seal.json')
 if digest(source_root/'retained_mentions.parquet')!=seal['retained_parquet_sha256']:raise ValueError('Retained source-input bytes differ')
 output=Path(output);output.mkdir(parents=True,exist_ok=False)
 rawpath=Path(unit['source_path']);source=rawpath.read_bytes();assert sha(source)==unit['source_sha256']
 rows=pq.read_table(source_root/'retained_mentions.parquet',filters=[('wiki_site','=',unit['wiki_site']),('page_id','=',unit['page_id']),('processing_revision_id','=',unit['processing_revision_id'])],use_threads=False).to_pylist();rows.sort(key=lambda r:r['source_row_index'])
 assert len(rows)==unit['retained_count'] and {r['source_row_index'] for r in rows}==set(unit['expected_row_indices'])
 assert {r['occurrence_id'] for r in rows}=={mention_id(unit['input_sha256'],i) for i in unit['expected_row_indices']}
 assert all(r['processing_revision_sha256']==unit['source_sha256'] and r['first_run_scope_member'] for r in rows)
 groups=group_mentions([processing_record(r) for r in rows]);assert not groups['unresolved'] and sum(len(g['members']) for g in groups['groups'])==len(rows)
 shard={k:unit[k] for k in ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')};shard['row_indices']=unit['expected_row_indices']
 handoff=dict(manifest=unit,shards=[shard],occurrences=[dict(r,original_row_index=r['source_row_index']) for r in rows],decisions=[],pending_evidence=[dict(occurrence_id=r['occurrence_id'],source_row_index=r['source_row_index'],raw_type=r['entity_group'],status='PENDING_MATCHING_NOT_RUN',none_decision=False) for r in rows],version=f'unit-{unit["page_id"]}-{unit["processing_revision_id"]}-source-pending-v1',prior_version=None,input_seal_sha256=seal_sha)
 for name,value in [('unit.json',unit),('source_members.json',rows),('groups.json',groups)]: (output/name).write_bytes(encoded(value))
 unit_hash=sha(encoded(handoff));seal_unit(output/'sealed_pending',handoff,source,unit_hash);assert recover(output/'sealed_pending',unit_hash)['handoff']==handoff
 proof=dict(status='SEALED_UNIT_SOURCE_AND_GROUPING_ONLY',page_id=unit['page_id'],processing_revision_id=unit['processing_revision_id'],occurrences=len(rows),groups=len(groups['groups']),identity_decisions=0,pending=len(rows),none=0,matching_stage='NOT_RUN',unit_sha256=unit_hash,input_seal_sha256=seal_sha,output_sha256={str(p.relative_to(output)):digest(p) for p in output.rglob('*') if p.is_file()})
 (output/'receipt.json').write_bytes(encoded(proof))
 raw=source.decode('utf8');view=policy.build_view(raw);assert digest(POLICY)==(policy_code_sha256 or read(PROJECT/'integration_direct_20261101/candidate_cache_0002/ledger.json')['policy_code_sha256'])
 links=[dict(row,component=decision(view,row)) for row in raw_links(raw)];templates=[dict(row,component=decision(view,row)) for row in template_targets(raw,include_unsupported=True)];bytitle=defaultdict(list)
 for row in links:bytitle[row['target_title']].append(row)
 retained={title for title,rr in bytitle.items() if any(r['component']['status']=='IN' for r in rr)};mappings=defaultdict(list)
 for path in [PILOT/'Data/external/hundred_page_pilot_20261028/collection_titles_final/title_qid_mapping.parquet',PILOT/'Data/external/hundred_page_pilot_20261028/template_name_pilot_20261029/recovery_100_v2/title_qid_mapping.parquet']:
  for row in pq.read_table(path,filters=[('target_title','in',sorted(retained))],use_threads=False).to_pylist():
   if isinstance(row.get('qid'),str) and row['qid'].startswith('Q'):mappings[row['target_title']].append(dict(cache_file=str(path),assertion=row))
 metadata=local_metadata();needed={x['assertion']['qid'] for rr in mappings.values() for x in rr};meta_path=resource_path('cache', 'geoai_bigquery_20261018/entity_metadata.json.gz');candidate_meta={}
 for qid,record in metadata.items():
  title=record.get('sitelinks',{}).get('enwiki',{}).get('title')
  if title in retained:mappings[title].append(dict(cache_file=str(meta_path),assertion=dict(target_title=title,qid=qid,qid_status='CACHED_EXACT_ENWIKI_SITELINK',mapping_temporal_basis='CACHED_CURRENT_TITLE_RESOLUTION')))
  if qid in needed or title in retained:candidate_meta[qid]=dict(cache_file=str(meta_path),assertion=dict(qid=qid,label=record.get('label'),aliases=record.get('aliases',[]),native_types=record.get('direct_types',[]),parents=record.get('parents',[]),metadata_revision=record.get('revision'),metadata_modified=record.get('modified'),metadata_source=record.get('reference_source'),metadata_temporal_basis='CACHED_METADATA_SEPARATE_FROM_PROCESSING_REVISION',metadata_path=str(meta_path)))
 targets=[];active=set()
 for title,rr in sorted(bytitle.items()):
  assertions=mappings.get(title,[]) if title in retained else [];qids=sorted({r['assertion']['qid'] for r in assertions})
  # Conflicting source mappings stay visible;do not select one silently.
  active.update(qids);targets.append(dict(target_title=title,source_links=rr,included_from_relevant_component=title in retained,cached_title_assertions=assertions,candidate_qids=qids,mapping_conflict=len(qids)>1,cache_status='RESOLVED_CACHED_MAPPING' if qids else 'UNRESOLVED' if title in retained else 'EXCLUDED_COMPONENT_ONLY'))
 ledger=dict(source_unit=unit,source_temporal_basis='VERIFIED_PROCESSING_REVISION_NOT_EXTRACTION_REVISION',policy_code_sha256=digest(POLICY),all_raw_targets_with_inclusion_evidence=targets,template_evidence=templates,active_cached_candidates=[dict(qid=q,cached_metadata=[candidate_meta[q]] if q in candidate_meta else [],type_policy_applied=False,accepted_identity=False) for q in sorted(active)],unresolved_relevant_targets=[r['target_title'] for r in targets if r['included_from_relevant_component'] and not r['candidate_qids']],completeness='NOT_ESTABLISHED;unsupported templates and uncached/unlinked targets remainunknown,notNONE',original_groups=str(output/'groups.json'),source_members=str(output/'source_members.json'))
 cand=output/'candidate_inputs_0001';cand.mkdir();(cand/'ledger.json').write_bytes(encoded(ledger));(cand/'receipt.json').write_bytes(encoded(dict(ledger_sha256=digest(cand/'ledger.json'),policy_code_sha256=digest(POLICY),mapping_conflicts=sum(t['mapping_conflict'] for t in targets))))
 return output
