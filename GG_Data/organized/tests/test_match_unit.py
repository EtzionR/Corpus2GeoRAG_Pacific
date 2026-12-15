"""Prepared-manifest custody tests for the public matching ArtifactRef adapter."""
import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from source_artifacts import artifact_ref,read_json


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(json.dumps(value,ensure_ascii=False).encode('utf8'))
    return artifact_ref(path)


def repin(folder):
    manifest=read_json(artifact_ref(folder/'manifest.json'))
    manifest['output_sha256']={p.name:artifact_ref(p)['sha256'] for p in folder.glob('*.json') if p.name not in ('manifest.json','inference_handoff.json')}
    source=folder/'source/groups.json'
    manifest['protected_source_sha256']={str(source):artifact_ref(source)['sha256']}
    ref=write(folder/'manifest.json',manifest)
    write(folder/'inference_handoff.json',dict(manifest_sha256=ref['sha256'],file_sha256=manifest['output_sha256']))
    return ref


def prepared_fixture(tmp_path):
    folder=tmp_path/'prepared'
    groups=[]
    mapping=[]
    for gid,name,route,oid in [('gx','Exact','PROTECTED_EXACT','exact'),('gn','xyz','ORDINARY_MODEL_INPUT','none'),
                              ('ga','Alias','ORDINARY_MODEL_INPUT','alias'),('gd','1945','DATE_DEFERRED','date')]:
        member=dict(occurrence_id=oid,page_id=4,processing_revision_id=17,Text=name,start=0,end=len(name),processing_surface_status='VERIFIED_ORIGINAL_SPAN_ONLY')
        groups.append(dict(group_id=gid,key=dict(word=name,entity_group='DATE' if oid=='date' else 'LOC'),members=[member]))
        mapping.append(dict(occurrence_id=oid,group_id=gid,route=route,protected_exact_qid='Q9' if oid=='exact' else None))
    write(folder/'source/groups.json',dict(groups=groups))
    write(folder/'all_groups_and_members.json',dict(groups=groups))
    write(folder/'all_occurrence_mapping.json',mapping)
    entities=[dict(qid='Q1',label='abc',aliases=['Alias'],metadata_evidence=[dict(assertion=dict(qid='Q1',label='abc',aliases=['Alias']))]),
              dict(qid='Q9',label='Exact',aliases=[])]
    write(folder/'entity_candidates.json',entities)
    wiki=[dict(id=e['qid'],name=e['label'],aliases=e['aliases']) for e in entities]
    raw_groups=[dict(id='gn',name='xyz'),dict(id='ga',name='Alias')]
    requests=[dict(raw=dict(direction='reverse',entity=g,candidates=wiki)) for g in raw_groups]
    requests += [dict(raw=dict(direction='forward',entity=e,candidates=raw_groups)) for e in wiki]
    write(folder/'capacity_ready_requests.json',requests)
    write(folder/'capacity_pending_requests.json',[])
    exact=[dict(occurrence_id='exact',qid='Q9',evidence=dict(method='APPROVED_UNIQUE_LITERAL_EXACT',page_id=4,processing_revision_id=17,original_proof={'untouched':[1,2]}))]
    write(folder/'exact_decision_patch.json',dict(decisions=exact))
    write(folder/'deferred_routes.json',dict(event_candidates=[]))
    write(folder/'manifest.json',dict(source_directory=str(folder/'source'),input_version='synthetic-prepared-v1',
        scope=dict(page_id=4,processing_revision_id=17,occurrences=4,candidate_QIDs=2,ordinary_QIDs=2,ordinary_raw_groups=2,questions=4,protected_exact_occurrences=1)))
    return folder,repin(folder)


def call(ref,output):
    import matching
    assert hasattr(matching,'match_unit'),'Public match_unit adapter is not implemented'
    return matching.match_unit(ref,output)


def test_public_adapter_preserves_decisions_holds_and_code_provenance(tmp_path):
    folder,ref=prepared_fixture(tmp_path)
    before={str(p):p.read_bytes() for p in folder.rglob('*') if p.is_file()}
    output=call(ref,tmp_path/'matching')
    result=read_json(output)
    assert {r['occurrence_id']:(r['status'],r['qid']) for r in result['results']}=={
        'exact':('IDENTITY','Q9'),'none':('NONE',None),'alias':('IDENTITY','Q1'),'date':('PENDING',None)}
    exact=read_json(artifact_ref(folder/'exact_decision_patch.json'))['decisions']
    assert result['patch']['decisions'][:1]==exact
    assert result['summary']['callable_sha256']==artifact_ref(ROOT/'matching.py')['sha256']
    assert result['summary']['canonical_state_read_or_written'] is False
    assert result['transport']['prepared_manifest']==ref
    assert call(ref,tmp_path/'matching')==output
    assert before=={str(p):p.read_bytes() for p in folder.rglob('*') if p.is_file()}


@pytest.mark.parametrize('change',['manifest_hash','input_hash','source_hash','member_revision','alias','directions','exact_binding','alias_revision'])
def test_rejects_unverified_input_before_writing(tmp_path,change):
    folder,ref=prepared_fixture(tmp_path)
    if change=='manifest_hash':ref=dict(ref,sha256='0'*64)
    elif change=='input_hash':write(folder/'entity_candidates.json',[])
    elif change=='source_hash':write(folder/'source/groups.json',dict(groups=[]))
    else:
        if change=='member_revision':
            d=read_json(artifact_ref(folder/'all_groups_and_members.json'));d['groups'][0]['members'][0]['processing_revision_id']=18
            write(folder/'all_groups_and_members.json',d);write(folder/'source/groups.json',d)
        if change=='alias':
            d=read_json(artifact_ref(folder/'entity_candidates.json'));d[0]['metadata_evidence'][0]['assertion']['aliases']=[];write(folder/'entity_candidates.json',d)
        if change=='directions':
            d=read_json(artifact_ref(folder/'capacity_ready_requests.json'));d[0]['raw']['candidates'][0]['aliases']=[];write(folder/'capacity_ready_requests.json',d)
        if change=='exact_binding':
            d=read_json(artifact_ref(folder/'all_occurrence_mapping.json'));d[0]['protected_exact_qid']='Q99';write(folder/'all_occurrence_mapping.json',d)
        if change=='alias_revision':
            response=write(folder/'official.json',dict(entities={'Q1':dict(lastrevid=3,aliases=dict(en=[dict(value='Alias')]))}))
            write(folder/'alias_evidence.json',[dict(qid='Q1',previous_aliases=['Alias'],added_aliases=[],source=dict(response_file=response['path'],response_sha256=response['sha256'],qid='Q1',aliases=['Alias'],source_revision=99))])
        ref=repin(folder)
    with pytest.raises(ValueError):call(ref,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


def test_missing_declared_direction_is_pending_not_none(tmp_path):
    folder,ref=prepared_fixture(tmp_path)
    requests=read_json(artifact_ref(folder/'capacity_ready_requests.json'))
    write(folder/'capacity_ready_requests.json',requests[1:])
    ref=repin(folder)
    output=read_json(call(ref,tmp_path/'matching'))
    assert output['summary']['declared_list_complete'] is False
    assert all(r['protected_exact'] or r['status']=='PENDING' for r in output['results'])


def test_adapter_does_not_accept_unverified_pool_dictionary(tmp_path):
    ref=write(tmp_path/'pool.json',dict(groups=[],entities=[],mapping=[],complete=True))
    with pytest.raises(ValueError,match='manifest.json'):call(ref,tmp_path/'matching')
