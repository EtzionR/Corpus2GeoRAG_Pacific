"""Reproduce source corrections from immutable baseline evidence before admission."""
from functools import lru_cache
from pathlib import Path

from source_artifacts import artifact_ref,read_json,read_bytes
from support.artifact_io import content_hash

ROOT=Path(__file__).resolve().parents[1]
BASE_FRONTIER='9d7b65504cfe690f6b1aa7510579b6db9a740c767638c10205aa9ae0ed7c1b51'
BASE_INVENTORY='5f52386fc145dce83917fae7054baa84c02486bedd00e1a094ba191a2a1e02ea'


@lru_cache(maxsize=1)
def _catalog(plan_path,plan_sha):
    from audit_context_corrections import catalog
    plan=read_json(dict(path=plan_path,sha256=plan_sha))
    if plan['original_frontier']['sha256']!=BASE_FRONTIER or plan['inventory']['sha256']!=BASE_INVENTORY:
        raise ValueError('Correction baseline is not the authorized reduced snapshot')
    config=read_json(plan['config']);supplied=read_json(plan['catalog'])
    if (config['source_policy']['sha256']!='bb3124482d1f75c427c1c2fa55383e46a21e2a30ce06f3aae586c1dec3aa6391'
            or config['native_registry']['sha256']!='0b2555aaeb06717ac78cbbb3e6a455776347bfed8138b24fda534ffd99cf6f9c'):
        raise ValueError('Correction source policy/registry is not the approved snapshot')
    names,actual=catalog(config)
    if content_hash(actual)!=content_hash(supplied):raise ValueError('Correction catalog does not reproduce')
    entries=read_json(plan['inventory'])['units']
    return names,{content_hash(e['unit']):e for e in entries}


def verify_context_matching(unit_ref,unit,matching):
    """A rehashed mutable correction ledger cannot authorize a different identity."""
    from audit_context_corrections import unit_proposals
    from correct_identities import replacement
    proof=matching['context_correction']
    if proof['processor']!=artifact_ref(ROOT/'correct_identities.py'):raise ValueError('Correction processor changed')
    if proof['adapter']!=artifact_ref(ROOT/'apply_context_corrections_r2.py'):raise ValueError('Correction admission adapter changed')
    read_bytes(proof['audit_actor']);audit=read_json(proof['audit']);original=audit['original']
    names,entries=_catalog(proof['plan']['path'],proof['plan']['sha256'])
    if entries.get(content_hash(original['unit']))!=original:raise ValueError('Correction original unit is outside the frozen inventory')
    if proof['original_matching']!=original['matching']:raise ValueError('Correction original matching binding differs')
    old,rows,_=unit_proposals(original,names)
    if content_hash(rows)!=content_hash(audit['proposals']):raise ValueError('Correction evidence does not reproduce from source')
    expected=replacement(old,rows,proof['audit'])
    if content_hash(expected)!=content_hash(unit):raise ValueError('Corrected unit differs from source-authorized replacement')
    before=read_json(original['outcomes']);changes={r['occurrence_id']:r for r in rows if r['changed']}
    for row in before:
        change=changes.get(row['occurrence_id'])
        if not change:continue
        after=change['after'];context=[after['status'],after['qid'],after['surface'],row['occurrence_id'] if after['status']=='PENDING' else None]
        row.update(status=after['status'],qid=after['qid'],group_id='context-'+content_hash(context),
            reason=['SOURCE_CONTEXT_CORRECTED' if after['status']=='IDENTITY' else after['reason']],
            protected_exact=False,evidence=dict(method=__import__('correct_identities').VERSION,correction=proof['audit'],prior=change['before']))
    if content_hash(read_json(matching['policy_verification']))!=content_hash(before):raise ValueError('Corrected route outcomes differ from authorized replacements')
    return True
