"""P05 transport integration must not expose rich model fields as consumer rows."""
import copy
import gzip
import json
import pytest
import create_file as api
from support.artifact_io import read, write


def test_explicit_projection_preserves_consumer_aliases_and_private_raw(model,tmp_path):
    manifest = read(model['manifest']); bundle = read(manifest['consumer_export'])
    public = api.consumer_tables(bundle)
    bundle['consumer_projection'] = copy.deepcopy(public)
    bundle['tables']['entities'][0]['aliases'] = ['private native alias']
    bundle['tables']['entities'][0]['name'] = 'rich model name'
    bundle['consumer_projection']['entities'][0]['aliases'] = []
    manifest['consumer_export'] = write(tmp_path/'rich-bundle.json',bundle)
    model['manifest'] = write(tmp_path/'rich-manifest.json',manifest)
    result = read(api.create_file(model,tmp_path/'out'))
    graph = json.loads((tmp_path/'out/graph.json').read_text())
    assert graph['nodes'][0]['name'] == 'Alpha'
    assert graph['nodes'][0]['aliases'] == []
    with gzip.open(tmp_path/'out/model/entities.json.gz','rt') as stream:
        assert json.load(stream)[0]['aliases'] == []
    assert read(result['private_tables'])['entities'][0]['aliases'] == ['private native alias']


@pytest.mark.parametrize('field,value', [('schema_version','mixed-schema'),('parent_batch_no',7),('batch_no',True),('data_version','mixed-version'),('frontier_sha256','b'*64)])
@pytest.mark.parametrize('target',['manifest','bundle'])
def test_all_five_version_fields_rejected_before_output(model,tmp_path,field,value,target):
    manifest = read(model['manifest']); bundle = read(manifest['consumer_export'])
    if target == 'manifest': manifest[field] = value
    else: bundle[field] = value
    manifest['consumer_export'] = write(tmp_path/'mixed-bundle.json',bundle)
    model['manifest'] = write(tmp_path/'mixed-manifest.json',manifest)
    with pytest.raises(ValueError,match='Mixed model'):
        api.create_file(model,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_missing_explicit_projection_never_falls_back_to_rich_tables(model,tmp_path):
    manifest = read(model['manifest']); bundle = read(manifest['consumer_export'])
    bundle.pop('consumer_projection',None)
    manifest['consumer_export'] = write(tmp_path/'no-projection-bundle.json',bundle)
    model['manifest'] = write(tmp_path/'no-projection-manifest.json',manifest)
    with pytest.raises(ValueError,match='consumer projection'):
        api.create_file(model,tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_create_file_returns_pinned_receipt_artifact(model,tmp_path):
    result = api.create_file(model,tmp_path/'out')
    assert set(result) == {'path','sha256'}
    report = read(result)
    assert report['batch_no'] == 0
    assert report['consumer_completion_admitted'] is False


@pytest.mark.parametrize('pointer',[None,{'file':'other.parquet','place_id':'Q1','sha256':'a'*64}])
def test_consumer_projection_geometry_pointer_is_checked_separately(model,tmp_path,pointer):
    manifest = read(model['manifest']); bundle = read(manifest['consumer_export'])
    bundle['consumer_projection']['geography'][0]['geometry_ref'] = pointer
    manifest['consumer_export'] = write(tmp_path/'wrong-pointer-bundle.json',bundle)
    model['manifest'] = write(tmp_path/'wrong-pointer-manifest.json',manifest)
    with pytest.raises(ValueError,match='Consumer geometry'):
        api.create_file(model,tmp_path/'out')
    assert not (tmp_path/'out').exists()
