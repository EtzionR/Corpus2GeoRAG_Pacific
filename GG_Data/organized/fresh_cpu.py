"""Fresh source -> candidate ledger -> independent CPU engine -> committed snapshot.

No prior decisions/frontier are imported. The original arm uses the retained
runtime_trigram kernel; the organized arm uses matching.py on its own fresh pool.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import importlib
from pathlib import Path
import shutil
import sqlite3
import sys

import matching
import source
from fresh_source import prepare_received
from source_artifacts import artifact_ref, read_bytes, read_json, write_json
from support.artifact_io import content_hash
from support.backend import ROOT, configure


def evaluate_pool(pool, engine):
    """Execute one declared pool; never compare by borrowing the other outcome."""
    if engine == 'organized':
        kernel = matching
    elif engine == 'original':
        if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
        kernel = importlib.import_module('pipeline.stages.matching.runtime_trigram')
    else:
        raise ValueError('Explicit original/organized CPU engine required')
    cases = kernel.decide_pool(pool['groups'],pool['entities'],complete=pool['complete'])
    return dict(group_cases=cases,**kernel.merge_occurrences(pool['all_occurrence_mapping'],cases['groups'],
        pool['protected_exact'],pool['occurrence_holds']))


def checkpoint_identity(commit,manifest,receipt,unit,policy_sha,kernel_sha):
    """A completed unit is reusable only under its exact scope and CPU policy."""
    if (receipt.get('engine')!='organized' or receipt['source_scope']!=manifest
            or commit['source_scope']!=manifest or unit['manifest']!=manifest
            or receipt['policy']['sha256']!=policy_sha or receipt['policy_code']['sha256']!=kernel_sha
            or commit['active_head']!=dict(version=unit['version'],sha256=content_hash(unit))):
        raise ValueError('Checkpoint source, engine, policy or sealed content differs')
    return True


def load_resume(resume_ref,config_ref,policy,kernel):
    """Verify completed commits and retain the original full preparation ledger.

    Only the two orchestration modules may differ from the interrupted runner.
    Source helpers, thresholds and matching kernel must still be byte-identical.
    """
    checkpoint=read_json(resume_ref)
    if checkpoint['input_config']!=config_ref:raise ValueError('Resume input selection differs')
    binding=read_json(checkpoint['original_run_binding'])
    for relative,sha in binding['code_sha256'].items():
        if relative not in {'fresh_cpu.py','run.py'}:
            read_bytes(dict(path=str(Path(__file__).parent/relative),sha256=sha))
    prepared=read_json(checkpoint['preparation']);config=read_json(config_ref)
    if [m['Source'] for m in prepared['units']]!=config['source_ids']:raise ValueError('Prepared source scope differs')
    seal=read_json(prepared['seal']);read_bytes(prepared['retained']);read_bytes(prepared['quarantine'])
    for name in ['input','received_corpus','page_index']:
        read_bytes(config[name]);read_bytes(seal[name])
        if config[name]['sha256']!=seal[name]['sha256']:raise ValueError('Prepared source generation differs')
    refs=checkpoint['commits'];unit_refs=checkpoint['units'];match_refs=checkpoint['matches']
    if len(refs)!=len(unit_refs) or len(refs)!=len(match_refs):raise ValueError('Incomplete checkpoint vectors')
    reused={}
    for index,(commit_ref,unit_ref,match_ref) in enumerate(zip(refs,unit_refs,match_refs)):
        commit,unit,match=read_json(commit_ref),read_json(unit_ref),read_json(match_ref)
        receipt=read_json(commit['policy_receipt']);manifest=prepared['units'][index]
        checkpoint_identity(commit,manifest,receipt,unit,policy['sha256'],kernel['sha256'])
        expected_unit=dict(path=str(Path(commit['sealed_unit']['unit_directory'])/'unit.private.json'),sha256=commit['sealed_unit']['unit_sha256'])
        if (unit_ref!=expected_unit or match['unit_ref']!=unit_ref
                or match['fresh_cpu_receipt']!=commit['policy_receipt'] or match['policy_verification']!=receipt['outcomes']):
            raise ValueError('Checkpoint receipt/decision custody differs')
        for name in ['source_pool','group_scores','decision_patch','outcomes','policy','policy_code']:read_bytes(receipt[name])
        source.validate_unit(unit)
        patch=read_json(receipt['decision_patch']);outcomes=read_json(receipt['outcomes'])
        if patch['decisions']!=unit['decisions'] or patch['decision_version']!=unit['version']:raise ValueError('Checkpoint patch differs')
        expected={r['occurrence_id']:('IDENTITY' if r.get('qid') else 'NONE',r.get('qid')) for r in unit['decisions']}
        expected.update({r['occurrence_id']:('PENDING',None) for r in unit['pending_evidence']})
        if (len(outcomes)!=len(expected) or {r['occurrence_id']:(r['status'],r.get('qid')) for r in outcomes}!=expected):
            raise ValueError('Checkpoint outcome coverage differs')
        pending=receipt['source_pending_unit']
        pending=read_json(dict(path=str(Path(pending['unit_directory'])/'unit.private.json'),sha256=pending['unit_sha256']))
        reused[index]=(unit_ref,match_ref,commit_ref,commit,unit,pending,outcomes)
    if len(reused)!=checkpoint['completed_new_CPU_units']:raise ValueError('Checkpoint unit count differs')
    print(dict(stage='CPU_RESUME_VALIDATED',reused_units=len(reused),remaining_units=len(prepared['units'])-len(reused)),flush=True)
    return prepared,reused


def prepare_fresh(config_ref, output, *, engine,resume_ref=None,context_config_ref=None):
    """Create fresh per-unit commits and one immutable cohort frontier.

    Empty admitted scopes are represented explicitly; their raw source-pending
    rows remain in the preparation ledger. This is not full consumer completion.
    """
    if context_config_ref is not None and (resume_ref is not None or engine!='organized'):
        raise ValueError('Fresh context requires a new organized run without old checkpoints')
    output = Path(output).resolve()
    if output.exists():raise ValueError('Fresh CPU requires a new output directory')
    if shutil.disk_usage(output.anchor).free < 12*1024**3:
        raise ValueError('CPU preparation would violate system/stage reserve')
    modules = configure(output)
    builder = importlib.import_module('pipeline.stages.source.prepare_unit')
    pools = importlib.import_module('pipeline.stages.source.base_bridge_cpu_pool')
    ledger = importlib.import_module('pipeline.stages.source.build_unit_candidate_ledger')
    durable = importlib.import_module('pipeline.stages.state.durable_unit')
    policy = artifact_ref(ROOT/'config/matching_policy.json')
    policy_code = artifact_ref(Path(matching.__file__) if engine=='organized' else
        ROOT/'pipeline/stages/matching/runtime_trigram.py')
    builder_pin = artifact_ref(Path(builder.__file__))
    source_policy = artifact_ref(ledger.POLICY)
    reused={}
    if resume_ref is None:prepared=prepare_received(config_ref,output/'received')
    else:
        if engine!='organized':raise ValueError('Only organized checkpoints may resume')
        prepared,reused=load_resume(resume_ref,config_ref,policy,policy_code)
        output.mkdir(parents=True,exist_ok=False)
    context_ref=None
    if context_config_ref is not None:
        from support.fresh_context import prepare_context,refine_fresh,verify_fresh_matching
        context_ref=prepare_context(context_config_ref,output/'context')
    source_root=Path(prepared['retained']['path']).parent
    store = modules['store'].ContributionStore(output/'corpus.sqlite')
    units, matches, frontier, totals = [], [], [], Counter()
    try:
        for index,manifest in enumerate(prepared['units']):
            if shutil.disk_usage(output.anchor).free < 12*1024**3:
                raise ValueError('CPU stopped before violating free-space reserve')
            if index in reused:
                unit_ref,match_ref,commit_ref,commit,active,pending,outcomes=reused[index]
                raw=read_bytes(dict(path=manifest['source_path'],sha256=manifest['source_sha256']))
                store.apply(pending,raw);store.apply(active,raw)
                frontier.append(dict(scope=[manifest[k] for k in source.SCOPE_FIELDS],active_head=commit['active_head'],order_index=index,evidence=commit_ref))
                units.append(unit_ref);matches.append(match_ref);totals.update(row['status'] for row in outcomes)
                continue
            folder = output/'units'/str(index);folder.mkdir(parents=True)
            source_dir = folder/'source'
            builder.prepare_source(manifest,source_dir,source_root=source_root,
                input_seal_sha256=prepared['seal']['sha256'],policy_code_sha256=source_policy['sha256'])
            pool = pools.prepare_pool(source_dir,expected_builder_sha256=builder_pin['sha256'],metadata=builder.local_metadata())
            pool['source_evidence_descriptor'] = {}
            pool_ref = write_json(folder,'source_pool.json',pool)
            value = evaluate_pool(pool,engine)
            pending_ref = artifact_ref(source_dir/'sealed_pending/unit.private.json')
            pending = read_json(pending_ref);source.validate_unit(pending)
            version = matching.POLICY['version']+':fresh:'+manifest['input_sha256'][:12]+':'+str(manifest['page_id'])+':'+str(manifest['support_revision_id'])
            context_fields={}
            if context_ref is not None:
                value,proof=refine_fresh(pending_ref,pool_ref,value,context_ref,folder)
                context_fields=dict(fresh_context=proof)
                version+=':context:'+proof['sha256'][:12]
            value['patch']['decision_version'] = version
            active = deepcopy(pending)
            by_oid = {r['occurrence_id']:r for r in value['results']}
            active.update(version=version,prior_version=pending['version'],decisions=value['patch']['decisions'],
                pending_evidence=[dict(r,status='PENDING',reason=by_oid[r['occurrence_id']]['reason'],
                    evidence=by_oid[r['occurrence_id']]['evidence']) for r in pending['pending_evidence']
                    if by_oid[r['occurrence_id']]['status']=='PENDING'])
            source.validate_unit(active)
            raw = read_bytes(dict(path=manifest['source_path'],sha256=manifest['source_sha256']))
            raw_bytes = durable.encoded(active);unit_sha = durable.sha(raw_bytes)
            durable.seal_unit(folder/'sealed',active,raw,unit_sha,prior_history=[pending])
            unit_ref = artifact_ref(folder/'sealed/unit.private.json')
            routing = []
            for r in value['results']:
                reasons = r['reason']+(['PENDING_NO_VERIFIED_CONTEXT'] if 'UNAPPROVED_SOURCE_CONTEXT_SURFACE' in r['reason'] else [])
                routing.append(dict(r,reason=reasons))
            outcomes = write_json(folder,'all_occurrence_decision_evidence.json',routing)
            scores = write_json(folder,'group_scores.json',value['group_cases'])
            patch = write_json(folder,'decision_patch.json',value['patch'])
            receipt = write_json(folder,'CPU_policy_receipt.json',dict(schema='geoai-fresh-cpu-execution-v1',
                status='VERIFIED_CPU_TRIGRAM_EXECUTION',execution='EXECUTED_LOCAL_CPU',engine=engine,
                policy=policy,policy_code=policy_code,source_pool=pool_ref,source_scope=manifest,
                source_pending_unit=dict(unit_directory=str(source_dir/'sealed_pending'),unit_sha256=pending_ref['sha256']),
                decision_patch=patch,outcomes=outcomes,group_scores=scores,learned_decisions_reused=False,model_calls=0,**context_fields))
            scope = {k:manifest[k] for k in source.SCOPE_FIELDS}
            matched = write_json(folder,'matching.json',dict(schema='geoai-fresh-matching-v1',unit_ref=unit_ref,
                source_scope=scope,decision_version=version,
                input_occurrences_sha256=content_hash(sorted(active['occurrences'],key=lambda r:r['occurrence_id'])),
                policy_verification=outcomes,original_cpu_receipt=receipt,fresh_cpu_receipt=receipt,
                raw_rows_unchanged=True,consumer_completion_admitted=False,publication=False,**context_fields))
            if context_ref is not None:verify_fresh_matching(unit_ref,matched,context_ref)
            store.apply(pending,raw);store.apply(active,raw)
            head=dict(version=version,sha256=modules['store'].digest(active))
            commit=write_json(folder,'commit.json',dict(schema='geoai-cpu-unit-commit-v1',
                status='CPU_COMMITTED_PENDING_DOWNSTREAM',order_index=index,source_scope=manifest,
                active_head=head,sealed_unit=dict(unit_directory=str(folder/'sealed'),unit_sha256=unit_sha),
                policy_receipt=receipt))
            frontier.append(dict(scope=[scope[k] for k in source.SCOPE_FIELDS],active_head=head,order_index=index,evidence=commit))
            units.append(unit_ref);matches.append(matched)
            totals.update(r['status'] for r in value['results'])
            print(dict(stage='fresh_CPU',engine=engine,units=index+1,newly_computed=index+1-len(reused),checkpoint_reused=len(reused),occurrences=sum(totals.values()),outcomes=dict(totals)),flush=True)
        database=output/'cpu.sqlite'
        with sqlite3.connect(database) as target:store.db.backup(target)
        history=store.stats()['contributions']
    finally:store.close()
    frontier.sort(key=lambda r:tuple(r['scope']))
    snapshot=write_json(output,'cpu_frontier.json',dict(schema='geoai-immutable-cpu-frontier-v1',status='READY_CPU_ONLY',
        database=artifact_ref(database),canonical_source_store=str(output/'corpus.sqlite'),
        active_units=len(units),history_contributions=history,frontier=frontier,frontier_sha256=content_hash(frontier),
        captured_utc=datetime.now(timezone.utc).isoformat(),reader=artifact_ref(modules['reader'].__file__),
        full_process_completion_asserted=False,canonical_store_write_allowed=False))
    read_bytes(config_ref);read_bytes(builder_pin);read_bytes(source_policy);read_bytes(policy_code)
    if resume_ref is not None:read_bytes(resume_ref)
    result=dict(units=units,matches=matches,frontier=snapshot,preparation=prepared,
        outcomes=dict(totals),engine=engine,checkpoint_reused_units=len(reused),newly_computed_units=len(units)-len(reused),publication=False)
    if context_ref is not None:
        read_bytes(context_config_ref)
        result['fresh_context']=context_ref
    write_json(output,'fresh_cpu.json',result)
    return result


def extension_membership(prior,config):
    """Reuse this engine's same-input work, never the comparison arm's decisions."""
    manifests=prior['preparation']['units']
    previous=[unit['Source'] for unit in manifests];remaining=config['source_ids']
    if (prior.get('engine')!='organized' or len(set(previous))!=len(previous)
            or len(set(remaining))!=len(remaining) or set(previous)&set(remaining)
            or any(unit['input_sha256']!=config['input']['sha256'] for unit in manifests)):
        raise ValueError('Extension requires organized same-input disjoint source units')
    return set(previous)|set(remaining)


def prepare_extension(config_ref,prior_ref,output,*,resume_ref=None):
    """Compute only new sources, then merge sealed history and held raw records.

    The initial 100 decisions are immutable input to this corpus continuation.
    Counts, Event/relations, geometry and consumer output are rebuilt globally.
    """
    config,prior=read_json(config_ref),read_json(prior_ref)
    expected=extension_membership(prior,config)
    seal=read_json(prior['preparation']['seal'])
    for name in ['input','received_corpus','page_index']:
        read_bytes(config[name]);read_bytes(seal[name])
        if config[name]['sha256']!=seal[name]['sha256']:raise ValueError('Extension source generation differs')
    kernel=artifact_ref(Path(matching.__file__));policy=artifact_ref(ROOT/'config/matching_policy.json')
    for ref in prior['matches']:
        receipt=read_json(read_json(ref)['fresh_cpu_receipt'])
        if (receipt['engine']!='organized' or receipt['policy_code']['sha256']!=kernel['sha256']
                or receipt['policy']['sha256']!=policy['sha256']):
            raise ValueError('Prior CPU policy/engine differs')
        read_bytes(receipt['policy_code']);read_bytes(receipt['policy'])
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    fresh=prepare_fresh(config_ref,output/'remaining',engine='organized',resume_ref=resume_ref)
    units=prior['units']+fresh['units'];matches=prior['matches']+fresh['matches']
    loaded=[read_json(ref) for ref in units]
    if ({unit['manifest']['Source'] for unit in loaded}!=expected or len(units)!=len(expected)
            or any(unit['manifest']['input_sha256']!=config['input']['sha256'] for unit in loaded)):
        raise ValueError('Combined source scope differs from exact extension')
    previous_frontier=read_json(prior['frontier']);new_frontier=read_json(fresh['frontier'])
    read_bytes(previous_frontier['database'])
    with sqlite3.connect('file:'+previous_frontier['database']['path']+'?mode=ro',uri=True) as src:
        with sqlite3.connect(output/'corpus.sqlite') as target:src.backup(target)
    modules=configure(output);store=modules['store'].ContributionStore(output/'corpus.sqlite')
    try:
        for unit,match in zip(loaded[len(prior['units']):],fresh['matches']):
            receipt=read_json(read_json(match)['fresh_cpu_receipt'])
            pending=receipt['source_pending_unit']
            pending=read_json(dict(path=str(Path(pending['unit_directory'])/'unit.private.json'),sha256=pending['unit_sha256']))
            raw=read_bytes(dict(path=unit['manifest']['source_path'],sha256=unit['manifest']['source_sha256']))
            store.apply(pending,raw);store.apply(unit,raw)
        history=store.db.execute('SELECT COUNT(*) FROM contributions').fetchone()[0]
        if store.db.execute('SELECT COUNT(*) FROM active').fetchone()[0]!=len(expected):raise ValueError('Merged active scope differs')
        with sqlite3.connect(output/'cpu.sqlite') as target:store.db.backup(target)
    finally:store.close()
    frontier=previous_frontier['frontier']+new_frontier['frontier']
    for i,row in enumerate(frontier):row=dict(row,order_index=i);frontier[i]=row
    frontier.sort(key=lambda row:tuple(row['scope']))
    snapshot=write_json(output,'cpu_frontier.json',dict(previous_frontier,
        database=artifact_ref(output/'cpu.sqlite'),canonical_source_store=str(output/'corpus.sqlite'),
        active_units=len(units),history_contributions=history,frontier=frontier,frontier_sha256=content_hash(frontier),
        captured_utc=datetime.now(timezone.utc).isoformat(),extension_parts=[prior['frontier'],fresh['frontier']]))
    quarantine=output/'quarantine.jsonl';pending_count=0
    with quarantine.open('xb') as target:
        for part in [prior['preparation'],fresh['preparation']]:
            data=read_bytes(part['quarantine']);pending_count+=data.count(b'\n');target.write(data)
    parts=[prior['preparation'],fresh['preparation']]
    preparation=dict(units=[u for part in parts for u in part['units']],parts=parts,
        input_rows=sum(part['input_rows'] for part in parts),retained_rows=sum(part['retained_rows'] for part in parts),
        pending_rows=sum(part['pending_rows'] for part in parts),quarantine=artifact_ref(quarantine),
        no_input_rows_dropped=True,quarantine_order='PRIOR_COHORT_THEN_REMAINING_SOURCES')
    if pending_count!=preparation['pending_rows']:raise ValueError('Held source rows were lost')
    totals=Counter(prior['outcomes']);totals.update(fresh['outcomes'])
    read_bytes(prior_ref);read_bytes(config_ref);read_bytes(kernel);read_bytes(policy)
    result=dict(units=units,matches=matches,frontier=snapshot,preparation=preparation,outcomes=dict(totals),
        engine='organized',prior_CPU=prior_ref,prior_units_reused=len(prior['units']),checkpoint_reused_units=fresh['checkpoint_reused_units'],new_units_computed=fresh['newly_computed_units'],publication=False)
    write_json(output,'fresh_cpu.json',result)
    print(dict(stage='CPU_EXTENSION_COMPLETE',prior_units=len(prior['units']),new_units=len(fresh['units']),total_units=len(units),pending_source_rows=pending_count),flush=True)
    return result
