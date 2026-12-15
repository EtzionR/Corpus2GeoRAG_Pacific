"""Global denominators, exact replay and source-frontier custody; generated only."""
import copy
import importlib.util
from pathlib import Path
import pytest
from source_artifacts import artifact_ref, read_json, write_json
from support.artifact_io import content_hash
from test_source import unit_fixture

ROOT = Path(__file__).resolve().parents[1]


def api():
    path = ROOT/'counts.py'
    assert path.exists(), 'Missing isolated full-reference counts adapter'
    spec = importlib.util.spec_from_file_location('candidate_counts', path)
    module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def unit(tmp_path, page, index, qid):
    directory = tmp_path/f'page-{page}';directory.mkdir()
    u, _ = unit_fixture(directory, original_index=index, oid=f'o{index}')
    u['manifest']['page_id'] = page
    u['shards'][0]['page_id'] = page
    u['occurrences'][0]['page_id'] = page
    u['version'] = f'page-{page}-v1'
    if qid:
        u['decisions'] = [dict(occurrence_id=f'o{index}', qid=qid, evidence=dict(kind='generated'))]
        u['pending_evidence'] = []
    return u, Path(u['manifest']['source_path']).read_bytes()


def seeded(tmp_path):
    a = api();state, history, receipt = {}, [], None
    units = [unit(tmp_path, 1, 0, 'Q1'), unit(tmp_path, 2, 1, 'Q1'), unit(tmp_path, 3, 2, 'Q2')]
    # Q2 shares physical page1 with Q1; its source scope is deliberately identical.
    second = copy.deepcopy(units[0][0]);second['manifest']['expected_row_indices'] = [0, 2]
    second['manifest']['retained_count'] = 2;second['shards'][0]['row_indices'] = [0, 2]
    second['occurrences'] += [dict(units[2][0]['occurrences'][0], page_id=1)]
    second['decisions'] += units[2][0]['decisions']
    units = [(second, units[0][1]), units[1]]
    for u, raw in units:receipt = a.refresh_counts(state,u,raw,receipt,history,include_pairs=True)
    return a,state,history,receipt,units


def test_withdrawal_recomputes_other_page_denominator_and_rejects_old_receipt(tmp_path):
    a,state,history,before,units = seeded(tmp_path)
    pair = before['projection']['pairs'][0]
    assert pair['source_strength'] == .5 and pair['target_strength'] == 1.
    replacement = copy.deepcopy(units[1][0]);replacement.update(version='page-2-v2',prior_version='page-2-v1')
    replacement['decisions'][0]['qid'] = None
    after = a.refresh_counts(state,replacement,units[1][1],before,history,include_pairs=True)
    assert after['projection']['pairs'][0]['source_strength'] == 1.
    assert after['projection']['explicit_unmatched_occurrences'] == 1
    assert after['stale_previous_projection_rejected'] is True
    with pytest.raises(ValueError,match='Stale'):a.require_current(before,state)
    assert a.refresh_counts(state,replacement,units[1][1],after,history,include_pairs=True) == after
    assert len(history) == 3
    with pytest.raises(ValueError,match='stale'):a.refresh_counts(state,units[1][0],units[1][1],after,history,include_pairs=True)


def test_conflicting_versions_of_original_row_remain_uncounted_without_winner(tmp_path):
    a = api();state, history = {}, []
    first,raw = unit(tmp_path,1,0,'Q1')
    before = a.refresh_counts(state,first,raw,None,history)
    other = copy.deepcopy(first);other['version'] = 'support-revision-18';other['manifest']['support_revision_id'] = 18
    other['manifest']['processing_revision_id'] = 18;other['shards'][0]['support_revision_id'] = 18
    other['occurrences'][0].update(revision_id=18,processing_revision_id=18)
    other['decisions'][0]['qid'] = 'Q2'
    result = a.refresh_counts(state,other,raw,before,history)
    assert result['projection']['unique_occurrences'] == 1
    assert result['projection']['support_records'] == 2
    assert result['projection']['conflicted_occurrences'] == 1
    assert result['projection']['identity_counts'] == []


