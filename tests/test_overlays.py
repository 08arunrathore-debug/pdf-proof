import pikepdf
import pypdfium2 as pdfium
import pytest

from pdfproof.locations import exact_locations
from pdfproof.overlays import observe
from spike.fixtures import SECRET, generate


def test_overlay_is_review_only_and_follows_text(tmp_path):
    generate(tmp_path)
    pdf = pdfium.PdfDocument(tmp_path / 'defective.pdf')
    page = pdf[0]
    text = page.get_textpage()
    bounds = exact_locations(page, text, SECRET, 1)
    findings = observe(page, [{'source': 'page_text', 'match_mode': 'exact', 'term_index': 1, 'bounds': bounds}], 1)
    assert len(findings) == 1 and findings[0]['result_type'] == 'review'
    text.close(); page.close(); pdf.close()


def test_rectangle_before_text_does_not_produce_overlay(tmp_path):
    generate(tmp_path)
    path = tmp_path / 'before.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Contents = pdf.make_stream(b'0 0 0 rg 70 635 150 18 re f\nBT /F1 12 Tf 72 640 Td (SYNTHETIC-ID-4826) Tj ET')
        pdf.save(path)
    pdf = pdfium.PdfDocument(path)
    page = pdf[0]; text = page.get_textpage()
    bounds = exact_locations(page, text, SECRET, 1)
    assert not observe(page, [{'source': 'page_text', 'match_mode': 'exact', 'term_index': 1, 'bounds': bounds}], 1)
    text.close(); page.close(); pdf.close()


@pytest.mark.parametrize(('color', 'alpha', 'expected'), [
    ('1 1 1', 1, True),
    ('1 0 0', 1, True),
    ('0 0 0', 0.5, False),
])
def test_filled_rectangle_colors_and_opacity(tmp_path, color, alpha, expected):
    generate(tmp_path)
    path = tmp_path / 'colored.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Resources.ExtGState = pikepdf.Dictionary(
            GS=pikepdf.Dictionary(ca=alpha))
        page.obj.Contents = pdf.make_stream(
            (f'BT /F1 12 Tf 72 640 Td ({SECRET}) Tj ET\n'
             f'/GS gs {color} rg 70 635 150 18 re f').encode())
        pdf.save(path)
    pdf = pdfium.PdfDocument(path)
    page = pdf[0]; text = page.get_textpage()
    bounds = exact_locations(page, text, SECRET, 1)
    findings = observe(page, [{'source': 'page_text', 'match_mode': 'exact',
                               'term_index': 1, 'bounds': bounds}], 1)
    assert bool(findings) is expected
    if findings:
        assert findings[0]['result_type'] == 'review'
        assert SECRET not in str(findings)
    text.close(); page.close(); pdf.close()


@pytest.mark.parametrize(('path_command', 'expected'), [
    # Curves deliberately make this a non-rectangular path.
    ('70 635 m 70 653 220 653 220 635 c 70 635 l h f', True),
    ('300 635 m 300 653 450 653 450 635 c 300 635 l h f', False),
])
def test_curved_path_reports_bounding_box_only(tmp_path, path_command, expected):
    generate(tmp_path)
    path = tmp_path / 'curved.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Contents = pdf.make_stream(
            (f'BT /F1 12 Tf 72 640 Td ({SECRET}) Tj ET\n'
             f'0 0 0 rg {path_command}').encode())
        pdf.save(path)
    pdf = pdfium.PdfDocument(path)
    page = pdf[0]; text = page.get_textpage()
    bounds = exact_locations(page, text, SECRET, 1)
    findings = observe(page, [{'source': 'page_text', 'match_mode': 'exact',
                               'term_index': 1, 'bounds': bounds}], 1)
    assert bool(findings) is expected
    if findings:
        assert findings[0]['rule_id'] == 'PRIV-OVERLAY-002'
        assert findings[0]['result_type'] == 'review'
        assert 'may not overlap' in findings[0]['description']
        assert SECRET not in str(findings)
    text.close(); page.close(); pdf.close()
