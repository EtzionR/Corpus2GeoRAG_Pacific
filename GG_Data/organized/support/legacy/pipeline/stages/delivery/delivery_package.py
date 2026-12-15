"""Owned package builder. No network; prepares only an explicit consumer allowlist."""
from pipeline.paths import code_path, config_path, consumer_path, resource_path
import ast,gzip,json,re,shutil,subprocess,sys
from importlib.metadata import version
from pathlib import Path
from pipeline.stages.delivery.verify_delivery import sha, safe_text, DATA_FILES, PUBLIC_FILES
from pipeline.stages.delivery.delivery_layout import delivery_paths
HERE=resource_path('incremental', 'publisher_direct_20261101/delivery_0001')
PUBLISHER=resource_path('incremental', 'publisher_direct_20261101')
SOURCE=resource_path('main', '.')

def read(path):
 data=Path(path).read_bytes()
 return json.loads(gzip.decompress(data) if str(path).endswith('.gz') else data)

def write(path,value):
 data=(json.dumps(value,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
 path.write_bytes(gzip.compress(data,mtime=0) if path.suffix=='.gz' else data)

def select(row,fields):return {k:row[k] for k in fields if k in row}

def copy_functions(source,destination,names,imports):
 text=source.read_text(encoding='utf-8-sig');tree=ast.parse(text)
 selected=[ast.get_source_segment(text,node) for node in tree.body if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name in names]
 if len(selected)!=len(names):raise ValueError('Missing existing consumer helper')
 destination.write_text('"""Exact existing consumer helper bodies; see accompanying Apache LICENSE."""\n'+imports+'\n\n'+'\n\n'.join(selected)+'\n',encoding='utf-8')
 return sha(source)

def prepare_package(snapshot,output_dir,*,checkpoint_id,source_receipt,source_receipt_sha256,consumer_root,test_only=True,preserve_public_parquet_bytes=False):
 """Return verified manifest hash; test_only packages can never enter live publish.

 Caller must separately supply a hash-pinned final cadence-eligible checkpoint
 to publish_checkpoint. Local component/simulation receipts alone never authorize upload.
 """
 import geopandas as gpd
 snapshot=Path(snapshot).resolve();output=Path(output_dir).resolve();source_receipt=Path(source_receipt).resolve()
 delivery_paths(checkpoint_id)
 if output.exists() or not output.is_relative_to(PUBLISHER.resolve()):raise ValueError('Use a new owned package directory')
 if type(test_only) is not bool:raise ValueError('Explicit test_only flag required')
 if sha(source_receipt)!=source_receipt_sha256:raise ValueError('Source receipt hash differs')
 receipt=read(source_receipt)
 if receipt.get('status') not in {'PASS_NEW_FRONTIER_COMPONENT_MATERIALIZATION','SUCCESS_LOCAL_CHECKPOINT_SIMULATION'}:raise ValueError('No verified materialization receipt')
 pins={str(source_receipt):source_receipt_sha256}
 for name,digest in receipt['artifact_sha256'].items():
  path=(snapshot/name).resolve()
  if not path.is_relative_to(snapshot) or path.is_symlink() or sha(path)!=digest:raise ValueError('Source artifact differs')
  pins[str(path)]=digest
 for name in DATA_FILES:
  if str((snapshot/name).resolve()) not in pins:raise ValueError('Required consumer input not receipt-pinned: '+name)
 consumer=Path(consumer_root).resolve()
 for name in ['graph_store.py','model_dates.py']:
  path=consumer/'geo_agent'/name
  if receipt.get('consumer_copy_sha256',receipt.get('source_sha256',receipt.get('inputs_sha256',{}))).get(str(path))!=sha(path):
   # Refresh receipts bind the copied consumer through their input hashes.
   if receipt.get('input_sha256',{}).get(str(path))!=sha(path):raise ValueError('Consumer code not bound by source receipt')
  pins[str(path)]=sha(path)
 output.mkdir();(output/'model').mkdir()
 # Preserve graph bytes; internal metadata is rejected rather than silently rewritten.
 graph=read(snapshot/'graph.json');safe_text(graph);shutil.copyfile(snapshot/'graph.json',output/'graph.json')
 frame=gpd.read_parquet(snapshot/'model/geometries.parquet')
 fields=['place_id','source_dataset','source_object_id','source_url','retrieved_at','geometry']
 missing_geometry_metadata=[name for name in fields if name not in frame.columns]
 if any(name in missing_geometry_metadata for name in ['place_id','geometry']):raise ValueError('Required geometry identity/data missing')
 if preserve_public_parquet_bytes:
  if not set(frame.columns)<=set(fields):raise ValueError('Unexpected source Parquet columns for byte-preserved public export')
  for name in frame.columns:
   if name!='geometry':safe_text(frame[name].dropna().tolist())
  shutil.copyfile(snapshot/'model/geometries.parquet',output/'model/geometries.parquet')
 else:
  public_frame=frame[[name for name in fields if name in frame.columns]].copy()
  for name in missing_geometry_metadata:public_frame[name]=None
  public_frame=public_frame[fields];public_frame.to_parquet(output/'model/geometries.parquet',index=False)
 original={r.place_id:r.geometry.wkb for r in frame.itertuples()}
 reread=gpd.read_parquet(output/'model/geometries.parquet')
 if original!={r.place_id:r.geometry.wkb for r in reread.itertuples()} or not reread.crs.equals(frame.crs):raise ValueError('Geometry changed during public projection')
 geometry_hash=sha(output/'model/geometries.parquet')
 geographies=[]
 for row in read(snapshot/'model/geography.json.gz'):
  public=select(row,['place_id','name','place_type','source_dataset','source_object_id','source_url','retrieved_at'])
  public['geometry_ref']=None if row['geometry_ref'] is None else dict(file='geometries.parquet',place_id=row['place_id'],sha256=geometry_hash)
  geographies.append(public)
 write(output/'model/geography.json.gz',geographies)
 relations=[]
 for row in read(snapshot/'model/relations.json.gz'):
  public=select(row,['observation_id','subject_entity_id','object_entity_id','time_from','time_to','time_point','time_precision',
   'selected_source','selected_source_predicate','source_record_id','source_reference','source_support','evidence_references','relation_map_version'])
  public['attributes']=select(row.get('attributes',{}),['qualifiers','time_selection'])
  relations.append(public)
 write(output/'model/relations.json.gz',relations)
 events=[select(row,['event_id','start_date','end_date','point_date','temporal_evidence']) for row in read(snapshot/'model/events.json.gz')]
 write(output/'model/events.json.gz',events)
 support=[select(row,['id','kind','source','target','shared_page_count','source_page_count','target_page_count','directional_strength']) for row in read(snapshot/'model/cooccurrence_support.json.gz')]
 write(output/'model/cooccurrence_support.json.gz',support)
 runtime=output/'runtime';gg=runtime/'GG_Data/pipeline';agent=runtime/'geo_agent'
 gg.mkdir(parents=True);agent.mkdir()
 for path in [runtime/'GG_Data/__init__.py',gg/'__init__.py',agent/'__init__.py']:path.write_text('',encoding='utf-8')
 for name in ['graph_store.py','model_dates.py']:shutil.copyfile(consumer/'geo_agent'/name,agent/name)
 pipeline=SOURCE/'GG_Data/pipeline'
 pins[str(code_path('D:\\Projects\\GeoAI\\GG_Data\\pipeline\\graph_contract.py'))]=sha(code_path('D:\\Projects\\GeoAI\\GG_Data\\pipeline\\graph_contract.py'))
 shutil.copyfile(code_path('D:\\Projects\\GeoAI\\GG_Data\\pipeline\\graph_contract.py'),gg/'graph_contract.py')
 helpers=[('poc.py',{'digest','read_json'},'import gzip,hashlib,json\nfrom pathlib import Path\nfrom typing import Any'),
  ('relations.py',{'SourceException','date_parts'},'import re'),
  ('relation_selection.py',{'year_span'},'from .relations import SourceException'),
  ('graph_export.py',{'event_date_attributes'},'from .relations import date_parts')]
 for name,names,imports in helpers:pins[str(pipeline/name)]=copy_functions(pipeline/name,gg/name,names,imports)
 shutil.copyfile(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\delivery_0001\\verify_delivery.py'),output/'verify_delivery.py');pins[str(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\delivery_0001\\verify_delivery.py'))]=sha(code_path('D:\\Projects\\GeoAI-incremental-dev-20261101\\publisher_direct_20261101\\delivery_0001\\verify_delivery.py'))
 shutil.copyfile(SOURCE/'LICENSE',output/'LICENSE');pins[str(SOURCE/'LICENSE')]=sha(SOURCE/'LICENSE')
 dependencies=['pydantic','rank-bm25','rapidfuzz','shapely','geopandas','pyproj','pyarrow']
 (output/'requirements.txt').write_text(''.join(name+'=='+version(name)+'\n' for name in dependencies),encoding='utf-8')
 large=[p.relative_to(output).as_posix() for p in output.rglob('*') if p.is_file() and p.stat().st_size>=50*1024*1024]
 (output/'.gitattributes').write_text('* -text\n'+''.join(name+' filter=lfs diff=lfs merge=lfs -text\n' for name in large),encoding='utf-8')
 (output/'README.md').write_text('Consumer checkpoint '+checkpoint_id+'\n\nInstall requirements, then run python -B verify_delivery.py <trusted manifest SHA256>.\nGraph JSON, separate GeoParquet and the model date/page support preserve consumer semantics.\nThis package uses the proposed optional CO_MENTIONED strength consumer; Daniel approval is not recorded.\nPrivate source records and model inputs are excluded. Full private evidence remains with the producer.\n'+('LOCAL TEST ONLY. Upload is forbidden.\n' if test_only else 'Upload requires a separately pinned final cadence-eligible checkpoint.\n'),encoding='utf-8')
 if {p.relative_to(output).as_posix() for p in output.rglob('*') if p.is_file()}!=PUBLIC_FILES:raise ValueError('Package allowlist differs')
 checks={k:receipt['consumer_checks'][k] for k in ['nodes','edges','geometries','support_identities']}
 if not checks:raise ValueError('No verified consumer population')
 manifest=dict(schema='geoai-public-delivery-v1',checkpoint_id=checkpoint_id,test_only=test_only,proposed_contract=True,
  daniel_approval='not recorded',source_receipt_sha256=source_receipt_sha256,
  decision_version=receipt.get('decision_version',receipt.get('frontier',{}).get('identity_version')),
  data_files=sorted(DATA_FILES),files={name:sha(output/name) for name in sorted(PUBLIC_FILES)},checks=checks,lfs_files=large)
 if receipt.get('public_export_features') is not None:manifest['features']=receipt['public_export_features']
 write(output/'delivery_manifest.json',manifest);manifest_hash=sha(output/'delivery_manifest.json')
 process=subprocess.run([sys.executable,'-B',str(output/'verify_delivery.py'),manifest_hash],cwd=output,text=True,capture_output=True)
 if process.returncode:raise ValueError('Portable public readback failed: '+process.stderr)
 if not all(sha(path)==digest for path,digest in pins.items()):raise ValueError('Source changed during packaging')
 return dict(verified=True,checkpoint_id=checkpoint_id,test_only=test_only,package_dir=str(output),manifest_sha256=manifest_hash,
  source_receipt_sha256=source_receipt_sha256,checks=json.loads(process.stdout),missing_optional_geometry_metadata=missing_geometry_metadata,Parquet_bytes_preserved=sha(snapshot/'model/geometries.parquet')==sha(output/'model/geometries.parquet'),publication=False)

