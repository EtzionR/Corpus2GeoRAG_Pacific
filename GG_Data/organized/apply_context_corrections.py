"""Admit verified targeted decision replacements into an isolated CPU checkpoint.

This is not the six-table model writer. It preserves every old unit and source,
recomputes the source proofs, seals replacements and publishes one new frontier.
"""
from copy import deepcopy
import ast
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'support/legacy'))
from pipeline.stages.state import durable_unit
from pipeline.stages.state.contribution_store import ContributionStore,digest
from audit_context_corrections import catalog,unit_proposals
from correct_identities import replacement,VERSION
from source import validate_unit
from source_artifacts import artifact_ref,read_bytes,read_json,write_json
from support.artifact_io import content_hash


def verify_audit_actor(plan):
    """The audited refine body is frozen; later replacement code is bound separately."""
    frozen=HERE/'context_audit_0001/audit_processor_frozen.py'
    if artifact_ref(frozen)['sha256']!=plan['processor']['sha256']:raise ValueError('Audit actor unavailable')
    def body(path):
        return ast.dump(next(n for n in ast.parse(Path(path).read_text(encoding='utf8')).body if isinstance(n,ast.FunctionDef) and n.name=='refine'),include_attributes=False)
    if body(frozen)!=body(HERE/'correct_identities.py'):raise ValueError('Refinement changed after audit')
    return artifact_ref(frozen)


