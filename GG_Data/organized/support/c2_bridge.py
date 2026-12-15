"""Replay/import one admitted C2v3 commit; never build candidates or apply patches.

The caller selects a hash-pinned immutable frontier. Its exact commit/head is the
authority, not list position or a CPU-success flag. Original source evidence and
all saved policy outputs must still agree before this bridge emits route inputs.
"""
from copy import deepcopy
from pathlib import Path
import sys
import matching as core
from source import validate_unit
from source_artifacts import artifact_ref,read_bytes,read_json,write_json
from support.artifact_io import content_hash

FIELDS=('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')
POLICY_CODE='817265683587cd6c50c5546603283b583bf55320b5bceef1d0589611a3be6f47'
ADOPTER_CODE='455774877020925b41d110c77ec65597afaa000698bff0465bd4674af3c69606'
# Exact alias from the pinned current check_routes.py (632e4de8...); it does not
# change an identity or claim execution of the required context processor.
CONTEXT_ALIAS={'UNAPPROVED_SOURCE_CONTEXT_SURFACE':'PENDING_NO_VERIFIED_CONTEXT'}
LEGACY_STATUSES={'CPU_POLICY_AND_DURABLE_CONTRIBUTION_SAVED',
    'CPU_SEALED_PENDING_REQUIRED_ROUTES','CPU_SEALED_SOURCE_PENDING'}


def equal(left,right,message):
    if content_hash(left)!=content_hash(right):
        raise ValueError(message)


