import pikepdf
import pytest

from pdfproof.object_fields import object_strings


def test_rejects_xmp_doctype():
    pdf = pikepdf.Pdf.new()
    pdf.add_blank_page()
    pdf.Root.Metadata = pdf.make_stream(b'<!DOCTYPE x [<!ENTITY x "value">]><x>&x;</x>')
    with pytest.raises(ValueError, match='unsupported XML'):
        list(object_strings(pdf))
    pdf.close()


def test_rejects_cyclic_form_reference():
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    form = pdf.make_stream(b'/Loop Do')
    form.Type = pikepdf.Name.XObject
    form.Subtype = pikepdf.Name.Form
    form.BBox = pikepdf.Array([0, 0, 1, 1])
    resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Loop=form))
    form.Resources = resources
    page.obj.Resources = resources
    page.obj.Contents = pdf.make_stream(b'/Loop Do')
    with pytest.raises(ValueError, match='cyclic form'):
        list(object_strings(pdf))
    pdf.close()


def test_rejects_utf16_encoded_dtd():
    pdf = pikepdf.Pdf.new()
    pdf.add_blank_page()
    xml = '<!DOCTYPE x [<!ENTITY x "value">]><x>&x;</x>'.encode('utf-16')
    pdf.Root.Metadata = pdf.make_stream(xml)
    with pytest.raises(ValueError, match='unsupported XML'):
        list(object_strings(pdf))
    pdf.close()


def test_bookmark_cycle_is_rejected_without_exposing_values():
    pdf = pikepdf.Pdf.new(); pdf.add_blank_page()
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Outlines))
    node = pdf.make_indirect(pikepdf.Dictionary(Title=pikepdf.String('synthetic-secret'), Parent=root))
    node.Next = node
    root.First = node
    pdf.Root.Outlines = root
    with pytest.raises(ValueError, match='cyclic outline') as error:
        list(object_strings(pdf))
    assert 'synthetic-secret' not in str(error.value)
    pdf.close()


@pytest.mark.parametrize(('reference', 'expected_page'), [
    ('catalog', None), ('page', 1), ('annotation', 1),
])
def test_attachment_specification_metadata_sources(reference, expected_page):
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    spec = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Filespec, UF=pikepdf.String('filename-token'),
        Desc=pikepdf.String('description-token')))
    if reference == 'catalog':
        pdf.Root.AF = pikepdf.Array([spec])
    elif reference == 'page':
        page.obj.AF = pikepdf.Array([spec])
    else:
        page.obj.Annots = pikepdf.Array([pikepdf.Dictionary(
            Subtype=pikepdf.Name.FileAttachment, FS=spec)])
    fields = list(object_strings(pdf))
    assert ('attachment_filename', expected_page, 'filename-token') in fields
    assert ('attachment_description', expected_page, 'description-token') in fields
    pdf.close()


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-16', 'utf-32'])
def test_xml_metadata_encoding_and_declaration_safety(encoding):
    from pdfproof.object_fields import safe_xml
    assert safe_xml('<x>synthetic-token</x>'.encode(encoding)).text == 'synthetic-token'
    with pytest.raises(ValueError, match='unsupported XML'):
        safe_xml('<!DOCTYPE x [<!ENTITY leak "value">]><x>&leak;</x>'.encode(encoding))


def test_form_labels_orphan_widgets_and_alternative_text():
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    widget = pdf.make_indirect(pikepdf.Dictionary(
        Subtype=pikepdf.Name.Widget, V=pikepdf.String('orphan-value'),
        TU=pikepdf.String('tooltip-token'), Opt=pikepdf.Array([pikepdf.String('option-token')])) )
    page.obj.Annots = pikepdf.Array([widget])
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Array([
        pikepdf.Dictionary(Alt=pikepdf.String('alternative-token'))]))
    page.obj.Contents = pdf.make_stream(b'/Span << /Alt (marked-token) >> BDC EMC')
    fields = list(object_strings(pdf))
    assert ('form_value', None, 'orphan-value') in fields
    assert ('form_metadata', None, 'tooltip-token') in fields
    assert ('form_metadata', None, 'option-token') in fields
    assert ('structure_alt_text', None, 'alternative-token') in fields
    assert ('marked_content_alt', 1, 'marked-token') in fields
    pdf.close()


def test_new_field_sources_remain_masked_in_cli_reports(tmp_path):
    import hashlib
    import json
    import subprocess
    import sys
    secret = 'SYNTHETIC-FIELD-SECRET-7294'
    source = tmp_path / 'fields.pdf'
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    field = pdf.make_indirect(pikepdf.Dictionary(FT=pikepdf.Name.Tx,
        T=pikepdf.String(secret), TU=pikepdf.String(secret), V=pikepdf.String(secret)))
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([field]))
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Array([
        pikepdf.Dictionary(Alt=pikepdf.String(secret))]))
    pdf.Root.Metadata = pdf.make_stream(('<x>' + secret + '</x>').encode('utf-16'))
    pdf.save(source, fix_metadata_version=False)
    pdf.close()
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text(secret)
    output, report = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
        '--checks', 'privacy', '--terms', str(terms), '--out', str(output), '--html', str(report)],
        capture_output=True)
    assert result.returncode == 2
    sources = {f['source'] for f in json.loads(output.read_text())['documents'][0]['findings']}
    assert {'form_value', 'form_metadata', 'structure_alt_text', 'xmp_metadata'} <= sources
    assert secret not in output.read_text() + report.read_text()
    assert secret.encode() not in result.stdout + result.stderr
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
