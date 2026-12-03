"""Overlay observations require a located term, including normalized matches."""
import json
import subprocess
import sys

import pikepdf
import pytest

from spike.fixtures import generate


@pytest.mark.parametrize(('mode', 'term'), [
    ('exact', 'SYNTHETIC-ID-4826'),
    ('normalized', 'synthetic-id-4826'),
])
@pytest.mark.parametrize('visible', [True, False])
def test_cli_overlay_uses_verified_exact_and_normalized_bounds(tmp_path, mode, term, visible):
    generate(tmp_path)
    path = tmp_path / 'test.pdf'
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        page = pdf.pages[0]
        render_mode = b'0 Tr' if visible else b'3 Tr'
        page.obj.Contents = pdf.make_stream(
            b'BT /F1 12 Tf ' + render_mode + b' 72 640 Td (SYNTHETIC-ID-4826) Tj ET\n'
            b'0 0 0 rg 70 635 150 18 re f')
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text(term, encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                             '--checks', 'privacy', '--terms', str(terms), '--match', mode,
                             '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2  # full-scope coverage remains incomplete
    serialized = report.read_text(encoding='utf-8')
    markup = html.read_text(encoding='utf-8')
    assert term not in serialized and term not in markup
    assert term.encode() not in result.stdout + result.stderr
    findings = json.loads(serialized)['documents'][0]['findings']
    match = next(f for f in findings if f['rule_id'] == 'PRIV-TERM-001' and f['source'] == 'page_text')
    assert match['result_type'] == 'confirmed_match' and match['match_mode'] == mode
    assert bool(match['bounds']) is visible
    overlays = [f for f in findings if f['rule_id'] == 'PRIV-OVERLAY-001']
    assert bool(overlays) is visible
    if overlays:
        assert len(overlays) == 1 and overlays[0]['result_type'] == 'review'
        assert overlays[0]['term_index'] == match['term_index']
        assert 'Review whether' in overlays[0]['action']


def test_unlocated_normalized_match_never_observes_an_overlay():
    from pdfproof.overlays import observe

    # A missing box must not cause an attempt to infer overlap from page objects.
    findings = [{'source': 'page_text', 'match_mode': 'normalized', 'term_index': 1, 'bounds': None}]
    assert observe(None, findings, 1) == []
