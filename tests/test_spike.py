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
