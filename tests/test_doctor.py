"""The doctor reports local readiness without leaking paths or contacting network."""
import json
from pathlib import Path
import subprocess

import pytest

from pdfproof import doctor
from pdfproof.cli import main


def test_default_diagnostics_are_ready_without_optional_tools(capsys):
    result = doctor.inspect()
    assert result['status'] == 'ready'
    assert {item['name'] for item in result['core']} == {'pikepdf', 'pypdfium2'}
    assert all(item['status'] == 'not_configured' for item in result['optional'])
    assert doctor.exit_code(result) == 0
    assert 'not_configured' in doctor.format_text(result)


def test_cli_machine_output_is_versioned_and_has_no_user_paths(capsys, tmp_path):
    assert main(['doctor', '--json', '--verapdf', str(tmp_path / 'missing'),
                 '--ocr', str(tmp_path / 'tesseract-with-private-folder')]) == 1
    output = capsys.readouterr().out
    result = json.loads(output)
    assert result['schema_version'] == '1.0'
    assert result['status'] == 'attention'
    assert str(tmp_path) not in output
    assert 'tesseract-with-private-folder' not in output
    assert {item['status'] for item in result['optional']} == {'unavailable', 'not_checked'}


def test_tool_versions_are_sanitized_and_incompatible_validator_is_actionable(tmp_path, monkeypatch):
    executable = tmp_path / 'verapdf'
    executable.write_text('synthetic executable', encoding='utf-8')
    executable.chmod(0o755)
    monkeypatch.setattr(doctor.shutil, 'which', lambda value: None)

    def run(command, **kwargs):
        assert command == [str(executable), '--version']
        return subprocess.CompletedProcess(command, 0,
            stdout=f'installed under {tmp_path}/private veraPDF 1.31.0', stderr='')

    monkeypatch.setattr(doctor.subprocess, 'run', run)
    result = doctor.inspect(verapdf=executable)
    item = result['optional'][0]
    assert item['status'] == 'version_mismatch'
    assert item['version'] == 'veraPDF 1.31.0'
    assert str(tmp_path) not in str(result)
    assert '1.30.4' in item['guidance']


def test_real_version_response_and_language_models_are_reported_without_paths(tmp_path, monkeypatch):
    executable = tmp_path / 'tesseract'
    executable.write_text('synthetic executable', encoding='utf-8')
    executable.chmod(0o755)
    data = tmp_path / 'models'
    data.mkdir()
    (data / 'eng.traineddata').write_bytes(b'local test model')
    monkeypatch.setattr(doctor.shutil, 'which', lambda value: None)

    def run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0,
            stdout=f'Tesseract 5.5.1\nmodel location {tmp_path}', stderr='')

    monkeypatch.setattr(doctor.subprocess, 'run', run)
    result = doctor.inspect(ocr=executable, ocr_data=data, ocr_languages='eng+hin')
    ocr = next(item for item in result['optional'] if item['name'] == 'Tesseract')
    models = next(item for item in result['optional'] if item['name'] == 'OCR language data')
    assert ocr == {'name': 'Tesseract', 'status': 'available', 'version': 'Tesseract 5.5.1',
                   'guidance': 'Available locally.'}
    assert models['status'] == 'incomplete'
    assert models['languages_available'] == ['eng'] and models['languages_missing'] == ['hin']
    assert str(tmp_path) not in str(result)


@pytest.mark.parametrize('failure,expected', [
    ('timeout', 'timeout'), ('missing', 'unavailable'), ('nonzero', 'version_check_failed'),
])
def test_requested_tool_failures_stay_distinguishable(monkeypatch, tmp_path, failure, expected):
    executable = tmp_path / 'tesseract'
    executable.touch()
    executable.chmod(0o755)
    monkeypatch.setattr(doctor.shutil, 'which', lambda value: None)

    def run(command, **kwargs):
        if failure == 'timeout':
            raise subprocess.TimeoutExpired(command, kwargs['timeout'])
        if failure == 'missing':
            raise OSError('private path unavailable')
        return subprocess.CompletedProcess(command, 9, stdout='private path', stderr='')

    monkeypatch.setattr(doctor.subprocess, 'run', run)
    result = doctor.inspect(ocr=executable)
    tool = next(item for item in result['optional'] if item['name'] == 'Tesseract')
    assert tool['status'] == expected
    assert str(tmp_path) not in str(result)
    assert result['status'] == 'attention'


def test_invalid_language_and_timeout_are_rejected_before_probing(monkeypatch):
    monkeypatch.setattr(doctor.subprocess, 'run', lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    with pytest.raises(ValueError, match='language identifiers'):
        doctor.inspect(ocr=Path('/missing'), ocr_languages='../private')
    with pytest.raises(ValueError, match='timeout'):
        doctor.inspect(timeout=61)


@pytest.mark.parametrize('output,expected', [
    ('veraPDF 1.30.4', 'available'),
    ('veraPDF 11.30.4', 'version_mismatch'),
    ('veraPDF 1.30.40', 'version_mismatch'),
    ('veraPDF 1.30.4-beta', 'version_mismatch'),
    ('veraPDF 1.30.4+other', 'version_mismatch'),
    ('Tesseract 1.30.4', 'version_check_failed'),
])
def test_validator_requires_exact_pinned_product_and_version(monkeypatch, output, expected):
    monkeypatch.setattr(doctor, '_resolve', lambda _: 'local-validator')
    monkeypatch.setattr(doctor.subprocess, 'run', lambda command, **kwargs:
                        subprocess.CompletedProcess(command, 0, stdout=output))
    result = doctor.inspect(verapdf='validator')
    assert result['optional'][0]['status'] == expected
    assert doctor.exit_code(result) == (0 if expected == 'available' else 1)


@pytest.mark.parametrize('output,expected', [
    ('Tesseract 5.5.1', 'available'),
    ('Tesseract 4.1.1', 'version_mismatch'),
    ('veraPDF 5.5.1', 'version_check_failed'),
    ('veraPDF 1.30.4\nTesseract 5.5.1', 'available'),
])
def test_ocr_checks_the_requested_product_not_first_other_tool(monkeypatch, output, expected):
    monkeypatch.setattr(doctor, '_resolve', lambda _: 'local-ocr')
    monkeypatch.setattr(doctor.subprocess, 'run', lambda command, **kwargs:
                        subprocess.CompletedProcess(command, 0, stdout=output))
    result = doctor.inspect(ocr='ocr')
    assert result['optional'][1]['status'] == expected
    assert doctor.exit_code(result) == (0 if expected == 'available' else 1)


def test_empty_model_file_is_incomplete(tmp_path, capsys):
    (tmp_path / 'eng.traineddata').touch()
    (tmp_path / 'hin.traineddata').write_bytes(b'nonempty synthetic model')
    assert main(['doctor', '--json', '--ocr-data', str(tmp_path),
                 '--ocr-languages', 'eng+hin']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'attention'
    models = result['optional'][-1]
    assert models['status'] == 'incomplete'
    assert models['languages_available'] == ['hin']
    assert models['languages_missing'] == ['eng']
    assert str(tmp_path) not in str(result)
