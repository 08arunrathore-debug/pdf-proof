"""Pinned OCR model setup retries transport failures without weakening integrity."""
from datetime import datetime, timezone
from email.utils import format_datetime
from hashlib import sha256
from http.client import IncompleteRead
from io import BytesIO
import ssl
from urllib.error import HTTPError, URLError

import pytest

from scripts import prepare_ocr


def http_error(code, headers=None):
    return HTTPError('https://example.invalid/model', code, 'synthetic response', headers or {}, None)


def model_for(data=b'pinned model'):
    return {'language': 'eng', 'url': 'https://example.invalid/model',
            'bytes': len(data), 'sha256': sha256(data).hexdigest()}


def test_rate_limit_retries_then_installs_only_hash_verified_bytes(tmp_path, monkeypatch):
    model = model_for()
    calls, delays = [], []

    def open_url(url, *, timeout):
        calls.append((url, timeout))
        if len(calls) == 1:
            raise http_error(429)
        return BytesIO(b'pinned model')

    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    prepare_ocr.provision(model, tmp_path)

    assert len(calls) == 2
    assert calls[0][1] == prepare_ocr.DOWNLOAD_TIMEOUT_SECONDS
    assert delays == [60]
    assert (tmp_path / 'eng.traineddata').read_bytes() == b'pinned model'


def test_permanent_http_error_is_not_retried(tmp_path, monkeypatch):
    calls, delays = [], []

    def open_url(*args, **kwargs):
        calls.append(1)
        raise http_error(404)

    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(HTTPError):
        prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1] and delays == []
    assert not (tmp_path / 'eng.traineddata').exists()


def test_transient_exhaustion_is_bounded_and_leaves_no_partial_file(tmp_path, monkeypatch):
    calls, delays = [], []

    def open_url(*args, **kwargs):
        calls.append(1)
        raise http_error(503)

    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(OSError, match='after 5 attempts'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert len(calls) == prepare_ocr.DOWNLOAD_ATTEMPTS
    assert delays == [1, 2, 4, 8]
    assert not (tmp_path / 'eng.traineddata').exists()


def test_bad_checksum_fails_without_retry(tmp_path, monkeypatch):
    calls, delays = [], []

    def open_url(*args, **kwargs):
        calls.append(1)
        return BytesIO(b'wrong model')

    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(ValueError, match='integrity verification'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1] and delays == []
    assert not (tmp_path / 'eng.traineddata').exists()


def test_retry_after_header_is_bounded_and_respected(tmp_path, monkeypatch):
    delays = []
    calls = []

    def open_url(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise http_error(429, {'Retry-After': '90'})
        return BytesIO(b'pinned model')

    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(OSError, match='required wait 90s exceeds'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert len(calls) == 1 and delays == []
    assert not (tmp_path / 'eng.traineddata').exists()


def test_incomplete_transfer_retries_but_tls_verification_does_not(tmp_path, monkeypatch):
    calls, delays = [], []

    def incomplete_then_success(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise IncompleteRead(b'partial', 4)
        return BytesIO(b'pinned model')

    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', incomplete_then_success)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    prepare_ocr.provision(model_for(), tmp_path)
    assert len(calls) == 2 and delays == [1]

    tls_delays = []
    def certificate_error(*args, **kwargs):
        return_error = ssl.SSLCertVerificationError('certificate verify failed')
        raise URLError(return_error)

    (tmp_path / 'eng.traineddata').unlink()
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', certificate_error)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', tls_delays.append)
    with pytest.raises(URLError):
        prepare_ocr.provision(model_for(), tmp_path)
    assert tls_delays == [] and not (tmp_path / 'eng.traineddata').exists()

@pytest.mark.parametrize('code', [429, 503])
@pytest.mark.parametrize('date_header', [False, True])
def test_retry_after_seconds_and_http_date_are_honored(tmp_path, monkeypatch, code, date_header):
    now = 1_800_000_000.25
    header = format_datetime(datetime.fromtimestamp(now + 20.75, timezone.utc), usegmt=True) if date_header else '21'
    calls, delays = [], []
    def open_url(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise http_error(code, {'Retry-After': header})
        return BytesIO(b'pinned model')
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    monkeypatch.setattr(prepare_ocr.time, 'time', lambda: now)
    prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1, 1] and delays == [21]


def test_retry_after_http_date_exceeding_budget_defers_without_retry(tmp_path, monkeypatch):
    now = 1_800_000_000
    header = format_datetime(datetime.fromtimestamp(now + 90, timezone.utc), usegmt=True)
    calls, delays = [], []
    def open_url(*args, **kwargs):
        calls.append(1)
        raise http_error(429, {'Retry-After': header})
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    monkeypatch.setattr(prepare_ocr.time, 'time', lambda: now)
    with pytest.raises(OSError, match='required wait 90s exceeds'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1] and delays == []
    assert not list(tmp_path.iterdir())


def test_repeated_unhinted_rate_limit_waits_once_then_defers(tmp_path, monkeypatch):
    calls, delays = [], []
    def open_url(*args, **kwargs):
        calls.append(1)
        raise http_error(429)
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(OSError, match='remaining 0s retry wait budget'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1, 1] and delays == [60]
    assert not list(tmp_path.iterdir())


def test_cumulative_wait_budget_is_not_shortened(tmp_path, monkeypatch):
    calls, delays = [], []
    def open_url(*args, **kwargs):
        calls.append(1)
        raise http_error(429, {'Retry-After': '40'})
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(OSError, match='required wait 40s exceeds the remaining 20s'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1, 1] and delays == [40]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('header', ['-1', 'later', ''])
def test_invalid_provider_guidance_defers(tmp_path, monkeypatch, header):
    calls, delays = [], []
    def open_url(*args, **kwargs):
        calls.append(1)
        raise http_error(429, {'Retry-After': header})
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(OSError, match='invalid Retry-After'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1] and delays == []
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('header', ['0', 'Thu, 01 Jan 1970 00:00:00 GMT'])
def test_zero_or_past_retry_after_retains_local_backoff(tmp_path, monkeypatch, header):
    calls, delays = [], []
    def open_url(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise http_error(429, {'Retry-After': header})
        return BytesIO(b'pinned model')
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    monkeypatch.setattr(prepare_ocr.time, 'time', lambda: 1_800_000_000)
    prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1, 1] and delays == [1]


def test_wrong_length_fails_without_retry(tmp_path, monkeypatch):
    calls, delays = [], []
    def open_url(*args, **kwargs):
        calls.append(1)
        return BytesIO(b'pinned model and unexpected bytes')
    monkeypatch.setattr(prepare_ocr.urllib.request, 'urlopen', open_url)
    monkeypatch.setattr(prepare_ocr.time, 'sleep', delays.append)
    with pytest.raises(ValueError, match='integrity verification'):
        prepare_ocr.provision(model_for(), tmp_path)
    assert calls == [1] and delays == []
    assert not list(tmp_path.iterdir())
