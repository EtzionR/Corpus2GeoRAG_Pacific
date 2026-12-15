"""Plan reduced-only source-context corrections; never mutate old CPU artifacts."""
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
TASK=HERE.parent
sys.path.insert(0,str(HERE/'support/legacy'))
from pipeline.stages.relations.event_discovery import load_types,discover_assigned_events
from pipeline.stages.relations.event_rule_v2 import evaluate_wwii
from pipeline.shared.pilot.GG_Data.entity_resolution.hundred_page_pilot.collect_entities import raw_links
from correct_identities import refine,VERSION
from source_artifacts import artifact_ref,read_bytes,read_json,write_json

BASE_CONFIG=TASK/'geoai_reduced_official_completion_20261104/reduced_outputs/replay_0004/event-1/config.json'


def catalog(config):
    """Reuse approved, hash-pinned complete source records; no source acquisition."""
    policy=read_json(config['source_policy']);registry=read_json(config['native_registry'])
    records=read_json(policy['scope_sources'])
    for q,node in read_json(policy['membership_sources']).items():records.setdefault(q,node)
    for q,row in registry['selected_references'].items():records[q]=dict(record=row['envelope']['entity'],source=row['provenance'],coverage='FULL')
    for q,node in read_json(policy['native_event_evidence']).items():
        records.setdefault(q,dict(record=node['raw_record'],source=node['source'],coverage='FULL'))
    folder=Path(r'D:/Projects/GeoAI/GG_Data/pipeline/outputs/event_hierarchy_bigquery_occurrence_test_20261021')
    approval=artifact_ref(folder/'recognition_approval.json');types=artifact_ref(folder/'parameters/event_types.csv')
    if types['sha256']!='7eabfa5c87a07d5e60ba48bcc44c5a76f4152a906a3c47cc1320162fe9955dc0':raise ValueError('Changed approved Event hierarchy')
    recognized=discover_assigned_events(records,set(records),load_types(approval['path'],types['path']),evaluate_wwii)
    names={};items={}
    for q,decision in recognized['accepted'].items():
        name=records[q]['record'].get('labels',{}).get('en',{}).get('value')
        if name:
            names.setdefault(name,set()).add(q)
            items[q]=dict(name=name,decision=decision,source=records[q]['source'])
    return names,dict(items=items,inputs=dict(source_policy=config['source_policy'],native_registry=config['native_registry'],approval=approval,types=types),global_source_completeness=False)


def unit_proposals(entry,names):
    """Revisit only Event-name/role candidates, with occurrence-local source evidence."""
    unit=read_json(entry['unit']);matching=read_json(entry['matching']);outcomes=read_json(entry['outcomes'])
    if matching['unit_ref']!=entry['unit'] or matching['policy_verification']!=entry['outcomes']:raise ValueError('Original matching custody differs')
    old={r['occurrence_id']:r for r in outcomes};decisions={r['occurrence_id']:r for r in unit['decisions']}
    if set(old)!={r['occurrence_id'] for r in unit['occurrences']}:raise ValueError('Original policy membership differs')
    event_qids=set().union(*names.values());initial={name.casefold().split()[0] for name in names}
    wanted=[m for m in unit['occurrences'] if m['entity_group']!='DATE'
        and 'EVENT_SEPARATE' not in old[m['occurrence_id']]['reason']
        and (decisions.get(m['occurrence_id'],{}).get('qid') in event_qids
             or m['processing_surface'].casefold().split()[0] in initial)]
    if not wanted:return unit,[],0
    source=dict(path=unit['manifest']['source_path'],sha256=unit['manifest']['source_sha256']);raw=read_bytes(source).decode('utf8')
    receipt=read_json(matching['original_cpu_receipt']);pool_ref=receipt['source_pool'];pool=read_json(pool_ref)
    ledger_path=Path(pool['source_directory'])/'candidate_inputs_0001/ledger.json'
    digest=pool['source_sha256'][str(ledger_path)]
    ledger_ref=dict(path=str(ledger_path),sha256=digest);ledger=read_json(ledger_ref)
    targets={r['target_title']:r for r in ledger['all_raw_targets_with_inclusion_evidence']}
    links=[]
    for link in raw_links(raw):
        target=targets.get(link['target_title'])
        if not target:continue
        identical=[r for r in target['source_links'] if r['raw_start']==link['raw_start'] and r['raw_end']==link['raw_end']]
        if len(identical)!=1:raise ValueError('Source link/ledger binding differs')
        links.append(dict(link,candidate_qids=target['candidate_qids'],status=identical[0]['component']['status']))
    rows=[]
    for member in wanted:
        oid=member['occurrence_id'];prior=old[oid]
        value=refine(member,prior.get('qid'),raw,links,names,protected=prior.get('protected_exact',False))
        if value is None:continue
        changed=((prior['status'],prior.get('qid'))!=(value['status'],value['qid'])
            or value['surface']!=member['processing_surface'])
        a=member['processing_surface_start'];b=member['processing_surface_end']
        rows.append(dict(occurrence_id=oid,input_row=member['original_row_index'],original_group_id=prior['group_id'],
            before=dict(status=prior['status'],qid=prior.get('qid'),surface=member['processing_surface']),
            after=value,changed=changed,context=member['prepared_text'][max(0,a-160):b+240],
            source=source,source_pool=pool_ref,source_ledger=ledger_ref))
    return unit,rows,len(wanted)


