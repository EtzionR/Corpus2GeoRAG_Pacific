"""Source-bound corrections of affected reduced-input occurrences only."""
from copy import deepcopy
import hashlib
import json

VERSION = 'native-event-visible-context-correction-v1'


def refine(member, old_qid, raw, links, names, *, protected=False):
    """Complete a visible canonical Event name; never infer it from a fragment.

    Examples: two `Battle of` spans may name different battles. A place-like
    `Iwo Jima` span stays pending without protected, source-bound identity.
    Names/QIDs supplied here must already have approved class and P361 proof.
    """
    text=member['prepared_text'];a=member['processing_surface_start'];b=member['processing_surface_end']
    surface=member['processing_surface'];left=member['selected_raw_start'];right=member['selected_raw_end']
    event_qids=set().union(*names.values())
    matching=[]
    for name,qids in names.items():
        end=a+len(name)
        if (text[a:end].casefold()==name.casefold()
                and (end==len(text) or not text[end].isalnum())
                and name.casefold().startswith(surface.casefold()) and end>=b):
            matching.append((end,name,set(qids)))
    exact=[r for r in matching if r[0]==b]
    incomplete=(surface.casefold().split()[-1:] in [['of'],['on'],['at'],['for']]
        and any(name.casefold().startswith(surface.casefold()+' ') for name in names))
    covering=[r for r in links if r['anchor_start']<=left<right<=r['anchor_end']]
    event_link=any(set(r.get('candidate_qids',[])) & event_qids for r in covering)
    relevant=old_qid in event_qids or bool(matching) or (incomplete and member['entity_group']=='MISC') or event_link
    if not relevant:return None
    proof=dict(version=VERSION,original_surface=surface,original_local_span=[a,b],original_raw_span=[left,right],links=covering)
    def pending(reason):
        return dict(status='PENDING',qid=None,surface=surface,start=a,end=b,raw_span=[left,right],reason=reason,proof=proof)
    if text[a:b]!=surface or raw[left:right]!=surface:return pending('UNVERIFIED_SOURCE_SURFACE')
    if len(covering)>1:return pending('AMBIGUOUS_SOURCE_LINK')
    link=covering[0] if covering else None
    target=None
    if link:
        qids=set(link.get('candidate_qids',[]))
        if link.get('status')!='IN' or len(qids)!=1:return pending('UNRESOLVED_SOURCE_TARGET')
        target=next(iter(qids))
        if target not in event_qids:
            return pending('SOURCE_TARGET_DISAGREES_WITH_EVENT') if old_qid in event_qids else None
    # Raw NER type cannot veto a protected alias with the same unique source
    # target. Validate binding/ambiguity first; visible-name conflicts stay below.
    if protected and target is not None and target==old_qid and not matching:return None
    if member['entity_group'] in {'LOC','PER','ORG'} and not matching:
        return pending('SOURCE_EVENT_ROLE_CONFLICT') if old_qid in event_qids or event_link else None
    if matching:
        # Longest fully visible canonical label; a shorter prefix is not a
        # competing complete name (Battle of Leyte vs Battle of Leyte Gulf).
        end=max(r[0] for r in matching);choices={q for e,n,qs in matching if e==end for q in qs}
        if target is not None:
            if target not in choices:return pending('SOURCE_TARGET_AND_VISIBLE_NAME_DISAGREE')
            choices={target}
        if len(choices)!=1:return pending('AMBIGUOUS_CANONICAL_EVENT_NAME')
        qid=next(iter(choices));value=text[a:end];raw_end=left+len(value)
        if raw[left:raw_end]!=value:return pending('UNVERIFIED_VISIBLE_COMPLETION')
        if protected and old_qid!=qid:return pending('CONFLICTING_PROTECTED_EXACT')
        if old_qid==qid and end==b:return None
        return dict(status='IDENTITY',qid=qid,surface=value,start=a,end=end,raw_span=[left,raw_end],
            reason='PROVEN_SOURCE_CANONICAL_EVENT_NAME',proof=dict(proof,canonical_qids=sorted(choices),visible_text=value))
    # A source-linked alias can retain an existing MISC Event identity. It
    # cannot create a new identity without a full canonical-name proof.
    if old_qid in event_qids and target==old_qid and member['entity_group']=='MISC':return None
    if old_qid in event_qids or incomplete:return pending('INCOMPLETE_OR_AMBIGUOUS_EVENT_SURFACE')
    return None


def replacement(unit, proposals, audit_ref):
    """Replace decisions only; closed source members and their raw spans are immutable."""
    result=deepcopy(unit);members={m['occurrence_id']:m for m in unit['occurrences']}
    decisions={r['occurrence_id']:deepcopy(r) for r in unit['decisions']}
    pending={r['occurrence_id']:deepcopy(r) for r in unit['pending_evidence']}
    seen=set()
    for row in proposals:
        if not row['changed']:continue
        oid=row['occurrence_id']
        if oid in seen or oid not in members:raise ValueError('Correction occurrence membership differs')
        seen.add(oid);old=decisions.get(oid);member=members[oid]
        before=dict(status=('IDENTITY' if old.get('qid') else 'NONE') if old else 'PENDING',
            qid=old.get('qid') if old else None,surface=member['processing_surface'])
        if before!=row['before']:raise ValueError('Correction expected prior decision differs')
        after=row['after']
        if after['status'] not in {'IDENTITY','PENDING'} or (after['status']=='IDENTITY')!=(after['qid'] is not None):
            raise ValueError('Invalid correction status/QID')
        evidence=dict(method=VERSION,correction=audit_ref,previous_decision=before,
            source_route='SOURCE_CONTEXT_CORRECTION',none_decision=False,
            verified_visible_surface=dict(text=after['surface'],local_span=[after['start'],after['end']],
                raw_span=after['raw_span']),reason=after['reason'])
        decisions.pop(oid,None);pending.pop(oid,None)
        if after['status']=='IDENTITY':
            decisions[oid]=dict(occurrence_id=oid,qid=after['qid'],evidence=dict(evidence,decision='ACCEPTED_IDENTITY'))
        else:
            pending[oid]=dict(occurrence_id=oid,source_row_index=member['source_row_index'],raw_type=member['entity_group'],
                status='PENDING',none_decision=False,reason=[after['reason']],evidence=evidence)
    result['decisions']=[decisions[m['occurrence_id']] for m in unit['occurrences'] if m['occurrence_id'] in decisions]
    result['pending_evidence']=[pending[m['occurrence_id']] for m in unit['occurrences'] if m['occurrence_id'] in pending]
    result.update(prior_version=unit['version'],version=unit['version']+':'+VERSION+':'+audit_ref['sha256'][:12],
        source_context_correction=audit_ref)
    return result
