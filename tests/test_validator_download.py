"""CI provisioning retries recover network faults without weakening pin checks."""
import hashlib
from io import BytesIO
import socket
import ssl
from urllib.error import HTTPError, URLError

import pytest

from scripts import prepare_verapdf_ci as provision

PAYLOAD=b'authored installer control'
SHA=hashlib.sha256(PAYLOAD).hexdigest()


def test_transient_dns_failure_recovers_and_verifies_content(tmp_path,monkeypatch):
    attempts=[];delays=[]
    def fetch(url,timeout):
        attempts.append(timeout)
        if len(attempts)<3:raise URLError(socket.gaierror(-2,'controlled DNS failure'))
        return BytesIO(PAYLOAD)
    monkeypatch.setattr(provision,'urlopen',fetch)
    monkeypatch.setattr(provision.time,'sleep',delays.append)
    target=tmp_path/'installer.zip'
    provision.download('https://example.invalid/installer',SHA,target)
    assert target.read_bytes()==PAYLOAD
    assert attempts==[90,90,90] and delays==[1,2]


def test_exhausted_network_failure_preserves_existing_destination(tmp_path,monkeypatch):
    attempts=[];delays=[]
    def fail(*args,**kwargs):
        attempts.append(1);raise URLError('controlled outage')
    monkeypatch.setattr(provision,'urlopen',fail)
    monkeypatch.setattr(provision.time,'sleep',delays.append)
    target=tmp_path/'existing';target.write_bytes(b'previously verified')
    with pytest.raises(URLError):provision.download('https://example.invalid/',SHA,target)
    assert len(attempts)==provision.DOWNLOAD_ATTEMPTS
    assert delays==[1,2,4,8,16,30]
    assert target.read_bytes()==b'previously verified'


@pytest.mark.parametrize('code,retry',[ (404,False),(403,False),(429,True),(503,True) ])
def test_permanent_http_errors_do_not_retry_but_transient_ones_do(tmp_path,monkeypatch,code,retry):
    calls=[]
    def fetch(*args,**kwargs):
        calls.append(1)
        if len(calls)==1:raise HTTPError('https://example.invalid/',code,'controlled',None,None)
        return BytesIO(PAYLOAD)
    monkeypatch.setattr(provision,'urlopen',fetch)
    monkeypatch.setattr(provision.time,'sleep',lambda _:None)
    target=tmp_path/'installer'
    if retry:
        provision.download('https://example.invalid/',SHA,target)
        assert len(calls)==2 and target.read_bytes()==PAYLOAD
    else:
        with pytest.raises(HTTPError):provision.download('https://example.invalid/',SHA,target)
        assert len(calls)==1 and not target.exists()


def test_wrong_checksum_fails_immediately_without_overwriting(tmp_path,monkeypatch):
    calls=[]
    def fetch(*args,**kwargs):calls.append(1);return BytesIO(b'wrong data')
    monkeypatch.setattr(provision,'urlopen',fetch)
    target=tmp_path/'installer';target.write_bytes(b'original')
    with pytest.raises(ValueError,match='checksum'):provision.download('https://example.invalid/',SHA,target)
    assert len(calls)==1 and target.read_bytes()==b'original'


def test_tls_verification_failure_is_not_retried(tmp_path,monkeypatch):
    calls=[]
    def fetch(*args,**kwargs):
        calls.append(1);raise URLError(ssl.SSLCertVerificationError('controlled certificate failure'))
    monkeypatch.setattr(provision,'urlopen',fetch)
    with pytest.raises(URLError):provision.download('https://example.invalid/',SHA,tmp_path/'installer')
    assert len(calls)==1
