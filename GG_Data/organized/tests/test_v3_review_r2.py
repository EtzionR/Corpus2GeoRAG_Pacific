"""Regressions for independent review P2s; synthetic data only."""
import io,json,sqlite3
from pathlib import Path
import pytest
from ijson.common import JSONError
import update_data_model as writer
from support import journal_v3 as journal,storage_json_v3 as codec
from support.artifact_io import read,write,pin
from test_track_integration import request,source_projection


class ShortReads(io.BytesIO):
    def read(self,n=-1):return super().read(min(n,1) if n>0 else n)


@pytest.mark.parametrize('short',[False,True])
def test_utf8_bom_exact_initial_prefix_and_multibyte_splits(short):
    value={'unicode':'\u05e9\u05dc\u05d5\u05dd\U0001f600\ufeff','types':[True,1,1.0,None],'large':2**100}
    raw=b'\xef\xbb\xbf'+writer._encoded(value)
    reader=ShortReads(raw) if short else io.BytesIO(raw)
    assert writer._encoded(codec.load(reader))==writer._encoded(value)


@pytest.mark.parametrize('raw',[b'\xef\xbb',b'\xef\xbb\xbf\xef\xbb\xbf{}',b' \xef\xbb\xbf{}',b'\xff\xfe{\x00}\x00'])
def test_invalid_or_noninitial_bom_is_not_silently_removed(raw):
    with pytest.raises((ValueError,UnicodeError,JSONError)):codec.load(io.BytesIO(raw))


def test_bom_component_retains_legacy_acceptance_and_raw_hash(tmp_path,bundle,source_projection):
    call,_=request(tmp_path,bundle,source_projection)
    old=call['component_refs']['counts'];p=tmp_path/'bom-counts.json'
    p.write_bytes(b'\xef\xbb\xbf'+Path(old['path']).read_bytes());call['component_refs']['counts']=pin(p)
    prepared=writer._prepare_request(call['data_version'],None,call['frontier_ref'],call['component_refs'])
    assert prepared['tables']['Entities']
    assert prepared['source_hashes']['counts']==pin(p)['sha256']


def test_oversized_commitment_rejected_before_any_decoder_or_unbounded_read(tmp_path,bundle,source_projection,monkeypatch):
    call,_=request(tmp_path,bundle,source_projection)
    with monkeypatch.context() as patch:
        patch.setattr(writer,'_export_committed',lambda *a,**kw:(_ for _ in ()).throw(OSError('post commit')))
        with pytest.raises(OSError):writer.update_data_model(**call)
    root=Path(call['output_root'])/call['data_version'];p=root/'commitments/batch_000000.json'
    value=json.loads(p.read_text(encoding='utf-8'));value['padding']='x'*(journal.COMMITMENT_BYTES+1)
    p.write_text(json.dumps(value),encoding='utf-8')
    with sqlite3.connect(root/'working.sqlite') as c:
        marker=journal.header(c,0)[1];marker['commitment']=pin(p)
        c.execute('UPDATE batch_journal SET payload_json=?',(json.dumps(marker),))
    decoded=[];original=codec.load
    def spy(stream):
        if Path(getattr(stream,'name','none')).name==p.name:decoded.append(True)
        return original(stream)
    monkeypatch.setattr(codec,'load',spy)
    with pytest.raises(ValueError,match='size bound'):writer.update_data_model(**call)
    assert decoded==[]
    with sqlite3.connect(root/'working.sqlite') as c:assert c.execute('SELECT COUNT(*) FROM batch_journal').fetchone()[0]==1


@pytest.mark.parametrize('hide_initial_size',[False,True])
def test_shared_commitment_reader_bounds_before_decode_even_if_size_grows(tmp_path,monkeypatch,hide_initial_size):
    p=tmp_path/'proof.json';p.write_bytes(b' '* (journal.COMMITMENT_BYTES+2))
    ref=pin(p);opened=[];decoded=[];original_open=Path.open;original_stat=journal.os.fstat
    class LoggedFile:
        def __init__(self,stream):self.stream=stream
        def __enter__(self):return self
        def __exit__(self,*args):self.stream.close()
        def fileno(self):return self.stream.fileno()
        def read(self,n):
            opened.append(n)
            assert 0<=n<=journal.COMMITMENT_BYTES+1
            return self.stream.read(n)
    def open_proof(path,*args,**kw):
        stream=original_open(path,*args,**kw)
        return LoggedFile(stream) if path==p else stream
    calls=[]
    def stat(fd):
        result=original_stat(fd);calls.append(True)
        if hide_initial_size and len(calls)==1:
            from types import SimpleNamespace
            return SimpleNamespace(st_size=1)
        return result
    monkeypatch.setattr(Path,'open',open_proof)
    monkeypatch.setattr(journal.os,'fstat',stat)
    monkeypatch.setattr(journal.json,'loads',lambda *a,**kw:decoded.append(True))
    with pytest.raises(ValueError,match='size bound'):journal.read_commitment(ref)
    assert decoded==[]
    assert opened==([journal.COMMITMENT_BYTES+1] if hide_initial_size else [])
