"""Current-source context refinement and cached native selection for fresh runs.

No frozen CPU units, manual decisions, type changes or acquisition are imported.
The existing visible canonical Event-name and native evidence rules are reused.
"""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

import correct_identities
import source
from source_artifacts import artifact_ref, read_bytes, read_json, write_json
from support.artifact_io import content_hash
from state import verify_refs

# Successful checks only; payloads and matching matrices are never retained.
_VERIFIED_MATCHING=set()


def _processors():
    import audit_context_corrections as audit
    from pipeline.stages.relations import event_discovery, event_rule, event_rule_v2
    return {name:artifact_ref(path) for name,path in dict(adapter=__file__,
        refinement=correct_identities.__file__,catalog=audit.__file__,
        discovery=event_discovery.__file__,membership=event_rule.__file__,
        membership_root=event_rule_v2.__file__,source_links=audit.raw_links.__code__.co_filename).items()}


@lru_cache(maxsize=2)
def _catalog(path, digest, processor_digest):
    from audit_context_corrections import catalog
    return catalog(read_json(dict(path=path,sha256=digest)))


def prepare_context(config_ref, output):
    """Pin the existing approved native catalog independently of any CPU frontier."""
    config=read_json(config_ref);processors=_processors()
    names,catalog=_catalog(config_ref['path'],config_ref['sha256'],content_hash(processors))
    policy=read_json(config['source_policy'])
    source_inputs=dict(source_policy=config['source_policy'],native_registry=config['native_registry'],
        policy_inputs=policy,catalog_inputs=catalog['inputs'])
    verify_refs(source_inputs)
    value=dict(schema='geoai-fresh-source-context-v1',config=config_ref,
        catalog=write_json(output,'catalog.json',catalog),processors=processors,
        source_inputs=source_inputs,matching_policy_changed=False,raw_type_changes=False)
    return write_json(output,'context.json',value)


def _names(context_ref):
    context=read_json(context_ref)
    if context.get('schema')!='geoai-fresh-source-context-v1' or context['processors']!=_processors():
        raise ValueError('Fresh context processor changed')
    verify_refs(context)
    config=context['config']
    names,actual=_catalog(config['path'],config['sha256'],content_hash(context['processors']))
    selected=read_json(config);policy=read_json(selected['source_policy'])
    expected_inputs=dict(source_policy=selected['source_policy'],native_registry=selected['native_registry'],
        policy_inputs=policy,catalog_inputs=actual['inputs'])
    if content_hash(context['source_inputs'])!=content_hash(expected_inputs):
        raise ValueError('Fresh context source inputs differ')
    verify_refs(expected_inputs)
    if content_hash(actual)!=content_hash(read_json(context['catalog'])):
        raise ValueError('Fresh context catalog does not reproduce')
    return names


