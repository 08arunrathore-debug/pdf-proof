import json
import queue
import subprocess
import sys

import pikepdf
import pypdfium2 as pdfium
import pytest

from pdfproof.engine import _inventory


TERM = 'SYNTHETIC-SECRET-4836'


def make_page(path, kind):
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(200, 100))
    resources = pikepdf.Dictionary()
    content = b''
    if kind in ('text', 'mixed', 'mixed-form'):
        resources.Font = pikepdf.Dictionary(F1=pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
        content += b'BT /F1 10 Tf 10 50 Td (' + TERM.encode() + b') Tj ET\n'
    if kind in ('image', 'mixed', 'mixed-form'):
        image = pdf.make_stream(bytes([0, 0, 0]))
        image.Type = pikepdf.Name.XObject
        image.Subtype = pikepdf.Name.Image
        image.Width = image.Height = 1
        image.ColorSpace = pikepdf.Name.DeviceRGB
        image.BitsPerComponent = 8
        if kind == 'mixed-form':
            form = pdf.make_stream(b'q 50 0 0 50 100 0 cm /Im Do Q')
            form.Type, form.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
            form.BBox = pikepdf.Array([0, 0, 200, 100])
            form.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=image))
            resources.XObject = pikepdf.Dictionary(Fm=form)
            content += b'/Fm Do\n'
        else:
            resources.XObject = pikepdf.Dictionary(Im=image)
            content += b'q 50 0 0 50 100 0 cm /Im Do Q\n'
    page.obj.Resources = resources
    page.obj.Contents = pdf.make_stream(content)
    pdf.save(path)
    pdf.close()


@pytest.mark.parametrize(('kind', 'reason'), [
    ('text', None),
    ('mixed', 'image_content_not_inspected'),
    ('mixed-form', 'image_content_not_inspected'),
    ('image', 'no_native_text_image_detected_ocr_disabled'),
    ('blank', 'no_native_text_ocr_disabled'),
])
def test_full_scope_reports_image_and_native_text_coverage(tmp_path, kind, reason):
    path = tmp_path / 'input.pdf'
    make_page(path, kind)
    terms = tmp_path / 'terms.txt'
    terms.write_text(TERM, encoding='utf-8')
    output, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                             '--checks', 'privacy', '--terms', str(terms),
                             '--out', str(output), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    report = json.loads(output.read_text(encoding='utf-8'))
    doc = report['documents'][0]
    assert doc['coverage']['accessibility']['status'] == 'skipped'
    stage = doc['coverage']['privacy']['stages']['native_text']
    assert stage == ({'status': 'partial', 'reason': 'unsupported_page_content'} if reason
                     else {'status': 'completed', 'reason': 'native_text_extracted'})
    assert doc['page_coverage'] == ([{'page': 1, 'reason': reason}] if reason else [])
    page_inventory = doc['inventory']['page_object_inventory'][0]
    assert page_inventory['status'] == 'completed'
    assert page_inventory['object_contents_inspected'] is False
    assert page_inventory['native_text_present'] == (kind in ('text', 'mixed', 'mixed-form'))
    assert page_inventory['object_counts']['image'] == (1 if kind in ('image', 'mixed', 'mixed-form') else 0)
    assert page_inventory['image_only_candidate'] == (kind == 'image')
    assert 'Object presence only; content is not inspected here' in html.read_text(encoding='utf-8')
    if reason:
        assert reason in html.read_text(encoding='utf-8')
    matches = [f for f in doc['findings'] if f['rule_id'] == 'PRIV-TERM-001' and f['source'] == 'page_text']
    assert bool(matches) == (kind in ('text', 'mixed', 'mixed-form'))
    assert report['policy']['blocking_findings'] == bool(matches)
    assert all(TERM not in value for value in (output.read_text(), html.read_text(), result.stderr.decode()))


def test_accessibility_only_run_still_reports_page_object_presence(tmp_path):
    path = tmp_path / 'mixed.pdf'
    make_page(path, 'mixed')
    out = tmp_path / 'report.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                    '--checks', 'accessibility', '--out', str(out)], capture_output=True)
    document = json.loads(out.read_text())['documents'][0]
    page = document['inventory']['page_object_inventory'][0]
    assert page['native_text_present'] is True
    assert page['object_counts']['image'] == 1
    assert page['image_only_candidate'] is False
    assert page['object_contents_inspected'] is False


def test_page_object_failure_preserves_native_text_findings(tmp_path, monkeypatch):
    path = tmp_path / 'input.pdf'
    make_page(path, 'text')

    def fail_page_objects(*args, **kwargs):
        raise ValueError('untrusted parser detail')

    monkeypatch.setattr(pdfium.PdfPage, 'get_objects', fail_page_objects)
    output = queue.Queue()
    _inventory(path, 1000000, 10, {'privacy'}, [TERM], 'exact', None, 'full', output)
    result = output.get_nowait()
    assert 'error' not in result
    assert result['page_coverage'] == [{'page': 1, 'reason': 'page_object_inspection_unresolved'}]
    page_inventory = result['inventory']['page_object_inventory'][0]
    assert page_inventory['status'] == 'failed'
    assert page_inventory['counts_complete'] is False
    assert page_inventory['reason'] == 'page_object_inventory_unresolved'
    assert page_inventory['image_only_candidate'] is None
    assert any(f['source'] == 'page_text' and f['result_type'] == 'confirmed_match'
               for f in result['findings'])
    assert 'untrusted parser detail' not in repr(result)
