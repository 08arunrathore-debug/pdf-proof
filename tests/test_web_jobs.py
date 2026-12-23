"""Real local job outcomes, process-tree cancellation and private cleanup."""
import base64
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from pdfproof import web
from spike.fixtures import generate, SECRET
from test_native_gate import image_pdf


@contextmanager
def local_server(tmp_path, **options):
    frontend = tmp_path / 'ui'
    frontend.mkdir()
    reports = tmp_path / 'reports'
    reports.mkdir()
    with web.LocalServer(('127.0.0.1', 0), frontend, reports, **options) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        origin = f'http://127.0.0.1:{server.server_port}'
        session = json.load(urlopen(origin + '/api/session'))
        headers = {'Content-Type': 'application/json', 'Origin': origin,
                   'X-PDFProof-Token': session['token']}
        try:
            yield server, origin, headers, session
        finally:
            server.shutdown()
            thread.join()


def post(origin, path, payload, headers):
    return json.load(urlopen(Request(origin + path, json.dumps(payload).encode(), headers=headers)))


def wait_job(server, identity):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        job = server.jobs.get(identity)
        if job['state'] not in ('running', 'cancelling'):
            return job
        time.sleep(.02)
    pytest.fail('Local job did not terminate')


def test_real_jobs_mixed_outcomes_report_integrity_and_retry(tmp_path):
    generate(tmp_path)
    image_pdf(tmp_path / 'image-only.pdf')
    original = {name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
                for name in ('approved.pdf', 'defective.pdf', 'image-only.pdf')}
    with local_server(tmp_path) as (server, origin, headers, session):
        assert set(session['profiles']) == set(web.PROFILES)
        assert session['ocr_languages'] == ['eng']
        results = []
        for name, expected in [('approved.pdf', 0), ('defective.pdf', 1),
                               ('image-only.pdf', 2), ('broken.pdf', 2)]:
            content = (tmp_path / name).read_bytes() if name != 'broken.pdf' else b'not a PDF'
            payload = {'pdf': base64.b64encode(content).decode(), 'profile': 'native-text', 'terms': SECRET}
            submitted = post(origin, '/api/jobs', payload, headers)
            job = wait_job(server, submitted['id'])
            assert job['state'] == 'completed'
            summary = job['result']
            assert summary['exit_code'] == expected
            for field in ('html', 'json'):
                report = urlopen(origin + summary[field]).read()
                assert SECRET.encode() not in report and name.encode() not in report
            assert summary['coverage']['accessibility'] == 'skipped'
            results.append(summary)
        assert results[-1]['error'] == 'unreadable_or_invalid_pdf'
        # An incomplete or failed document cannot erase a previous blocking finding.
        assert max(item['exit_code'] for item in results) == 2
        assert results[1]['findings'] > 0
        bad = post(origin, '/api/jobs', {'profile': 'native-text', 'terms': SECRET}, headers)
        assert wait_job(server, bad['id'])['state'] == 'failed'
        retry = post(origin, '/api/jobs', {'profile': 'native-text', 'terms': SECRET,
                    'pdf': base64.b64encode((tmp_path / 'approved.pdf').read_bytes()).decode()}, headers)
        done = wait_job(server, retry['id'])
        assert done['result']['exit_code'] == 0
        assert post(origin, f"/api/jobs/{retry['id']}/cancel", {}, headers)['state'] == 'completed'
        assert SECRET not in json.dumps(server.jobs.records)
    assert all(hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == sha for name, sha in original.items())


def test_cancel_requires_origin_token_waits_for_cleanup_and_hides_partial_reports(tmp_path, monkeypatch):
    started = threading.Event()
    private = tmp_path / 'private-input'

    def slow(payload, output, *, cancel_event, **options):
        private.mkdir()
        (private / 'terms.txt').write_text(SECRET)
        (output / 'report.json').write_text('{}')
        started.set()
        try:
            assert cancel_event.wait(10)
            raise web.CheckCancelled()
        finally:
            shutil.rmtree(private)

    monkeypatch.setattr(web, 'run_check', slow)
    with local_server(tmp_path) as (server, origin, headers, session):
        job = post(origin, '/api/jobs', {'terms': SECRET}, headers)
        assert started.wait(5)
        for path, request_headers in [('/api/jobs', headers),
                                      (f"/api/jobs/{job['id']}/cancel", {})]:
            with pytest.raises(HTTPError) as error:
                post(origin, path, {}, request_headers)
            assert error.value.code == (409 if path == '/api/jobs' else 403)
        with pytest.raises(HTTPError) as error:
            urlopen(origin + f"/results/{job['id']}/report.json")
        assert error.value.code == 404
        post(origin, f"/api/jobs/{job['id']}/cancel", {}, headers)
        assert wait_job(server, job['id']) == {'id': job['id'], 'state': 'cancelled'}
        assert not private.exists() and not list(server.reports.iterdir())
        assert server.scan_lock.acquire(blocking=False)
        server.scan_lock.release()
        assert SECRET not in json.dumps(server.jobs.records)