def _proposals(pending_ref,pool_ref,value,names):
    """Apply audit.unit_proposals logic to this newly prepared source and pool."""
    from audit_context_corrections import raw_links
    unit=read_json(pending_ref);pool=read_json(pool_ref);source.validate_unit(unit)
    if unit['decisions'] or content_hash(pool['source_unit'])!=content_hash(unit['manifest']):
        raise ValueError('Fresh context requires the same new source-pending unit')
    ids=[m['occurrence_id'] for m in unit['occurrences']]
    old={r['occurrence_id']:r for r in value['results']}
    if len(old)!=len(value['results']) or set(old)!=set(ids):
        raise ValueError('Fresh context outcome membership differs')
    for path,digest in pool['source_sha256'].items():read_bytes(dict(path=path,sha256=digest))
    ledger_path=str(Path(pool['source_directory'])/'candidate_inputs_0001/ledger.json')
    ledger_ref=dict(path=ledger_path,sha256=pool['source_sha256'][ledger_path])
    ledger=read_json(ledger_ref)
    if content_hash(ledger['source_unit'])!=content_hash(unit['manifest']):
        raise ValueError('Fresh source ledger scope differs')
    rawref=dict(path=unit['manifest']['source_path'],sha256=unit['manifest']['source_sha256'])
    raw=read_bytes(rawref).decode('utf8')
    targets={r['target_title']:r for r in ledger['all_raw_targets_with_inclusion_evidence']}
    if len(targets)!=len(ledger['all_raw_targets_with_inclusion_evidence']):
        raise ValueError('Duplicate source ledger targets')
    links=[]
    for link in raw_links(raw):
        target=targets.get(link['target_title'])
        if target is None:
            # Unrelated missing targets do not invalidate this source page, but
            # a covering unverified link must still block identity promotion.
            links.append(dict(link,candidate_qids=[],status='UNRESOLVED'))
            continue
        identical=[r for r in target['source_links'] if r['raw_start']==link['raw_start'] and r['raw_end']==link['raw_end']]
        if len(identical)!=1 or any(identical[0].get(k)!=v for k,v in link.items()):
            raise ValueError('Source link/ledger binding differs')
        links.append(dict(link,candidate_qids=target['candidate_qids'],status=identical[0]['component']['status']))
    event_qids=set().union(*names.values());initial={name.casefold().split()[0] for name in names}
    rows=[]
    for member in unit['occurrences']:
        oid=member['occurrence_id'];prior=old[oid];surface=member['processing_surface']
        if (member['entity_group']=='DATE' or ('EVENT_SEPARATE' in prior['reason'] and not prior.get('protected_exact'))
                or not (prior.get('qid') in event_qids or surface.casefold().split()[:1] and surface.casefold().split()[0] in initial)):
            continue
        # Uncertain source identity cannot be laundered through a visible name.
        if set(pool['occurrence_holds'].get(oid,[]))-{'UNAPPROVED_SOURCE_CONTEXT_SURFACE'}:continue
        after=correct_identities.refine(member,prior.get('qid'),raw,links,names,protected=prior.get('protected_exact',False))
        if after is None:continue
        before=dict(status=prior['status'],qid=prior.get('qid'),surface=surface)
        rows.append(dict(occurrence_id=oid,input_row=member['original_row_index'],original_group_id=prior['group_id'],
            before=before,after=after,changed=(prior['status'],prior.get('qid'),surface)!=(after['status'],after['qid'],after['surface']),
            source=rawref,source_pool=pool_ref,source_ledger=ledger_ref))
    return rows


def _apply(value,proposals,proof_ref):
    result=deepcopy(value);decisions={r['occurrence_id']:r for r in result['patch']['decisions']}
    changes={r['occurrence_id']:r for r in proposals if r['changed']}
    for row in result['results']:
        change=changes.get(row['occurrence_id'])
        if change is None:continue
        after=change['after'];oid=row['occurrence_id']
        evidence=dict(method=correct_identities.VERSION,correction=proof_ref,previous_decision=change['before'],
            source_route='SOURCE_CONTEXT_CORRECTION',none_decision=False,
            verified_visible_surface=dict(text=after['surface'],local_span=[after['start'],after['end']],raw_span=after['raw_span']),
            reason=after['reason'])
        enrichment=[r for r in row['reason'] if r.startswith(('EVENT_','DATE_'))]
        if after['status']=='IDENTITY':enrichment.append('EVENT_SOURCE_CONTEXT_CORRECTED')
        row.update(status=after['status'],qid=after['qid'],protected_exact=False,
            reason=sorted(set([after['reason']]+enrichment)),evidence=evidence)
        decisions.pop(oid,None)
        if after['status']=='IDENTITY':
            decisions[oid]=dict(occurrence_id=oid,qid=after['qid'],evidence=dict(evidence,decision='ACCEPTED_IDENTITY'))
    if changes:
        result['patch']['decisions']=[decisions[r['occurrence_id']] for r in result['results'] if r['occurrence_id'] in decisions]
        result['residual_patch']['decisions']=[r for r in result['patch']['decisions']
            if not next(x for x in result['results'] if x['occurrence_id']==r['occurrence_id'])['protected_exact']]
    return result


