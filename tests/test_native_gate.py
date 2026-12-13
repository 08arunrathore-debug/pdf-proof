import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pikepdf
import pytest
from spike.fixtures import generate


def image_pdf(path, *, mixed=False):
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(100, 100))
    image = pdf.make_stream(bytes([0, 0, 0]))
    image.Type = pikepdf.Name.XObject
    image.Subtype = pikepdf.Name.Image
    image.Width = image.Height = 1
    image.ColorSpace = pikepdf.Name.DeviceRGB
    image.BitsPerComponent = 8
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=image), Font=pikepdf.Dictionary(
        F1=pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    page.obj.Contents = pdf.make_stream(b'q 100 0 0 100 0 0 cm /Im Do Q\n' +
        (b'BT /F1 12 Tf 10 50 Td (SYNTHETIC-ID-4826) Tj ET' if mixed else b''))
    pdf.save(path)
    pdf.close()


@pytest.mark.parametrize(('kind', 'expected'), [('clean', 0), ('leak', 1), ('invalid', 2), ('image', 2), ('mixed', 2), ('batch', 2)])
@pytest.mark.parametrize('interface', ['scope', 'profile', 'standard-profile'])
def test_installed_cli_native_scope(kind, expected, interface, tmp_path):
    # The fixture files are synthetic. Tests are invoked through the installed entry point.
    generate(tmp_path / 'fixtures')
    root = tmp_path / 'inputs'; root.mkdir()
    if kind in ('clean', 'batch'):
        (root / 'a.pdf').write_bytes((tmp_path / 'fixtures' / 'approved.pdf').read_bytes())
    if kind in ('leak', 'batch'):
        (root / 'b.pdf').write_bytes((tmp_path / 'fixtures' / 'defective.pdf').read_bytes())
    if kind in ('invalid', 'batch'):
        (root / 'c.pdf').write_bytes(b'invalid PDF')
    if kind in ('image', 'mixed'):
        image_pdf(root / 'd.pdf', mixed=kind == 'mixed')
    terms = tmp_path / 'terms.txt'; terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    output = tmp_path / 'out.json'; html = tmp_path / 'out.html'
    script = shutil.which('pdfproof') or str(Path(sys.executable).parent / ('pdfproof.exe' if os.name == 'nt' else 'pdfproof'))
    profile = 'standard-privacy' if interface == 'standard-profile' else 'native-text'
    option = 'scope' if interface == 'scope' else 'profile'
    result = subprocess.run([script, 'check', str(root), f'--{option}', profile,
                             '--checks', 'privacy', '--terms', str(terms), '--out', str(output), '--html', str(html)], capture_output=True)
    assert result.returncode == expected
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['schema_version'] == ('0.1' if interface == 'scope' else '0.2')
    if interface != 'scope':
        assert all(d['inspection']['profile'] == profile for d in report['documents'])
        if kind == 'clean':
            stage = report['documents'][0]['inspection']['stages'][0]
            assert stage['duration_reason'] == 'measured'
            assert stage['duration_seconds'] >= 0
    elif kind == 'clean':
        reference_path = Path(__file__).resolve().parents[1] / 'docs' / 'sample-native-text.json'
        reference = json.loads(reference_path.read_text(encoding='utf-8'))
        actual = json.loads(json.dumps(report))
        for field in ('file', 'sha256'):
            actual['documents'][0][field] = reference['documents'][0][field]
        assert actual == reference
    assert all('stage_timings' not in d for d in report['documents'])
    assert report['policy']['status'] == {0: 'passed', 1: 'blocked', 2: 'incomplete'}[expected]
    assert report['policy']['status'] in html.read_text(encoding='utf-8')
    if interface == 'standard-profile':
        assert all(d['inspection']['coverage']['declared_required'] == 2 for d in report['documents'])
        assert all(d['inspection']['coverage']['required'] == 2 - d['inspection']['coverage']['not_applicable']
                   for d in report['documents'])
        assert 'Required for profile' in html.read_text(encoding='utf-8')
        if kind != 'invalid':
            assert 'Outside selected profile' in html.read_text(encoding='utf-8')
    else:
        assert all(d['coverage']['privacy'].get('scope') == 'known_terms_in_native_page_text' for d in report['documents'])
        assert 'known_terms_in_native_page_text' in html.read_text(encoding='utf-8')
    assert all(d['coverage']['accessibility']['status'] == 'skipped' for d in report['documents'])
    assert all('SYNTHETIC-ID-4826' not in v for v in (output.read_text(), html.read_text(), result.stderr.decode()))
    if kind in ('leak', 'mixed', 'batch'):
        assert any(f['result_type'] == 'confirmed_match' for d in report['documents'] for f in d['findings'])
    if kind in ('image', 'mixed'):
        assert report['documents'][0]['page_coverage'][0]['reason'] == 'image_content_not_inspected'
