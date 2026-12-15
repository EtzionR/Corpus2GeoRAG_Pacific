"""Synthetic transport only; authorization is tested through the model writer."""
import hashlib,json,sqlite3
from pathlib import Path
import pytest
from support import journal_v3 as journal


def database(tmp_path,legacy=False):
    c=sqlite3.connect(tmp_path/'fixture.sqlite')
    schema=Path(journal.__file__).parents[1]/('model_schema.sql' if legacy else 'model_schema_v3.sql')
    c.executescript(schema.read_text(encoding='utf-8'))
    return c


def seal(c,tmp_path,payload):
    c.execute('BEGIN')
    marker=journal.store(c,0,'request','a'*64,payload)
    p=tmp_path/'intent.json'; p.write_text(json.dumps({'prepared_sha256':marker['sha256'],'raw_bytes':marker['raw_bytes']}),encoding='utf-8')
    ref={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    journal.bind(c,0,ref);c.commit()
    return ref


def test_roundtrip_order_types_unicode_and_large_scalar_under_small_value_limit(tmp_path,monkeypatch):
    monkeypatch.setattr(journal,'CHUNK_BYTES',4096)
    c=database(tmp_path);c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,65536)
    value={'rows':[{'n':n,'typed':[True,1,1.0,None]} for n in [8,2,5]],'scalar':'אב🌍'*24000,'huge_int':2**100}
    seal(c,tmp_path,value)
    assert journal.read(c,0)==value
    assert c.execute('select max(raw_bytes),max(length(data)) from journal_chunks').fetchone()[0]<=4096


def test_legacy_inline_read_and_new_schema_inline_downgrade_rejected(tmp_path):
    c=database(tmp_path,True);value={'legacy':[1,True,None]}
    c.execute('insert into batch_journal values(0,?,?,?,NULL)',('r','k',json.dumps(value)))
    assert journal.read(c,0)==value
    c.close();p=tmp_path/'v3';p.mkdir();c=database(p);seal(c,p,{'new':True})
    c.execute('delete from journal_chunks');c.execute('update batch_journal set payload_json=?',(json.dumps(value),));c.commit()
    with pytest.raises(ValueError,match='format|marker'):journal.read(c,0)


@pytest.mark.parametrize('fault',['missing','reordered','mutated','truncated'])
def test_corrupt_chunk_sequence_rejected(tmp_path,monkeypatch,fault):
    monkeypatch.setattr(journal,'CHUNK_BYTES',1024)
    c=database(tmp_path);seal(c,tmp_path,{'scalar':'different-block-'+''.join(str(n) for n in range(5000))})
    rows=c.execute('select ordinal,data from journal_chunks order by ordinal').fetchall()
    if fault=='missing':c.execute('delete from journal_chunks where ordinal=1')
    elif fault=='reordered':
        a,b=rows[:2]
        c.execute('update journal_chunks set data=?,stored_bytes=?,sha256=? where ordinal=0',(b[1],len(b[1]),hashlib.sha256(b[1]).hexdigest()))
        c.execute('update journal_chunks set data=?,stored_bytes=?,sha256=? where ordinal=1',(a[1],len(a[1]),hashlib.sha256(a[1]).hexdigest()))
    else:
        raw=rows[0][1][:-1] if fault=='truncated' else b'X'+rows[0][1][1:]
        c.execute('update journal_chunks set data=?,stored_bytes=? where ordinal=0',(raw,len(raw)))
    c.commit()
    with pytest.raises(ValueError):journal.read(c,0)


def test_oversized_blob_rejected_before_selecting_blob_data(tmp_path,monkeypatch):
    monkeypatch.setattr(journal,'CHUNK_BYTES',1024)
    c=database(tmp_path);seal(c,tmp_path,{'x':'a'*5000})
    blob=b'x'*10000
    c.execute('update journal_chunks set data=?,stored_bytes=? where ordinal=0',(blob,len(blob)));c.commit()
    statements=[];c.set_trace_callback(statements.append)
    with pytest.raises(ValueError,match='bound'):journal.read(c,0)
    assert not any(s.startswith('SELECT data FROM journal_chunks') for s in statements)


def test_new_format_rejects_unsealed_and_schema_version_conflicts(tmp_path):
    c=database(tmp_path);c.execute('BEGIN');journal.store(c,0,'r','k',{'x':1});c.commit()
    with pytest.raises(ValueError,match='unsealed'):journal.read(c,0)
    c.execute('pragma user_version=0')
    with pytest.raises(ValueError,match='schema|format'):journal.read(c,0)
