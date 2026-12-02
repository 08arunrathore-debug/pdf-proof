"""Exercise the labeled feasibility fixtures through the installed CLI."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from spike.fixtures import generate


MANIFEST = json.loads((Path(__file__).resolve().parents[1] / 'fixtures' / 'manifest.json').read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('case', MANIFEST['fixtures'], ids=lambda case: case['file'])
@pytest.mark.parametrize('fixture_variant', ['generated', 'checked-in'])
def test_manifest_findings_through_cli(tmp_path, case, fixture_variant):
    fixture_dir = tmp_path / 'fixtures'
    if fixture_variant == 'generated':
        generate(fixture_dir)
    else:
        fixture_dir = Path(__file__).resolve().parents[1] / 'fixtures'
    term = MANIFEST['synthetic_term']
    terms = tmp_path / 'terms.txt'
    terms.write_text(term + '\n', encoding='utf-8')
    before = {path: digest(path) for path in [*fixture_dir.glob('*.pdf'), terms]}
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    executable = Path(sys.executable).parent / ('pdfproof.exe' if os.name == 'nt' else 'pdfproof')
    command = ([str(executable)] if executable.exists() else [sys.executable, '-m', 'pdfproof.cli'])
    result = subprocess.run(command + ['check', str(fixture_dir / case['file']),
        '--checks', 'privacy,accessibility', '--terms', str(terms),
        '--baseline', str(fixture_dir / 'approved.pdf'),
        '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    data = json.loads(report.read_text(encoding='utf-8'))
    markup = html.read_text(encoding='utf-8')
    assert len(data['documents']) == 1
    doc = data['documents'][0]
    assert doc['reading_order']['status'] == 'compared'
    assert all(doc['coverage'][module]['status'] == 'partial' for module in ('privacy', 'accessibility'))
    assert data['policy']['status'] == 'incomplete'
    assert data['policy']['blocking_findings'] == bool(case['expect']['PRIV-TERM-001'])
    findings = Counter(finding['rule_id'] for finding in doc['findings'])
    for rule, expected_count in case['expect'].items():
        # The manifest counts finding records, not individual occurrences or change groups.
        assert findings[rule] == expected_count
        assert (rule in markup) == bool(expected_count)
    if case['expect']['PRIV-TERM-001']:
        match = next(f for f in doc['findings'] if f['rule_id'] == 'PRIV-TERM-001')
        assert match['page'] == 1 and match['source'] == 'page_text'
        assert match['result_type'] == 'confirmed_match' and match['count'] == 1
        assert match['bounds'] and len(match['bounds']) == 1
    assert 'partial' in markup and 'incomplete' in markup
    assert term not in report.read_text(encoding='utf-8') and term not in markup
    assert term.encode() not in result.stdout + result.stderr
    assert all(digest(path) == original for path, original in before.items())
