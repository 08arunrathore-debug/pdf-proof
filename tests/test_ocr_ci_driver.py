"""The real CI driver must use the selected private engine, not a PATH fallback."""
import runpy
from pathlib import Path

import pytest


def test_explicit_engine_is_preserved_through_metrics_and_real_tests(monkeypatch):
    engine = '/synthetic private environment/bin/tesseract'
    monkeypatch.setenv('PDFPROOF_TESSERACT', engine)
    monkeypatch.setenv('PDFPROOF_OCR_DATA', '/synthetic models')
    monkeypatch.setattr('shutil.which', lambda *a: pytest.fail('explicit engine must win'))
    calls = []
    monkeypatch.setattr('subprocess.run', lambda args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setattr('subprocess.call', lambda args, **kwargs: calls.append((args, kwargs)) or 0)
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/test_ocr_ci.py'))
    assert result.value.code == 0
    assert calls[0][0] == [engine, '--version']
    assert calls[1][0][calls[1][0].index('--ocr') + 1] == engine
    assert calls[2][1]['env']['PDFPROOF_TESSERACT'] == engine
    assert calls[2][1]['env']['PDFPROOF_OCR_DATA'] == '/synthetic models'
