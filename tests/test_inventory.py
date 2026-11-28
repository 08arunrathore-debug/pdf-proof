import pikepdf
import pytest
from pdfproof.inventory import attachments


def test_attachment_sources_detected_without_reading_contents():
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    stream = pdf.make_stream(b'synthetic-private-attachment')
    fs = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Filespec, EF=pikepdf.Dictionary(F=stream)))
    child = pdf.make_indirect(pikepdf.Dictionary(Names=pikepdf.Array([pikepdf.String('private-name'), fs])))
    pdf.Root.Names = pikepdf.Dictionary(EmbeddedFiles=pikepdf.Dictionary(Kids=pikepdf.Array([child])))
    pdf.Root.AF = pikepdf.Array([fs])
    page.obj.AF = pikepdf.Array([fs])
    page.obj.Annots = pikepdf.Array([pikepdf.Dictionary(Subtype=pikepdf.Name.FileAttachment, FS=fs)])
    result = attachments(pdf)
    assert result['embedded_references_by_source'] == {'name_tree': 1, 'catalog_associated': 1, 'page_associated': 1, 'file_annotations': 1}
    assert result['embedded_file_contents_inspected'] is False
    assert 'synthetic-private' not in str(result) and 'private-name' not in str(result)
    pdf.close()


def test_attachment_tree_cycle_rejected():
    pdf = pikepdf.Pdf.new()
    pdf.add_blank_page()
    node = pdf.make_indirect(pikepdf.Dictionary())
    node.Kids = pikepdf.Array([node])
    pdf.Root.Names = pikepdf.Dictionary(EmbeddedFiles=node)
    with pytest.raises(ValueError, match='cyclic'):
        attachments(pdf)
    pdf.close()
