"""Bounded transport for ONE full snapshot/batch. Hashes alone are not authority.

The model writer must bind this transport to independently pinned source inputs
and immutable snapshots. Readers inspect SQL lengths before fetching any BLOB.
"""
import hashlib
import io
import json
import os
import re
import zlib
from pathlib import Path
from . import storage_json_v3 as stream_json

FORMAT='geoai-json-zlib-chunks-v3'
LEGACY_FORMAT='geoai-json-inline-v1'
CHUNK_BYTES=1024*1024
HEADER_BYTES=8192
COMMITMENT_BYTES=1024*1024


def storage_format(connection):
    version=connection.execute('PRAGMA user_version').fetchone()[0]
    table=connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='journal_chunks'").fetchone()
    if version==0 and table is None:return LEGACY_FORMAT
    if version!=3 or table is None:raise ValueError('Unsupported journal schema/format; no silent migration')
    columns=[(r[1],r[2],r[3],r[5]) for r in connection.execute('PRAGMA table_info(journal_chunks)')]
    expected=[('batch_no','INTEGER',1,1),('ordinal','INTEGER',1,2),('raw_bytes','INTEGER',1,0),
        ('stored_bytes','INTEGER',1,0),('sha256','TEXT',1,0),('data','BLOB',1,0)]
    if columns!=expected:raise ValueError('Journal chunk schema differs')
    return FORMAT


def header(connection,batch_no):
    fmt=storage_format(connection)
    info=connection.execute('SELECT typeof(payload_json),length(CAST(payload_json AS BLOB)) FROM batch_journal WHERE batch_no=?',(batch_no,)).fetchone()
    if info is None:raise ValueError('Committed journal batch missing')
    if info[0]!='text' or (fmt==FORMAT and info[1]>HEADER_BYTES):raise ValueError('Journal marker bound/format differs')
    raw=connection.execute('SELECT payload_json FROM batch_journal WHERE batch_no=?',(batch_no,)).fetchone()[0]
    value=json.loads(raw)
    if fmt==LEGACY_FORMAT:
        if not isinstance(value,dict) or value.get('format')==FORMAT:raise ValueError('Legacy journal format differs')
        return fmt,value
    keys={'format','chunk_bytes','chunk_count','raw_bytes','sha256','commitment'}
    if not isinstance(value,dict) or set(value)!=keys or value.get('format')!=FORMAT:raise ValueError('Journal format marker differs')
    if type(value['chunk_bytes']) is not int or value['chunk_bytes']!=CHUNK_BYTES:raise ValueError('Journal chunk bound differs')
    for key in ['chunk_count','raw_bytes']:
        if type(value[key]) is not int or value[key]<=0:raise ValueError('Journal marker count differs')
    if not isinstance(value['sha256'],str) or not re.fullmatch('[0-9a-f]{64}',value['sha256']):raise ValueError('Journal root hash differs')
    return fmt,value


def store(connection,batch_no,request_id,request_key,payload):
    if not connection.in_transaction:raise ValueError('Journal chunks require the model transaction')
    if storage_format(connection)!=FORMAT:raise ValueError('New journal requires v3 schema')
    marker=dict(format=FORMAT,chunk_bytes=CHUNK_BYTES,chunk_count=1,raw_bytes=1,sha256='0'*64,commitment=None)
    connection.execute('INSERT INTO batch_journal(batch_no,request_id,request_key,payload_json) VALUES(?,?,?,?)',
        (batch_no,request_id,request_key,json.dumps(marker)))
    pending=bytearray();root=hashlib.sha256();total=count=0
    def append(raw):
        nonlocal count,total
        data=zlib.compress(raw,6)
        if len(raw)>CHUNK_BYTES or len(data)>CHUNK_BYTES+1024:raise ValueError('Writer chunk bound exceeded')
        connection.execute('INSERT INTO journal_chunks VALUES(?,?,?,?,?,?)',
            (batch_no,count,len(raw),len(data),hashlib.sha256(data).hexdigest(),data))
        root.update(raw);total+=len(raw);count+=1
    for part in stream_json.parts(payload):
        offset=0
        while offset<len(part):
            take=min(CHUNK_BYTES-len(pending),len(part)-offset)
            pending.extend(part[offset:offset+take]);offset+=take
            if len(pending)==CHUNK_BYTES:append(bytes(pending));pending.clear()
    if pending:append(bytes(pending))
    marker.update(chunk_count=count,raw_bytes=total,sha256=root.hexdigest())
    connection.execute('UPDATE batch_journal SET payload_json=? WHERE batch_no=?',(json.dumps(marker),batch_no))
    return marker


def bind(connection,batch_no,commitment):
    fmt,marker=header(connection,batch_no)
    if fmt!=FORMAT or marker['commitment'] is not None:raise ValueError('Journal already sealed or wrong format')
    if set(commitment)!={'path','sha256'}:raise ValueError('Exact commitment ref required')
    marker['commitment']=commitment
    connection.execute('UPDATE batch_journal SET payload_json=? WHERE batch_no=?',(json.dumps(marker),batch_no))


