from pathlib import Path

from source_artifacts import artifact_ref,read_json
import complete_special_cases
from normalize_context_references import normalize


def test_recovered_reference_metadata_is_normalized_at_full_admission_boundary(tmp_path):
    root=Path(__file__).resolve().parents[1]
    original=artifact_ref(root/'context_apply_0002/RESULT.json')
    corrected=read_json(normalize(original,tmp_path))
    matching_ref=corrected['matches'][0];matching=read_json(matching_ref);unit_ref=corrected['units'][0]
    assert set(unit_ref)=={'path','sha256'}
    assert unit_ref['sha256']==read_json(original)['units'][0]['sha256']
    unit=read_json(unit_ref)
    assert complete_special_cases._checked_matching(unit_ref,unit,matching_ref)['unit_ref']==unit_ref
