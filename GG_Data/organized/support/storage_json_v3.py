"""Canonical JSON byte streams; business objects still occupy memory.

The stdlib encoder can construct one complete escaped scalar token. We bound
UTF-8 conversion/chunk buffers, not the size of an existing scalar or row list.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import uuid
import ijson.backends.python as parser


def parts(value):
    encoder=json.JSONEncoder(sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    for token in encoder.iterencode(value):
        for offset in range(0,len(token),8192):
            yield token[offset:offset+8192].encode('utf-8')


def stats(value):
    digest=hashlib.sha256();size=0
    for part in parts(value):digest.update(part);size+=len(part)
    return dict(sha256=digest.hexdigest(),bytes=size)


def digest(value):return stats(value)['sha256']


class _InitialUTF8BOM(io.RawIOBase):
    """Remove exactly one initial UTF-8 BOM, even with short source reads."""
    def __init__(self, source):
        self.source=source;self.pending=None

    def readable(self):return True

    def readinto(self, buffer):
        if not buffer:return 0
        if self.pending is None:
            prefix=b''
            while len(prefix)<3:
                part=self.source.read(3-len(prefix))
                if not part:break
                prefix+=part
            self.pending=b'' if prefix==b'\xef\xbb\xbf' else prefix
        take=min(len(buffer),len(self.pending))
        buffer[:take]=self.pending[:take];self.pending=self.pending[take:]
        if take<len(buffer):
            part=self.source.read(len(buffer)-take)
            buffer[take:take+len(part)]=part;take+=len(part)
        return take


def load(stream):
    """Preserve arbitrary integer and float/bool distinctions without JSON text join."""
    values=parser.items(io.BufferedReader(_InitialUTF8BOM(stream)),'',use_float=True)
    try: value=next(values)
    except StopIteration: raise ValueError('Missing JSON value') from None
    try: next(values)
    except StopIteration: return value
    raise ValueError('Multiple JSON values')


def publish(path,value):
    """Stage on destination volume; never overwrite a differing immutable file."""
    path=Path(path);expected=None
    if path.exists():
        expected=stats(value)
        with path.open('rb') as f: actual=hashlib.file_digest(f,'sha256').hexdigest()
        if actual!=expected['sha256']:raise ValueError('Immutable artifact differs: '+str(path))
        return dict(path=str(path.resolve()),sha256=actual)
    temporary=path.with_name(path.name+'.partial-'+uuid.uuid4().hex)
    digest_=hashlib.sha256()
    with temporary.open('xb') as f:
        for part in parts(value):f.write(part);digest_.update(part)
        f.flush();os.fsync(f.fileno())
    os.replace(temporary,path)
    return dict(path=str(path.resolve()),sha256=digest_.hexdigest())
