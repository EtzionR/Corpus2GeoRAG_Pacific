"""Explicit code map and external data roots; never fall back to original Python files."""
from functools import lru_cache
import json
from pathlib import Path

COPY_ROOT = Path(__file__).resolve().parent.parent

@lru_cache(None)
def _load(name):
    return json.loads((COPY_ROOT / 'config' / name).read_text(encoding='utf-8'))

def config_path(name):
    return COPY_ROOT / 'config' / name

def code_path(original):
    lookup = {str(Path(k)).replace('\\', '/').lower():v for k,v in _load('code_paths.json').items()}
    key = str(Path(original)).replace('\\', '/').lower()
    if key not in lookup:
        raise KeyError('Code dependency absent from side copy: ' + str(original))
    return COPY_ROOT / lookup[key]

def consumer_path():
    return COPY_ROOT / 'pipeline' / 'consumer'

def resource_path(root, relative='.'):
    return Path(_load('resources.local.json')['roots'][root]) / relative
