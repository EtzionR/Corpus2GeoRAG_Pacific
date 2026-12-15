"""Explicit cadence-gated delivery. No network unless execute=True; no review approval/bypass."""
from pipeline.paths import code_path, config_path, consumer_path, resource_path
import json,os,re,shutil,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
from pipeline.stages.delivery.verify_delivery import sha
from pipeline.stages.delivery.delivery_layout import delivery_paths, install_full_layout, verify_full_layout, verify_staged_paths, LAYOUT
HERE=resource_path('incremental', 'publisher_direct_20261101/delivery_0001')
PUBLISHER=resource_path('incremental', 'publisher_direct_20261101')
ROOT=resource_path('incremental', '.')
REPOSITORY='EtzionR/Corpus2GeoRAG_Pacific'
REMOTE='https://github.com/'+REPOSITORY+'.git'
GH=r'C:\Program Files\GitHub CLI\gh.exe'
pass
from pipeline.stages.delivery.cadence_caller import checkpoint_decision, verified_unit, instant, save, CADENCE

def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def pinned(descriptor):
 if sha(descriptor['path'])!=descriptor['sha256']:raise ValueError('Pinned checkpoint input differs')
 return read(descriptor['path'])
def owned(path):
 path=Path(path).resolve()
 if not path.is_relative_to(PUBLISHER.resolve()):raise ValueError('Use an owned publisher path')
 return path

def initialize_publication_clock(path,*,run_start,required_stages):
 """Explicit separate clock; local simulation success must never advance it."""
 path=owned(path);stages=list(required_stages)
 if not stages or len(set(stages))!=len(stages):raise ValueError('Explicit unique required stages required')
 config=dict(clock_kind='MERGED_PUBLICATION_ONLY',run_start=instant(run_start).isoformat(),required_stages=stages,cadence_code_sha256=sha(CADENCE))
 if path.exists():
  state=read(path)
  if any(state.get(k)!=v for k,v in config.items()):raise ValueError('Publication clock configuration differs')
  return state
 state=dict(config,last_successful_checkpoint=None,acknowledged_units=[],last_success_receipt_sha256=None)
 save(path,state);return state

def validate_checkpoint(checkpoint_receipt,manifest,*,manifest_sha256):
 if manifest.get('test_only') is not False:raise ValueError('Cannot publish a test-only package')
 gate=pinned(checkpoint_receipt)
 if gate.get('schema')!='geoai-upload-checkpoint-v1' or gate.get('status')!='VERIFIED_UPLOAD_CHECKPOINT':raise ValueError('Final verified upload checkpoint required')
 if gate.get('contents_final') is not True or gate.get('fixture') is not False:raise ValueError('Final actual contents required')
 if any(type(gate[k]) is not bool for k in ['approved_geometry_or_correction','final_flush']):raise ValueError('Explicit cadence option booleans required')
 if (gate['checkpoint_id'],gate['manifest_sha256'])!=(manifest['checkpoint_id'],manifest_sha256):raise ValueError('Final checkpoint/package differs')
 source=pinned(gate['snapshot_receipt'])
 if gate['snapshot_receipt']['sha256']!=manifest['source_receipt_sha256'] or source.get('status')!='SUCCESS_LOCAL_CHECKPOINT_SIMULATION':raise ValueError('Final persisted consumer checkpoint required')
 attempt=pinned(gate['cadence_attempt']);state=pinned(gate['publication_clock'])
 reason=attempt['decision']['reason']
 if gate['final_flush']!=(reason=='final_flush') or gate['approved_geometry_or_correction']!=(reason=='approved_geometry_or_correction'):raise ValueError('Cadence options differ from persisted attempt')
 if source['attempt_sha256']!=gate['cadence_attempt']['sha256'] or not attempt['decision']['due']:raise ValueError('Checkpoint/attempt differs or cadence not due')
 if state['clock_kind']!='MERGED_PUBLICATION_ONLY' or state['cadence_code_sha256']!=sha(CADENCE) or attempt['cadence_code_sha256']!=sha(CADENCE):raise ValueError('Publication cadence binding differs')
 if source['decision_version']!=manifest['decision_version']:raise ValueError('Checkpoint identity version differs')
 options=dict(run_start=instant(state['run_start']),required_stages=state['required_stages'])
 records=[verified_unit(ref) for ref in attempt['verified_references']]
 previous=instant(state['last_successful_checkpoint']) if state['last_successful_checkpoint'] else None
 now=instant(attempt['decision_time'])
 # Reuse the approved function against the MERGED clock, rather than accepting a caller's due bit.
 result=checkpoint_decision(now,previous,records,state['acknowledged_units'],
  approved_geometry_or_correction=gate['approved_geometry_or_correction'],final_flush=gate['final_flush'],**options)
 if not result['due']:raise ValueError('Publication cadence gate is not due')
 eligible=[]
 for record in records:
  if checkpoint_decision(now,previous,[record],state['acknowledged_units'],final_flush=True,**options)['new_completed_units']:
   scope=record['receipt']['scope'];eligible.append([scope['wiki_site'],scope['page_id'],scope['support_revision_id']])
 if not source.get('artifact_sha256'):raise ValueError('Final persisted artifacts required')
 for artifact,digest in source['artifact_sha256'].items():
  if sha(artifact)!=digest:raise ValueError('Final checkpoint artifact differs')
 return dict(gate=gate,decision=result,eligible_units=sorted(set(map(tuple,eligible))))

