"""Verify existing DATE/Event/context execution independently of consumer QA."""
from pathlib import Path
from support.artifact_io import read, checked_path, content_hash, write, pin
from support.p05_contract import validate_route_versions
from support.required_routes import required_routes

SCOPE_FIELDS = ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')


def verify_routes(unit, required, stages):
    """Verify required terminal route outcomes against one exact unit.

    UNRESOLVED with execution evidence is terminal; NOT_RUN never is. DATE
    evidence must use structured QID Wikidata, never a raw-text parser result.
    """
    missing, verified = {}, []
    scope = {field: unit['manifest'][field] for field in SCOPE_FIELDS}
    validate_route_versions(unit, required, stages)
    occurrences = {row['occurrence_id']: row for row in unit['occurrences']}
    if len(occurrences) != len(unit['occurrences']):
        raise ValueError('Duplicate unit occurrence IDs')
    for name, ids in required.items():
        if name not in {'date_route','event_route','context_route'} or len(set(ids)) != len(ids) or not set(ids) <= occurrences.keys():
            raise ValueError('Invalid required route occurrences')
        if not ids:
            continue
        receipt = stages.get(name)
        if receipt is None:
            missing[name] = dict(status='NOT_RUN', occurrences=len(ids))
            continue
        rows = sorted((occurrences[oid] for oid in ids), key=lambda row: row['occurrence_id'])
        if receipt.get('source_scope') != scope or receipt.get('input_occurrences_sha256') != content_hash(rows):
            raise ValueError('Route receipt source/input differs: '+name)
        outcomes = receipt.get('outcomes', [])
        valid = (receipt.get('status') in {'COMPLETED','COMPLETED_UNRESOLVED'}
                 and receipt.get('execution') in {'EXECUTED','REUSED_VERIFIED_OUTPUT'}
                 and len(outcomes) == len(ids) and {r['occurrence_id'] for r in outcomes} == set(ids)
                 and all(r.get('status') in {'RESOLVED','UNRESOLVED','NOT_APPLICABLE'} and r.get('method') and r.get('reason') for r in outcomes))
        if not valid:
            missing[name] = dict(status='NO_VERIFIED_TERMINAL_OUTCOMES', occurrences=len(ids))
            continue
        checked_path(receipt['processor'])
        if not receipt.get('artifacts'):
            raise ValueError('Persisted route outputs are missing: '+name)
        for artifact in receipt['artifacts']:
            checked_path(artifact)
        if name == 'date_route' and receipt.get('temporal_basis') != 'STRUCTURED_QID_WIKIDATA':
            missing[name] = dict(status='DIAGNOSTIC_ONLY', occurrences=len(ids))
            continue
        if receipt.get('not_completed_operations') or receipt.get('does_not_certify_full_process_completion'):
            missing[name] = dict(status='PARTIAL_EXECUTION', occurrences=len(ids))
            continue
        verified.append(name)
    return dict(complete=not missing, required={k:len(v) for k,v in required.items() if v}, missing=missing, verified=verified)


