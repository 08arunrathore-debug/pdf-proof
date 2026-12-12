"""Loopback-only UI adapter. All PDF inspection remains in the existing CLI."""
import base64
import binascii
import json
import secrets
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

MAX_PDF = 20 * 1024 * 1024
MAX_REQUEST = 58 * 1024 * 1024


class RequestError(ValueError):
    pass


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
              ocr_data=None, ocr_languages='eng'):
    """Use fixed private filenames; never accept a client filesystem path."""
    checks = payload.get('checks')
    if not isinstance(checks, list) or not checks or any(x not in ('privacy', 'accessibility') for x in checks):
        raise RequestError('Select privacy, accessibility, or both.')
    scope, mode = payload.get('scope', 'full'), payload.get('match', 'exact')
    if scope not in ('full', 'native-text', 'pdfua-machine') or mode not in ('exact', 'normalized'):
        raise RequestError('Invalid scope or matching mode.')
    threshold = payload.get('fail_on', 'high')
    if threshold not in ('info', 'low', 'medium', 'high', 'critical'):
        raise RequestError('Invalid blocking severity threshold.')
    terms = payload.get('terms', '')
    if not isinstance(terms, str) or len(terms.encode('utf-8')) > 1024 * 1024:
        raise RequestError('Terms must be UTF-8 text no larger than 1 MiB.')
    if terms and 'privacy' not in checks:
        raise RequestError('Terms require the privacy check.')
    if scope == 'native-text' and (set(checks) != {'privacy'} or not terms.strip()):
        raise RequestError('Native-text scope requires privacy only and supplied terms.')
    if scope == 'pdfua-machine' and (set(checks) != {'accessibility'} or not validator or payload.get('baseline')):
        raise RequestError('Machine-only scope requires accessibility only, configured veraPDF, and no baseline.')
    if payload.get('ocr') not in (None, False, True):
        raise RequestError('Invalid OCR selection.')
    if payload.get('ocr') and (not ocr or 'privacy' not in checks or scope != 'full' or not terms.strip()):
        raise RequestError('OCR requires a configured local engine, full privacy scope, and supplied terms.')
    if payload.get('baseline') and 'accessibility' not in checks:
        raise RequestError('A baseline requires the accessibility check.')
    if payload.get('approval') and not payload.get('baseline'):
        raise RequestError('An approval manifest requires a baseline PDF.')
    with tempfile.TemporaryDirectory(prefix='pdfproof-input-') as temporary:
        work = Path(temporary)
        candidate = work / 'candidate.pdf'
        candidate.write_bytes(decode_file(payload.get('pdf'), MAX_PDF, 'PDF'))
        command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(candidate),
                   '--checks', ','.join(dict.fromkeys(checks)), '--scope', scope, '--match', mode,
                   '--fail-on', threshold, '--out', str(output / 'report.json'), '--html', str(output / 'report.html')]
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
        if payload.get('ocr'):
            command += ['--ocr', str(ocr), '--ocr-languages', ocr_languages]
            if ocr_data:
                command += ['--ocr-data', str(ocr_data)]
            if ocr_renderer:
                command += ['--ocr-renderer', str(ocr_renderer)]
        try:
            result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=100, check=False)
        except subprocess.TimeoutExpired:
            raise RequestError('The check timed out. Try a smaller document.') from None
        if result.returncode not in (0, 1, 2) or not (output / 'report.json').exists() or not (output / 'report.html').exists():
            raise RequestError('No report was produced. Check the terms, baseline approval, and selected scope. A report may also be withheld to protect a supplied term.')
        report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
        # No client filename, supplied term, or document text is returned here.
        document = report['documents'][0]
        return {'exit_code': result.returncode, 'policy': report['policy']['status'],
                'findings': len(document['findings']),
                'coverage': {k: v['status'] for k, v in document['coverage'].items()},
                'error': document.get('error')}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False  # Finish cleanup before removing the temporary workspace.

    def __init__(self, address, frontend, reports, *, validator=None, ocr=None,
                 ocr_renderer=None, ocr_data=None, ocr_languages='eng'):
        if address[0] != '127.0.0.1':
            raise ValueError('The UI must bind to loopback')
        self.frontend, self.reports = Path(frontend), Path(reports)
        self.validator = validator
        self.ocr_options = dict(ocr=ocr, ocr_renderer=ocr_renderer,
                                ocr_data=ocr_data, ocr_languages=ocr_languages)
        self.token = secrets.token_urlsafe(32)
        self.scan_lock = threading.Lock()
        super().__init__(address, Handler)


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
            self.reply(200, {'token': self.server.token, 'validator': bool(self.server.validator),
                             'ocr': bool(self.server.ocr_options['ocr'])})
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
            if not file.is_file():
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
        if self.path != '/api/check':
            self.reply(404, {'error': 'Not found.'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if not 0 < length <= MAX_REQUEST or self.headers.get('Content-Type') != 'application/json':
            self.reply(413, {'error': 'Request is empty, too large, or not JSON. PDF limit: 20 MiB each.'})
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
