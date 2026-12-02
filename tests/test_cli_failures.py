"""Failures in the CLI must remain incomplete and avoid disclosing paths."""
import json
import subprocess
import sys

import pytest

from pdfproof.cli import atomic_write
from spike.fixtures import SECRET, generate


def run_cli(*args):
    return subprocess.run([sys.executable, '-m', 'pdfproof.cli', *map(str, args)],
                          capture_output=True, text=True)


@pytest.mark.parametrize('value', ['nan', 'inf', '-inf', '0', '-1', '86401'])
@pytest.mark.parametrize('command', ['check', 'approve-baseline'])
def test_invalid_timeout_is_rejected_without_traceback(tmp_path, command, value):
    # A real PDF is unnecessary: timeout validation precedes document processing.
    pdf = tmp_path / 'input.pdf'
    pdf.write_bytes(b'not inspected')
    output = tmp_path / 'output.json'
    arguments = [command, pdf, '--out', output, f'--timeout={value}']
    if command == 'approve-baseline':
        arguments.append('--confirm-approved')
    result = run_cli(*arguments)
    assert result.returncode == 2
    assert '--timeout must be greater than zero and at most 86400 seconds' in result.stderr
    assert 'Traceback' not in result.stderr
    assert not output.exists()


def test_timeout_upper_bound_is_accepted(tmp_path):
    generate(tmp_path / 'fixtures')
    output = tmp_path / 'report.json'
    result = run_cli('check', tmp_path / 'fixtures' / 'approved.pdf', '--checks', 'privacy',
                     '--timeout=86400', '--out', output)
    assert result.returncode == 2  # The full-scope report remains incomplete.
    assert json.loads(output.read_text(encoding='utf-8'))['policy']['status'] == 'incomplete'
    assert 'timeout must' not in result.stderr


@pytest.mark.parametrize('failed_report', ['json', 'html'])
def test_report_write_failure_does_not_disclose_terms_and_returns_incomplete(tmp_path, failed_report):
    fixtures = tmp_path / 'fixtures'
    generate(fixtures)
    terms = tmp_path / 'terms.txt'
    terms.write_text(SECRET, encoding='utf-8')
    # A file used as a directory fails on every supported OS, and the parent
    # name ensures exception details would disclose the supplied term.
    inaccessible = tmp_path / f'output-{SECRET}'
    inaccessible.write_text('keep', encoding='utf-8')
    bad_path = inaccessible / 'report'
    good_json = tmp_path / 'report.json'
    json_path = bad_path if failed_report == 'json' else good_json
    html_path = bad_path if failed_report == 'html' else tmp_path / 'report.html'
    result = run_cli('check', fixtures / 'defective.pdf', '--checks', 'privacy',
                     '--terms', terms, '--out', json_path, '--html', html_path)
    assert result.returncode == 2
    assert result.stderr == 'Unable to write output.\n'
    assert SECRET not in result.stdout + result.stderr
    assert inaccessible.read_text(encoding='utf-8') == 'keep'
    if failed_report == 'json':
        assert not html_path.exists()
        assert not good_json.exists()
    else:
        text = good_json.read_text(encoding='utf-8')
        assert SECRET not in text
        assert json.loads(text)['policy']['status'] == 'incomplete'


def test_baseline_approval_write_failure_is_generic(tmp_path):
    fixtures = tmp_path / 'fixtures'
    generate(fixtures)
    inaccessible = tmp_path / f'approval-{SECRET}'
    inaccessible.write_text('keep', encoding='utf-8')
    result = run_cli('approve-baseline', fixtures / 'approved.pdf', '--confirm-approved',
                     '--out', inaccessible / 'manifest.json')
    assert result.returncode == 2
    assert result.stderr == 'Unable to write output.\n'
    assert SECRET not in result.stdout + result.stderr
    assert inaccessible.read_text(encoding='utf-8') == 'keep'


def test_atomic_write_cleans_temporary_file_when_replace_fails(tmp_path, monkeypatch):
    destination = tmp_path / 'report.json'
    destination.write_text('previous', encoding='utf-8')

    def fail_replace(*args):
        raise OSError('sensitive operating system detail')

    monkeypatch.setattr('pdfproof.cli.os.replace', fail_replace)
    with pytest.raises(OSError):
        atomic_write(destination, 'new')
    assert destination.read_text(encoding='utf-8') == 'previous'
    assert not list(tmp_path.glob('.pdfproof-*'))
