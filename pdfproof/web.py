"""Loopback-only UI adapter. All PDF inspection remains in the existing CLI."""
import base64
import binascii
import json
import os
import re
import signal
import shutil
import time
import secrets
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .coverage import PROFILES, PROFILE_SCOPES

MAX_PDF = 20 * 1024 * 1024
MAX_REQUEST = 58 * 1024 * 1024


class RequestError(ValueError):
    pass


class CheckCancelled(Exception):
    """Cancellation is distinct from an incomplete inspection report."""


def stop_process_tree(process):
    """Stop the isolated CLI and its workers before deleting private inputs."""
    if os.name == 'nt':
        # A process group alone does not terminate descendants on Windows.
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=10, check=False)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=10)


def execute_check(command, work, cancel_event):
    # Descendant temporary files are also kept under this private workspace,
    # including when cancellation prevents their own finally blocks from running.
    environment = dict(os.environ, TMPDIR=str(work), TMP=str(work), TEMP=str(work))
    options = ({'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt'
               else {'start_new_session': True})
    with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env=environment, **options) as process:
        deadline = time.monotonic() + 100
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise CheckCancelled()
                if time.monotonic() >= deadline:
                    raise RequestError('The check timed out. Try a smaller document.')
                try:
                    return process.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            # Kill descendants even if the CLI has just exited during cancellation.
            if process.poll() is None or (cancel_event is not None and cancel_event.is_set()):
                stop_process_tree(process)


