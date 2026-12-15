"""Recognize already accepted source QIDs using the approved saved class set.

This adds an Event role, never an identity decision or a fabricated mention.
WWII membership still requires the existing provenance-backed P361 rule.
"""
import csv
import hashlib
import json
import re
from pathlib import Path

VERSION = 'assigned-native-events-approved-occurrence-types-v1'


def load_types(approval_path, types_path):
    """Use the entire accepted occurrence hierarchy; reject changed parameters."""
    approval = json.loads(Path(approval_path).read_text(encoding='utf-8-sig'))
    expected = {Path(k).name: v for k, v in approval['parameter_hashes'].items()}
    raw = Path(types_path).read_bytes()
    if (approval['status'] != 'RECOGNITION_RULE_ACCEPTED'
            or approval['root_qid'] != 'Q1190554'
            or hashlib.sha256(raw).hexdigest() != expected.get('event_types.csv')):
        raise ValueError('Approved Event type parameters changed')
    rows = list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
    if not rows or any(r['root_qid'] != 'Q1190554' or not re.fullmatch(r'Q[1-9]\d*', r['subtype_qid']) for r in rows):
        raise ValueError('Invalid approved Event type parameters')
    return {r['subtype_qid'] for r in rows}


def discover_assigned_events(records, assigned_qids, approved_types, evaluate_scope):
    """Add roles only for accepted QIDs with full, same-ID, attributed native data.

    Example: an already matched battle can become an Event as well as MISC.
    A person participating in WWII cannot become an Event via P361 alone.
    Uncached, deprecated, unknown and out-of-scope items remain unpromoted.
    """
    accepted, recognized, unresolved = {}, [], []
    for qid in sorted(assigned_qids):
        node = records.get(qid)
        if (not node or node.get('coverage', 'FULL') != 'FULL'
                or not node.get('source') or node['record'].get('id') != qid):
            continue
        statements = []
        for statement in node['record'].get('claims', {}).get('P31', []):
            snak = statement.get('mainsnak', {})
            value = snak.get('datavalue', {}).get('value')
            if (statement.get('rank') in ('normal', 'preferred')
                    and snak.get('snaktype') == 'value' and snak.get('property') == 'P31'
                    and isinstance(value, dict) and value.get('id') in approved_types):
                statements.append(statement)
        if not statements:
            continue
        recognized.append(qid)
        decision = evaluate_scope(qid, records)
        if decision['keep_event']:
            accepted[qid] = dict(decision, recognition=dict(version=VERSION,
                native_P31=statements, source=node['source'], ordinary_identity_changed=False))
        else:
            unresolved.append(decision)
    return dict(version=VERSION, accepted=accepted, recognized_assigned_qids=recognized,
        retained_scope_decisions=unresolved, identity_decisions_changed=False)