def complete_cases(frontier_ref, cpu_refs, event_ref, output_dir):
    """Execute DATE/context and join freshly executed same-frontier Event outcomes.

    cpu_refs are matching receipts bound to exact sealed units. The frontier
    supplies source_unit_refs, cpu_frontier and route_registry explicitly. No
    identity or source field is changed by completing these required routes.
    """
    from special_case_date import run_date_receipt, _registry
    from support.approved_context import decide
    from source_artifacts import read_bytes
    frontier=read(frontier_ref);expected=frontier['source_unit_refs'];registry=frontier['route_registry']
    checked_path(registry);matching={}
    for ref in cpu_refs:
        value=read(ref);key=content_hash(value['unit_ref'])
        if key in matching:raise ValueError('Duplicate matching unit custody')
        matching[key]=ref
    if set(matching)!={content_hash(ref) for ref in expected}:raise ValueError('Matching/source frontier differs')
    ordered=[matching[content_hash(ref)] for ref in expected]
    output=Path(output_dir);output.mkdir(parents=True,exist_ok=True)
    inputs=prepare_special_case_inputs(expected,ordered,output/'required')
    event=read(event_ref)
    if event['frozen_frontier']!=frontier['cpu_frontier']:raise ValueError('Event/current CPU frontier differs')
    hand=read(event['route']);checked_path(hand['processor']);config=read(hand['config'])
    if config['frozen_cpu_frontier']!=frontier['cpu_frontier']:raise ValueError('Executed Event config frontier differs')
    event_rows=read(hand['artifacts']['per_unit']);indexed={content_hash(row['source_scope']):row for row in event_rows}
    if len(indexed)!=len(expected):raise ValueError('Executed Event unit coverage differs')
    selection=read(hand['artifacts']['selection']);routes=[]
    for index,entry in enumerate(read(inputs)['units']):
        unit=read(entry['unit']);match=_checked_matching(entry['unit'],unit,entry['matching'])
        required=entry['required_routes'];scope={k:unit['manifest'][k] for k in SCOPE_FIELDS}
        current_event=indexed.get(content_hash(scope))
        if current_event is None or current_event['decision_version']!=unit['version'] or current_event['source_unit']!=entry['unit']:
            raise ValueError('Executed Event unit/version custody differs')
        folder=output/str(index);folder.mkdir()
        if required.get('date_route'):routes.append(run_date_receipt(entry['unit'],registry,folder/'date'))
        if required.get('context_route'):
            pool=read(read(match['original_cpu_receipt'])['source_pool'])
            names={g['id']:g['name'] for g in pool['groups']}
            names.update({g['group_id']:g['name'] for g in pool['deferred_routes']['groups']})
            policy={row['occurrence_id']:row for row in read(match['policy_verification'])}
            members={row['occurrence_id']:row for row in unit['occurrences']}
            raw=read_bytes(dict(path=unit['manifest']['source_path'],sha256=unit['manifest']['source_sha256'])).decode('utf-8')
            outcomes=[];evidence=[]
            for oid in sorted(required['context_route']):
                value,proof=decide(members[oid],names[policy[oid]['group_id']],raw,unit['manifest'])
                outcomes.append(value);evidence.append(dict(proof,original_policy_outcome=policy[oid]))
            proof=write(folder/'context_evidence.json',evidence)
            rows=sorted((members[oid] for oid in required['context_route']),key=lambda row:row['occurrence_id'])
            receipt=dict(route='context_route',status='COMPLETED_UNRESOLVED' if any(r['status']=='UNRESOLVED' for r in outcomes) else 'COMPLETED',
                execution='EXECUTED',source_scope=scope,decision_version=unit['version'],input_occurrences_sha256=content_hash(rows),
                outcomes=outcomes,processor=pin(Path(__file__).parent/'support/approved_context.py'),
                artifacts=[proof,entry['unit'],entry['matching']],consumer_completion_admitted=False,publication=False)
            routes.append(write(folder/'context_route.json',receipt))
        if required.get('event_route'):
            row=indexed[content_hash(scope)]
            if row['decision_version']!=unit['version'] or row['source_unit']!=entry['unit'] or row['execution']!='EXECUTED':
                raise ValueError('Executed Event unit/version custody differs')
            outcomes=[dict(value,method=selection['version']) for value in row['outcomes']]
            receipt=dict(row,outcomes=outcomes,processor=hand['processor'],
                artifacts=[hand['artifacts']['per_unit'],event['route'],hand['config']],consumer_completion_admitted=False,publication=False)
            routes.append(write(folder/'event_route.json',receipt))
    result=verify_special_case_receipts(inputs,routes,None,output/'verified')
    if read(result)['complete'] is not True:raise ValueError('Required processors have no complete verified outcomes')
    value=dict(read(result),status='VERIFIED_EXECUTED_SPECIAL_CASE_STAGE',verification=result,
        processor_execution_performed=any(row['required_routes'].get('date_route') or row['required_routes'].get('context_route') for row in read(inputs)['units']),
        Event_execution='BOUND_NATIVE_EXECUTED_OUTCOMES',execution_adapter=pin(__file__))
    result=write(output/'special_cases.json',value)
    _registry.cache_clear()
    return result


def _checked_matching(unit_ref, unit, matching_ref):
    """Require active-unit custody before routing evidence can select obligations.

    List position is not evidence. The admitted matching receipt must pin the
    exact sealed unit, six-field source scope, decision version and every input
    occurrence. A proposal or legacy receipt without that custody fails closed.
    """
    checked_path(unit_ref)
    matching = read(matching_ref)
    if matching.get('schema')=='geoai-source-context-corrected-matching-v1':
        from support.context_admission import verify_context_matching
        verify_context_matching(unit_ref,unit,matching)
    bound = matching.get('unit_ref')
    if (not isinstance(bound,dict) or set(bound) != {'path','sha256'}
            or not isinstance(bound['path'],str) or bound['sha256'] != unit_ref['sha256']):
        raise ValueError('Matching unit custody differs')
    checked_path(bound)
    scope = {field:unit['manifest'][field] for field in SCOPE_FIELDS}
    if content_hash(matching.get('source_scope')) != content_hash(scope):
        raise ValueError('Matching source scope differs')
    validate_route_versions(unit, {}, {})
    if matching.get('decision_version') != unit['version']:
        raise ValueError('Matching active decision version differs')
    rows = sorted(unit['occurrences'],key=lambda row:row['occurrence_id'])
    ids = [row['occurrence_id'] for row in rows]
    if len(ids) != len(set(ids)) or matching.get('input_occurrences_sha256') != content_hash(rows):
        raise ValueError('Matching input occurrence custody differs')
    evidence = matching['policy_verification']
    path = checked_path(evidence)
    selected = next((path.parent/name for name in ('all_occurrence_decision_evidence.json','all90_decision_evidence.json','pending_and_decision_evidence_106.json') if (path.parent/name).exists()),None)
    if selected is None or selected.resolve() != path.resolve():
        raise ValueError('Matching required route evidence must be the pinned selected file')
    records = read(evidence)
    if (not isinstance(records,list) or any(not isinstance(row,dict) or 'occurrence_id' not in row
            or not isinstance(row.get('reason'),list) or any(not isinstance(reason,str) for reason in row['reason']) for row in records)
            or len(records) != len(ids) or {row['occurrence_id'] for row in records} != set(ids)):
        raise ValueError('Matching route occurrence membership differs')
    return matching