def decode_file(value, limit, label):
    if not isinstance(value, str) or len(value) > ((limit + 2) // 3) * 4:
        raise RequestError(f'{label} exceeds the local upload limit.')
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise RequestError(f'{label} is not a valid upload.') from None
    if not data or len(data) > limit:
        raise RequestError(f'{label} is empty or exceeds the local upload limit.')
    return data


def run_check(payload, output, *, validator=None, ocr=None, ocr_renderer=None,
              ocr_data=None, ocr_languages='eng', cancel_event=None):
    """Use fixed private filenames; never accept a client filesystem path."""
    profile = payload.get('profile')
    if profile is not None and (not isinstance(profile, str) or profile not in PROFILES):
        raise RequestError('Select a supported inspection profile.')
    checks = payload.get('checks', list(PROFILES[profile]) if profile else None)
    if profile and (not isinstance(checks, list) or any(not isinstance(x, str) for x in checks)
                    or set(checks) != set(PROFILES[profile])):
        raise RequestError('Checks must match the selected inspection profile.')
    if not isinstance(checks, list) or not checks or any(x not in ('privacy', 'accessibility') for x in checks):
        raise RequestError('Select privacy, accessibility, or both.')
    scope, mode = payload.get('scope', 'full'), payload.get('match', 'exact')
    if scope not in ('full', 'native-text', 'pdfua-machine') or mode not in ('exact', 'normalized'):
        raise RequestError('Invalid scope or matching mode.')
    threshold = payload.get('fail_on', 'high')
    if threshold not in ('info', 'low', 'medium', 'high', 'critical'):
        raise RequestError('Invalid blocking severity threshold.')
    if profile and scope != 'full':
        raise RequestError('Use the selected profile without a conflicting custom scope.')
    terms = payload.get('terms', '')
    if not isinstance(terms, str) or len(terms.encode('utf-8')) > 1024 * 1024:
        raise RequestError('Terms must be UTF-8 text no larger than 1 MiB.')
    if profile in ('native-text', 'standard-privacy', 'extended-privacy', 'ocr-assisted') and not terms.strip():
        raise RequestError('This profile requires supplied sensitive terms.')
    if profile == 'pdfua-machine' and (not validator or payload.get('baseline')):
        raise RequestError('Machine-only profile requires configured veraPDF and no baseline.')
    if profile == 'tagged-order' and not (payload.get('baseline') and payload.get('approval')):
        raise RequestError('Tagged-order profile requires a baseline and its approval manifest.')
    use_ocr = payload.get('ocr') or profile == 'ocr-assisted'
    if profile in ('native-text', 'standard-privacy', 'pdfua-machine', 'tagged-order') and use_ocr:
        raise RequestError('OCR is outside the selected profile. Select OCR-assisted or a custom check.')
    languages = payload.get('ocr_languages', ocr_languages)
    if (not isinstance(languages, str) or not re.fullmatch(r'[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*', languages)
            or not set(languages.split('+')) <= set(ocr_languages.split('+'))):
        raise RequestError('Select only OCR languages configured on this server.')
    if terms and 'privacy' not in checks:
        raise RequestError('Terms require the privacy check.')
    if scope == 'native-text' and (set(checks) != {'privacy'} or not terms.strip()):
        raise RequestError('Native-text scope requires privacy only and supplied terms.')
    if scope == 'pdfua-machine' and (set(checks) != {'accessibility'} or not validator or payload.get('baseline')):
        raise RequestError('Machine-only scope requires accessibility only, configured veraPDF, and no baseline.')
    if payload.get('ocr') not in (None, False, True):
        raise RequestError('Invalid OCR selection.')
    if use_ocr and (not ocr or 'privacy' not in checks or scope != 'full' or not terms.strip()):
        raise RequestError('OCR requires a configured local engine, full privacy scope, and supplied terms.')
    if payload.get('baseline') and 'accessibility' not in checks:
        raise RequestError('A baseline requires the accessibility check.')
    if payload.get('approval') and not payload.get('baseline'):
        raise RequestError('An approval manifest requires a baseline PDF.')
    with tempfile.TemporaryDirectory(prefix='pdfproof-input-') as temporary:
        work = Path(temporary)
        candidate = work / 'candidate.pdf'
        candidate.write_bytes(decode_file(payload.get('pdf'), MAX_PDF, 'PDF'))
        if cancel_event is not None and cancel_event.is_set():
            raise CheckCancelled()
        command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(candidate),
                   '--checks', ','.join(dict.fromkeys(checks)), '--scope', scope, '--match', mode,
                   '--fail-on', threshold, '--out', str(output / 'report.json'), '--html', str(output / 'report.html')]
        if profile:
            command += ['--profile', profile]
        if terms:
            path = work / 'terms.txt'
            path.write_text(terms, encoding='utf-8')
            command += ['--terms', str(path)]
        for field, filename, limit, flag in [
            ('baseline', 'baseline.pdf', MAX_PDF, '--baseline'),
            ('approval', 'approval.json', 16384, '--baseline-approval'),
        ]:
            if payload.get(field):
                path = work / filename
                path.write_bytes(decode_file(payload[field], limit, field.title()))
                command += [flag, str(path)]
        if validator and 'accessibility' in checks:
            command += ['--verapdf', str(validator)]
        if use_ocr:
            command += ['--ocr', str(ocr), '--ocr-languages', languages]
            if ocr_data:
                command += ['--ocr-data', str(ocr_data)]
            if ocr_renderer:
                command += ['--ocr-renderer', str(ocr_renderer)]
        returncode = execute_check(command, work, cancel_event)
        if returncode not in (0, 1, 2) or not (output / 'report.json').exists() or not (output / 'report.html').exists():
            raise RequestError('No report was produced. Check the terms, baseline approval, and selected scope. A report may also be withheld to protect a supplied term.')
        report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
        # No client filename, supplied term, or document text is returned here.
        document = report['documents'][0]
        return {'exit_code': returncode, 'policy': report['policy']['status'],
                'findings': len(document['findings']),
                'review_findings': sum(f.get('result_type') == 'review' for f in document['findings']),
                'profile': profile or 'custom',
                'coverage': {k: v['status'] for k, v in document['coverage'].items()},
                'error': document.get('error')}


