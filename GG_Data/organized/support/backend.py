"""Local retained algorithms; only output ownership is redirected to this copy.

Data/cache roots remain explicit in legacy/config/resources.local.json. No
backend entry point that acquires sources or starts workers is invoked here.
"""
import importlib
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent/'legacy'


def configure(output_root):
    """Load fixed existing downstream producers with a private write boundary."""
    path=str(ROOT)
    if path not in sys.path:sys.path.insert(0,path)
    os.environ['PYTHONPATH']=path+os.pathsep+os.environ.get('PYTHONPATH','')
    modules={name:importlib.import_module('pipeline.stages.'+target) for name,target in {
        'counts':'export.prepare_consumer_inputs','compact':'export.compact_checkpoint',
        'event':'relations.current_event_refresh','ordinary':'relations.ordinary_relations',
        'geometry':'geometry.automatic_geometry_v2','consumer':'export.automatic_consumer_v2',
        'materializer':'export.materialize_components_v2','store':'state.contribution_store',
        'reader':'orchestration.capture_cpu_frontier','exceptions':'export.exception_codec'}.items()}
    root=Path(output_root).resolve()
    for name in ['counts','compact','consumer','materializer','exceptions']:modules[name].PUBLISHER=root
    for name in ['event','ordinary']:modules[name].HERE=root
    modules['geometry'].WRITE_ROOT=root
    modules['materializer'].HERE=ROOT/'pipeline/stages/export'
    return modules
