"""Verify reported text bounds against pixels rendered by PDFium."""

import json
import subprocess
import sys

import pikepdf
import pypdfium2 as pdfium
import pytest


@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_cli_term_bounds_match_rendered_cropped_page(tmp_path, rotation):
    term = 'SYNTHETIC'
    source = tmp_path / 'cropped.pdf'
    terms = tmp_path / 'terms.txt'
    report = tmp_path / 'report.json'
    terms.write_text(term, encoding='utf-8')

    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(120, 240))
    page.obj.CropBox = pikepdf.Array([10, 20, 110, 220])
    page.obj.Rotate = rotation
    page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                           BaseFont=pikepdf.Name.Helvetica))))
    # Red distinguishes the text pixels from the page background.  The nonzero
    # crop origin and asymmetric text position expose rotation/origin mistakes.
    page.obj.Contents = pdf.make_stream(b'1 0 0 rg BT /F1 12 Tf 20 80 Td (SYNTHETIC) Tj ET')
    pdf.save(source)
    pdf.close()

    result = subprocess.run(
        [sys.executable, '-m', 'pdfproof.cli', 'check', str(source), '--checks', 'privacy',
         '--scope', 'native-text', '--terms', str(terms), '--out', str(report)],
        capture_output=True, check=False,
    )
    assert result.returncode == 1
    report_text = report.read_text(encoding='utf-8')
    assert term not in report_text
    assert term.encode() not in result.stdout + result.stderr
    findings = json.loads(report_text)['documents'][0]['findings']
    finding = next(f for f in findings if f.get('source') == 'page_text')
    assert finding['count'] == 1
    assert len(finding['bounds']) == 1

    document = pdfium.PdfDocument(source)
    rendered_page = document[0]
    bitmap = rendered_page.render(scale=4)
    try:
        image = bitmap.to_pil().convert('RGB')
        red_pixels = [(x, y) for y in range(image.height) for x in range(image.width)
                      if (lambda rgb: rgb[0] > 200 and rgb[1] < 150 and rgb[2] < 150)(image.getpixel((x, y)))]
        assert red_pixels
        expected = [min(x for x, y in red_pixels) / image.width,
                    min(y for x, y in red_pixels) / image.height,
                    (max(x for x, y in red_pixels) + 1) / image.width,
                    (max(y for x, y in red_pixels) + 1) / image.height]
        assert finding['bounds'][0] == pytest.approx(expected, abs=0.005)
    finally:
        bitmap.close()
        rendered_page.close()
        document.close()
