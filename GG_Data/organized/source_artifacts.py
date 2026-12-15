"""Exact-byte artifact custody shared by this source/cleaning track only."""
import hashlib
import json
import re
from pathlib import Path


def artifact_ref(path):
    """Pin existing bytes; paths remain explicit and no original code is imported."""
    path = Path(path)
    return dict(path=str(path.resolve()), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def read_bytes(ref):
    """Reject changed/missing bytes before parsing or executing a stage."""
    if not isinstance(ref, dict) or not isinstance(ref.get('path'), str) or not re.fullmatch('[0-9a-f]{64}', ref.get('sha256', '')):
        raise ValueError('Exact path and lowercase SHA-256 required')
    raw = Path(ref['path']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise ValueError('Artifact bytes changed: ' + ref['path'])
    return raw


def read_json(ref):
    """Decode only verified UTF-8 JSON; keep original numeric types and key presence."""
    return json.loads(read_bytes(ref).decode('utf-8-sig'))


def write_json(output_dir, name, value):
    """Exclusive immutable output; exact replay returns the same artifact reference."""
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode('utf8')
    directory = Path(output_dir)
    path = directory / name
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('Existing artifact differs; choose a new output directory')
    else:
        directory.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(raw)
    return artifact_ref(path)
