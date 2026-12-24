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
    # Check the diagnostic against the actual pinned platform launcher.
    from pdfproof import doctor
    result = doctor.inspect(verapdf=executable, timeout=30)
    assert result['optional'][0]['status'] == 'available'
    assert result['optional'][0]['version'] == 'veraPDF 1.30.4'
    assert doctor.exit_code(result) == 0
    for kind, digest, expected in [
        ('pass', 'd23e975cd682506ff027f16a56ae00e19abbfce47083881def90c003bc1da000', []),
        ('fail', '13b1bb2783599efec203a9080a4233d71c6e45d9f2a8403fdaa7e61049f37500', [('veraPDF:7.2:2', 3)]),
    ]:
        path = Path(directory) / ('pdfproof-verapdf-' + kind + '.pdf')
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        status, findings = validate(Path(executable), path, 30)
        assert status['status'] == 'completed'
        assert [(finding['rule_id'], finding['count']) for finding in findings] == expected

        # Exercise real validation through the CLI, policy and both renderers.
        import json
        import subprocess
        import sys
        import tempfile
        with tempfile.TemporaryDirectory() as temporary:
            report = Path(temporary) / 'report.json'
            html = Path(temporary) / 'report.html'
            result = subprocess.run([
                sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                '--checks', 'accessibility', '--verapdf', executable,
                '--baseline', str(path), '--out', str(report), '--html', str(html),
            ], capture_output=True, check=False)
            assert result.returncode == 2  # Full accessibility still needs human review.
            document = json.loads(report.read_text(encoding='utf-8'))['documents'][0]
            assert document['verapdf']['status'] == 'completed'
            assert document['coverage']['accessibility']['stages']['verapdf']['status'] == 'completed'
            assert document['coverage']['privacy']['reason'] == 'not_requested'
            assert [(f['rule_id'], f['count']) for f in document['findings']
                    if f['source'] == 'verapdf'] == expected
            if kind == 'pass':
                assert document['reading_order']['status'] == 'compared'
                assert len(document['reading_order']['sequence']) == 4
                assert not any(f['rule_id'] == 'A11Y-ORDER-001' for f in document['findings'])
            text = html.read_text(encoding='utf-8')
            assert 'PDF/UA-1' in text and 'completed' in text
            for rule, _ in expected:
                assert rule in text
            scoped = subprocess.run([
                sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                '--checks', 'accessibility', '--scope', 'pdfua-machine', '--verapdf', executable,
                '--out', str(report), '--html', str(html)], capture_output=True, check=False)
            assert scoped.returncode == (1 if expected else 0)
            scoped_doc = json.loads(report.read_text())['documents'][0]
            assert scoped_doc['coverage']['accessibility']['status'] == 'completed'
            assert scoped_doc['coverage']['accessibility']['scope'] == 'pdfua1_machine_rules_only'
            profiled = subprocess.run([
                sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                '--profile', 'pdfua-machine', '--verapdf', executable,
                '--out', str(report), '--html', str(html)], cwd=temporary, capture_output=True, check=False)
            assert profiled.returncode == (1 if expected else 0)
            profiled_doc = json.loads(report.read_text())['documents'][0]
            assert profiled_doc['inspection']['coverage']['percentage'] == 100
            validator_stage = next(stage for stage in profiled_doc['inspection']['stages']
                                   if stage['stage'] == 'verapdf')
            assert validator_stage['duration_reason'] == 'measured'
            assert validator_stage['duration_seconds'] > 0


@pytest.mark.parametrize('compliant,exit_code', [('true', 1), ('false', 0)])
def test_validator_exit_must_agree_with_report(monkeypatch, tmp_path, compliant, exit_code):
    from types import SimpleNamespace
    from pdfproof.verapdf import validate

    contents = sample(compliant=compliant)
    if compliant == 'true':
        contents = contents.replace(contents[contents.index(b'<rule '):contents.index(b'</rule>') + 7], b'')

    def run(args, stdout, **kwargs):
        stdout.write(contents)
        return SimpleNamespace(returncode=exit_code)

    monkeypatch.setattr('pdfproof.verapdf.subprocess.run', run)
    status, findings = validate('validator', tmp_path / 'file.pdf', 1)
    assert status == {'status': 'failed', 'reason': 'validator_invalid_report'}
    assert findings == []


def test_failed_rule_requires_positive_count():
    with pytest.raises(ValueError):
        parse_report(sample().replace(b'failedChecks="2"', b'failedChecks="0"'))


@pytest.mark.parametrize('status,blocked,expected_exit', [
    ('completed', False, 0), ('completed', True, 1),
    ('failed', False, 2), ('failed', True, 2),
])
def test_machine_only_gate_uses_required_validator_stage(tmp_path, monkeypatch, status, blocked, expected_exit):
    import json
    from pdfproof.cli import main
    from spike.fixtures import generate
    generate(tmp_path)
    findings = parse_report(sample()) if blocked else []
    stage = {'status': status}
    if status == 'failed':
        stage['reason'] = 'validator_timeout'
    monkeypatch.setattr('pdfproof.cli.validate', lambda *args: (stage, findings))
    report, html = tmp_path / 'machine.json', tmp_path / 'machine.html'
    result = main(['check', str(tmp_path / 'corrected.pdf'), '--checks', 'accessibility',
        '--scope', 'pdfua-machine', '--verapdf', str(tmp_path / 'validator'),
        '--out', str(report), '--html', str(html)])
    assert result == expected_exit
    data = json.loads(report.read_text())
    doc = data['documents'][0]
    assert doc['coverage']['privacy']['status'] == 'skipped'
    coverage = doc['coverage']['accessibility']
    assert coverage['scope'] == 'pdfua1_machine_rules_only'
    assert coverage['status'] == ('completed' if status == 'completed' else 'failed')
    assert coverage['stages']['reading_order']['reason'] == 'outside_selected_scope'
    assert bool(doc['findings']) == blocked
    assert 'pdfua1_machine_rules_only' in html.read_text()


def test_duplicate_rules_and_unknown_states_cannot_pass():
    contents = sample()
    rule = contents[contents.index(b'<rule '):contents.index(b'</rule>') + 7]
    with pytest.raises(ValueError, match='duplicate'):
        parse_report(contents.replace(rule, rule + rule))
    with pytest.raises(ValueError, match='status'):
        parse_report(contents.replace(b'status="failed"', b'status="unknown"'))
    with pytest.raises(ValueError, match='profile'):
        parse_report(contents.replace(b'PDF/UA-1 validation profile', b'PDF/UA-2 validation profile'))


@pytest.mark.parametrize('attributes', [b'failedRules="2"', b'failedChecks="3"',
                                        b'failedChecks="invalid"'])
def test_inconsistent_rule_aggregates_are_rejected(attributes):
    with pytest.raises(ValueError, match='counts'):
        parse_report(sample().replace(b'<details>', b'<details ' + attributes + b'>'))


def test_real_format_rule_aggregates_are_preserved():
    assert parse_report(sample().replace(b'<details>', b'<details failedRules="1" failedChecks="2">'))[0]['count'] == 2
