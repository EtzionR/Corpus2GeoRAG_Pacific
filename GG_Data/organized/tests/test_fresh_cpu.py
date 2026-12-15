"""One real pure CPU acceptance: retained and organized engines run independently."""
import importlib.util
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def test_independent_engines_preserve_identity_and_occurrence_hold():
    path=ROOT/'fresh_cpu.py'
    assert path.exists(), 'Fresh CPU entrypoint is not implemented'
    spec=importlib.util.spec_from_file_location('fresh_cpu',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    pool=dict(groups=[dict(id='g',name='Tokyo')],entities=[dict(id='Q1',name='Tokyo',aliases=[]),dict(id='Q2',name='Paris',aliases=[])],
              all_occurrence_mapping=[dict(occurrence_id='a',group_id='g',route='ORDINARY_MODEL_INPUT'),dict(occurrence_id='b',group_id='g',route='ORDINARY_MODEL_INPUT')],
              protected_exact=[],occurrence_holds={'b':['KNOWN_UNRESOLVED_SOURCE']},complete=True)
    old=module.evaluate_pool(pool,'original');new=module.evaluate_pool(pool,'organized')
    assert old==new
    assert [(r['status'],r['qid']) for r in new['results']]==[('IDENTITY','Q1'),('PENDING',None)]
    assert [r['occurrence_id'] for r in new['patch']['decisions']]==['a']


def test_extension_reuses_only_same_engine_input_and_disjoint_sources():
    import fresh_cpu
    prior=dict(engine='organized',preparation=dict(units=[dict(Source='Q1',input_sha256='input')]))
    config=dict(input=dict(sha256='input'),source_ids=['Q2'])
    assert fresh_cpu.extension_membership(prior,config)=={'Q1','Q2'}
    for bad_prior,bad_config in [
        (dict(prior,engine='original'),config),
        (prior,dict(config,input=dict(sha256='another-input'))),
        (prior,dict(config,source_ids=['Q1'])),
        (prior,dict(config,source_ids=['Q2','Q2'])),
    ]:
        with pytest.raises(ValueError):fresh_cpu.extension_membership(bad_prior,bad_config)


def test_resume_rejects_wrong_scope_engine_policy_or_changed_unit():
    import fresh_cpu
    from support.artifact_io import content_hash
    manifest=dict(Source='Q1',input_sha256='input')
    unit=dict(manifest=manifest,version='v1')
    commit=dict(source_scope=manifest,active_head=dict(version='v1',sha256=content_hash(unit)))
    receipt=dict(engine='organized',source_scope=manifest,policy=dict(sha256='policy'),policy_code=dict(sha256='kernel'))
    assert fresh_cpu.checkpoint_identity(commit,manifest,receipt,unit,'policy','kernel')
    for changed_commit,changed_manifest,changed_receipt,changed_unit in [
        (commit,dict(manifest,Source='Q2'),receipt,unit),
        (commit,manifest,dict(receipt,engine='original'),unit),
        (commit,manifest,dict(receipt,policy=dict(sha256='other')),unit),
        (commit,manifest,receipt,dict(unit,version='changed')),
    ]:
        with pytest.raises(ValueError):fresh_cpu.checkpoint_identity(changed_commit,changed_manifest,changed_receipt,changed_unit,'policy','kernel')
