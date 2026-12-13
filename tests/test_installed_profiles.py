"""Exercise remaining profile workflows through the installed entry point."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pdfproof.coverage import PROFILES
from spike.fixtures import generate


@pytest.mark.parametrize('profile', ['extended-privacy', 'combined', 'ocr-assisted', 'tagged-order'])
def test_installed_limited_profiles_preserve_their_required_incompleteness(profile, tmp_path):
    generate(tmp_path / 'fixtures')
    script = shutil.which('pdfproof') or str(Path(sys.executable).parent /
        ('pdfproof.exe' if os.name == 'nt' else 'pdfproof'))
    source = tmp_path / 'fixtures' / ('approved.pdf' if profile == 'tagged-order' else 'defective.pdf')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    output, html = tmp_path / 'report.json', tmp_path / 'report.html'
    args = [script, 'check', str(source), '--profile', profile,
            '--out', str(output), '--html', str(html)]
    if profile == 'tagged-order':
        approval = tmp_path / 'approval.json'
        subprocess.run([script, 'approve-baseline', str(source), '--confirm-approved',
                        '--out', str(approval)], cwd=tmp_path, check=True, capture_output=True)
        args += ['--baseline', str(source), '--baseline-approval', str(approval)]
    else:
        terms = tmp_path / 'terms.txt'
        terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
        args += ['--terms', str(terms)]
    if profile == 'ocr-assisted':
        # A configured run uses the real engine. Fast jobs explicitly exercise
        # missing-engine incompleteness rather than pretending OCR completed.
        executable = os.environ.get('PDFPROOF_TESSERACT', str(tmp_path / 'missing-tesseract'))
        args += ['--ocr', executable]
        if os.environ.get('PDFPROOF_OCR_DATA'):
            args += ['--ocr-data', os.environ['PDFPROOF_OCR_DATA']]
    result = subprocess.run(args, cwd=tmp_path, capture_output=True, timeout=110)
    assert result.returncode == 2
    report = json.loads(output.read_text(encoding='utf-8'))
    doc = report['documents'][0]
    assert report['schema_version'] == '0.2'
    assert report['policy']['status'] == 'incomplete'
    assert doc['inspection']['profile'] == profile
    assert doc['inspection']['coverage']['required'] == sum(map(len, PROFILES[profile].values()))
    assert doc['inspection']['coverage']['percentage'] < 100
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    assert 'SYNTHETIC-ID-4826' not in output.read_text() + html.read_text()
    if profile == 'tagged-order':
        assert doc['reading_order']['approval'] == 'verified'
        assert doc['reading_order']['status'] == 'compared'
    else:
        assert report['policy']['blocking_findings'] is True
    if profile == 'ocr-assisted':
        stage = doc['coverage']['privacy']['stages']['ocr']
        if os.environ.get('PDFPROOF_TESSERACT'):
            assert stage['status'] == 'partial'
            assert stage['pages_inspected'] == 1
        else:
            assert stage['status'] == 'failed'