def test_real_cancellation_stops_cli_and_descendant_before_cleanup(tmp_path):
    child = ("from pathlib import Path; import sys,time; p=Path(sys.argv[1]); "
             "p.write_text('ready'); "
             "exec(\"while True:\\n p.write_text(str(time.monotonic()))\\n time.sleep(.02)\")")
    parent = ("import subprocess,sys,time; from pathlib import Path; "
              "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]]); "
              "Path(sys.argv[3]).write_text('ready'); time.sleep(60)")
    work = tmp_path / 'private'
    work.mkdir()
    heartbeat = work / 'child.txt'
    ready = work / 'parent.txt'
    cancelled = threading.Event()
    errors = []

    def execute():
        try:
            web.execute_check([sys.executable, '-c', parent, child, str(heartbeat), str(ready)], work, cancelled)
        except web.CheckCancelled:
            errors.append('cancelled')
        except Exception as exc:
            errors.append(type(exc).__name__)

    thread = threading.Thread(target=execute)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not (ready.exists() and heartbeat.exists()) and time.monotonic() < deadline:
            time.sleep(.02)
        assert ready.exists() and heartbeat.exists()
    finally:
        cancelled.set()
        thread.join(15)
    assert not thread.is_alive() and errors == ['cancelled']
    before = heartbeat.read_bytes()
    time.sleep(.15)
    assert heartbeat.read_bytes() == before
    shutil.rmtree(work)  # Windows also proves that no descendant holds it open.
    assert not work.exists()


@pytest.mark.parametrize('payload,options', [
    ({'profile': 'unknown'}, {}), ({'profile': []}, {}),
    ({'profile': 'native-text', 'checks': ['accessibility'], 'terms': SECRET}, {}),
    ({'profile': 'native-text', 'checks': [{}]}, {}),
    ({'profile': 'standard-privacy'}, {}),
    ({'profile': 'pdfua-machine'}, {}), ({'profile': 'tagged-order'}, {}),
    ({'profile': 'ocr-assisted', 'terms': SECRET}, {}),
    ({'checks': ['privacy'], 'ocr_languages': '../../secret'}, {'ocr_languages': 'eng+hin'}),
    ({'checks': ['privacy'], 'ocr_languages': 'fra'}, {'ocr_languages': 'eng+hin'}),
])
def test_profile_configuration_fails_before_writing_private_files(tmp_path, payload, options):
    with pytest.raises(web.RequestError) as error:
        web.run_check(payload, tmp_path, **options)
    assert SECRET not in str(error.value)
    assert not list(tmp_path.iterdir())


def test_session_job_limit_and_shutdown_cancels_worker(tmp_path, monkeypatch):
    started = threading.Event()
    cleaned = threading.Event()

    def slow(payload, output, *, cancel_event, **kwargs):
        started.set()
        assert cancel_event.wait(10)
        cleaned.set()
        raise web.CheckCancelled()

    monkeypatch.setattr(web, 'run_check', slow)
    with local_server(tmp_path) as (server, origin, headers, session):
        job = post(origin, '/api/jobs', {}, headers)
        assert started.wait(5)
    assert cleaned.is_set()
    assert server.jobs.get(job['id'])['state'] == 'cancelled'
    assert not list(server.reports.iterdir())
    assert server.jobs.thread.is_alive() is False


def test_cleanup_failure_is_reported_and_does_not_deadlock(tmp_path, monkeypatch):
    def failed(payload, output, **kwargs):
        raise web.RequestError('Invalid local configuration.')

    def cleanup_failed(*args, **kwargs):
        raise PermissionError('synthetic cleanup failure')

    monkeypatch.setattr(web, 'run_check', failed)
    with local_server(tmp_path) as (server, origin, headers, session):
        with monkeypatch.context() as patch:
            patch.setattr(web.shutil, 'rmtree', cleanup_failed)
            job = post(origin, '/api/jobs', {}, headers)
            result = wait_job(server, job['id'])
            assert result['state'] == 'failed' and 'cleanup failed' in result['error']
            assert server.scan_lock.acquire(blocking=False)
            server.scan_lock.release()
        server.jobs.records = {str(i): {'state': 'cancelled'} for i in range(50)}
        with pytest.raises(web.RequestError, match='Session check limit'):
            server.jobs.start({})


@pytest.mark.parametrize('profile', tuple(web.PROFILES))
def test_all_profiles_use_the_cli_contract_and_selected_languages(tmp_path, monkeypatch, profile):
    commands = []
    output = tmp_path / 'output'
    output.mkdir()

    def execute(command, private, cancelled):
        commands.append(command)
        assert (private / 'candidate.pdf').read_bytes() == b'PDF control'
        report = {'documents': [{'findings': [], 'coverage': {
            module: {'status': 'partial' if module in web.PROFILES[profile] else 'skipped'}
            for module in ('privacy', 'accessibility')}}], 'policy': {'status': 'incomplete'}}
        (output / 'report.json').write_text(json.dumps(report))
        (output / 'report.html').write_text('<h1>synthetic adapter output</h1>')
        return 2

    monkeypatch.setattr(web, 'execute_check', execute)
    payload = {'profile': profile, 'pdf': base64.b64encode(b'PDF control').decode(), 'ocr_languages': 'hin'}
    if 'privacy' in web.PROFILES[profile]:
        payload['terms'] = SECRET
    if profile == 'tagged-order':
        payload.update(baseline=base64.b64encode(b'baseline control').decode(),
                       approval=base64.b64encode(b'approval control').decode())
    result = web.run_check(payload, output, validator='validator', ocr='ocr', ocr_languages='eng+hin')
    command = commands[0]
    assert command[command.index('--profile') + 1] == profile
    assert set(command[command.index('--checks') + 1].split(',')) == set(web.PROFILES[profile])
    assert ('--verapdf' in command) == ('accessibility' in web.PROFILES[profile])
    assert ('--ocr' in command) == (profile == 'ocr-assisted')
    if profile == 'ocr-assisted':
        assert command[command.index('--ocr-languages') + 1] == 'hin'
    assert result['profile'] == profile and result['exit_code'] == 2
    assert SECRET not in json.dumps(result) + ' '.join(command)
    assert not Path(command[4]).exists()  # Fixed private input removed.
