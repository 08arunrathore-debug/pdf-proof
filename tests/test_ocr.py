import json
from pathlib import Path
import subprocess

import pytest

from pdfproof.ocr import inspect_ocr


@pytest.mark.parametrize('failure', [None, 'render', 'timeout', 'ocr'])
def test_ocr_masks_text_and_distinguishes_stage_failures(tmp_path, monkeypatch, failure):
    secret = 'SYNTHETIC-OCR-TOKEN-532'
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if command[0] == 'renderer':
            if failure == 'timeout':
                raise subprocess.TimeoutExpired(command, 1)
            Path(command[-1] + '.pgm').write_bytes(b'P5\n1 1\n255\n\xff')
            return subprocess.CompletedProcess(command, 1 if failure == 'render' else 0)
        kwargs['stdout'].write(secret.encode())
        return subprocess.CompletedProcess(command, 1 if failure == 'ocr' else 0)

    monkeypatch.setattr('pdfproof.ocr.subprocess.run', run)
    stage, findings = inspect_ocr(tmp_path / 'source.pdf', 1, [secret], 'exact', 'ocr', renderer='renderer')
    assert secret not in json.dumps([stage, findings])
    if failure:
        assert not findings
        assert stage['status'] == 'failed'
        assert stage['reason'] == {'render': 'ocr_render_failed', 'timeout': 'ocr_timeout',
                                   'ocr': 'ocr_execution_failed'}[failure]
    else:
        assert stage == {'status': 'partial', 'reason': 'rendered_pages_ocr_only', 'pages_inspected': 1}
        assert findings[0]['term_index'] == 1
        assert findings[0]['result_type'] == 'review'
        assert findings[0]['bounds'] is None
        assert findings[0]['page'] == 1


def test_ocr_page_limit_preserves_review_findings(tmp_path, monkeypatch):
    monkeypatch.setattr('pdfproof.ocr.MAX_PAGES', 1)

    def run(command, **kwargs):
        if command[0] == 'renderer':
            Path(command[-1] + '.pgm').write_bytes(b'image')
        else:
            kwargs['stdout'].write(b'synthetic-token')
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr('pdfproof.ocr.subprocess.run', run)
    stage, findings = inspect_ocr(tmp_path / 'source.pdf', 2, ['synthetic-token'], 'exact',
                                  'ocr', renderer='renderer')
    assert stage['reason'] == 'ocr_page_limit'
    assert stage['pages_inspected'] == 1
    assert len(findings) == 1


def test_missing_ocr_preserves_native_findings_and_masked_reports(tmp_path):
    import hashlib
    import sys
    import pikepdf
    secret = 'SYNTHETIC-OCR-NATIVE-7396'
    source = tmp_path / 'source.pdf'
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    font = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
    page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    page.obj.Contents = pdf.make_stream(b'BT /F1 18 Tf 20 200 Td (' + secret.encode() + b') Tj ET')
    pdf.save(source)
    pdf.close()
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text(secret)
    output = tmp_path / 'report.json'
    report = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
        '--checks', 'privacy', '--terms', str(terms), '--ocr', str(tmp_path / 'missing-ocr'),
        '--ocr-renderer', str(tmp_path / 'missing-renderer'),
        '--out', str(output), '--html', str(report)], capture_output=True)
    assert result.returncode == 2
    doc = json.loads(output.read_text())['documents'][0]
    assert doc['coverage']['privacy']['stages']['ocr']['status'] == 'failed'
    assert any(f['source'] == 'page_text' for f in doc['findings'])
    assert secret not in output.read_text() + report.read_text()
    assert secret.encode() not in result.stdout + result.stderr
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_real_ocr_on_synthetic_image_only_pdf(tmp_path):
    import hashlib
    import os
    import sys
    import pikepdf
    import pypdfium2 as pdfium
    executable = os.environ.get('PDFPROOF_TESSERACT')
    if not executable:
        pytest.skip('set PDFPROOF_TESSERACT for real local OCR integration')
    secret = 'CONFIDENTIAL-7294'
    native = tmp_path / 'native.pdf'
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(600, 200))
    font = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
    page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    page.obj.Contents = pdf.make_stream(b'BT /F1 32 Tf 40 100 Td (' + secret.encode() + b') Tj ET')
    pdf.save(native)
    pdf.close()
    rendered = pdfium.PdfDocument(native)
    page = rendered[0]
    bitmap = page.render(scale=2, grayscale=True)
    pixels = b''.join(bytes(bitmap.buffer[y*bitmap.stride:y*bitmap.stride+bitmap.width])
                      for y in range(bitmap.height))
    image_pdf = pikepdf.Pdf.new()
    image_page = image_pdf.add_blank_page(page_size=(600, 200))
    image = image_pdf.make_stream(pixels)
    image.Type = pikepdf.Name.XObject
    image.Subtype = pikepdf.Name.Image
    image.Width, image.Height = bitmap.width, bitmap.height
    image.ColorSpace = pikepdf.Name.DeviceGray
    image.BitsPerComponent = 8
    image_page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=image))
    image_page.obj.Contents = image_pdf.make_stream(b'q 600 0 0 200 0 0 cm /Im Do Q')
    source = tmp_path / 'image-only.pdf'
    image_pdf.save(source)
    image_pdf.close()
    bitmap.close(); page.close(); rendered.close()
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text(secret)
    output, report = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
        '--checks', 'privacy', '--terms', str(terms), '--ocr', executable,
        '--ocr-languages', os.environ.get('PDFPROOF_OCR_LANGUAGES', 'eng'),
        *(['--ocr-data', os.environ['PDFPROOF_OCR_DATA']] if os.environ.get('PDFPROOF_OCR_DATA') else []),
        '--out', str(output), '--html', str(report)], capture_output=True)
    assert result.returncode == 2
    doc = json.loads(output.read_text())['documents'][0]
    assert not any(f['source'] == 'page_text' for f in doc['findings'])
    assert any(f['rule_id'] == 'PRIV-OCR-001' for f in doc['findings'])
    assert doc['coverage']['privacy']['stages']['ocr']['pages_inspected'] == 1
    assert secret not in output.read_text() + report.read_text()
    assert secret.encode() not in result.stdout + result.stderr
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_best_models_and_multiple_languages_are_local_arguments(tmp_path, monkeypatch):
    data = tmp_path / 'private model directory'
    data.mkdir()
    for lang in ('eng', 'hin'):
        (data / (lang + '.traineddata')).write_bytes(b'mocked model')
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if command[0] == 'renderer':
            Path(command[-1] + '.pgm').write_bytes(b'image')
        else:
            kwargs['stdout'].write(b'SYNTHETIC-SECRET')
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr('pdfproof.ocr.subprocess.run', run)
    stage, findings = inspect_ocr(tmp_path / 'input.pdf', 1, ['SYNTHETIC-SECRET'],
        'exact', 'tesseract', renderer='renderer', languages='eng+hin', data_dir=data)
    assert stage['status'] == 'partial' and findings[0]['term_index'] == 1
    assert calls[1][-6:] == ['-l', 'eng+hin', '--oem', '1', '--tessdata-dir', str(data)]
    assert str(data) not in json.dumps([stage, findings])