def command(args,*,cwd=None,env=None):
 result=subprocess.run([str(x) for x in args],cwd=cwd,env=env,text=True,capture_output=True,timeout=600)
 if result.returncode:raise RuntimeError(result.stderr.strip() or result.stdout.strip() or 'Command failed')
 return result.stdout.strip()

def portable_check(package,manifest_sha256):
 return json.loads(command([sys.executable,'-B',Path(package)/'verify_delivery.py',manifest_sha256],cwd=package))

def publish_checkpoint(package_dir,*,manifest_sha256,checkpoint_receipt,work_dir,execute=False):
 """Prepare or execute one immutable delivery. Returns receipt only after verified merge.

 Remote failures leave an action journal. Inspect remote PR/branch state before
 retrying an uncertain mutation; never discard the journal or blindly rerun.
 """
 if type(execute) is not bool:raise ValueError('Explicit execute boolean required')
 package=Path(package_dir).resolve();manifest=read(package/'delivery_manifest.json')
 if manifest.get('test_only') is not False:raise ValueError('Cannot publish a test-only package')
 if sha(package/'delivery_manifest.json')!=manifest_sha256:raise ValueError('Manifest differs')
 checks=portable_check(package,manifest_sha256)
 validated=validate_checkpoint(checkpoint_receipt,manifest,manifest_sha256=manifest_sha256)
 checkpoint=manifest['checkpoint_id']
 if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}',checkpoint):raise ValueError('Unsafe checkpoint id')
 relative,latest_relative=delivery_paths(checkpoint)
 branch='deliver/'+checkpoint+'-'+manifest_sha256[:12]
 plan=dict(status='READY_LOCAL_ONLY_NO_PUBLICATION',repository=REPOSITORY,base='main',branch=branch,
  destination=relative,latest_destination=latest_relative,layout=LAYOUT,manifest_sha256=manifest_sha256,checks=checks,cadence=validated['decision'])
 if not execute:return plan
 work=owned(work_dir)
 if work.exists():raise ValueError('Use a fresh delivery work directory; inspect prior journal first')
 work.mkdir();journal=work/'operation.json';action='clone_remote_main';remote_mutation=False
 env=dict(os.environ,GIT_LFS_SKIP_SMUDGE='1',GIT_TERMINAL_PROMPT='0',GH_PROMPT_DISABLED='1',PYTHONDONTWRITEBYTECODE='1')
 def git(*args,cwd=None):return command(['git',*args],cwd=cwd,env=env)
 def gh(*args):return command([GH,*args],env=env)
 def record(label,**extra):
  nonlocal action
  action=label;save(journal,dict(plan,action=label,**extra))
 def checkout(destination,revision):
  git('clone','--filter=blob:none','--no-checkout','--single-branch','--branch','main',REMOTE,str(destination))
  git('sparse-checkout','set',relative,latest_relative,cwd=destination)
  git('checkout','--detach',revision,cwd=destination)
  return destination/relative
 try:
  record(action)
  repo=work/'repo';target=checkout(repo,'origin/main')
  if git('ls-tree','--name-only','HEAD','--',relative,cwd=repo):raise ValueError('Checkpoint id already exists on remote main')
  base_sha=git('rev-parse','HEAD',cwd=repo)
  git('switch','-c',branch,cwd=repo)
  install_full_layout(repo,package,manifest_sha256=manifest_sha256)
  latest=repo/latest_relative
  git('add','--',relative,latest_relative,cwd=repo)
  staged=set(git('diff','--cached','--name-only','--no-renames',cwd=repo).splitlines())
  verify_staged_paths(staged,checkpoint_id=checkpoint)
  if manifest['lfs_files']:git('lfs','version',cwd=repo)
  portable_check(target,manifest_sha256);portable_check(latest,manifest_sha256)
  verify_full_layout(repo,checkpoint_id=checkpoint,manifest_sha256=manifest_sha256)
  git('commit','-m','Deliver verified checkpoint '+checkpoint,cwd=repo)
  head=git('rev-parse','HEAD',cwd=repo)
  if sha(checkpoint_receipt['path'])!=checkpoint_receipt['sha256']:raise ValueError('Final receipt changed before push')
  validate_checkpoint(checkpoint_receipt,manifest,manifest_sha256=manifest_sha256)
  record('push_delivery_branch',head_sha=head,base_sha=base_sha);remote_mutation=True
  git('push','origin','HEAD:refs/heads/'+branch,cwd=repo)
  record('create_draft_pr',head_sha=head)
  body=work/'pr_body.txt'
  body.write_text('Deliver checkpoint '+checkpoint+' under '+relative+' and FULL '+latest_relative+'.\n\nOnly the public consumer allowlist is included. Private inputs and source receipts remain local.\nValidation: portable consumer readback, exact manifest hashes and public-content checks passed.\nManifest SHA256: '+manifest_sha256+'\nConsumer counts: '+json.dumps(checks)+'\nProposed optional CO_MENTIONED strength consumer; Daniel approval is not recorded.\n',encoding='utf-8')
  url=gh('pr','create','--repo',REPOSITORY,'--base','main','--head',branch,'--draft','--title','Deliver '+checkpoint,'--body-file',str(body)).strip()
  if not re.fullmatch(r'https://github.com/EtzionR/Corpus2GeoRAG_Pacific/pull/\d+',url):raise ValueError('Unexpected PR URL')
  record('verify_draft_pr',pr_url=url,head_sha=head)
  info=json.loads(gh('pr','view',url,'--repo',REPOSITORY,'--json','headRefOid,baseRefName,isDraft,statusCheckRollup,reviewDecision'))
  if info['headRefOid']!=head or info['baseRefName']!='main' or not info['isDraft']:raise ValueError('Draft PR identity differs')
  for check in info.get('statusCheckRollup') or []:
   if check.get('status') not in (None,'COMPLETED') or check.get('conclusion',check.get('state')) not in ('SUCCESS','NEUTRAL','SKIPPED','success'):raise ValueError('PR check pending or unsuccessful; retain draft')
  if info.get('reviewDecision') in ('CHANGES_REQUESTED','REVIEW_REQUIRED'):raise ValueError('Required review unresolved; retain draft')
  portable_check(target,manifest_sha256);portable_check(latest,manifest_sha256)
  verify_full_layout(repo,checkpoint_id=checkpoint,manifest_sha256=manifest_sha256)
  validate_checkpoint(checkpoint_receipt,manifest,manifest_sha256=manifest_sha256)
  record('ready_pr',pr_url=url,head_sha=head)
  gh('pr','ready',url,'--repo',REPOSITORY)
  validate_checkpoint(checkpoint_receipt,manifest,manifest_sha256=manifest_sha256)
  record('merge_pr',pr_url=url,head_sha=head)
  gh('pr','merge',url,'--repo',REPOSITORY,'--squash','--match-head-commit',head)
  info=json.loads(gh('pr','view',url,'--repo',REPOSITORY,'--json','state,mergedAt,mergeCommit,headRefOid,baseRefName'))
  if info['state']!='MERGED' or info['headRefOid']!=head or info['baseRefName']!='main':raise ValueError('Merge not confirmed')
  merge_sha=info['mergeCommit']['oid']
  record('independent_remote_readback',pr_url=url,head_sha=head,merge_sha=merge_sha)
  readback=checkout(work/'remote_readback',merge_sha)
  if manifest['lfs_files']:
   git('lfs','fetch','--include='+relative+'/**,'+latest_relative+'/**','--exclude=','origin',merge_sha,cwd=readback.parents[2])
   git('lfs','checkout',relative+'/**',latest_relative+'/**',cwd=readback.parents[2])
  remote_checks=portable_check(readback,manifest_sha256)
  latest_readback=readback.parents[2]/latest_relative
  if portable_check(latest_readback,manifest_sha256)!=remote_checks:raise ValueError('Latest consumer differs from versioned checkpoint')
  verify_full_layout(readback.parents[2],checkpoint_id=checkpoint,manifest_sha256=manifest_sha256)
  receipt=dict(status='MERGED_VERIFIED_PUBLIC_CHECKPOINT',repository=REPOSITORY,checkpoint_id=checkpoint,
   pr_url=url,head_sha=head,merge_sha=merge_sha,merged_at=info['mergedAt'],manifest_sha256=manifest_sha256,
   source_receipt_sha256=manifest['source_receipt_sha256'],checkpoint_receipt=checkpoint_receipt,
   publication_clock=validated['gate']['publication_clock'],eligible_units=validated['eligible_units'],
   remote_readback_dir=str(readback),latest_readback_dir=str(latest_readback),layout=LAYOUT,latest_destination=latest_relative,consumer_checks=remote_checks,publication=True)
  path=work/'merge_receipt.json';save(path,receipt)
  record('MERGED_AND_READBACK_VERIFIED',pr_url=url,head_sha=head,merge_sha=merge_sha,receipt_sha256=sha(path))
  return dict(receipt,receipt_path=str(path),receipt_sha256=sha(path))
 except Exception as error:
  previous=read(journal) if journal.exists() else plan
  save(journal,dict(previous,status='STOPPED',action=action,reason=str(error),remote_outcome='CHECK_REMOTE_STATE_BEFORE_RETRY' if remote_mutation else 'NO_REMOTE_MUTATION',publication_clock_advanced=False))
  raise

