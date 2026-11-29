"""Install the built wheel in a fresh environment and exercise its CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent.parent
wheels = list((root / 'dist').glob('*.whl'))
if len(wheels) != 1:
    raise SystemExit('Expected exactly one wheel in dist/')
with tempfile.TemporaryDirectory(prefix='pdfproof-wheel-') as temporary:
    work = Path(temporary)
    env = work / 'env'
    subprocess.run([sys.executable, '-m', 'venv', str(env)], check=True)
    python = env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    subprocess.run([str(python), '-m', 'pip', 'install', str(wheels[0])], check=True, cwd=work)
    subprocess.run([str(python), '-m', 'spike.fixtures'], check=True, cwd=work)
    report = work / 'report.json'
    html = work / 'report.html'
    command = env / ('Scripts/pdfproof.exe' if os.name == 'nt' else 'bin/pdfproof')
    result = subprocess.run([str(command), 'check', str(work / 'fixtures' / 'approved.pdf'),
                             '--checks', 'privacy', '--out', str(report), '--html', str(html)], cwd=work)
    if result.returncode != 2:
        raise SystemExit(f'Expected incomplete-coverage exit 2, got {result.returncode}')
    data = json.loads(report.read_text(encoding='utf-8'))
    if data['documents'][0]['coverage']['privacy']['status'] != 'partial' or not html.exists():
        raise SystemExit('Installed-wheel report did not contain expected coverage')
    terms = work / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    for filename, expected in [('approved.pdf', 0), ('defective.pdf', 1)]:
        result = subprocess.run([str(command), 'check', str(work / 'fixtures' / filename),
                                 '--checks', 'privacy', '--scope', 'native-text', '--terms', str(terms),
                                 '--out', str(report), '--html', str(html)], cwd=work, capture_output=True)
        if result.returncode != expected:
            raise SystemExit(f'Native-text {filename}: expected exit {expected}, got {result.returncode}')
        data = json.loads(report.read_text(encoding='utf-8'))
        if data['documents'][0]['coverage']['privacy']['scope'] != 'known_terms_in_native_page_text':
            raise SystemExit('Installed-wheel report omitted the declared scope')
        if 'SYNTHETIC-ID-4826' in report.read_text(encoding='utf-8') or 'SYNTHETIC-ID-4826' in html.read_text(encoding='utf-8'):
            raise SystemExit('Installed-wheel report leaked a supplied term')

print("Fresh wheel installation and scoped CLI checks passed")
