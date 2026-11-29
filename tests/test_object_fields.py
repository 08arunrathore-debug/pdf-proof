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