@pytest.mark.parametrize('languages,reason', [
    ('eng', 'ocr_language_data_unavailable'),
    ('../eng', 'ocr_invalid_languages'),
    ('eng+--bad', 'ocr_invalid_languages'),
])
def test_ocr_model_setup_failures_do_not_run_subprocess(tmp_path, monkeypatch, languages, reason):
    def forbidden(*args, **kwargs):
        raise AssertionError('must fail before rendering')
    monkeypatch.setattr('pdfproof.ocr.subprocess.run', forbidden)
    stage, findings = inspect_ocr(tmp_path / 'input.pdf', 1, ['secret'], 'exact',
        'tesseract', renderer='renderer', languages=languages, data_dir=tmp_path)
    assert not findings and stage == {'status': 'failed', 'reason': reason}


def test_model_setup_preserves_existing_file_and_rejects_bad_download(tmp_path, monkeypatch):
    import hashlib
    import io
    from scripts.prepare_ocr import provision
    model = {'language': 'eng', 'url': 'https://example.invalid/model',
             'sha256': hashlib.sha256(b'correct').hexdigest(), 'bytes': 7}
    target = tmp_path / 'eng.traineddata'
    target.write_bytes(b'existing')
    with pytest.raises(ValueError, match='Existing model'):
        provision(model, tmp_path)
    assert target.read_bytes() == b'existing'
    target.unlink()
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **kw: io.BytesIO(b'bad'))
    with pytest.raises(ValueError, match='integrity'):
        provision(model, tmp_path)
    assert not target.exists()


def test_real_hindi_image_only_pdf(tmp_path):
    import os
    import hashlib
    import sys
    import pikepdf
    from PIL import Image
    executable = os.environ.get('PDFPROOF_TESSERACT')
    data = os.environ.get('PDFPROOF_OCR_DATA')
    if not executable or not data:
        pytest.skip('configure real Tesseract and Hindi best-model data')
    # Check the diagnostic against the provisioned executable and both models.
    from pdfproof import doctor
    readiness = doctor.inspect(ocr=executable, ocr_data=data, ocr_languages='eng+hin', timeout=30)
    assert readiness['optional'][1]['status'] == 'available'
    assert readiness['optional'][2]['languages_available'] == ['eng', 'hin']
    assert doctor.exit_code(readiness) == 0
    fixture = Path('tests/fixtures/ocr-hindi.png')
    truth = json.loads(fixture.with_suffix('.json').read_text(encoding='utf-8'))
    assert hashlib.sha256(fixture.read_bytes()).hexdigest() == truth['image_sha256']
    with Image.open(fixture) as original:
        pixels = original.convert('L')
    pdf = pikepdf.Pdf.new(); page = pdf.add_blank_page(page_size=(800, 250))
    image = pdf.make_stream(pixels.tobytes())
    image.Type, image.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    image.Width, image.Height = pixels.size
    image.ColorSpace, image.BitsPerComponent = pikepdf.Name.DeviceGray, 8
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=image))
    page.obj.Contents = pdf.make_stream(b'q 800 0 0 250 0 0 cm /Im Do Q')
    source = tmp_path / 'hindi.pdf'; pdf.save(source); pdf.close()
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join(truth['text'] + ['असलीनहीं']), encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
        '--checks', 'privacy', '--terms', str(terms), '--ocr', executable,
        '--ocr-data', data, '--ocr-languages', 'hin', '--out', str(report), '--html', str(html)],
        capture_output=True)
    assert result.returncode == 2
    document = json.loads(report.read_text())['documents'][0]
    observations = [f for f in document['findings'] if f['rule_id'] == 'PRIV-OCR-001']
    assert {f['term_index']: f['count'] for f in observations} == {1: 1, 2: 1, 3: 1}
    assert not any(f['source'] == 'page_text' for f in document['findings'])
    for term in truth['text']:
        assert term not in report.read_text() + html.read_text() + result.stderr.decode()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