def main():
    root=HERE/'context_audit_0001'
    if root.exists():raise ValueError('Existing audit; reconcile instead of repeating')
    if shutil.disk_usage(HERE).free<12*1024**3:raise ValueError('Source audit reserve unavailable')
    config_ref=artifact_ref(BASE_CONFIG);config=read_json(config_ref)
    if config['frozen_cpu_frontier']['sha256']!='9d7b65504cfe690f6b1aa7510579b6db9a740c767638c10205aa9ae0ed7c1b51':raise ValueError('Not the approved reduced frontier')
    names,cat=catalog(config);root.mkdir();cat_ref=write_json(root,'catalog.json',cat)
    inventory=read_json(config['active_units']);units=[];reasons=Counter();changes=Counter();total=checked=affected_rows=0;unit_bytes=0
    for index,entry in enumerate(inventory['units']):
        unit,rows,seen=unit_proposals(entry,names);total+=len(unit['occurrences']);checked+=seen
        changed=[r for r in rows if r['changed']]
        if changed:
            ref=write_json(root/'units',str(index)+'.json',dict(original=entry,proposals=rows,source_scope=unit['manifest'],catalog=cat_ref))
            units.append(dict(index=index,audit=ref,changed_rows=len(changed)))
            affected_rows+=len(changed);unit_bytes+=Path(entry['unit']['path']).stat().st_size
        for r in changed:
            reasons[r['after']['reason']]+=1;changes[(r['before']['status'],r['after']['status'])]+=1
        if index%100==0:print(json.dumps(dict(stage='CONTEXT_AUDIT',units=index+1,changed_units=len(units),changed_rows=affected_rows)),flush=True)
    if total!=106853:raise ValueError('Reduced retained membership differs')
    result=dict(status='CORRECTION_PLAN_SOURCE_ROWS_UNCHANGED_NOT_MODEL_DB',version=VERSION,
        config=config_ref,original_frontier=config['frozen_cpu_frontier'],inventory=config['active_units'],catalog=cat_ref,
        processor=artifact_ref(HERE/'correct_identities.py'),adapter=artifact_ref(__file__),units=units,
        retained_rows=total,source_holds=63655,raw_input_rows=170508,revisited_candidates=checked,
        affected_rows=affected_rows,affected_units=len(units),reasons=dict(reasons),
        transitions={a+'->'+b:n for (a,b),n in changes.items()},
        changed_original_unit_bytes=unit_bytes,stage_upper_budget_bytes=2*unit_bytes+200_000_000,
        source_modified=False,matching_thresholds_changed=False,full_corpus_processed=False)
    ref=write_json(root,'PLAN.json',result);print(json.dumps(dict(plan=ref,**{k:result[k] for k in ['affected_rows','affected_units','reasons','transitions','changed_original_unit_bytes','stage_upper_budget_bytes']})),flush=True)


if __name__=='__main__':main()
