"""Purposeful source/decision readback, not an accuracy estimate or new match."""
import hashlib,json
from pathlib import Path
from source_artifacts import artifact_ref,read_json

HERE=Path(__file__).resolve().parent

def main():
    plan_ref=artifact_ref(HERE/'context_audit_0001/PLAN.json');plan=read_json(plan_ref)
    result=read_json(artifact_ref(HERE/'context_references_0001/RESULT.json'))
    targets={68131,68590,146995,147472,48725,48068}
    examples=[];raw_equal=[];proposals_by_row={}
    # Only three known affected pages are opened as sealed CPU units.
    for entry in plan['units']:
        audit=read_json(entry['audit'])
        found={p['input_row']:p for p in audit['proposals'] if p['input_row'] in targets}
        if not found and audit['source_scope'].get('page_id') not in {4986,778138,159895}:continue
        old=read_json(audit['original']['unit']);idx=entry['index']
        new=read_json(result['units'][idx]);old_decisions={d['occurrence_id']:d for d in old['decisions']}
        new_decisions={d['occurrence_id']:d for d in new['decisions']}
        proposals_by_row.update(found)
        if not any(x['original_row_index'] in targets for x in old['occurrences']):continue
        if old['occurrences']!=new['occurrences'] or old['manifest']!=new['manifest'] or old['shards']!=new['shards']:
            raise ValueError('Raw source membership/metadata changed')
        raw_equal.append(dict(index=idx,old=audit['original']['unit'],new=result['units'][idx],raw_members_equal=True))
        for row in new['occurrences']:
            number=row['original_row_index']
            # Required cases plus the nearby unchanged correctly matched person/island.
            if number not in targets and not (row['word'] in {'Jimmy Doolittle','Iwo Jima'} and old_decisions.get(row['occurrence_id'],{}).get('qid') in {'Q366547','Q21015'}):continue
            oid=row['occurrence_id'];before=old_decisions.get(oid);after=new_decisions.get(oid)
            proposal=found.get(number)
            examples.append(dict(input_row=number,page=row['page_id'],occurrence_id=oid,NER=row['entity_group'],
                raw_word=row['word'],retained_text=row['Text'],before_qid=before.get('qid') if before else None,
                after_qid=after.get('qid') if after else None,pending=any(e['occurrence_id']==oid and e.get('status')=='PENDING' for e in new['pending_evidence']),
                decision_evidence=(after or {}).get('evidence'),proposal=proposal,
                immutable_raw_row_sha256=hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest(),
                corrected_unit=result['units'][idx]))
    by_row={e['input_row']:e for e in examples}
    if not targets<=by_row.keys():raise ValueError('Required quality example not found')
    assert by_row[68131]['after_qid']=='Q250309'
    assert by_row[68590]['after_qid']=='Q700705'
    assert by_row[146995]['after_qid']==by_row[147472]['after_qid']=='Q713516'
    assert by_row[48725]['after_qid'] is None and by_row[48725]['pending']
    assert by_row[48068]['after_qid']==by_row[48068]['before_qid']=='Q180182'
    report=dict(scope='PURPOSEFUL_BOUNDARY_SAMPLE_NOT_RANDOM_ACCURACY_ESTIMATE',plan=plan_ref,
        raw_units_unchanged=raw_equal,examples=examples,model_DB_written=False,export_readback_not_yet_run=True,
        limitation='A source link can contradict island context; that case remains pending, never reassigned by majority or geometry.')
    with (HERE/'QUALITY_CORRECTION_READBACK.json').open('x',encoding='utf8') as f:json.dump(report,f,indent=2,ensure_ascii=False)
    print(json.dumps([dict(row=e['input_row'],before=e['before_qid'],after=e['after_qid'],pending=e['pending']) for e in examples]))

if __name__=='__main__':main()