def refine_fresh(pending_ref,pool_ref,value,context_ref,output):
    """Recompute source-local proposals before sealing this fresh CPU unit."""
    rows=_proposals(pending_ref,pool_ref,value,_names(context_ref))
    proof=write_json(output,'fresh_context_proof.json',dict(schema='geoai-fresh-context-proof-v1',
        context=context_ref,source_pending_unit=pending_ref,source_pool=pool_ref,
        base_evaluation_sha256=content_hash(value),proposals=rows,raw_rows_unchanged=True))
    return _apply(value,rows,proof),proof


def _whole_record(qid,envelope):
    """Same full-record contract as native_record; missing is never reassigned."""
    entity=envelope.get('entity',{})
    return (envelope.get('requested_qid')==qid and entity.get('id')==qid
        and 'missing' not in entity and isinstance(entity.get('claims'),dict))


def prepare_native_registry(counts_ref,config_ref,output):
    """Select whole cached records for fresh accepted QIDs; never acquire or merge."""
    config=read_json(config_ref);previous=read_json(config['native_registry'])
    counts=read_json(read_json(counts_ref)['counts_snapshot']);wanted={r['qid'] for r in counts['identity_counts']}
    policy=read_json(config['source_policy']);verify_refs(policy)
    records=read_json(policy['scope_sources'])
    for q,node in read_json(policy['membership_sources']).items():records.setdefault(q,node)
    for q,node in read_json(policy['native_event_evidence']).items():
        records.setdefault(q,dict(record=node['raw_record'],source=dict(provider='WIKIDATA',file=node['source']['path'],
            sha256=node['source']['sha256'],line=node['source']['line'],record_id=q,revision=node['revision'],modified=node['modified']),coverage='FULL'))
    selected={}
    for q in sorted(wanted):
        old=previous['selected_references'].get(q)
        if old and old.get('coverage','FULL')=='FULL' and old.get('provenance') and _whole_record(q,old.get('envelope',{})):
            selected[q]=old;continue
        node=records.get(q)
        if node and node.get('coverage','FULL')=='FULL' and node.get('source'):
            envelope=dict(requested_qid=q,entity=node['record'])
            if _whole_record(q,envelope):selected[q]=dict(envelope=envelope,provenance=node['source'])
    # Historical correction metadata is not current identity custody.
    previous={key:value for key,value in previous.items() if key!='correction'}
    registry=write_json(output,'registry.json',dict(previous,selected_references=selected,requested_accepted_qids=sorted(wanted),
        missing_qids={q:'NO_COMPLETE_SAME_ID_SOURCE_WITHIN_DECLARED_SCOPE' for q in sorted(wanted-set(selected))},
        context_base_registry=config['native_registry'],fresh_counts=counts_ref,processor=artifact_ref(__file__),acquisition_performed=False))
    return write_json(output,'event_config.json',dict(config,native_registry=registry))