def test_failed_recomputation_leaves_all_in_memory_state_and_history_unchanged(tmp_path,monkeypatch):
    a,state,history,before,units = seeded(tmp_path)
    prior_state,prior_history = copy.deepcopy(state),copy.deepcopy(history)
    changed = copy.deepcopy(units[1][0]);changed.update(version='page-2-v2',prior_version='page-2-v1')
    def fail(*args,**kwargs):raise RuntimeError('generated callback failure')
    monkeypatch.setattr(a,'_recompute',fail)
    with pytest.raises(RuntimeError):a.refresh_counts(state,changed,units[1][1],before,history,include_pairs=True)
    assert state == prior_state and history == prior_history


@pytest.mark.parametrize('fault',['none','head','scope','duplicate'])
def test_snapshot_counts_pin_active_heads_and_label_partial_cohort(tmp_path,fault):
    a = api();u,raw = unit(tmp_path,1,0,'Q1');ref = write_json(tmp_path/'units','unit.json',u)
    scope = [u['manifest'][k] for k in a.SCOPE_FIELDS]
    entry = dict(scope=scope,active_head=dict(version=u['version'],sha256=content_hash(u)))
    another = copy.deepcopy(entry);another['scope'][2]=99
    frontier = dict(status='READY_CPU_ONLY',active_units=2,frontier=[entry,another])
    Path(ref['path']).with_name('source.private.bin').write_bytes(raw)
    if fault=='head':entry['active_head']['version']='old'
    if fault=='scope':entry['scope'][2]=999
    refs = [ref,ref] if fault=='duplicate' else [ref]
    frozen = write_json(tmp_path/'frontier','receipt.json',frontier)
    if fault!='none':
        with pytest.raises(ValueError):a.prepare_counts(refs,frozen,tmp_path/'out')
        assert not (tmp_path/'out').exists()
    else:
        value = read_json(a.prepare_counts(refs,frozen,tmp_path/'out'))
        assert value['selected_units']==1 and value['frozen_frontier_units']==2
        assert value['complete_frontier'] is False and value['consumer_completion_admitted'] is False
        assert value['counts']['identity_counts']==[dict(qid='Q1',mention_count=1,page_count=1)]


@pytest.mark.parametrize('fault',['rehashed-counts','false-export','pair-mode'])
def test_forged_previous_projection_or_changed_mode_fails_before_memory_mutation(tmp_path,fault):
    a,state,history,previous,units = seeded(tmp_path)
    forged = copy.deepcopy(previous)
    if fault=='rehashed-counts':
        forged['projection']['identity_counts'][0]['page_count']=999
        forged['projection_sha256']=content_hash(forged['projection'])
    elif fault=='false-export':forged['consumer_export']=True
    before_state,before_history = copy.deepcopy(state),copy.deepcopy(history)
    with pytest.raises(ValueError):
        a.refresh_counts(state,units[1][0],units[1][1],forged,history,include_pairs=fault!='pair-mode')
    assert state==before_state and history==before_history


