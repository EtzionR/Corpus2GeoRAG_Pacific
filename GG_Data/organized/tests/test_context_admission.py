import copy
from pathlib import Path

import pytest
from source_artifacts import artifact_ref,read_json
from support.context_admission import verify_context_matching


def test_real_correction_roundtrip_and_rehashed_identity_tamper_rejected(tmp_path):
    root=Path(__file__).resolve().parents[1]
    matching=read_json(artifact_ref(root/'context_apply_0002/units/0/matching.json'))
    unit=read_json(matching['unit_ref'])
    assert verify_context_matching(matching['unit_ref'],unit,matching)
    corrupt=copy.deepcopy(unit)
    changed=next(r for r in corrupt['decisions'] if r['evidence'].get('method')=='native-event-visible-context-correction-v1')
    changed['qid']='Q999999999'
    import json
    path=tmp_path/'rehashed_unit.json';path.write_text(json.dumps(corrupt),encoding='utf8')
    ref=artifact_ref(path);altered=copy.deepcopy(matching);altered['unit_ref']=ref
    with pytest.raises(ValueError,match='source-authorized'):verify_context_matching(ref,read_json(ref),altered)