def verify_fresh_matching(unit_ref,matching_ref,context_ref):
    """Reproduce decisions from current pool/raw source, not mutable proposals."""
    import matching
    from fresh_cpu import evaluate_pool
    from support.backend import ROOT
    unit=read_json(unit_ref);matched=read_json(matching_ref);source.validate_unit(unit)
    receipt=read_json(matched['fresh_cpu_receipt']);proof_ref=matched['fresh_context'];proof=read_json(proof_ref)
    pending_locator=receipt['source_pending_unit']
    pending_ref=dict(path=str(Path(pending_locator['unit_directory'])/'unit.private.json'),sha256=pending_locator['unit_sha256'])
    pending=read_json(pending_ref);pool_ref=receipt['source_pool'];pool=read_json(pool_ref)
    if (matched.get('schema')!='geoai-fresh-matching-v1' or receipt.get('schema')!='geoai-fresh-cpu-execution-v1'
            or receipt.get('engine')!='organized' or matched['unit_ref']!=unit_ref
            or matched['original_cpu_receipt']!=matched['fresh_cpu_receipt']
            or receipt['fresh_context']!=proof_ref or proof['context']!=context_ref
            or proof['source_pending_unit']!=pending_ref or proof['source_pool']!=pool_ref
            or receipt['source_scope']!=pending['manifest'] or unit['manifest']!=pending['manifest']
            or receipt['policy_code']!=artifact_ref(matching.__file__)
            or receipt['policy']!=artifact_ref(ROOT/'config/matching_policy.json')
            or matched['policy_verification']!=receipt['outcomes']):
        raise ValueError('Fresh context matching custody differs')
    names=_names(context_ref)
    # A same-process hit rechecks every dependency byte and current processor.
    # Rehashed wrappers, changed source files and restarted processes replay.
    verify_refs(receipt);verify_refs(proof)
    read_bytes(dict(path=pending['manifest']['source_path'],sha256=pending['manifest']['source_sha256']))
    for path,digest in pool['source_sha256'].items():read_bytes(dict(path=path,sha256=digest))
    verified_key=content_hash([unit_ref,matching_ref,context_ref,artifact_ref(Path(__file__).parents[1]/'fresh_cpu.py')])
    if verified_key in _VERIFIED_MATCHING:return True
    base=evaluate_pool(pool,'organized')
    proposals=_proposals(pending_ref,pool_ref,base,names)
    expected_proof=dict(schema='geoai-fresh-context-proof-v1',context=context_ref,source_pending_unit=pending_ref,
        source_pool=pool_ref,base_evaluation_sha256=content_hash(base),proposals=proposals,raw_rows_unchanged=True)
    if content_hash(proof)!=content_hash(expected_proof):raise ValueError('Fresh context proof does not reproduce')
    value=_apply(base,proposals,proof_ref);manifest=pending['manifest']
    version=(matching.POLICY['version']+':fresh:'+manifest['input_sha256'][:12]+':'+str(manifest['page_id'])
        +':'+str(manifest['support_revision_id'])+':context:'+proof_ref['sha256'][:12])
    value['patch']['decision_version']=version
    by_id={r['occurrence_id']:r for r in value['results']}
    expected=deepcopy(pending)
    expected.update(version=version,prior_version=pending['version'],decisions=value['patch']['decisions'],
        pending_evidence=[dict(r,status='PENDING',reason=by_id[r['occurrence_id']]['reason'],evidence=by_id[r['occurrence_id']]['evidence'])
            for r in pending['pending_evidence'] if by_id[r['occurrence_id']]['status']=='PENDING'])
    outcomes=[dict(r,reason=r['reason']+(['PENDING_NO_VERIFIED_CONTEXT']
        if 'UNAPPROVED_SOURCE_CONTEXT_SURFACE' in r['reason'] else [])) for r in value['results']]
    if (content_hash(unit)!=content_hash(expected) or matched['decision_version']!=version
            or matched['source_scope']!={k:manifest[k] for k in source.SCOPE_FIELDS}
            or matched['input_occurrences_sha256']!=content_hash(sorted(unit['occurrences'],key=lambda r:r['occurrence_id']))
            or content_hash(read_json(receipt['decision_patch']))!=content_hash(value['patch'])
            or content_hash(read_json(receipt['group_scores']))!=content_hash(base['group_cases'])
            or content_hash(read_json(receipt['outcomes']))!=content_hash(outcomes)):
        raise ValueError('Fresh context unit or outcomes do not reproduce')
    if len(_VERIFIED_MATCHING)>=2048:_VERIFIED_MATCHING.clear()
    _VERIFIED_MATCHING.add(verified_key)
    return True


def verify_fresh_generation(fresh,config_ref):
    """Verify every current source head, including a saved same-run stage result."""
    context=fresh['fresh_context'];units=fresh['units'];matches=fresh['matches']
    if (read_json(context)['config']!=config_ref or fresh.get('engine')!='organized'
            or fresh.get('checkpoint_reused_units')!=0 or fresh.get('newly_computed_units')!=len(units)
            or len(matches)!=len(units) or len(fresh['preparation']['units'])!=len(units)):
        raise ValueError('Fresh context requires a complete newly computed source frontier')
    for unit_ref,match_ref,manifest in zip(units,matches,fresh['preparation']['units']):
        if read_json(unit_ref)['manifest']!=manifest:raise ValueError('Fresh source manifest differs')
        verify_fresh_matching(unit_ref,match_ref,context)
    return True
