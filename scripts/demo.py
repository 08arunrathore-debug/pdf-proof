"""Generate synthetic reports and serve the local frontend on a free port."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=0, help='local port; default selects a free port')
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory(prefix='pdfproof-demo-') as temporary:
        work = Path(temporary)
        subprocess.run([sys.executable, '-m', 'spike.fixtures'], cwd=work, check=True)
        for pdf in (work / 'fixtures').glob('*.pdf'):
            shutil.copyfile(pdf, work / pdf.name)
        terms = work / 'terms.txt'
        terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
        command = [sys.executable, '-m', 'pdfproof.cli']
        subprocess.run(command + ['approve-baseline', str(work / 'approved.pdf'),
                                  '--out', str(work / 'approval.json'), '--confirm-approved'],
                       cwd=work, check=True)
        for name in ('defective', 'corrected'):
            result = subprocess.run(command + ['check', str(work / (name + '.pdf')),
                '--checks', 'privacy,accessibility', '--terms', str(terms),
                '--baseline', str(work / 'approved.pdf'), '--baseline-approval', str(work / 'approval.json'),
                '--out', str(work / (name + '.json')), '--html', str(work / (name + '.html'))], cwd=work)
            if result.returncode != 2:
                raise SystemExit('Synthetic demo did not produce expected incomplete coverage')
        terms.unlink()
        for name in ('index.html', 'styles.css'):
            shutil.copyfile(root / 'frontend' / name, work / name)
        handler = partial(SimpleHTTPRequestHandler, directory=str(work))
        with ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
            print(f'PDF Proof demo: http://127.0.0.1:{server.server_port}/', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