class JobStore:
    def __init__(self, server):
        self.server = server
        self.lock = threading.Lock()
        self.records = {}
        self.active = None
        self.thread = None
        self.cancel_event = None
        self.closing = False

    def start(self, payload, *, reserved=False):
        with self.lock:
            if self.closing:
                raise RequestError('The local server is stopping.')
            if len(self.records) >= 50 or len(list(self.server.reports.iterdir())) >= 50:
                raise RequestError('Session check limit reached. Restart the server to clear reports.')
            if not reserved and not self.server.scan_lock.acquire(blocking=False):
                return None
            identity = secrets.token_hex(16)
            try:
                self.records[identity] = {'id': identity, 'state': 'running'}
                self.active = identity
                self.cancel_event = threading.Event()
                self.thread = threading.Thread(target=self._run, args=(identity, payload, self.cancel_event))
                self.thread.start()
                return dict(self.records[identity])
            except Exception:
                self.records.pop(identity, None)
                self.active = None
                if not reserved:
                    self.server.scan_lock.release()
                raise

    def _run(self, identity, payload, cancelled):
        output = self.server.reports / identity
        keep = False
        try:
            output.mkdir(mode=0o700)
            summary = run_check(payload, output, validator=self.server.validator,
                                cancel_event=cancelled, **self.server.ocr_options)
            with self.lock:
                if cancelled.is_set():
                    raise CheckCancelled()
                summary.update(html=f'/results/{identity}/report.html',
                               json=f'/results/{identity}/report.json')
                self.records[identity].update(state='completed', result=summary)
                keep = True
        except CheckCancelled:
            pass
        except RequestError as exc:
            with self.lock:
                self.records[identity].update(state='failed', error=str(exc))
        except Exception:
            with self.lock:
                self.records[identity].update(state='failed', error='The local check could not complete. No document details were logged.')
        finally:
            cleanup_failed = False
            if not keep and output.exists():
                try:
                    shutil.rmtree(output)
                except OSError:
                    cleanup_failed = True
            with self.lock:
                if cleanup_failed:
                    self.records[identity] = {'id': identity, 'state': 'failed',
                                              'error': 'Temporary report cleanup failed. Stop the server and remove its temporary workspace before sharing this computer.'}
                elif cancelled.is_set():
                    self.records[identity] = {'id': identity, 'state': 'cancelled'}
                self.active = None
                self.server.scan_lock.release()

    def get(self, identity):
        with self.lock:
            record = self.records.get(identity)
            # Do not publish reports or a terminal state until cleanup releases
            # the single-worker reservation, so Retry cannot race cleanup.
            if identity == self.active and record['state'] in ('completed', 'failed'):
                return {'id': identity, 'state': 'running'}
            return dict(record) if record else None

    def cancel(self, identity):
        with self.lock:
            if identity not in self.records:
                return None
            if identity == self.active and self.records[identity]['state'] == 'running':
                self.cancel_event.set()
                self.records[identity]['state'] = 'cancelling'
            return dict(self.records[identity])

    def close(self):
        with self.lock:
            self.closing = True
            if self.active:
                self.cancel_event.set()
            thread = self.thread
        if thread:
            thread.join()


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False  # Finish cleanup before removing the temporary workspace.

    def __init__(self, address, frontend, reports, *, validator=None, ocr=None,
                 ocr_renderer=None, ocr_data=None, ocr_languages='eng'):
        if address[0] != '127.0.0.1':
            raise ValueError('The UI must bind to loopback')
        if not re.fullmatch(r'[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*', ocr_languages):
            raise ValueError('Invalid configured OCR languages')
        self.frontend, self.reports = Path(frontend), Path(reports)
        self.validator = validator
        self.ocr_options = dict(ocr=ocr, ocr_renderer=ocr_renderer,
                                ocr_data=ocr_data, ocr_languages=ocr_languages)
        self.token = secrets.token_urlsafe(32)
        self.scan_lock = threading.Lock()
        self.jobs = JobStore(self)
        super().__init__(address, Handler)

    def server_close(self):
        self.jobs.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Do not log user-controlled request text or file data.

    def reply(self, status, data, content_type='application/json'):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode('utf-8')
        if content_type.startswith('text/html') and b'OFFLINE REVIEW REPORT' in data:
            # Only the serving adapter knows where the live checker is. The
            # standalone renderer must not create a broken filesystem home link.
            home = f'http://127.0.0.1:{self.server.server_port}/#new-check'
            navigation = (f'<nav aria-label="Report navigation"><a class="back-link" href="{home}">'
                          '← Back to document checks</a></nav>').encode('utf-8')
            data = data.replace(b'<span>OFFLINE REVIEW REPORT</span>', navigation, 1)
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

    def do_GET(self):
        if not self.valid_host():
            self.reply(403, {'error': 'Invalid local host.'})
            return
        path = urlsplit(self.path).path
        assets = {'/': ('index.html', 'text/html; charset=utf-8'),
                  '/styles.css': ('styles.css', 'text/css; charset=utf-8'),
                  '/app.js': ('app.js', 'text/javascript; charset=utf-8')}
        if path == '/api/session':
            def available(executable):
                return bool(executable and (shutil.which(str(executable)) or
                            (Path(executable).is_file() and (os.name == 'nt' or os.access(executable, os.X_OK)))))
            validator = available(self.server.validator)
            ocr = available(self.server.ocr_options['ocr'])
            self.reply(200, {'token': self.server.token, 'validator': validator,
                             'ocr': ocr,
                             'dependencies': {
                                 'validator': {'configured': bool(self.server.validator), 'available': validator},
                                 'ocr': {'configured': bool(self.server.ocr_options['ocr']), 'available': ocr}},
                             'ocr_languages': self.server.ocr_options['ocr_languages'].split('+'),
                             'profiles': {key: {'modules': list(value), 'scope': PROFILE_SCOPES[key]}
                                          for key, value in PROFILES.items()}})
        elif path.startswith('/api/jobs/'):
            identity = path.removeprefix('/api/jobs/')
            job = self.server.jobs.get(identity)
            self.reply(200 if job else 404, job or {'error': 'Check not found.'})
        elif path in assets:
            name, kind = assets[path]
            self.reply(200, (self.server.frontend / name).read_bytes(), kind)
        elif path.lstrip('/') in ('approved.pdf', 'defective.pdf', 'corrected.pdf', 'defective.html', 'corrected.html', 'defective.json', 'corrected.json'):
            file = self.server.frontend / path.lstrip('/')
            kind = 'application/pdf' if file.suffix == '.pdf' else 'text/html; charset=utf-8' if file.suffix == '.html' else 'application/json'
            self.reply(200, file.read_bytes(), kind)
        elif path.startswith('/results/'):
            parts = path.split('/')
            if (len(parts) != 4 or len(parts[2]) != 32 or any(c not in '0123456789abcdef' for c in parts[2])
                    or parts[3] not in ('report.html', 'report.json')):
                self.reply(404, {'error': 'Report not found.'})
                return
            file = self.server.reports / parts[2] / parts[3]
            job = self.server.jobs.get(parts[2])
            if (job and job['state'] != 'completed') or not file.is_file():
                self.reply(404, {'error': 'Report not found.'})
            else:
                self.reply(200, file.read_bytes(), 'text/html; charset=utf-8' if file.suffix == '.html' else 'application/json')
        else:
            self.reply(404, {'error': 'Not found.'})

    def do_POST(self):
        origin = f'http://127.0.0.1:{self.server.server_port}'
        if (not self.valid_host() or self.headers.get('Origin') != origin
                or self.headers.get('X-PDFProof-Token') != self.server.token):
            self.reply(403, {'error': 'Reload the local page before running a check.'})
            return
        if self.path.startswith('/api/jobs/') and self.path.endswith('/cancel'):
            identity = self.path[len('/api/jobs/'):-len('/cancel')]
            job = self.server.jobs.cancel(identity)
            self.reply(200 if job else 404, job or {'error': 'Check not found.'})
            return
        if self.path not in ('/api/check', '/api/jobs'):
            self.reply(404, {'error': 'Not found.'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if not 0 < length <= MAX_REQUEST or self.headers.get('Content-Type') != 'application/json':
            self.reply(413, {'error': 'Request is empty, too large, or not JSON. PDF limit: 20 MiB each.'})
            return
        if self.path == '/api/jobs':
            # Reserve before reading a potentially large body. Transfer the
            # reservation to the worker only after successful thread startup.
            if not self.server.scan_lock.acquire(blocking=False):
                self.reply(409, {'error': 'Another check is running. Wait for it to finish.'})
                return
            submitted = False
            try:
                self.connection.settimeout(30)
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise RequestError('Invalid check request.')
                job = self.server.jobs.start(payload, reserved=True)
                submitted = True
                self.reply(202, job)
            except RequestError as exc:
                self.reply(400, {'error': str(exc)})
            except Exception:
                self.reply(400, {'error': 'The local check request could not be read.'})
            finally:
                if not submitted:
                    self.server.scan_lock.release()
            return
        if not self.server.scan_lock.acquire(blocking=False):
            self.reply(409, {'error': 'Another check is running. Wait for it to finish.'})
            return
        try:
            self.connection.settimeout(30)
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise RequestError('Invalid check request.')
            # Bound report retention; preserve existing links until restart.
            if len(list(self.server.reports.iterdir())) >= 50:
                raise RequestError('Session report limit reached. Restart the server to clear reports.')
            identity = secrets.token_hex(16)
            output = self.server.reports / identity
            output.mkdir(mode=0o700)
            try:
                summary = run_check(payload, output, validator=self.server.validator,
                                    **self.server.ocr_options)
            except Exception:
                import shutil
                shutil.rmtree(output)
                raise
            summary['html'] = f'/results/{identity}/report.html'
            summary['json'] = f'/results/{identity}/report.json'
            self.reply(200, summary)
        except RequestError as exc:
            self.reply(400, {'error': str(exc)})
        except Exception:
            self.reply(400, {'error': 'The local check could not complete. No document details were logged.'})
        finally:
            self.server.scan_lock.release()



def prepare_demo(frontend, destination):
    """Create only synthetic downloadable examples alongside the static UI."""
    import shutil
    from spike.fixtures import generate, SECRET
    destination.mkdir()
    for name in ('index.html', 'styles.css', 'app.js'):
        shutil.copyfile(frontend / name, destination / name)
    generate(destination)
    approval = destination / 'approval.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'approve-baseline',
                    str(destination / 'approved.pdf'), '--out', str(approval),
                    '--confirm-approved'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for name in ('defective', 'corrected'):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            run_check({'pdf': base64.b64encode((destination / (name + '.pdf')).read_bytes()).decode(),
                       'checks': ['privacy', 'accessibility'], 'terms': SECRET,
                       'baseline': base64.b64encode((destination / 'approved.pdf').read_bytes()).decode(),
                       'approval': base64.b64encode(approval.read_bytes()).decode()}, output)
            shutil.copyfile(output / 'report.json', destination / (name + '.json'))
            shutil.copyfile(output / 'report.html', destination / (name + '.html'))
    approval.unlink()


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Run the local PDF Proof web interface')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--verapdf', type=Path, help='Optional pinned veraPDF 1.30.4 launcher')
    parser.add_argument('--ocr', type=Path, help='Optional local Tesseract executable')
    parser.add_argument('--ocr-renderer', type=Path)
    parser.add_argument('--ocr-data', type=Path, help='Local tessdata_best directory')
    parser.add_argument('--ocr-languages', default='eng')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    if (args.ocr_data or args.ocr_renderer or args.ocr_languages != 'eng') and not args.ocr:
        parser.error('OCR options require --ocr')
    frontend = Path(__file__).resolve().parent / 'ui'
    with tempfile.TemporaryDirectory(prefix='pdfproof-reports-') as temporary:
        work = Path(temporary)
        assets = work / 'assets'
        prepare_demo(frontend, assets)
        reports = work / 'reports'
        reports.mkdir()
        try:
            server = LocalServer(('127.0.0.1', args.port), assets, reports, validator=args.verapdf,
                                 ocr=args.ocr, ocr_renderer=args.ocr_renderer,
                                 ocr_data=args.ocr_data, ocr_languages=args.ocr_languages)
        except OSError:
            parser.exit(2, 'Unable to start the local server. The selected port may already be in use. Try --port 0.\n')
        with server:
            print(f'PDF Proof: http://127.0.0.1:{server.server_port}/', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
