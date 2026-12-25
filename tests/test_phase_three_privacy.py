"""End-to-end controls for known terms split across native-text operators."""
import hashlib
import json
import subprocess
import sys

import pikepdf
import pytest


TERM = 'SYNTHETIC-ID-4836'


def make_split_text_fixture(path, *, leak, separate_whitespace=False):
    pdf = pikepdf.Pdf.new()
    font = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
    for repetitions in (2, 1):
        page = pdf.add_blank_page(page_size=(400, 200))
        page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
        # Each half is a separate PDF text-showing operator at the current text
        # position; subsequent first halves carry their own separating space.
        first = b'(SYNTHETIC-) Tj (ID-4836) Tj' if leak else b'(PUBLIC-) Tj (RELEASE-2026) Tj'
        following = b'( SYNTHETIC-) Tj (ID-4836) Tj' if leak else b'( PUBLIC-) Tj (RELEASE-2026) Tj'
        tail = b' ( ) Tj ' + first if separate_whitespace and repetitions == 2 else b' ' + b' '.join([following] * (repetitions - 1))
        page.obj.Contents = pdf.make_stream(b'BT /F1 11 Tf 10 120 Td ' + first + tail + b' ET')
    pdf.save(path)
    pdf.close()


@pytest.mark.parametrize('scope', ['native-text', 'full'])
@pytest.mark.parametrize('leak', [False, True], ids=['clean', 'repeated-leak'])
def test_split_terms_are_counted_per_page_and_remain_masked(tmp_path, scope, leak):
    source = tmp_path / 'source.pdf'
    make_split_text_fixture(source, leak=leak)
    terms = tmp_path / 'terms.txt'
    terms.write_text(TERM + '\n', encoding='utf-8')
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    output, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
                             '--checks', 'privacy', '--scope', scope, '--terms', str(terms),
                             '--out', str(output), '--html', str(html)], capture_output=True)
    assert result.returncode == (2 if scope == 'full' else int(leak))
    json_text = output.read_text(encoding='utf-8')
    html_text = html.read_text(encoding='utf-8')
    report = json.loads(json_text)
    document = report['documents'][0]
    matches = [f for f in document['findings']
               if f['rule_id'] == 'PRIV-TERM-001' and f['source'] == 'page_text']
    if leak:
        assert [(f['page'], f['count']) for f in matches] == [(1, 2), (2, 1)]
        assert all(f['result_type'] == 'confirmed_match' and f['term_index'] == 1 for f in matches)
        assert 'PRIV-TERM-001' in html_text and 'Count: 2.' in html_text
    else:
        assert not matches
        assert 'PRIV-TERM-001' not in html_text
    assert report['policy']['blocking_findings'] is leak
    assert document['coverage']['accessibility']['status'] == 'skipped'
    assert document['coverage']['privacy']['status'] == ('completed' if scope == 'native-text' else 'partial')
    assert all(TERM not in text for text in (json_text, html_text, result.stderr.decode(), result.stdout.decode()))
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_whitespace_only_text_operator_preserves_findings_but_is_currently_unresolved(tmp_path):
    source = tmp_path / 'source.pdf'
    make_split_text_fixture(source, leak=True, separate_whitespace=True)
    terms = tmp_path / 'terms.txt'
    terms.write_text(TERM, encoding='utf-8')
    output, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
                             '--checks', 'privacy', '--scope', 'native-text', '--terms', str(terms),
                             '--out', str(output), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    text, markup = output.read_text(encoding='utf-8'), html.read_text(encoding='utf-8')
    data = json.loads(text)
    doc = data['documents'][0]
    matches = [f for f in doc['findings'] if f['rule_id'] == 'PRIV-TERM-001']
    assert [(f['page'], f['count']) for f in matches] == [(1, 2), (2, 1)]
    assert {'page': 1, 'reason': 'text_mapping_unresolved'} in doc['page_coverage']
    assert data['policy']['status'] == 'incomplete' and data['policy']['blocking_findings']
    assert 'text_mapping_unresolved' in markup
    assert all(TERM not in value for value in (text, markup, result.stdout.decode(), result.stderr.decode()))


def test_normalized_term_in_filename_is_omitted_by_default(tmp_path):
    name = 'SYNTHETIC-PRIVATE-9826'
    source = tmp_path / (name + '.pdf')
    make_split_text_fixture(source, leak=False)
    terms = tmp_path / 'terms.txt'
    terms.write_text(name.lower(), encoding='utf-8')
    output, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
                             '--checks', 'privacy', '--terms', str(terms), '--match', 'normalized',
                             '--out', str(output), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    report_text, markup = output.read_text(encoding='utf-8'), html.read_text(encoding='utf-8')
    assert json.loads(report_text)['documents'][0]['file'] == 'Document 1'
    assert name not in report_text + markup
    assert name.encode() not in result.stdout + result.stderr
