import hashlib,sqlite3,zlib
import pytest
from support import journal_v3 as journal
from test_journal_v3 import database,seal


def test_compressed_bomb_cannot_expand_past_chunk_bound(tmp_path,monkeypatch):
    monkeypatch.setattr(journal,'CHUNK_BYTES',1024)
    c=database(tmp_path);seal(c,tmp_path,{'x':'a'*5000})
    bomb=zlib.compress(b'X'*(1024*1024))
    assert len(bomb)<2048
    c.execute('UPDATE journal_chunks SET data=?,stored_bytes=?,sha256=? WHERE ordinal=0',
        (bomb,len(bomb),hashlib.sha256(bomb).hexdigest()));c.commit()
    with pytest.raises(ValueError,match='decompression bound'):journal.read(c,0)


def test_duplicate_chunk_schema_cannot_downgrade_ordinal_uniqueness(tmp_path):
    c=database(tmp_path);seal(c,tmp_path,{'x':1})
    c.executescript('ALTER TABLE journal_chunks RENAME TO saved_chunks; '
        'CREATE TABLE journal_chunks AS SELECT * FROM saved_chunks; '
        'INSERT INTO journal_chunks SELECT * FROM saved_chunks; DROP TABLE saved_chunks;')
    statements=[];c.set_trace_callback(statements.append)
    with pytest.raises(ValueError,match='schema'):journal.read(c,0)
    assert not any(s.startswith('SELECT data FROM journal_chunks') for s in statements)
