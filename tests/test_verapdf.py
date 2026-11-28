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
