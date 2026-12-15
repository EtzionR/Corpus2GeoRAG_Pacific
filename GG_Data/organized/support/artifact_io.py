"""Small local pinned-file helpers; integration may substitute common.py."""
import hashlib
import json
from pathlib import Path


def sha256(path):
    """Hash a file in chunks; return its hexadecimal SHA-256."""
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pin(path):
    """Return ArtifactRef for an existing immutable file, e.g. graph.json."""
    return dict(path=str(Path(path).resolve()), sha256=sha256(path))


def checked_path(ref):
    """Verify ArtifactRef before returning its path; changed bytes are errors."""
    path = Path(ref['path'])
    if sha256(path) != ref['sha256']:
        raise ValueError('ARTIFACT_HASH_MISMATCH: ' + str(path))
    return path


def read(ref):
    """Read pinned JSON without changing its values or provenance."""
    return json.loads(checked_path(ref).read_text(encoding='utf-8-sig'))


def content_hash(value):
    """Hash canonical JSON, matching existing route input hashes."""
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def write(path, value):
    """Write new canonical JSON exclusively and return its ArtifactRef."""
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return pin(path)
