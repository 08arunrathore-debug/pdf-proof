"""Exercise phase-one reading order on a two-column page and sidebar."""

import json
import subprocess
import sys

import pikepdf
import pypdfium2 as pdfium

from spike.inspect import tagged_sequence


def _make_columns(path):
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                           BaseFont=pikepdf.Name.Helvetica))))
    # Paint in row order, which is different from the chosen tagged order.
    page.obj.Contents = pdf.make_stream(b'\n'.join([
        b'/P <</MCID 0>> BDC BT /F1 12 Tf 50 700 Td (Left first) Tj ET EMC',
        b'/P <</MCID 2>> BDC BT /F1 12 Tf 280 700 Td (Right first) Tj ET EMC',
        b'/P <</MCID 1>> BDC BT /F1 12 Tf 50 670 Td (Left second) Tj ET EMC',
        b'/P <</MCID 3>> BDC BT /F1 12 Tf 280 670 Td (Right second) Tj ET EMC',
        b'/P <</MCID 4>> BDC BT /F1 12 Tf 460 700 Td (Sidebar) Tj ET EMC',
    ]))
    page.obj.StructParents = 0
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    elements = [pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=root, Pg=page.obj, K=mcid,
    )) for mcid in range(5)]
    root.K = pikepdf.Array(elements)
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Array(elements)])))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    pdf.close()


def _render(path):
    document = pdfium.PdfDocument(path)
    page = document[0]
    bitmap = page.render()
    try:
        return bytes(bitmap.buffer)
    finally:
        bitmap.close()
        page.close()
        document.close()


def _check(candidate, baseline, report):
    result = subprocess.run(
        [sys.executable, '-m', 'pdfproof.cli', 'check', str(candidate), '--checks', 'accessibility',
         '--baseline', str(baseline), '--out', str(report)],
        capture_output=True, check=False,
    )
    assert result.returncode == 2  # The general accessibility check remains partial.
    text = report.read_text(encoding='utf-8')
    for block in ('Left first', 'Left second', 'Right first', 'Right second', 'Sidebar'):
        assert block not in text
    return json.loads(text)['documents'][0]


def test_multicolumn_sidebar_tag_order_and_localized_swap(tmp_path):
    baseline = tmp_path / 'approved-columns.pdf'
    candidate = tmp_path / 'swapped-columns.pdf'
    report = tmp_path / 'report.json'
    _make_columns(baseline)
    with pikepdf.open(baseline) as pdf:
        tags = list(pdf.Root.StructTreeRoot.K)
        pdf.Root.StructTreeRoot.K = pikepdf.Array([tags[0], tags[2], tags[1], tags[3], tags[4]])
        pdf.save(candidate)

    assert _render(baseline) == _render(candidate)
    assert [block['text'] for block in tagged_sequence(baseline)] == [
        'Left first', 'Left second', 'Right first', 'Right second', 'Sidebar',
    ]
    assert [block['text'] for block in tagged_sequence(candidate)] == [
        'Left first', 'Right first', 'Left second', 'Right second', 'Sidebar',
    ]

    unchanged = _check(baseline, baseline, report)
    assert unchanged['reading_order']['status'] == 'compared'
    assert not any(f['rule_id'] == 'A11Y-ORDER-001' for f in unchanged['findings'])

    changed = _check(candidate, baseline, report)
    assert changed['reading_order']['status'] == 'compared'
    assert changed['reading_order']['sequence'] == [{'page': 1, 'mcid': n} for n in (0, 2, 1, 3, 4)]
    finding = next(f for f in changed['findings'] if f['rule_id'] == 'A11Y-ORDER-001')
    assert finding['result_type'] == 'review'
    assert finding['classification'] == 'order_changed'
    refs = [ref for change in finding['changes'] for ref in change['before'] + change['after']]
    assert refs and all(ref['page'] == 1 and ref['mcid'] in (1, 2) for ref in refs)
