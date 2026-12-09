"""Exercise the local UI boundary and its real CLI adapter."""
import base64
import hashlib
import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from pdfproof.web import LocalServer, RequestError, run_check
from spike.fixtures import generate, SECRET


def encoded(path):
    return base64.b64encode(path.read_bytes()).decode()


@pytest.mark.parametrize('name,expected', [('defective', 1), ('corrected', 0)])
def test_real_web_scoped_report_and_input_integrity(tmp_path, name, expected):
    generate(tmp_path)
    path = tmp_path / (name + '.pdf')
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    output = tmp_path / 'output'
    output.mkdir()
    result = run_check({'pdf': encoded(path), 'checks': ['privacy'],
                        'terms': SECRET, 'scope': 'native-text'}, output)
    assert result['exit_code'] == expected
    assert result['coverage'] == {'privacy': 'completed', 'accessibility': 'skipped'}
    assert SECRET not in json.dumps(result)
    assert SECRET not in (output / 'report.json').read_text() + (output / 'report.html').read_text()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_web_baseline_and_unreadable_pdf(tmp_path):
    generate(tmp_path)
    output = tmp_path / 'output'
    output.mkdir()
    result = run_check({'pdf': encoded(tmp_path / 'order-swapped.pdf'), 'checks': ['accessibility'],
                        'baseline': encoded(tmp_path / 'approved.pdf')}, output)
    assert result['exit_code'] == 2
    report = json.loads((output / 'report.json').read_text())
    document = report['documents'][0]
    assert document['reading_order']['approval'] == 'not_verified'
    assert any(f['rule_id'] == 'A11Y-ORDER-001' for f in document['findings'])
    for path in output.iterdir():
        path.unlink()
    result = run_check({'pdf': base64.b64encode(b'broken pdf').decode(), 'checks': ['privacy']}, output)
    assert result['exit_code'] == 2 and result['error'] == 'unreadable_or_invalid_pdf'


@pytest.mark.parametrize('payload', [
    {'checks': []}, {'checks': ['other']}, {'checks': ['privacy'], 'pdf': 'not-base64'},
    {'checks': ['privacy'], 'scope': 'native-text'},
    {'checks': ['accessibility'], 'terms': SECRET},
    {'checks': ['privacy'], 'baseline': 'abc'},
    {'checks': ['accessibility'], 'approval': 'abc'},
])
def test_invalid_uploads_fail_without_disclosing_terms(tmp_path, payload):
    with pytest.raises(RequestError) as error:
        run_check(payload, tmp_path)
    assert SECRET not in str(error.value)
    assert not list(tmp_path.iterdir())


def test_http_origin_token_and_report_boundary(tmp_path):
    frontend = tmp_path / 'ui'
    frontend.mkdir()
    (frontend / 'index.html').write_text('<h1>Local</h1>')
    reports = tmp_path / 'reports'
    reports.mkdir()
    with LocalServer(('127.0.0.1', 0), frontend, reports) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        origin = f'http://127.0.0.1:{server.server_port}'
        try:
            session = json.load(urlopen(origin + '/api/session'))
            headers = {'Content-Type': 'application/json', 'Origin': origin,
                       'X-PDFProof-Token': session['token']}
            for bad in ({}, {**headers, 'Origin': 'https://example.com'},
                        {**headers, 'X-PDFProof-Token': 'wrong'}):
                with pytest.raises(HTTPError) as error:
                    urlopen(Request(origin + '/api/check', b'{}', headers=bad))
                assert error.value.code == 403
            with pytest.raises(HTTPError) as error:
                urlopen(Request(origin + '/api/check', b'{}', headers=headers))
            assert error.value.code == 400
            assert not list(reports.iterdir())
            for path in ('/../terms.txt', '/results/../../terms.txt', '/approval.json'):
                with pytest.raises(HTTPError) as error:
                    urlopen(origin + path)
                assert error.value.code == 404
            # Real scan through HTTP and allowlisted report download.
            generate(tmp_path)
            payload = json.dumps({'pdf': encoded(tmp_path / 'approved.pdf'), 'checks': ['privacy']}).encode()
            data = json.load(urlopen(Request(origin + '/api/check', payload, headers=headers)))
            assert data['exit_code'] == 2
            report_response = urlopen(origin + data['json'])
            assert report_response.headers['Cache-Control'] == 'no-store'
            assert json.load(report_response)['documents'][0]['findings'] == []
            html_response = urlopen(origin + data['html'])
            assert html_response.status == 200
            assert b'Back to document checks' in html_response.read()
        finally:
            server.shutdown()
            thread.join()


