"""Find the CI-provisioned local engine and require real OCR tests on each OS."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

executable = os.environ.get('PDFPROOF_TESSERACT') or shutil.which('tesseract')
if executable is None and os.name == 'nt':
    candidate = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Tesseract-OCR/tesseract.exe'
    if candidate.is_file():
        executable = str(candidate)
if executable is None:
    raise SystemExit('Provisioned Tesseract executable was not found')
environment = dict(os.environ, PDFPROOF_TESSERACT=executable)
subprocess.run([executable, '--version'], check=True, timeout=15)
subprocess.run([sys.executable, 'scripts/benchmark_ocr.py', '--ocr', executable,
                '--data', environment['PDFPROOF_OCR_DATA'], '--out',
                str(Path(os.environ.get('RUNNER_TEMP', '.')) / 'pdfproof-ocr-metrics.json')],
               env=environment, check=True, timeout=90)
raise SystemExit(subprocess.call([sys.executable, '-m', 'pytest', '-q',
    'tests/test_ocr.py::test_real_ocr_on_synthetic_image_only_pdf',
    'tests/test_ocr.py::test_real_hindi_image_only_pdf',
    'tests/test_web.py::test_real_web_ocr_uses_configured_best_models'], env=environment))