def prepare(commit_ref,frontier_ref,output_dir):
    """Return active-unit matching custody after exact source and policy replay."""
    pins=[]
    def load(ref):
        value=read_json(ref);pins.append(ref);return value
    commit,frontier=load(commit_ref),load(frontier_ref)
    legacy=commit.get('status') in LEGACY_STATUSES
    if (not legacy and commit.get('status')!='CPU_COMMITTED_PENDING_DOWNSTREAM') or frontier.get('status')!='READY_CPU_ONLY':
        raise ValueError('Supported admitted C2 commit and immutable frontier required')
    sealed=commit['sealed_unit']
    unit_ref=dict(path=str(Path(sealed['unit_directory'])/'unit.private.json'),sha256=sealed['unit_sha256'])
    unit=load(unit_ref);validate_unit(unit)
    scope={key:unit['manifest'][key] for key in FIELDS}
    head=dict(version=unit['version'],sha256=content_hash(unit))
    entries=frontier['frontier']
    # The first13 units predate individual commit receipts. Their pinned shared
    # counts snapshot admits each canonical content hash and decision version.
    # Derive scope from the sealed unit and prove it in BOTH snapshots; never
    # manufacture missing commit fields or treat a legacy success flag as proof.
    selected=[row for row in entries if (content_hash(row.get('scope'))==content_hash([scope[k] for k in FIELDS])
        if legacy else row.get('evidence',{}).get('sha256')==commit_ref['sha256'])]
    if len(selected)!=1 or frontier['active_units']!=len(entries):
        raise ValueError('C2 commit is not uniquely selected by frontier')
    entry=selected[0];admission=load(entry['evidence'])
    equal(entry['scope'],[scope[key] for key in FIELDS],'C2 frontier source scope differs')
    equal(entry['active_head'],head,'C2 frontier active decision differs')
    if legacy:
        selected_heads=[row for row in admission.get('frontier',[]) if content_hash(row.get('scope'))==content_hash(scope)]
        if len(selected_heads)!=1 or 'order_index' in entry:
            raise ValueError('C2 legacy shared snapshot must uniquely admit source scope')
        row=selected_heads[0]
        equal(dict(version=row['decision_version'],sha256=row['contribution_sha256']),head,'C2 legacy admitted head differs')
        for key,source_key in (('page_id','page_id'),('processing_revision_id','support_revision_id')):
            if key in commit:equal(commit[key],scope[source_key],'C2 legacy result source differs')
    else:
        equal(commit['active_head'],head,'C2 commit active decision differs')
        equal(commit['source_scope'],unit['manifest'],'C2 committed source differs')
    cpu=load(commit['policy_receipt'])
    if (cpu.get('status')!='VERIFIED_CPU_TRIGRAM_EXECUTION' or cpu.get('execution')!='EXECUTED_LOCAL_CPU'
            or cpu.get('model_calls')!=0 or cpu.get('learned_decisions_reused') is not False):
        raise ValueError('Verified CPU policy receipt required')
    equal(cpu['source_scope'],unit['manifest'],'C2 CPU source scope differs')
    if cpu['policy']['sha256']!=core.POLICY_SHA256 or cpu['policy_code']['sha256']!=POLICY_CODE:
        raise ValueError('C2 approved policy differs')
    read_bytes(cpu['policy']);read_bytes(cpu['policy_code']);pins.extend([cpu['policy'],cpu['policy_code']])
    pool=load(cpu['source_pool'])
    if pool.get('status')!='C2_PURE_POOL_INPUT_ONLY' or type(pool['complete']) is not bool:
        raise ValueError('Pinned declared C2 pool required')
    for path,digest in pool['source_sha256'].items():
        ref=dict(path=path,sha256=digest);read_bytes(ref);pins.append(ref)
    source_dir=Path(pool['source_directory'])
    equal(pool['source_unit'],load(artifact_ref(source_dir/'unit.json')),'C2 pool source record differs')
    equal(pool['source_unit'],unit['manifest'],'C2 pool source scope differs from active unit')
    pending_ref=dict(path=str(Path(cpu['source_pending_unit']['unit_directory'])/'unit.private.json'),sha256=cpu['source_pending_unit']['unit_sha256'])
    pending=load(pending_ref);validate_unit(pending)
    if pending['decisions']:
        raise ValueError('C2 source seed contains learned decisions')
    equal(pending['manifest'],unit['manifest'],'C2 pending/active source scope differs')
    equal(pending['occurrences'],unit['occurrences'],'C2 original occurrence values differ')
    raw_ref=dict(path=str(Path(cpu['source_pending_unit']['unit_directory'])/'source.private.bin'),sha256=scope['source_sha256'])
    read_bytes(raw_ref);pins.append(raw_ref)
    equal(cpu['source_evidence_descriptor'],pool['source_evidence_descriptor'],'C2 correction descriptor differs')
    adopter=artifact_ref(Path(__file__).with_name('c2_source_evidence.py'))
    if adopter['sha256']!=ADOPTER_CODE or sys.flags.optimize:
        raise ValueError('Pinned source-correction verifier requires normal assertion mode')
    read_bytes(adopter);pins.append(adopter)
    from support.c2_source_evidence import adopt_source_evidence
    try:
        corrected=adopt_source_evidence(pool,pool['source_evidence_descriptor'])
    except AssertionError as error:
        raise ValueError('C2 source correction evidence failed') from error
    equal(corrected,pool,'C2 source corrections are not verified/idempotent')
    groups=load(artifact_ref(source_dir/'groups.json'))['groups']
    members={row['occurrence_id']:group['group_id'] for group in groups for row in group['members']}
    mappings=pool['all_occurrence_mapping'];ids=[row['occurrence_id'] for row in unit['occurrences']]
    if (len(mappings)!=len(ids) or len(members)!=len(ids) or set(members)!=set(ids)
            or len({row['occurrence_id'] for row in mappings})!=len(ids)
            or not set(pool['occurrence_holds'])<=set(ids)):
        raise ValueError('C2 occurrence/group membership differs')
    for row in mappings:
        if (row['group_id']!=members[row['occurrence_id']] or type(row['page_id']) is not type(scope['page_id'])
                or row['page_id']!=scope['page_id'] or type(row['processing_revision_id']) is not type(scope['support_revision_id'])
                or row['processing_revision_id']!=scope['support_revision_id']):
            raise ValueError('C2 occurrence/source binding differs')
    value=core.match_pool(pool['groups'],pool['entities'],mappings,pool['protected_exact'],pool['occurrence_holds'],complete=pool['complete'])
    version=core.POLICY['version']+':C2v3:'+str(scope['page_id'])+':'+str(scope['support_revision_id'])
    if unit['version']!=version:
        raise ValueError('C2 active policy decision version differs')
    value['patch']['decision_version']=version
    by_oid={row['occurrence_id']:row['group_id'] for row in mappings}
    for decision in value['patch']['decisions'][len(pool['protected_exact']):]:
        decision['evidence'].update(source_pool=cpu['source_pool'],source_group=by_oid[decision['occurrence_id']],source_sha256=scope['source_sha256'])
    equal(value['group_cases'],load(cpu['group_scores']),'C2 group scores differ from verified replay')
    outcomes=load(cpu['outcomes']);equal(value['results'],outcomes,'C2 outcomes differ from verified replay')
    patch=load(cpu['decision_patch']);equal(value['patch'],patch,'C2 patch differs from verified replay')
    equal({d['occurrence_id']:d for d in unit['decisions']},{d['occurrence_id']:d for d in patch['decisions']},'C2 sealed decisions differ from replay')
    routing=[];aliases=[]
    for row in outcomes:
        added=[alias for original,alias in CONTEXT_ALIAS.items() if original in row['reason'] and alias not in row['reason']]
        routing.append(dict(row,reason=row['reason']+added))
        if added:aliases.append(dict(occurrence_id=row['occurrence_id'],original_reasons=row['reason'],added_route_aliases=added))
    for ref in pins:read_bytes(ref)
    evidence=write_json(output_dir,'all_occurrence_decision_evidence.json',routing)
    alias_ref=write_json(output_dir,'explicit_context_reason_aliases.json',dict(mapping=CONTEXT_ALIAS,rows=aliases,original_evidence=cpu['outcomes']))
    return write_json(output_dir,'matching.json',dict(schema='geoai-c2-admitted-matching-v1',unit_ref=unit_ref,
        source_scope=scope,decision_version=version,input_occurrences_sha256=content_hash(sorted(unit['occurrences'],key=lambda row:row['occurrence_id'])),
        policy_verification=evidence,reason_alias_evidence=alias_ref,original_cpu_receipt=commit['policy_receipt'],
        admission_transport='legacy-shared-counts-snapshot' if legacy else 'individual-cpu-commit',admission_evidence=entry['evidence'],
        frozen_frontier=frontier_ref,cpu_commit=commit_ref,source_correction_verifier=adopter,adapter=artifact_ref(__file__),
        verified_policy_outputs_equal=True,raw_rows_unchanged=True,consumer_completion_admitted=False,publication=False))