def test_web_threshold_and_withheld_report(tmp_path):
    generate(tmp_path)
    output = tmp_path / 'output'
    output.mkdir()
    payload = {'pdf': encoded(tmp_path / 'defective.pdf'), 'checks': ['privacy'],
               'terms': SECRET, 'scope': 'native-text', 'fail_on': 'critical'}
    assert run_check(payload, output)['exit_code'] == 0
    for file in output.iterdir():
        file.unlink()
    payload['fail_on'] = 'high'
    payload['terms'] = 'privacy'  # Collides with report boilerplate: fail closed.
    with pytest.raises(RequestError, match='No report was produced'):
        run_check(payload, output)
    assert not list(output.iterdir())


@pytest.mark.parametrize('port', ['-1', '65536'])
def test_invalid_server_port_is_actionable(port):
    import subprocess
    import sys
    result = subprocess.run([sys.executable, '-m', 'pdfproof.web', '--port', port], capture_output=True)
    assert result.returncode == 2
    assert b'--port must be between 0 and 65535' in result.stderr
    assert b'Traceback' not in result.stderr


def test_busy_port_has_recovery_message(monkeypatch, capsys):
    import socket
    import sys
    from pdfproof import web
    # No fixture processing is needed to exercise the actual OS bind failure.
    monkeypatch.setattr(web, 'prepare_demo', lambda frontend, destination: destination.mkdir())
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        monkeypatch.setattr(sys, 'argv', ['pdfproof-web', '--port', str(listener.getsockname()[1])])
        with pytest.raises(SystemExit) as error:
            web.main()
        assert error.value.code == 2
    output = capsys.readouterr().err
    assert 'Try --port 0' in output and 'Traceback' not in output


@pytest.mark.parametrize('extra', [{}, {'ocr': '/local/tesseract', 'scope': 'native-text'},
                                  {'ocr': '/local/tesseract', 'checks': ['accessibility']}])
def test_ocr_requires_server_configuration_and_compatible_scope(tmp_path, extra):
    options = {k: v for k, v in extra.items() if k == 'ocr'}
    payload = {'checks': ['privacy'], 'terms': SECRET, 'ocr': True,
               **{k: v for k, v in extra.items() if k != 'ocr'}}
    with pytest.raises(RequestError):
        run_check(payload, tmp_path, **options)
    assert not list(tmp_path.iterdir())


def test_real_web_ocr_uses_configured_best_models(tmp_path):
    import os
    executable = os.environ.get('PDFPROOF_TESSERACT')
    data = os.environ.get('PDFPROOF_OCR_DATA')
    if not executable or not data:
        pytest.skip('set local Tesseract and best-model directory for real web OCR')
    generate(tmp_path)
    output = tmp_path / 'output'
    output.mkdir()
    summary = run_check({'pdf': encoded(tmp_path / 'defective.pdf'), 'checks': ['privacy'],
                          'terms': SECRET, 'scope': 'full', 'ocr': True}, output,
                         ocr=executable, ocr_data=data)
    assert summary['exit_code'] == 2
    doc = json.loads((output / 'report.json').read_text())['documents'][0]
    assert doc['coverage']['privacy']['stages']['ocr']['pages_inspected'] == 1
    assert doc['coverage']['privacy']['stages']['ocr']['status'] == 'partial'
    assert SECRET not in json.dumps(summary) + (output / 'report.json').read_text() + (output / 'report.html').read_text()
