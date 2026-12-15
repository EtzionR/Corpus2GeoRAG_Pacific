"""Strip diagnostic size metadata from strict ArtifactRef slots, preserving bytes."""
from copy import deepcopy
from pathlib import Path

from source_artifacts import artifact_ref,read_bytes,read_json,write_json


def normalize(result_ref,output):
    result=deepcopy(read_json(result_ref));changed=[]
    for i,(unit_ref,matching_ref) in enumerate(zip(result['units'],result['matches'])):
        read_bytes(unit_ref)
        if set(unit_ref)=={'path','sha256'}:continue
        if set(unit_ref)!={'path','sha256','bytes'} or unit_ref['bytes']!=Path(unit_ref['path']).stat().st_size:
            raise ValueError('Unexpected reference metadata; do not discard semantic fields')
        canonical=artifact_ref(unit_ref['path'])
        if canonical['sha256']!=unit_ref['sha256']:raise ValueError('Recovered unit bytes changed')
        matching=read_json(matching_ref)
        if matching['unit_ref']!=unit_ref:raise ValueError('Recovered matching/reference binding differs')
        matching=dict(matching,unit_ref=canonical,reference_normalization=dict(original_matching=matching_ref,processor=artifact_ref(__file__)))
        result['matches'][i]=write_json(Path(output)/str(i),'matching.json',matching)
        result['units'][i]=canonical;changed.append(i)
    result.update(reference_normalization=dict(original=result_ref,indices=changed,processor=artifact_ref(__file__)))
    return write_json(output,'RESULT.json',result)


if __name__=='__main__':
    root=Path(__file__).resolve().parent
    print(normalize(artifact_ref(root/'context_apply_0002/RESULT.json'),root/'context_references_0001'))