def _chunks(connection,batch_no,marker):
    query='SELECT ordinal,raw_bytes,stored_bytes,sha256,typeof(data),length(data) FROM journal_chunks WHERE batch_no=? ORDER BY ordinal'
    count=0;raw_total=0
    # Do not fetch any BLOB until ALL metadata bounds have passed.
    for index,(ordinal,raw,stored,digest,kind,size) in enumerate(connection.execute(query,(batch_no,))):
        if (type(ordinal)is not int or ordinal!=index or type(raw)is not int or not 0<raw<=CHUNK_BYTES
            or type(stored)is not int or not 0<stored<=CHUNK_BYTES+1024 or kind!='blob' or stored!=size
            or not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest)):
            raise ValueError('Journal chunk bound/order/length differs')
        count+=1;raw_total+=raw
        if count>marker['chunk_count']:raise ValueError('Journal duplicate/extra chunks')
    if count!=marker['chunk_count'] or raw_total!=marker['raw_bytes']:raise ValueError('Journal missing chunks/total length differs')
    root=hashlib.sha256();total=0
    for ordinal,raw_size,stored,digest,_,_ in connection.execute(query,(batch_no,)):
        data=connection.execute('SELECT data FROM journal_chunks WHERE batch_no=? AND ordinal=?',(batch_no,ordinal)).fetchone()[0]
        if len(data)!=stored or hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Journal chunk hash differs')
        try:
            decoder=zlib.decompressobj();raw=decoder.decompress(data,CHUNK_BYTES+1)
        except zlib.error as e:raise ValueError('Invalid compressed journal chunk') from e
        if len(raw)!=raw_size or len(raw)>CHUNK_BYTES or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
            raise ValueError('Journal decompression bound/truncation differs')
        root.update(raw);total+=len(raw);yield raw
    if total!=marker['raw_bytes'] or root.hexdigest()!=marker['sha256']:raise ValueError('Journal root digest/length differs')


class _ChunkReader(io.RawIOBase):
    def __init__(self,chunks):self.chunks=iter(chunks);self.pending=b'';self.offset=0
    def readable(self):return True
    def readinto(self,buffer):
        if self.offset==len(self.pending):
            try:self.pending=next(self.chunks);self.offset=0
            except StopIteration:return 0
        take=min(len(buffer),len(self.pending)-self.offset)
        buffer[:take]=self.pending[self.offset:self.offset+take];self.offset+=take
        return take


def read_commitment(ref):
    """Bound bytes on the open handle before decoding, for every proof reader."""
    if not isinstance(ref,dict):raise ValueError('Journal is unsealed')
    if set(ref)!={'path','sha256'}:raise ValueError('Journal commitment ref differs')
    if (not isinstance(ref['path'],str) or not isinstance(ref['sha256'],str)
        or not re.fullmatch('[0-9a-f]{64}',ref['sha256'])):
        raise ValueError('Journal commitment ref differs')
    path=Path(ref['path'])
    with path.open('rb') as f:
        if os.fstat(f.fileno()).st_size>COMMITMENT_BYTES:
            raise ValueError('Journal commitment size bound exceeded')
        raw=f.read(COMMITMENT_BYTES+1)
        size=os.fstat(f.fileno()).st_size
    if len(raw)>COMMITMENT_BYTES or size>COMMITMENT_BYTES:
        raise ValueError('Journal commitment size bound exceeded')
    if size!=len(raw) or hashlib.sha256(raw).hexdigest()!=ref['sha256']:
        raise ValueError('Journal commitment bytes changed')
    proof=json.loads(raw.decode('utf-8-sig'))
    if not isinstance(proof,dict):raise ValueError('Journal commitment must be an object')
    return proof


def _verify(connection,batch_no):
    fmt,marker=header(connection,batch_no)
    if fmt==LEGACY_FORMAT:return fmt,marker
    proof=read_commitment(marker['commitment'])
    if (proof.get('prepared_sha256')!=marker['sha256'] or type(proof.get('raw_bytes'))is not int
        or proof['raw_bytes']!=marker['raw_bytes']):raise ValueError('Journal differs from external commitment')
    for _ in _chunks(connection,batch_no,marker):pass
    return fmt,marker


def verify(connection,batch_no):
    """Check all transport bytes without materializing a second business model."""
    own=not connection.in_transaction
    if own:connection.execute('BEGIN')
    try:return _verify(connection,batch_no)
    finally:
        if own:connection.rollback()


def read(connection,batch_no):
    own=not connection.in_transaction
    if own:connection.execute('BEGIN')
    try:
        fmt,marker=_verify(connection,batch_no)
        if fmt==LEGACY_FORMAT:return marker
        # Validate the complete byte stream before entering the JSON parser, so
        # I/O/corruption failures cannot leave half-open parser coroutines.
        with io.BufferedReader(_ChunkReader(_chunks(connection,batch_no,marker))) as stream:
            value=stream_json.load(stream)
        if not isinstance(value,dict):raise ValueError('Journal root must be an object')
        return value
    finally:
        if own:connection.rollback()