def confirm_merge(publication_clock,*,receipt_path,receipt_sha256):
 """Advance only this owned publication clock after a hash-verified actual merged PR."""
 path=owned(publication_clock)
 if sha(receipt_path)!=receipt_sha256:raise ValueError('Merge receipt hash differs')
 receipt=read(receipt_path);state=read(path)
 if receipt.get('status')!='MERGED_VERIFIED_PUBLIC_CHECKPOINT' or receipt.get('publication') is not True or receipt['repository']!=REPOSITORY:raise ValueError('Verified public merge required')
 if state['last_success_receipt_sha256']==receipt_sha256:return True
 if receipt['publication_clock']!=dict(path=str(path),sha256=sha(path)):raise ValueError('Publication clock changed or is stale')
 info=json.loads(command([GH,'pr','view',receipt['pr_url'],'--repo',REPOSITORY,'--json','state,headRefOid,mergeCommit,mergedAt,baseRefName']))
 if info['state']!='MERGED' or info['headRefOid']!=receipt['head_sha'] or info['mergeCommit']['oid']!=receipt['merge_sha'] or info['baseRefName']!='main' or info['mergedAt']!=receipt['merged_at']:raise ValueError('Remote merge differs')
 if receipt.get('layout')!=LAYOUT or not receipt.get('latest_readback_dir'):raise ValueError('Verified FULL latest readback required')
 checks=portable_check(receipt['remote_readback_dir'],receipt['manifest_sha256'])
 if portable_check(receipt['latest_readback_dir'],receipt['manifest_sha256'])!=checks:raise ValueError('Latest consumer readback differs')
 verify_full_layout(Path(receipt['remote_readback_dir']).parents[2],checkpoint_id=receipt['checkpoint_id'],manifest_sha256=receipt['manifest_sha256'])
 state['last_successful_checkpoint']=instant(receipt['merged_at']).isoformat()
 state['acknowledged_units']=[list(x) for x in sorted(set(map(tuple,state['acknowledged_units']+receipt['eligible_units'])))]
 state['last_success_receipt_sha256']=receipt_sha256
 save(path,state);return True


