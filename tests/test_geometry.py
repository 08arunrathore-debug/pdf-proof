import pytest

from spike.geometry import normalized_bbox


@pytest.mark.parametrize(('rotation', 'expected'), [
    (0, [0.1, 0.6, 0.3, 0.8]),
    (90, [0.2, 0.1, 0.4, 0.3]),
    (180, [0.7, 0.2, 0.9, 0.4]),
    (270, [0.6, 0.7, 0.8, 0.9]),
])
def test_crop_and_rotation(rotation, expected):
    assert normalized_bbox((20, 60, 40, 100), (10, 20, 110, 220), rotation) == pytest.approx(expected)


def test_clip_and_reject_invalid():
    assert normalized_bbox((0, 0, 30, 60), (10, 20, 110, 220), 0) == pytest.approx([0, 0.8, 0.2, 1])
    with pytest.raises(ValueError):
        normalized_bbox((0, 0, 5, 5), (10, 20, 110, 220), 0)
    with pytest.raises(ValueError):
        normalized_bbox((20, 60, 40, 100), (10, 20, 110, 220), 45)

@pytest.mark.parametrize('rotation', [0, 90, 180, 270])
def test_transform_against_rendered_cropped_page(tmp_path, rotation):
    import pikepdf
    import pypdfium2 as pdfium

    path = tmp_path / 'page.pdf'
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(120, 240))
    page.obj.CropBox = pikepdf.Array([10, 20, 110, 220])
    page.obj.Rotate = rotation
    page.obj.Contents = pdf.make_stream(b'1 0 0 rg 20 60 20 40 re f')
    pdf.save(path)
    pdf.close()
    document = pdfium.PdfDocument(path)
    rendered_page = document[0]
    bitmap = rendered_page.render(scale=2)
    image = bitmap.to_pil().convert('RGB')
    red = [(x, y) for y in range(image.height) for x in range(image.width)
           if image.getpixel((x, y)) == (255, 0, 0)]
    assert red
    measured = [min(x for x, y in red) / image.width,
                min(y for x, y in red) / image.height,
                (max(x for x, y in red) + 1) / image.width,
                (max(y for x, y in red) + 1) / image.height]
    assert measured == pytest.approx(normalized_bbox((20, 60, 40, 100), (10, 20, 110, 220), rotation), abs=0.005)
    bitmap.close()
    rendered_page.close()
    document.close()
