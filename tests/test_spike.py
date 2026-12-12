import pypdfium2 as pdfium

from spike.fixtures import SECRET, generate
from spike.inspect import locate_term, tagged_sequence


def test_fixture_defect_and_correction(tmp_path):
    generate(tmp_path)
    approved = tmp_path / 'approved.pdf'
    defective = tmp_path / 'defective.pdf'
    corrected = tmp_path / 'corrected.pdf'
    assert not locate_term(approved, SECRET)
    matches = locate_term(defective, SECRET)
    assert len(matches) == 1 and matches[0]['page'] == 1
    x0, y0, x1, y1 = matches[0]['bbox']
    assert 70 <= x0 < x1 <= 220 and 635 <= y0 < y1 <= 653
    assert not locate_term(corrected, SECRET)
    assert [b['text'] for b in tagged_sequence(approved)] == ['First paragraph', 'Second paragraph']
    assert [b['text'] for b in tagged_sequence(defective)] == ['Second paragraph', 'First paragraph']
    assert tagged_sequence(corrected) == tagged_sequence(approved)


def test_order_change_has_identical_render(tmp_path):
    generate(tmp_path)
    images = []
    for name in ('approved.pdf', 'order-swapped.pdf'):
        pdf = pdfium.PdfDocument(tmp_path / name)
        page = pdf[0]
        bitmap = page.render()
        images.append(bytes(bitmap.buffer))
        bitmap.close()
        page.close()
        pdf.close()
    assert images[0] == images[1]
    assert tagged_sequence(tmp_path / 'approved.pdf') != tagged_sequence(tmp_path / 'order-swapped.pdf')


def test_form_content_inherits_parent_mcid(tmp_path):
    import pikepdf
    import pytest

    generate(tmp_path)
    source = tmp_path / 'approved.pdf'
    nested = tmp_path / 'nested.pdf'
    with pikepdf.open(source) as pdf:
        page = pdf.pages[0]
        form = pdf.make_stream(b'BT /F1 12 Tf 0 0 Td (Nested text) Tj ET')
        form.Type = pikepdf.Name.XObject
        form.Subtype = pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 0, 100, 100])
        form.Resources = page.obj.Resources
        page.obj.Resources.XObject = pikepdf.Dictionary(Fm=form)
        page.obj.Contents = pdf.make_stream(b'/P <</MCID 0>> BDC /Fm Do EMC')
        pdf.Root.StructTreeRoot.K = pikepdf.Array([pdf.Root.StructTreeRoot.K[0]])
        pdf.save(nested)
    sequence = tagged_sequence(nested)
    assert len(sequence) == 1 and sequence[0]['mcid'] == 0
    assert sequence[0]['text'] == 'Nested text'


def test_nested_structure_with_text_array_preserves_order(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'nested-structure.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        root = pdf.Root.StructTreeRoot
        old_children = root.K
        section = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Sect,
                                                        P=root, K=old_children))
        for child in old_children:
            child.P = section
        root.K = pikepdf.Array([section])
        pdf.pages[0].obj.Contents = pdf.make_stream(
            b'/P <</MCID 0>> BDC BT /F1 12 Tf 72 700 Td [(First) -20 ( paragraph)] TJ ET EMC\n'
            b'/P <</MCID 1>> BDC BT /F1 12 Tf 330 700 Td (Second paragraph) Tj ET EMC')
        pdf.save(path)
    assert [item['text'] for item in tagged_sequence(path)] == ['First paragraph', 'Second paragraph']


def test_tagged_replacement_text_and_image_are_resolved(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'replacement-and-image.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        image = pdf.make_stream(bytes([0, 0, 0]))
        image.Type = pikepdf.Name.XObject
        image.Subtype = pikepdf.Name.Image
        image.Width = image.Height = 1
        image.ColorSpace = pikepdf.Name.DeviceRGB
        image.BitsPerComponent = 8
        page.obj.Resources.XObject = pikepdf.Dictionary(Im=image)
        page.obj.Contents = pdf.make_stream(
            b'/P <</MCID 0 /ActualText (Replacement)>> BDC BT /F1 12 Tf 72 700 Td (Original) Tj ET EMC\n'
            b'/P <</MCID 1>> BDC /Im Do EMC')
        pdf.save(path)
    blocks = tagged_sequence(path)
    assert [(x['mcid'], x['kind']) for x in blocks] == [(0, 'text'), (1, 'image')]
    assert blocks[0]['text'] == 'Replacement'
    assert len(blocks[1]['text']) == 64


def test_structure_actualtext_replaces_child_content(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'structure-actual.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.Root.StructTreeRoot.K[0].ActualText = pikepdf.String('Accessible replacement')
        pdf.save(path)
    blocks = tagged_sequence(path)
    assert blocks[0]['text'] == 'Accessible replacement'
    assert blocks[1]['text'] == 'Second paragraph'


def test_empty_marked_content_is_not_an_unresolved_block(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'empty-block.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(
            b'/P <</MCID 0>> BDC EMC\n/P <</MCID 1>> BDC BT /F1 12 Tf 330 700 Td (Second paragraph) Tj ET EMC')
        pdf.save(path)
    blocks = tagged_sequence(path)
    assert [(block['page'], block['mcid']) for block in blocks] == [(1, 1)]


def test_tagged_form_stream_explicit_mcr_resolves(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'tagged-form.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        form = pdf.make_stream(b'/P <</MCID 0>> BDC BT /F1 12 Tf 0 0 Td (Form paragraph) Tj ET EMC')
        form.Type = pikepdf.Name.XObject
        form.Subtype = pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 0, 100, 100])
        form.Resources = page.obj.Resources
        page.obj.Resources.XObject = pikepdf.Dictionary(Fm=form)
        page.obj.Contents = pdf.make_stream(b'/Fm Do')
        root = pdf.Root.StructTreeRoot
        element = root.K[0]
        element.K = pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=page.obj, Stm=form, MCID=0)
        root.K = pikepdf.Array([element])
        pdf.save(path)
    blocks = tagged_sequence(path)
    assert len(blocks) == 1 and blocks[0]['text'] == 'Form paragraph'
    assert blocks[0]['page'] == 1 and blocks[0]['mcid'] == 0 and len(blocks[0]['stream']) == 2


def test_reused_tagged_form_on_same_page_is_unresolved(tmp_path):
    import pikepdf
    import pytest
    generate(tmp_path)
    path = tmp_path / 'reused-tagged-form.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        form = pdf.make_stream(b'/P <</MCID 0>> BDC BT /F1 12 Tf 0 0 Td (Repeated) Tj ET EMC')
        form.Type = pikepdf.Name.XObject
        form.Subtype = pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 0, 100, 100])
        form.Resources = page.obj.Resources
        page.obj.Resources.XObject = pikepdf.Dictionary(Fm=form)
        page.obj.Contents = pdf.make_stream(b'/Fm Do /Fm Do')
        pdf.save(path)
    with pytest.raises(ValueError, match='repeated marked content'):
        tagged_sequence(path)


def test_cyclic_form_stream_reference_fails_closed(tmp_path):
    import pikepdf
    import pytest
    generate(tmp_path)
    path = tmp_path / 'cyclic-form.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        form = pdf.make_stream(b'/Self Do')
        form.Type = pikepdf.Name.XObject
        form.Subtype = pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 0, 100, 100])
        form.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Self=form))
        page.obj.Resources.XObject = pikepdf.Dictionary(Fm=form)
        page.obj.Contents = pdf.make_stream(b'/Fm Do')
        pdf.save(path)
    with pytest.raises(ValueError, match='cyclic or direct form content'):
        tagged_sequence(path)
