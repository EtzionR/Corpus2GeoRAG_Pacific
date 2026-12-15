"""Compare public adapter against the frozen real121-occurrence producer output."""
import copy
from pathlib import Path

from matching import match_unit
from source_artifacts import artifact_ref,read_bytes,read_json,write_json

HERE=Path(__file__).resolve().parent
PREPARED=Path(r'D:\Projects\GeoAI-incremental-dev-20261101\runtime_model_inputs_direct_20261101\per_unit_builder_v1\unit_0003_64096955_1372397745_v1')
SAVED=Path(r'D:\Projects\GeoAI-incremental-dev-20261101\orchestration_direct_20261101\cpu_trigram_full_5747_0001\real_cpu_unit3_0001\policy_result.json')


def verify():
    prepared=artifact_ref(PREPARED/'manifest.json')
    assert prepared['sha256']=='bb1af912dd070d4c46e0e311a9c6dd5a47aabce8452c8d99dc130619787278b5'
    saved=artifact_ref(SAVED)
    assert saved['sha256']=='676c3945210cc22d5bfcc0ee6a67e6cf012ad1b3d2f10d100cf0c21c4dd3aac4'
    generation=artifact_ref(HERE/'matching.py')['sha256'][:12]
    output=match_unit(prepared,HERE/'runs'/('match-unit-real121-'+generation))
    actual=read_json(output)
    expected=read_json(saved)
    exact=read_json(artifact_ref(PREPARED/'exact_decision_patch.json'))['decisions']
    assert actual['patch']['decisions'][:len(exact)]==exact==expected['patch']['decisions'][:len(exact)]
    # Provenance intentionally identifies the new candidate files, never old code bytes.
    kernel=artifact_ref(HERE/'matching.py')['sha256']
    verifier=artifact_ref(HERE/'support/verified_matching.py')['sha256']
    for row in expected['results']:
        if not row['protected_exact']:
            row['evidence'].update(policy_source_sha256=kernel,adapter_sha256=verifier)
    for row in expected['patch']['decisions'][len(exact):]+expected['residual_patch']['decisions']:
        row['evidence'].update(policy_source_sha256=kernel,adapter_sha256=verifier)
    expected['summary'].update(callable_sha256=kernel,adapter_sha256=verifier)
    comparable=copy.deepcopy(actual)
    comparable.pop('transport')
    assert comparable==expected,'Prepared adapter changed something beyond declared candidate code provenance'
    assert match_unit(prepared,HERE/'runs'/('match-unit-real121-'+generation))==output
    for path,digest in actual['summary']['source_pins'].items():read_bytes(dict(path=path,sha256=digest))
    read_bytes(saved)
    report=dict(status='PASS_VERIFIED_MATCH_UNIT_REAL121',prepared_manifest=prepared,saved_producer_result=saved,output=output,
        exact_full_output_equal_except_explicit_code_provenance=True,protected_exact_unchanged=len(exact),
        occurrences=121,after=actual['summary']['after'],source_pins_unchanged=len(actual['summary']['source_pins']),
        replay_same_ref=True,global_completion_admitted=False,model_calls=0,canonical_writes=False,
        code=dict(kernel=artifact_ref(HERE/'matching.py'),verifier=artifact_ref(HERE/'support/verified_matching.py')))
    ref=write_json(HERE/'evidence','match_unit_real121-'+generation+'.json',report)
    print('PASS:121 full adapter outputs equal apart from explicit candidate code hashes;25 protected exact unchanged;replay identical')
    print('Evidence:',ref['path'])


if __name__=='__main__':verify()
