"""Controlled grouped-paint regression labels, separate from privacy matches."""
import hashlib

import pikepdf
import pypdfium2 as pdfium
import pytest

from pdfproof.locations import exact_locations
from pdfproof.overlays import observe
from spike.fixtures import SECRET, generate


@pytest.mark.parametrize('graphics,expected', [
    ('70 635 150 18 re f 70 635 150 18 re f', True),
    ('70 635 80 18 re f 140 635 80 18 re f', True),
    ('300 635 150 18 re f 300 635 150 18 re f', False),
    ('q 0 0 1 1 re W n 70 635 150 18 re f 70 635 150 18 re f Q', False),
])
@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_grouped_paint_controls(tmp_path, graphics, expected, rotation):
    generate(tmp_path)
    source = tmp_path / 'group.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Rotate = rotation
        page.obj.Contents = pdf.make_stream((
            f'BT /F1 12 Tf 72 640 Td ({SECRET}) Tj ET 0 0 0 rg {graphics}').encode())
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    with pdfium.PdfDocument(source) as pdf:
        page = pdf[0]; text = page.get_textpage()
        bounds = exact_locations(page, text, SECRET, 1)
        assert bounds  # Recoverability is established separately from graphics.
        bitmap = page.render(scale=.5); original = bytes(bitmap.buffer); bitmap.close()
        findings = observe(page, [{'source': 'page_text', 'match_mode': 'exact',
                           'term_index': 1, 'bounds': bounds}], 1)
        assert bool(findings) == expected
        if expected:
            assert len(findings) == 1
            finding = findings[0]
            assert finding['rule_id'] == 'PRIV-OVERLAY-003'
            assert finding['shape_count'] == 2
            assert finding['result_type'] == 'review'
            assert finding['rendered_occlusion']['suppressed_fraction'] == 1
            assert SECRET not in str(findings)
        bitmap = page.render(scale=.5)
        assert bytes(bitmap.buffer) == original
        bitmap.close(); text.close(); page.close()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_group_failure_restores_all_paths_and_text(tmp_path):
    generate(tmp_path)
    source = tmp_path / 'group.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream((
            f'BT /F1 12 Tf 72 640 Td ({SECRET}) Tj ET '
            '0 0 0 rg 70 635 150 18 re f 70 635 150 18 re f').encode())
        pdf.save(source)
    with pdfium.PdfDocument(source) as pdf:
        page = pdf[0]; text = page.get_textpage()
        bounds = exact_locations(page, text, SECRET, 1)
        render = page.render
        bitmap = render(scale=.5); original = bytes(bitmap.buffer); bitmap.close()
        calls = 0
        def failing(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise RuntimeError('controlled failure')
            return render(**kwargs)
        page.render = failing
        with pytest.raises(RuntimeError, match='controlled failure'):
            observe(page, [{'source':'page_text','match_mode':'exact','term_index':1,'bounds':bounds}], 1)
        page.render = render
        bitmap = render(scale=.5)
        assert bytes(bitmap.buffer) == original
        bitmap.close(); text.close(); page.close()

@pytest.mark.parametrize('count', [2, 65])
def test_group_before_text_and_shape_limit(tmp_path, count):
    generate(tmp_path)
    source = tmp_path / 'group.pdf'
    graphics = '70 635 150 18 re f ' * count
    text_op = f'BT /F1 12 Tf 72 640 Td ({SECRET}) Tj ET '
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        # Two shapes before text cannot establish a later overlay. 65 after
        # text must fail explicitly rather than silently truncating the group.
        content = graphics + text_op if count == 2 else text_op + graphics
        pdf.pages[0].obj.Contents = pdf.make_stream(content.encode())
        pdf.save(source)
    with pdfium.PdfDocument(source) as pdf:
        page = pdf[0]; text = page.get_textpage()
        bounds = exact_locations(page, text, SECRET, 1)
        finding = [{'source':'page_text','match_mode':'exact','term_index':1,'bounds':bounds}]
        if count == 65:
            with pytest.raises(RuntimeError, match='overlay object limit'):
                observe(page, finding, 1)
        else:
            assert observe(page, finding, 1) == []
        text.close(); page.close()


def test_group_installed_command_preserves_match_and_masking(tmp_path):
    import json
    import os
    import sys
    import subprocess
    from pathlib import Path
    generate(tmp_path)
    source = tmp_path / 'group.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream((
            f'BT /F1 12 Tf 72 640 Td ({SECRET}) Tj ET '
            '0 0 0 rg 70 635 150 18 re f 70 635 150 18 re f').encode())
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'; terms.write_text(SECRET)
    report = tmp_path / 'report.json'; html = tmp_path / 'report.html'
    command = Path(sys.executable).with_name('pdfproof.exe' if os.name=='nt' else 'pdfproof')
    result = subprocess.run([str(command) if command.exists() else 'pdfproof', 'check', str(source),
         '--profile','standard-privacy','--terms',str(terms),'--out',str(report),'--html',str(html)],
         cwd=tmp_path, capture_output=True)
    assert result.returncode == 1, result.stderr
    doc = json.loads(report.read_text())['documents'][0]
    rules = {f['rule_id'] for f in doc['findings']}
    assert {'PRIV-TERM-001','PRIV-OVERLAY-003'} <= rules
    assert SECRET not in report.read_text() + html.read_text() + result.stdout.decode() + result.stderr.decode()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
