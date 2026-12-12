"""Fast guards and optional real-binary controls for the pinned table case."""
import hashlib
import json
import os
from pathlib import Path

import pytest

from scripts import diagnose_verapdf_rowspan as diagnosis


def test_rejects_unknown_fixture_before_running_validator(tmp_path, monkeypatch):
    source = tmp_path / 'unknown.pdf'
    source.write_bytes(b'private unrecognized input')
    monkeypatch.setattr(diagnosis, 'validate', lambda *args: pytest.fail('must not run'))
    with pytest.raises(ValueError, match='fingerprint'):
        diagnosis.diagnose(source, 'validator')
    assert source.read_bytes() == b'private unrecognized input'


def test_diagnostic_failure_does_not_erase_expected_rule(tmp_path, monkeypatch):
    # Reuse a synthetic PDF-like blob without changing the production pin.
    source = tmp_path / 'source.pdf'
    source.write_bytes(b'synthetic diagnostic input')
    monkeypatch.setattr(diagnosis, 'FIXTURE_SHA256', hashlib.sha256(source.read_bytes()).hexdigest())
    monkeypatch.setattr(diagnosis, 'EXPECTED', {'original': ['veraPDF:7.2:42']})
    monkeypatch.setattr(diagnosis, 'validate', lambda *args: ({'status': 'failed', 'reason': 'validator_timeout'}, []))
    result = diagnosis.diagnose(source, 'validator')
    assert not result['diagnostic_controls_passed']
    assert result['results'][0]['expected_table_rules'] == ['veraPDF:7.2:42']
    assert result['results'][0]['validator']['reason'] == 'validator_timeout'
    assert result['source_unchanged']
    assert result['original_filename_rule_agrees'] is None
    assert 'synthetic diagnostic input' not in json.dumps(result)


def test_real_rowspan_controls_when_configured():
    executable = os.environ.get('PDFPROOF_VERAPDF')
    directory = os.environ.get('PDFPROOF_VERAPDF_CORPUS')
    if not executable or not directory:
        pytest.skip('set real validator and pinned corpus environment')
    source = Path(directory) / 'pdfproof-verapdf-rowspan.pdf'
    result = diagnosis.diagnose(source, executable)
    assert result['diagnostic_controls_passed']
    assert not result['original_filename_rule_agrees']
    assert [r['actual_table_rules'] for r in result['results']] == [
        ['veraPDF:7.2:42'], [], ['veraPDF:7.2:41']]
