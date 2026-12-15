"""Frozen C2 commit import is not fresh candidate construction or completion."""
import copy
import json
from pathlib import Path
import pytest
import matching
from source_artifacts import artifact_ref,read_json,write_json
from support.artifact_io import content_hash
from test_source import unit_fixture

ROOT=Path(__file__).resolve().parents[1]


def fixture(tmp_path,held=False):
    pending,_=unit_fixture(tmp_path)
    source=tmp_path/'source';source.mkdir()
    write_json(source,'unit.json',pending['manifest'])
    row=pending['occurrences'][0];oid=row['occurrence_id'];gid='g1'
    write_json(source,'groups.json',dict(groups=[dict(group_id=gid,key=dict(word='Tokyo'),members=[row])]))
    pending_ref=write_json(source/'sealed_pending','unit.private.json',pending)
    raw=source/'sealed_pending/source.private.bin';raw.write_bytes(Path(pending['manifest']['source_path']).read_bytes())
    pins={str(p):artifact_ref(p)['sha256'] for p in (source/'unit.json',source/'groups.json',Path(pending_ref['path']),raw)}
    pool=dict(status='C2_PURE_POOL_INPUT_ONLY',source_directory=str(source),source_unit=pending['manifest'],
        groups=[dict(id=gid,name='Tokyo')],entities=[dict(id='Q1',name='Tokyo',aliases=[])],complete=True,
        all_occurrence_mapping=[dict(occurrence_id=oid,source_row_index=row['original_row_index'],group_id=gid,
            route='ORDINARY_MODEL_INPUT',protected_exact_qid=None,page_id=4,processing_revision_id=17)],
        protected_exact=[],occurrence_holds={oid:['UNAPPROVED_SOURCE_CONTEXT_SURFACE']} if held else {},
        deferred_routes=dict(event_candidates=[],groups=[]),unresolved_targets=[],source_sha256=pins,
        source_evidence_descriptor={},active_promotion=False,route_counts={'ORDINARY_MODEL_INPUT':1})
    pool_ref=write_json(tmp_path/'pool','pool.json',pool)
    value=matching.match_pool(pool['groups'],pool['entities'],pool['all_occurrence_mapping'],[],pool['occurrence_holds'])
    value['patch']['decision_version']=matching.POLICY['version']+':C2v3:4:17'
    for decision in value['patch']['decisions']:
        decision['evidence'].update(source_pool=pool_ref,source_group=gid,source_sha256=pending['manifest']['source_sha256'])
    sealed=copy.deepcopy(pending);sealed['version']=value['patch']['decision_version'];sealed['decisions']=value['patch']['decisions']
    if sealed['decisions']:sealed['pending_evidence']=[]
    sealed_ref=write_json(tmp_path/'sealed','unit.private.json',sealed)
    receipt=dict(status='VERIFIED_CPU_TRIGRAM_EXECUTION',execution='EXECUTED_LOCAL_CPU',order_index=0,
        source_pool=pool_ref,source_pending_unit=dict(unit_directory=str(source/'sealed_pending'),unit_sha256=pending_ref['sha256']),
        source_scope=pending['manifest'],source_evidence_descriptor={},
        policy=artifact_ref(ROOT/'tests/fixtures/approved_policy.json'),policy_code=artifact_ref(ROOT/'tests/fixtures/c2_policy_code.txt'),
        decision_patch=write_json(tmp_path/'cpu','decision_patch.json',value['patch']),
        outcomes=write_json(tmp_path/'cpu','occurrence_outcomes.json',value['results']),
        group_scores=write_json(tmp_path/'cpu','group_scores.json',value['group_cases']),model_calls=0,learned_decisions_reused=False)
    cpu=write_json(tmp_path/'cpu','CPU_policy_receipt.json',receipt)
    head=dict(version=sealed['version'],sha256=content_hash(sealed))
    commit=dict(status='CPU_COMMITTED_PENDING_DOWNSTREAM',order_index=0,source_scope=sealed['manifest'],
        active_head=head,sealed_unit=dict(unit_directory=str(tmp_path/'sealed'),unit_sha256=sealed_ref['sha256']),policy_receipt=cpu)
    commit_ref=write_json(tmp_path/'commit','unit.json',commit)
    frontier=dict(status='READY_CPU_ONLY',active_units=1,frontier=[dict(scope=[sealed['manifest'][k] for k in
        ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')],active_head=head,evidence=commit_ref)])
    return commit_ref,write_json(tmp_path/'frontier','receipt.json',frontier)


def call(commit,frontier,out):
    assert hasattr(matching,'prepare_c2_matching'),'Missing verified C2 admitted-commit bridge'
    return matching.prepare_c2_matching(commit,frontier,out)


def test_c2_import_binds_active_unit_and_replay_without_completion(tmp_path):
    commit,frontier=fixture(tmp_path)
    ref=call(commit,frontier,tmp_path/'out');result=read_json(ref)
    assert result['decision_version']==read_json(commit)['active_head']['version']
    assert result['source_scope']['page_id']==4
    assert read_json(result['unit_ref'])['occurrences'][0]['occurrence_id']=='unchanged-id'
    assert result['consumer_completion_admitted'] is False
    assert call(commit,frontier,tmp_path/'out')==ref


def test_c2_context_alias_preserves_original_and_requires_execution(tmp_path):
    commit,frontier=fixture(tmp_path,held=True)
    matching_ref=call(commit,frontier,tmp_path/'out');value=read_json(matching_ref)
    rows=read_json(value['policy_verification'])
    assert rows[0]['reason']==['UNAPPROVED_SOURCE_CONTEXT_SURFACE','PENDING_NO_VERIFIED_CONTEXT']
    import complete_special_cases as routes
    derived=routes.prepare_special_case_inputs([value['unit_ref']],[matching_ref],tmp_path/'route-inputs')
    assert read_json(derived)['units'][0]['required_routes']=={'context_route':['unchanged-id']}
    report=read_json(routes.verify_special_case_receipts(derived,[],None,tmp_path/'routes'))
    assert report['complete'] is False


@pytest.mark.parametrize('fault',['frontier-head','frontier-scope','unit-sha','receipt-scope','policy','source-pin','outcomes'])
def test_c2_rejects_unbound_or_changed_inputs_before_output(tmp_path,fault):
    commit,frontier=fixture(tmp_path)
    c=read_json(commit);f=read_json(frontier);cpu=read_json(c['policy_receipt'])
    if fault=='frontier-head':f['frontier'][0]['active_head']['version']='stale'
    elif fault=='frontier-scope':f['frontier'][0]['scope'][2]=999
    elif fault=='unit-sha':c['sealed_unit']['unit_sha256']='0'*64
    elif fault=='receipt-scope':cpu['source_scope']['page_id']=999
    elif fault=='policy':cpu['policy']['sha256']='0'*64
    elif fault=='source-pin':Path(read_json(cpu['source_pool'])['source_directory'],'groups.json').write_text('{}')
    else:Path(cpu['outcomes']['path']).write_text('[]')
    if fault in {'receipt-scope','policy'}:c['policy_receipt']=write_json(tmp_path/'changed-cpu','receipt.json',cpu)
    if fault in {'unit-sha','receipt-scope','policy'}:
        commit=write_json(tmp_path/'changed-commit','unit.json',c);f['frontier'][0]['evidence']=commit
    if fault in {'frontier-head','frontier-scope','unit-sha','receipt-scope','policy'}:
        frontier=write_json(tmp_path/'changed-frontier','receipt.json',f)
    with pytest.raises(ValueError):call(commit,frontier,tmp_path/'out')
    assert not (tmp_path/'out').exists()


@pytest.mark.parametrize('field',['outcomes','decision_patch'])
def test_c2_rehashed_saved_output_still_requires_exact_replay(tmp_path,field):
    commit,frontier=fixture(tmp_path)
    c=read_json(commit);f=read_json(frontier);cpu=read_json(c['policy_receipt'])
    data=read_json(cpu[field])
    if field=='outcomes':data[0]['qid']='Q999'
    else:data['decision_version']='uncommitted-version'
    cpu[field]=write_json(tmp_path/'changed-output','data.json',data)
    c['policy_receipt']=write_json(tmp_path/'changed-cpu','receipt.json',cpu)
    commit=write_json(tmp_path/'changed-commit','unit.json',c)
    f['frontier'][0]['evidence']=commit
    frontier=write_json(tmp_path/'changed-frontier','receipt.json',f)
    with pytest.raises(ValueError,match='replay'):
        call(commit,frontier,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_c2_correction_descriptor_cannot_be_rebound(tmp_path):
    commit,frontier=fixture(tmp_path)
    c=read_json(commit);f=read_json(frontier);cpu=read_json(c['policy_receipt'])
    cpu['source_evidence_descriptor']={'unverified':'another source'}
    c['policy_receipt']=write_json(tmp_path/'changed-cpu','receipt.json',cpu)
    commit=write_json(tmp_path/'changed-commit','unit.json',c);f['frontier'][0]['evidence']=commit
    frontier=write_json(tmp_path/'changed-frontier','receipt.json',f)
    with pytest.raises(ValueError,match='correction descriptor'):
        call(commit,frontier,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_c2_rehashed_pool_source_scope_still_matches_active_unit(tmp_path):
    commit,frontier=fixture(tmp_path,held=True)
    c=read_json(commit);f=read_json(frontier);cpu=read_json(c['policy_receipt']);pool=read_json(cpu['source_pool'])
    pool['source_unit']['page_id']=999
    path=Path(pool['source_directory'])/'unit.json'
    path.write_text(json.dumps(pool['source_unit']))
    pool['source_sha256'][str(path)]=artifact_ref(path)['sha256']
    cpu['source_pool']=write_json(tmp_path/'changed-pool','pool.json',pool)
    c['policy_receipt']=write_json(tmp_path/'changed-cpu','receipt.json',cpu)
    commit=write_json(tmp_path/'changed-commit','unit.json',c);f['frontier'][0]['evidence']=commit
    frontier=write_json(tmp_path/'changed-frontier','receipt.json',f)
    with pytest.raises(ValueError,match='pool source scope'):
        call(commit,frontier,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def legacy_fixture(tmp_path, status='CPU_POLICY_AND_DURABLE_CONTRIBUTION_SAVED'):
    """Older transport has no commit head; both snapshots must bind sealed content."""
    commit, frontier = fixture(tmp_path, held=True)
    c, f = read_json(commit), read_json(frontier)
    head = c.pop('active_head')
    scope = c.pop('source_scope')
    c['status'] = status
    commit = write_json(tmp_path/'legacy-result', 'unit_result.json', c)
    shared = dict(frontier=[dict(scope={k: scope[k] for k in
        ('input_sha256','wiki_site','page_id','support_revision_id','source_sha256','policy_version')},
        decision_version=head['version'], contribution_sha256=head['sha256'])])
    shared_ref = write_json(tmp_path/'legacy-counts', 'counts_snapshot.json', shared)
    f['frontier'][0]['evidence'] = shared_ref
    return commit, write_json(tmp_path/'legacy-frontier', 'receipt.json', f)


@pytest.mark.parametrize('status', ['CPU_POLICY_AND_DURABLE_CONTRIBUTION_SAVED',
    'CPU_SEALED_PENDING_REQUIRED_ROUTES', 'CPU_SEALED_SOURCE_PENDING'])
def test_c2_legacy_shared_snapshot_binds_head_without_claiming_completion(tmp_path, status):
    commit, frontier = legacy_fixture(tmp_path, status)
    ref = call(commit, frontier, tmp_path/'out')
    result = read_json(ref)
    assert result['admission_transport'] == 'legacy-shared-counts-snapshot'
    assert result['admission_evidence'] == read_json(frontier)['frontier'][0]['evidence']
    assert result['consumer_completion_admitted'] is False
    assert read_json(result['policy_verification'])[0]['status'] == 'PENDING'
    assert call(commit, frontier, tmp_path/'out') == ref


@pytest.mark.parametrize('fault', ['snapshot-head', 'snapshot-version', 'snapshot-scope',
    'duplicate-scope', 'frontier-head', 'unrelated-cpu', 'unknown-status', 'result-scope'])
def test_c2_legacy_rejects_unbound_rehashed_transport(tmp_path, fault):
    commit, frontier = legacy_fixture(tmp_path)
    c, f = read_json(commit), read_json(frontier)
    shared = read_json(f['frontier'][0]['evidence'])
    if fault == 'snapshot-head': shared['frontier'][0]['contribution_sha256'] = '0'*64
    elif fault == 'snapshot-version': shared['frontier'][0]['decision_version'] = 'old'
    elif fault == 'snapshot-scope': shared['frontier'][0]['scope']['page_id'] = 999
    elif fault == 'duplicate-scope': shared['frontier'].append(copy.deepcopy(shared['frontier'][0]))
    elif fault == 'frontier-head': f['frontier'][0]['active_head']['version'] = 'old'
    elif fault == 'unknown-status': c['status'] = 'UNVERIFIED_LOCAL_RESULT'
    elif fault == 'result-scope': c['page_id'] = 999
    else:
        cpu = read_json(c['policy_receipt']);cpu['source_scope']['page_id'] = 999
        c['policy_receipt'] = write_json(tmp_path/'unrelated-cpu', 'receipt.json', cpu)
    f['frontier'][0]['evidence'] = write_json(tmp_path/'changed-shared', 'snapshot.json', shared)
    commit = write_json(tmp_path/'changed-legacy-result', 'result.json', c)
    frontier = write_json(tmp_path/'changed-legacy-frontier', 'receipt.json', f)
    with pytest.raises(ValueError): call(commit, frontier, tmp_path/'out')
    assert not (tmp_path/'out').exists()