def _derive_routes(unit_ref, unit, matching_ref):
    """Bracket the unchanged route rule with exact matching-custody checks."""
    matching = _checked_matching(unit_ref,unit,matching_ref)
    required = required_routes(unit,matching_ref)
    _checked_matching(unit_ref,unit,matching_ref)
    return matching,required


def prepare_special_case_inputs(unit_refs, matching_refs, output_dir):
    """Derive required IDs with the frozen original rule, preserving unit/version.

    Each matching receipt pins its routing evidence; no caller-supplied required
    list can suppress DATE, EVENT_* or PENDING_NO_VERIFIED_CONTEXT obligations.
    """
    if len(unit_refs) != len(matching_refs):
        raise ValueError('Exact unit/matching pairing required')
    entries = []
    for unit_ref,matching_ref in zip(unit_refs,matching_refs):
        unit = read(unit_ref)
        matching,required = _derive_routes(unit_ref,unit,matching_ref)
        evidence = matching['policy_verification']
        entries.append(dict(unit=unit_ref, matching=matching_ref,
                            routing_evidence=evidence, required_routes=required))
        checked_path(evidence)
    output = Path(output_dir)
    output.mkdir(parents=True,exist_ok=False)
    return write(output/'unit_inputs.json',dict(schema='geoai-p05-derived-route-inputs-v2',units=entries,rule=pin(Path(__file__).parent/'support/required_routes.py')))


def verify_special_case_receipts(unit_inputs_ref, route_refs, event_ref, output_dir):
    """Verify supplied route receipts independently of producer orchestration.

    Example: a DATE with no same-scope QID can finish UNRESOLVED. This receipt
    does not admit final completion; consumer readback is still required.
    """
    frontier = read(unit_inputs_ref)
    if frontier.get('schema') != 'geoai-p05-derived-route-inputs-v2' or frontier.get('rule') != pin(Path(__file__).parent/'support/required_routes.py'):
        raise ValueError('Required route derivation proof missing or changed')
    refs = list(route_refs) + ([event_ref] if event_ref else [])
    indexed = {}
    for ref in refs:
        receipt = read(ref)
        key = (content_hash(receipt['source_scope']), receipt['route'])
        if key in indexed:
            raise ValueError('Duplicate route receipts')
        indexed[key] = receipt
    units = [(entry,read(entry['unit'])) for entry in frontier['units']]
    scopes = {content_hash({field:unit['manifest'][field] for field in SCOPE_FIELDS}) for _,unit in units}
    if any(scope not in scopes for scope,_ in indexed):
        raise ValueError('Route receipt source/input differs from frontier')
    results = []
    for entry,unit in units:
        matching,required = _derive_routes(entry['unit'],unit,entry['matching'])
        if matching['policy_verification'] != entry['routing_evidence']:
            raise ValueError('Required route evidence differs')
        checked_path(entry['routing_evidence'])
        if required != entry['required_routes']:
            raise ValueError('Required route IDs differ from frozen rule')
        scope_hash = content_hash({field:unit['manifest'][field] for field in SCOPE_FIELDS})
        stages = {route:r for (scope,route),r in indexed.items() if scope == scope_hash}
        results.append(verify_routes(unit, entry['required_routes'], stages))
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=False)
    result = dict(status='VERIFIED_SUPPLIED_SPECIAL_CASE_RECEIPTS', complete=all(r['complete'] for r in results),
                  units=results, unit_inputs=unit_inputs_ref, route_receipts=refs,
                  processor_execution_performed=False,consumer_completion_admitted=False, publication=False)
    return write(output/'special_cases.json', result)
