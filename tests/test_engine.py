import hashlib
import json
import subprocess
import sys

from spike.fixtures import generate


def test_batch_continues_and_reports_incomplete(tmp_path):
    generate(tmp_path)
    bad = tmp_path / 'bad.pdf'
    bad.write_bytes(b'not a pdf')
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.glob('*.pdf')}
    out = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path),
                             '--checks', 'privacy', '--out', str(out)], capture_output=True)
    assert result.returncode == 2
    docs = json.loads(out.read_text())['documents']
    assert len(docs) == 5
    failed = next(d for d in docs if d['file'].endswith('bad.pdf'))
    assert failed['error'] == 'unreadable_or_invalid_pdf'
    valid = next(d for d in docs if d['file'].endswith('approved.pdf'))
    assert valid['sha256'] == before['approved.pdf']
    assert valid['inventory']['pages'] == 1
    assert valid['coverage']['privacy']['status'] == 'partial'
    assert valid['coverage']['accessibility'] == {'status': 'skipped', 'reason': 'not_requested'}
    assert before == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.glob('*.pdf')}


def test_refuses_to_overwrite_input(tmp_path):
    generate(tmp_path)
    path = tmp_path / 'approved.pdf'
    before = path.read_bytes()
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--out', str(path)], capture_output=True)
    assert result.returncode == 2
    assert path.read_bytes() == before
