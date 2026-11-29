import pytest
from pdfproof.verapdf import parse_report


def sample(compliant='false', version='1.30.4'):
    return f'''<report><buildInformation><releaseDetails id="core" version="{version}"/><releaseDetails id="validation-model" version="{version}"/></buildInformation><jobs><job><validationReport jobEndStatus="normal" profileName="PDF/UA-1 validation profile" isCompliant="{compliant}"><details><rule specification="ISO 14289-1:2014" clause="7.1" testNumber="8" status="failed" failedChecks="2"><description>secret content</description></rule></details></validationReport></job></jobs></report>'''.encode()


def test_verapdf_rule_id_and_masking():
    findings = parse_report(sample())
    assert findings[0]['rule_id'] == 'veraPDF:7.1:8'
    assert findings[0]['count'] == 2 and findings[0]['page'] is None
    assert 'secret content' not in str(findings)


def test_rejects_version_and_dtd():
    with pytest.raises(ValueError):
        parse_report(sample(version='1.0.0') )
    with pytest.raises(ValueError):
        parse_report(b'<!DOCTYPE report><report/>')


def test_noncompliant_exit_one_is_parsed(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from pdfproof.verapdf import validate

    def fake_run(args, stdout, **kwargs):
        stdout.write(sample())
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr('pdfproof.verapdf.subprocess.run', fake_run)
    status, findings = validate('validator', tmp_path / 'document.pdf', 5)
    assert status['status'] == 'completed'
    assert findings[0]['rule_id'] == 'veraPDF:7.1:8'


def test_validator_timeout_is_incomplete(monkeypatch, tmp_path):
    import subprocess
    from pdfproof.verapdf import validate

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired('validator', 1)
    monkeypatch.setattr('pdfproof.verapdf.subprocess.run', timeout)
    status, findings = validate('validator', tmp_path / 'document.pdf', 1)
    assert status == {'status': 'failed', 'reason': 'validator_timeout'}
    assert not findings


def test_validator_failures_have_distinct_reasons(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from pdfproof.verapdf import validate

    def mocked_output(contents):
        def run(args, stdout, **kwargs):
            stdout.write(contents)
            return SimpleNamespace(returncode=0)
        return run

    monkeypatch.setattr('pdfproof.verapdf.subprocess.run', mocked_output(sample(version='1.0.0')))
    assert validate('validator', tmp_path / 'file.pdf', 1)[0]['reason'] == 'validator_wrong_version'
    monkeypatch.setattr('pdfproof.verapdf.subprocess.run', mocked_output(b'<broken'))
    assert validate('validator', tmp_path / 'file.pdf', 1)[0]['reason'] == 'validator_invalid_report'
    def missing(*args, **kwargs):
        raise FileNotFoundError('private path')
    monkeypatch.setattr('pdfproof.verapdf.subprocess.run', missing)
    assert validate('validator', tmp_path / 'file.pdf', 1)[0]['reason'] == 'validator_unavailable'


def test_real_corpus_when_configured():
    import hashlib
    import os
    from pathlib import Path
    from pdfproof.verapdf import validate

    executable = os.environ.get('PDFPROOF_VERAPDF')
    directory = os.environ.get('PDFPROOF_VERAPDF_CORPUS')
    if not executable or not directory:
        pytest.skip('set PDFPROOF_VERAPDF and PDFPROOF_VERAPDF_CORPUS for real validator tests')
    for kind, digest, expected in [
        ('pass', 'd23e975cd682506ff027f16a56ae00e19abbfce47083881def90c003bc1da000', []),
        ('fail', '13b1bb2783599efec203a9080a4233d71c6e45d9f2a8403fdaa7e61049f37500', [('veraPDF:7.2:2', 3)]),
    ]:
        path = Path(directory) / ('pdfproof-verapdf-' + kind + '.pdf')
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        status, findings = validate(Path(executable), path, 30)
        assert status['status'] == 'completed'
        assert [(finding['rule_id'], finding['count']) for finding in findings] == expected
