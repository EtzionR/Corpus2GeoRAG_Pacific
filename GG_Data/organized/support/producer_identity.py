"""Reuse a sealed producer result only under the same exact current algorithm."""
import hashlib
from pathlib import Path


def verify_relocated_producer(producer, expected):
    def digest(path):
        with Path(path).open('rb') as stream:
            return hashlib.file_digest(stream,'sha256').hexdigest()
    actual=digest(producer['path'])
    if actual != producer['sha256'] or actual != digest(expected):
        raise ValueError('Unexpected GEO producer content/identity')
