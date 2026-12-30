"""Exercise PDFium's bounded form traversal with synthetic local PDFs."""
import json
import subprocess
import sys

import pikepdf
import pytest


TERM = 'SYNTHETIC-FORM-SECRET-159'


def make_nested_pdf(path, *, levels, content='image', page_text=True, visible_image=False):
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(200, 100))
    image = pdf.make_stream(bytes([0, 0, 0]))
    image.Type, image.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    image.Width = image.Height = 1
    image.ColorSpace, image.BitsPerComponent = pikepdf.Name.DeviceRGB, 8
    child = image if content == 'image' else None
    for _ in range(levels):
        form = pdf.make_stream(b'/X Do' if child is not None else b'')
        form.Type, form.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 0, 200, 100])
        form.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(X=child) if child is not None else pikepdf.Dictionary())
        child = form
    resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm=child))
    stream = b''
    if page_text:
        resources.Font = pikepdf.Dictionary(F1=pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
        stream += b'BT /F1 10 Tf 10 50 Td (' + TERM.encode() + b') Tj ET\n'
    if visible_image:
        resources.XObject.Im = image
        stream += b'/Im Do\n'
    stream += b'/Fm Do\n'
    page.obj.Resources = resources
    page.obj.Contents = pdf.make_stream(stream)
    pdf.save(path)
    pdf.close()


def run_check(tmp_path, *, checks='privacy,accessibility', **fixture):
    path = tmp_path / 'input.pdf'
    make_nested_pdf(path, **fixture)
    terms = tmp_path / 'terms.txt'
    terms.write_text(TERM, encoding='utf-8')
    output, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                             '--checks', checks,
                             *(['--terms', str(terms)] if 'privacy' in checks else []),
                             '--out', str(output), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    raw_json, raw_html = output.read_text(), html.read_text()
    assert all(TERM not in text for text in (raw_json, raw_html, result.stderr.decode(), result.stdout.decode()))
    return json.loads(raw_json)['documents'][0], raw_html


def test_deep_image_form_marks_stage_partial_and_retains_findings(tmp_path):
    doc, html = run_check(tmp_path, levels=15)
    assert {'page': 1, 'reason': 'page_form_depth_limit'} in doc['page_coverage']
    assert doc['coverage']['privacy']['stages']['native_text']['status'] == 'partial'
    assert 'page_form_depth_limit' in html
    assert any(f['source'] == 'page_text' and f['result_type'] == 'confirmed_match' for f in doc['findings'])
    assert doc['coverage']['accessibility']['stages']['catalog_presence']['status'] == 'completed'
    assert any(f['module'] == 'accessibility' for f in doc['findings'])


@pytest.mark.parametrize(('levels', 'content', 'reason'), [
    (14, 'image', 'image_content_not_inspected'),
    (15, 'empty', None),
])
def test_boundary_does_not_flag_fully_inspected_forms(tmp_path, levels, content, reason):
    doc, _ = run_check(tmp_path, levels=levels, content=content)
    reasons = [entry['reason'] for entry in doc['page_coverage']]
    assert 'page_form_depth_limit' not in reasons
    assert reasons == ([reason] if reason else [])
    inventory = doc['inventory']['page_object_inventory'][0]
    assert inventory['status'] == 'completed'
    assert inventory['counts_complete'] is True


def test_depth_limit_reported_even_after_visible_image(tmp_path):
    doc, _ = run_check(tmp_path, levels=15, visible_image=True)
    assert {entry['reason'] for entry in doc['page_coverage']} == {
        'image_content_not_inspected', 'page_form_depth_limit'}


def test_depth_limit_without_native_text_is_explicit(tmp_path):
    doc, _ = run_check(tmp_path, levels=15, page_text=False)
    assert 'page_form_depth_limit' in {entry['reason'] for entry in doc['page_coverage']}
    assert doc['coverage']['privacy']['stages']['native_text']['status'] == 'partial'


@pytest.mark.parametrize('checks', ['privacy', 'accessibility', 'privacy,accessibility'])
@pytest.mark.parametrize('page_text', [True, False])
def test_inventory_depth_limit_is_explicit_for_every_module(tmp_path, checks, page_text):
    doc, html = run_check(tmp_path, levels=15, checks=checks, page_text=page_text)
    inventory = doc['inventory']['page_object_inventory'][0]
    assert inventory['status'] == 'partial'
    assert inventory['reason'] == 'page_form_depth_limit'
    assert inventory['counts_complete'] is False
    assert inventory['object_counts']['image'] == 0
    assert inventory['image_only_candidate'] is None
    assert '<th scope="col">Inspection status</th>' in html
    assert 'page_form_depth_limit' in html
    assert 'Incomplete counts are lower bounds.' in html


def test_native_text_scope_inventory_still_detects_depth_limit(tmp_path):
    path = tmp_path / 'input.pdf'
    make_nested_pdf(path, levels=15)
    output = tmp_path / 'report.json'
    terms = tmp_path / 'terms.txt'
    terms.write_text(TERM, encoding='utf-8')
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                             '--checks', 'privacy', '--scope', 'native-text', '--terms', str(terms),
                             '--out', str(output)], capture_output=True)
    assert result.returncode == 2
    inventory = json.loads(output.read_text())['documents'][0]['inventory']['page_object_inventory'][0]
    assert inventory['status'] == 'partial'
    assert inventory['counts_complete'] is False
    assert inventory['image_only_candidate'] is None