def test_original_pure_function_bodies_and_module_are_pinned():
    import ast
    import hashlib
    path = ROOT/'support/reference_counts.py';raw=path.read_bytes()
    manifest=read_json(artifact_ref(path.with_name('reference_counts_manifest.json')))
    assert hashlib.sha256(raw).hexdigest()==manifest['copied_module_sha256']
    text=raw.decode('utf-8');functions={n.name:n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
    assert set(functions)=={r['function'] for r in manifest['functions']}
    for record in manifest['functions']:
        chunk=ast.get_source_segment(text,functions[record['function']])
        assert hashlib.sha256(chunk.encode('utf-8')).hexdigest()==record['function_sha256']


@pytest.mark.parametrize('new_version',[False,True])
def test_numeric_to_boolean_raw_member_drift_is_rejected_before_state_changes(tmp_path,new_version):
    a=api();u,raw=unit(tmp_path,1,0,'Q1');u['occurrences'][0]['score']=1.0
    state,history={},[];previous=a.refresh_counts(state,u,raw,None,history)
    changed=copy.deepcopy(u);changed['occurrences'][0]['score']=True
    assert changed==u and content_hash(changed)!=content_hash(u)
    if new_version:changed.update(version='page-1-v2',prior_version=u['version'])
    before=content_hash([list(state.items()),history])
    with pytest.raises(ValueError):a.refresh_counts(state,changed,raw,previous,history)
    assert content_hash([list(state.items()),history])==before


@pytest.mark.parametrize('changed_value',[True,1.0])
def test_manifest_numeric_type_drift_is_not_an_exact_replay(tmp_path,changed_value):
    a=api();u,raw=unit(tmp_path,1,0,'Q1');state,history={},[]
    previous=a.refresh_counts(state,u,raw,None,history)
    changed=copy.deepcopy(u);changed['manifest']['retained_count']=changed_value
    assert changed==u and content_hash(changed)!=content_hash(u)
    before=content_hash([list(state.items()),history])
    with pytest.raises(ValueError):a.refresh_counts(state,changed,raw,previous,history)
    assert content_hash([list(state.items()),history])==before


def test_same_version_evidence_float_cannot_be_replaced_with_true(tmp_path):
    a=api();u,raw=unit(tmp_path,1,0,'Q1');u['decisions'][0]['evidence']['confidence']=1.0
    state,history={},[];previous=a.refresh_counts(state,u,raw,None,history)
    changed=copy.deepcopy(u);changed['decisions'][0]['evidence']['confidence']=True
    assert changed==u and content_hash(changed)!=content_hash(u)
    before=content_hash([list(state.items()),history])
    with pytest.raises(ValueError):a.refresh_counts(state,changed,raw,previous,history)
    assert content_hash([list(state.items()),history])==before


@pytest.mark.parametrize('changed_value',[True,1.0])
def test_previous_receipt_scope_binding_compares_numeric_types(tmp_path,changed_value):
    a,state,history,previous,units=seeded(tmp_path)
    changed=copy.deepcopy(previous);changed['decision_binding'][0]['scope'][2]=changed_value
    assert changed==previous and content_hash(changed)!=content_hash(previous)
    before=content_hash([list(state.items()),history])
    with pytest.raises(ValueError):a.require_current(changed,state)
    with pytest.raises(ValueError):a.refresh_counts(state,units[1][0],units[1][1],changed,history,include_pairs=True)
    assert content_hash([list(state.items()),history])==before


def test_rehashed_pair_strength_boolean_does_not_equal_original_float(tmp_path):
    a,state,history,previous,units=seeded(tmp_path)
    changed=copy.deepcopy(previous);changed['projection']['pairs'][0]['target_strength']=True
    changed['projection_sha256']=content_hash(changed['projection'])
    assert changed['projection']==previous['projection']
    with pytest.raises(ValueError):a.require_current(changed,state)


@pytest.mark.parametrize('mode',[1.0,0.0,1,0])
def test_pair_mode_requires_an_actual_boolean(tmp_path,mode):
    a=api();u,raw=unit(tmp_path,1,0,'Q1');state,history={},[]
    with pytest.raises(ValueError):a.count_state(state,include_pairs=mode)
    with pytest.raises(ValueError):a.refresh_counts(state,u,raw,None,history,include_pairs=mode)
    assert state=={} and history==[]


@pytest.mark.parametrize('total',[True,1.0])
def test_frontier_active_count_cannot_use_boolean_or_float_as_integer(tmp_path,total):
    a=api();u,raw=unit(tmp_path,1,0,'Q1');ref=write_json(tmp_path/'unit','unit.json',u)
    Path(ref['path']).with_name('source.private.bin').write_bytes(raw)
    entry=dict(scope=[u['manifest'][k] for k in a.SCOPE_FIELDS],active_head=dict(version=u['version'],sha256=content_hash(u)))
    frontier=write_json(tmp_path/'frontier','receipt.json',dict(status='READY_CPU_ONLY',active_units=total,frontier=[entry]))
    with pytest.raises(ValueError):a.prepare_counts([ref],frontier,tmp_path/'out')
    assert not (tmp_path/'out').exists()
