"""Independent PDF object families retain findings when another family fails."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pikepdf
import pytest

from pdfproof.object_fields import object_strings
from spike.fixtures import SECRET, generate


@pytest.mark.parametrize('broken_family', ['xmp', 'marked_content', 'attachment_inventory'])
def test_unresolved_object_family_preserves_other_findings(tmp_path, broken_family):
    generate(tmp_path)
    source = tmp_path / 'independent-families.pdf'
    terms = [SECRET, 'form-value-iso-7913', 'structure-replacement-iso-9281',
             'marked-replacement-iso-1648']
    with pikepdf.open(tmp_path / 'defective.pdf') as pdf:
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([
            pdf.make_indirect(pikepdf.Dictionary(FT=pikepdf.Name.Tx, V=pikepdf.String(terms[1])))
        ]))
        pdf.Root.StructTreeRoot.K[0].ActualText = pikepdf.String(terms[2])
        page = pdf.pages[0]
        extra = (b'/Span /Missing BDC EMC' if broken_family == 'marked_content' else
                 b'/Span <</ActualText (marked-replacement-iso-1648)>> BDC EMC')
        page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes() + b'\n' + extra)
        if broken_family == 'xmp':
            pdf.Root.Metadata = pdf.make_stream(b'<!DOCTYPE x [<!ENTITY x "value">]><x>&x;</x>')
        elif broken_family == 'attachment_inventory':
            # An odd-length name tree is malformed; payloads are never read.
            pdf.Root.Names = pikepdf.Dictionary(EmbeddedFiles=pikepdf.Dictionary(
                Names=pikepdf.Array([pikepdf.String('malformed-key')])))
        pdf.save(source, fix_metadata_version=False)
    terms_file = tmp_path / 'terms.txt'
    terms_file.write_text('\n'.join(terms), encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
                             '--checks', 'privacy', '--terms', str(terms_file),
                             '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    raw_json = report.read_text(encoding='utf-8')
    raw_html = html.read_text(encoding='utf-8')
    for term in terms:
        assert term not in raw_json and term not in raw_html
        assert term.encode() not in result.stdout + result.stderr
    document = json.loads(raw_json)['documents'][0]
    assert document['coverage']['privacy']['status'] == 'partial'
    assert document['coverage']['privacy']['stages']['object_fields'] == {
        'status': 'failed', 'reason': 'object_fields_unresolved',
    }
    found = {(f['source'], f['term_index']) for f in document['findings']}
    assert {('page_text', 1), ('form_value', 2), ('structure_actual_text', 3)} <= found
    if broken_family != 'marked_content':
        assert ('marked_content_actual_text', 4) in found
    if broken_family == 'attachment_inventory':
        assert document['inventory']['attachments_present'] is None
        assert document['inventory']['embedded_references_by_source'] is None
        assert document['coverage']['privacy']['stages']['attachment_inventory'] == {
            'status': 'failed', 'reason': 'attachment_inventory_unresolved',
        }


def test_attachment_inventory_failure_does_not_affect_accessibility_stages(tmp_path):
    generate(tmp_path)
    source = tmp_path / 'invalid-attachment-tree.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.Root.Names = pikepdf.Dictionary(EmbeddedFiles=pikepdf.Dictionary(
            Names=pikepdf.Array([pikepdf.String('malformed-key')])))
        del pdf.Root.Lang
        pdf.save(source)
    report = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
                             '--checks', 'accessibility', '--out', str(report)], capture_output=True)
    assert result.returncode == 2
    document = json.loads(report.read_text(encoding='utf-8'))['documents'][0]
    assert document['coverage']['privacy'] == {'status': 'skipped', 'reason': 'not_requested'}
    assert 'attachment_inventory' not in document['coverage']['accessibility']['stages']
    assert any(f['rule_id'] == 'A11Y-LANG-001' for f in document['findings'])


@pytest.mark.parametrize('failure', ['rich_text', 'field_depth'])
def test_annotation_and_page_errors_preserve_later_independent_matches(tmp_path, failure):
    generate(tmp_path)
    source = tmp_path / 'independent-pages.pdf'
    terms = ['annotation-author-isolated-139', 'later-annotation-isolated-582',
             'later-page-actual-isolated-726']
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        first = pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text,
                                  Rect=pikepdf.Array([0, 0, 10, 10]), T=pikepdf.String(terms[0]))
        if failure == 'rich_text':
            first.RC = pikepdf.String('<unclosed>')
        else:
            nested = pikepdf.String('ignored')
            for _ in range(70):
                nested = pikepdf.Array([nested])
            first.Contents = nested
        page.obj.Annots = pikepdf.Array([first, pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text,
            Rect=pikepdf.Array([0, 0, 10, 10]), Contents=pikepdf.String(terms[1]))])
        page.obj.Contents = pdf.make_stream(b'/Span /Missing BDC EMC')
        page2 = pdf.add_blank_page()
        page2.obj.Contents = pdf.make_stream(
            b'/Span <</ActualText (later-page-actual-isolated-726)>> BDC EMC')
        pdf.save(source)

    # The public helper retains its original fail-fast behavior by default.
    with pikepdf.open(source) as pdf, pytest.raises((ValueError, ET.ParseError)):
        list(object_strings(pdf))
    terms_file = tmp_path / 'terms.txt'
    terms_file.write_text('\n'.join(terms), encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
                             '--checks', 'privacy', '--terms', str(terms_file),
                             '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    json_text, html_text = report.read_text(encoding='utf-8'), html.read_text(encoding='utf-8')
    for term in terms:
        assert term not in json_text and term not in html_text
        assert term.encode() not in result.stdout + result.stderr
    document = json.loads(json_text)['documents'][0]
    findings = {(item['source'], item['term_index'], item['page']) for item in document['findings']}
    assert {('annotation_author', 1, 1), ('annotation_contents', 2, 1),
            ('marked_content_actual_text', 3, 2)} <= findings
    assert document['coverage']['privacy']['stages']['object_fields'] == {
        'status': 'failed',
        'reason': 'object_fields_unresolved' if failure == 'rich_text' else 'object_traversal_limit',
    }
