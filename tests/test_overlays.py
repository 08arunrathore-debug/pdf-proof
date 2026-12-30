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


@pytest.mark.parametrize(('transparent', 'expected'), [(False, True), (True, False)])
def test_later_image_requires_rendered_glyph_suppression(tmp_path, transparent, expected):
    import hashlib
    generate(tmp_path)
    source = tmp_path / 'image-overlay.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        pixels = pdf.make_stream(bytes([0, 0, 0]))
        pixels.Type, pixels.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        pixels.Width = pixels.Height = 1
        pixels.ColorSpace = pikepdf.Name.DeviceRGB
        pixels.BitsPerComponent = 8
        if transparent:
            mask = pdf.make_stream(bytes([0]))
            mask.Type, mask.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
            mask.Width = mask.Height = 1
            mask.ColorSpace = pikepdf.Name.DeviceGray
            mask.BitsPerComponent = 8
            pixels.SMask = mask
        page.obj.Resources.XObject = pikepdf.Dictionary(Im=pixels)
        page.obj.Contents = pdf.make_stream(
            b'BT /F1 12 Tf 72 640 Td (SYNTHETIC-ID-4826) Tj ET\n'
            b'q 150 0 0 18 70 635 cm /Im Do Q')
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()

    with pdfium.PdfDocument(source) as pdf:
        page = pdf[0]
        text = page.get_textpage()
        bounds = exact_locations(page, text, SECRET, 1)
        findings = observe(page, [{'source': 'page_text', 'match_mode': 'exact',
                                   'term_index': 1, 'bounds': bounds}], 1)
        assert bool(findings) is expected
        if findings:
            assert findings[0]['rule_id'] == 'PRIV-OVERLAY-004'
            assert findings[0]['result_type'] == 'review'
            assert findings[0]['rendered_occlusion']['suppressed_fraction'] == 1
            assert SECRET not in str(findings)
        text.close(); page.close()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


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


@pytest.mark.parametrize('graphics', [
    b'q 0 0 1 1 re W n 0 0 0 rg 70 635 150 18 re f Q',
    b'/GS gs 1 1 1 rg 70 635 150 18 re f',
])
def test_clipped_or_noncontributing_blend_is_not_reported(tmp_path, graphics):
    import hashlib
    generate(tmp_path)
    source = tmp_path / 'clipped.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Resources.ExtGState = pikepdf.Dictionary(GS=pikepdf.Dictionary(BM=pikepdf.Name.Multiply))
        page.obj.Contents = pdf.make_stream(
            b'BT /F1 12 Tf 72 640 Td (SYNTHETIC-ID-4826) Tj ET ' + graphics)
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    with pdfium.PdfDocument(source) as pdf:
        page = pdf[0]
        text = page.get_textpage()
        bounds = exact_locations(page, text, SECRET, 1)
        assert bounds
        assert not observe(page, [{'source': 'page_text', 'match_mode': 'exact',
                                   'term_index': 1, 'bounds': bounds}], 1)
        text.close(); page.close()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


@pytest.mark.parametrize('inside', [False, True])
@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_transformed_nested_form_locations_and_overlay(tmp_path, inside, rotation):
    import hashlib
    generate(tmp_path)
    source = tmp_path / 'nested.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        page = pdf.pages[0]
        child = pdf.make_stream(b'BT /F1 12 Tf 10 20 Td (SYNTHETIC-ID-4826) Tj ET ' +
                               (b'0 0 0 rg 8 15 150 18 re f' if inside else b''))
        child.Type, child.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
        child.BBox = pikepdf.Array([0, 0, 200, 100])
        child.Resources = pikepdf.Dictionary(Font=page.obj.Resources.Font)
        page.obj.Resources.XObject = pikepdf.Dictionary(Fm=child)
        page.obj.Rotate = rotation
        page.obj.Contents = pdf.make_stream(b'q 2 0 0 2 100 200 cm /Fm Do Q ' +
                                           (b'' if inside else b'0 0 0 rg 116 230 300 36 re f'))
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    with pdfium.PdfDocument(source) as pdf:
        page = pdf[0]; text = page.get_textpage()
        bounds = exact_locations(page, text, SECRET, 1)
        assert bounds
        if rotation == 0:
            assert bounds[0][0] == pytest.approx(120 / 612, abs=.01)
        original = page.render(scale=.5)
        pixels = bytes(original.buffer); original.close()
        findings = observe(page, [{'source': 'page_text', 'match_mode': 'exact',
                                   'term_index': 1, 'bounds': bounds}], 1)
        assert len(findings) == 1 and findings[0]['rendered_pixel_change'] is True
        assert findings[0]['rendered_occlusion']['suppressed_fraction'] == 1
        assert findings[0]['rendered_occlusion']['reference_glyph_pixels'] > 0
        restored = page.render(scale=.5)
        assert bytes(restored.buffer) == pixels
        restored.close(); text.close(); page.close()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_render_failure_restores_in_memory_objects(tmp_path):
    generate(tmp_path)
    with pdfium.PdfDocument(tmp_path / 'defective.pdf') as pdf:
        page = pdf[0]; text = page.get_textpage()
        bounds = exact_locations(page, text, SECRET, 1)
        original_render = page.render
        bitmap = original_render(scale=.5); original = bytes(bitmap.buffer); bitmap.close()
        calls = 0
        def failing_render(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise RuntimeError('synthetic render failure')
            return original_render(*args, **kwargs)
        page.render = failing_render
        with pytest.raises(RuntimeError, match='synthetic render failure'):
            observe(page, [{'source': 'page_text', 'match_mode': 'exact', 'term_index': 1, 'bounds': bounds}], 1)
        page.render = original_render
        bitmap = page.render(scale=.5)
        assert bytes(bitmap.buffer) == original
        bitmap.close(); text.close(); page.close()
