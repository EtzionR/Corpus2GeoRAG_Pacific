import pytest
from support.producer_identity import verify_relocated_producer
import hashlib


def test_byte_identical_relocated_producer(tmp_path):
    old=tmp_path/'old.py'; new=tmp_path/'new.py'
    old.write_bytes(b'# frozen producer\n'); new.write_bytes(old.read_bytes())
    ref=dict(path=str(old),sha256=hashlib.sha256(old.read_bytes()).hexdigest())
    verify_relocated_producer(ref,new)


def test_rehashed_different_code_and_stale_descriptor_rejected(tmp_path):
    old=tmp_path/'old.py'; new=tmp_path/'new.py'
    old.write_bytes(b'# changed\n'); new.write_bytes(b'# expected\n')
    ref=dict(path=str(old),sha256=hashlib.sha256(old.read_bytes()).hexdigest())
    with pytest.raises(ValueError): verify_relocated_producer(ref,new)
    old.write_bytes(new.read_bytes())
    with pytest.raises(ValueError): verify_relocated_producer(ref,new)
