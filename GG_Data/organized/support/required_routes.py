"""Exact approved definitions; provenance: fixtures/route_lineage.json."""
import json
from pathlib import Path
from support.artifact_io import read as pinned
def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


ROUTES=('date_route','event_route','context_route')

def required_routes(unit,matching_receipt=None):
    result={name:set() for name in ROUTES}
    result['date_route']={row['occurrence_id'] for row in unit['occurrences'] if row['entity_group']=='DATE'}
    if matching_receipt:
        matching=pinned(matching_receipt);folder=Path(matching['policy_verification']['path']).parent
        path=next((folder/name for name in ('all_occurrence_decision_evidence.json','all90_decision_evidence.json','pending_and_decision_evidence_106.json') if (folder/name).exists()),None)
        if path is None:raise ValueError('Policy occurrence routing evidence is missing')
        for row in read(path):
            reasons=row.get('reason',[])+row.get('evidence',{}).get('enrichment_routes',[])
            if any(str(reason).startswith('EVENT_') for reason in reasons):result['event_route'].add(row['occurrence_id'])
            if 'PENDING_NO_VERIFIED_CONTEXT' in reasons:result['context_route'].add(row['occurrence_id'])
    return {name:sorted(ids) for name,ids in result.items() if ids}
