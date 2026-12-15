import copy
import json
from pathlib import Path
import geopandas as gpd
import pytest
from shapely.geometry import Polygon
from support.artifact_io import write, pin


@pytest.fixture
def bundle():
    return json.loads((Path(__file__).resolve().parents[1]/'fixtures/consumer.json').read_text())


@pytest.fixture
def model(tmp_path, bundle):
    geometry = tmp_path/'source.parquet'
    shape = Polygon([(130,30),(131,30),(131,31),(130,30)])
    gpd.GeoDataFrame({'place_id':['Q1']}, geometry=[shape], crs='EPSG:4326').to_parquet(geometry, index=False)
    bundle = copy.deepcopy(bundle)
    bundle['special_cases'] = write(tmp_path/'special.json', dict(complete=True, consumer_completion_admitted=False))
    bundle['tables']['geography'][0]['geometry_ref'] = dict(file=geometry.name,place_id='Q1',sha256=pin(geometry)['sha256'])
    bundle['consumer_projection']['geography'][0]['geometry_ref'] = dict(file='geometries.parquet',place_id='Q1',sha256=pin(geometry)['sha256'])
    projection = write(tmp_path/'projection.json', bundle)
    version = {key:bundle[key] for key in ('schema_version','data_version','batch_no','parent_batch_no','frontier_sha256')}
    manifest = write(tmp_path/'manifest.json', dict(version, consumer_export=projection))
    database = write(tmp_path/'frozen-model-placeholder.json', {'fixture': 'not a real SQLite writer'})
    return dict(version,manifest=manifest,database=database,geometry=pin(geometry),coverage=projection)
