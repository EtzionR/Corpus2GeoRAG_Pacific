"""Local export artifact checks; this is not the portable public delivery package."""
import gzip
import json
import re
from pathlib import Path

LOCAL_FILES = (
    'graph.json','model/entities.json.gz','model/events.json.gz',
    'model/relations.json.gz','model/geography.json.gz','model/cooccurrence_support.json.gz',
    'model/geometries.parquet','model/manifest.json',
)


def local_export_files(root):
    """Return local consumer export files, excluding private source-table receipts."""
    root = Path(root)
    paths = [root/name for name in LOCAL_FILES]
    if not all(p.is_file() for p in paths):
        raise ValueError('Missing required consumer file')
    return paths


def qa_local_export(root):
    """Check local export filenames and graph path leaks without editing data.

    This candidate fails closed on source paths; integration must retain its
    approved codec rather than erase a provenance field silently.
    """
    root = Path(root)
    paths = local_export_files(root)
    expected = {p.relative_to(root).as_posix() for p in paths}
    actual = {p.relative_to(root).as_posix() for p in (root/'model').rglob('*') if p.is_file()} | {'graph.json'}
    if actual != expected:
        raise ValueError('Public file allowlist differs')
    for path in paths:
        if path.name != 'graph.json':
            continue
        opener = gzip.open if path.suffix == '.gz' else open
        with opener(path,'rt',encoding='utf-8') as stream:
            value = json.load(stream)
        # Search decoded values, not JSON escape sequences. Relative model
        # pointers and Wikipedia URLs remain valid consumer data.
        pending = [value]
        while pending:
            item = pending.pop()
            if isinstance(item, dict): pending.extend(item.values())
            elif isinstance(item, list): pending.extend(item)
            elif isinstance(item, str) and (re.match(r'^[A-Za-z]:[\\/]',item) or item.startswith(('\\\\','/Users/','/home/'))):
                raise ValueError('Private absolute path in public package')
    return dict(files=len(paths), private_files_included=False, publication=False)