def main():
    plan_ref=artifact_ref(HERE/'context_audit_0001/PLAN.json');plan=read_json(plan_ref)
    actor=verify_audit_actor(plan);root=HERE/'context_apply_0001'
    if root.exists():raise ValueError('Existing apply/partial state: reconcile, never restart blindly')
    if shutil.disk_usage(HERE).free<12*1024**3+plan['stage_upper_budget_bytes']:raise ValueError('Targeted stage capacity unavailable')
    config=read_json(plan['config']);names,cat=catalog(config)
    if content_hash(cat)!=content_hash(read_json(plan['catalog'])):raise ValueError('Catalog/source proof changed')
    inventory=read_json(plan['inventory'])['units'];selected={r['index']:r for r in plan['units']}
    frontier=read_json(plan['original_frontier']);read_bytes(frontier['database'])
    root.mkdir();dbpath=root/'corrected_cpu.sqlite'
    with sqlite3.connect('file:'+Path(frontier['database']['path']).as_posix()+'?mode=ro&immutable=1',uri=True) as original:
        with sqlite3.connect(dbpath) as target:original.backup(target)
    store=ContributionStore(dbpath);units=[];matches=[];newheads={};commits=[];transitions={}
    try:
        for index,entry in enumerate(inventory):
            if index not in selected:
                units.append(entry['unit']);matches.append(entry['matching']);continue
            if shutil.disk_usage(HERE).free<12*1024**3:raise ValueError('Targeted stage reserve reached; partial preserved')
            audit_ref=selected[index]['audit'];audit=read_json(audit_ref)
            if audit['original']!=entry:raise ValueError('Audit original unit/matching binding changed')
            old,proposals,_=unit_proposals(entry,names)
            if content_hash(proposals)!=content_hash(audit['proposals']):raise ValueError('Correction does not reproduce from source')
            new=replacement(old,proposals,audit_ref);validate_unit(new)
            if content_hash(new['occurrences'])!=content_hash(old['occurrences']):raise ValueError('Correction altered source members')
            folder=root/'units'/str(index);folder.mkdir(parents=True)
            matching=read_json(entry['matching']);receipt=read_json(matching['original_cpu_receipt'])
            predecessor=receipt['source_pending_unit'];pending_ref=dict(path=str(Path(predecessor['unit_directory'])/'unit.private.json'),sha256=predecessor['unit_sha256'])
            pending=read_json(pending_ref);raw=read_bytes(dict(path=old['manifest']['source_path'],sha256=old['manifest']['source_sha256']))
            history=[pending,old]
            durable_unit.seal_unit(folder/'sealed',new,raw,durable_unit.sha(durable_unit.encoded(new)),prior_history=history)
            unit_ref=artifact_ref(folder/'sealed/unit.private.json')
            if durable_unit.recover(folder/'sealed',unit_ref['sha256'],history)['handoff']!=new:raise ValueError('Correction seal recovery differs')
            changes={r['occurrence_id']:r for r in proposals if r['changed']};outcomes=read_json(entry['outcomes'])
            for row in outcomes:
                item=changes.get(row['occurrence_id'])
                if not item:continue
                value=item['after'];context=[value['status'],value['qid'],value['surface'],row['occurrence_id'] if value['status']=='PENDING' else None]
                row.update(status=value['status'],qid=value['qid'],group_id='context-'+content_hash(context),
                    reason=['SOURCE_CONTEXT_CORRECTED' if value['status']=='IDENTITY' else value['reason']],
                    protected_exact=False,evidence=dict(method=VERSION,correction=audit_ref,prior=item['before']))
            outcomes_ref=write_json(folder,'all_occurrence_decision_evidence.json',outcomes)
            matched=dict(matching,schema='geoai-source-context-corrected-matching-v1',unit_ref=unit_ref,
                decision_version=new['version'],policy_verification=outcomes_ref,
                context_correction=dict(audit=audit_ref,original_matching=entry['matching'],plan=plan_ref,
                    audit_actor=actor,processor=artifact_ref(HERE/'correct_identities.py'),adapter=artifact_ref(__file__),prior_history=[pending_ref,entry['unit']]))
            matching_ref=write_json(folder,'matching.json',matched)
            if store.apply(new,raw) is not True or store.apply(new,raw) is not False:raise ValueError('Exact correction replay is not idempotent')
            scope=tuple(old['manifest'][k] for k in ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version'))
            head=dict(version=new['version'],sha256=digest(new))
            commit_ref=write_json(folder,'commit.json',dict(status='SOURCE_CONTEXT_CORRECTION_COMMITTED_PRIVATE_CPU',source_scope=old['manifest'],active_head=head,
                sealed_unit=unit_ref,matching=matching_ref,original_unit=entry['unit'],correction=audit_ref))
            newheads[scope]=(head,commit_ref);units.append(unit_ref);matches.append(matching_ref);commits.append(commit_ref)
            if len(commits)%50==0:print(json.dumps(dict(stage='TARGETED_CORRECTIONS_SEALED',units=len(commits),free=shutil.disk_usage(HERE).free)),flush=True)
        rows=list(store.db.execute('SELECT a.scope,c.version,c.sha256 FROM active a JOIN contributions c ON c.seq=a.seq'))
        actual={tuple(json.loads(scope)):dict(version=version,sha256=sha) for scope,version,sha in rows}
        if len(actual)!=521:raise ValueError('Corrected CPU membership differs')
        for row in frontier['frontier']:
            key=tuple(row['scope'])
            if key in newheads:row.update(active_head=newheads[key][0],evidence=newheads[key][1])
            if actual[key]!=row['active_head']:raise ValueError('Corrected active frontier differs')
        history_count=store.db.execute('SELECT count(*) FROM contributions').fetchone()[0]
    finally:store.close()
    frontier.update(database=artifact_ref(dbpath),canonical_source_store=str(dbpath),frontier_sha256=content_hash(frontier['frontier']),
        history_contributions=history_count,source_context_correction_plan=plan_ref,original_frontier=plan['original_frontier'],canonical_store_write_allowed=False)
    frontier_ref=write_json(root,'cpu_frontier.json',frontier)
    result=dict(status='TARGETED_CPU_DECISION_CORRECTIONS_SEALED_NOT_MODEL_DB',plan=plan_ref,units=units,matches=matches,frontier=frontier_ref,
        corrected_units=len(commits),reused_units=521-len(commits),corrected_rows=plan['affected_rows'],
        identity_counts_expected=dict(IDENTITY=53126,PENDING=48001,NONE=5726),raw_input_rows=170508,retained_rows=106853,source_hold_rows=63655,
        raw_source_changed=False,thresholds_changed=False,full_corpus_processed=False,publication=False)
    ref=write_json(root,'RESULT.json',result);print(json.dumps(dict(result=ref,corrected_units=len(commits),reused_units=result['reused_units'])),flush=True)


if __name__=='__main__':main()
