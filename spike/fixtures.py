"""Generate deliberately small tagged PDFs for the feasibility spike."""
from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name

SECRET = "SYNTHETIC-ID-4826"


def make_fixture(path: Path, *, swapped: bool = False, covered: bool = False) -> None:
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    page.obj.Resources = Dictionary(Font=Dictionary(F1=pdf.make_indirect(Dictionary(
        Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))))
    lines = [
        b'/P <</MCID 0>> BDC BT /F1 12 Tf 72 700 Td (First paragraph) Tj ET EMC',
        b'/P <</MCID 1>> BDC BT /F1 12 Tf 330 700 Td (Second paragraph) Tj ET EMC',
    ]
    if covered:
        lines += [f'BT /F1 12 Tf 72 640 Td ({SECRET}) Tj ET'.encode(),
                  b'0 0 0 rg 70 635 150 18 re f']
    page.obj.Contents = pdf.make_stream(b'\n'.join(lines))
    page.obj.StructParents = 0
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    elements = []
    for mcid in (0, 1):
        elements.append(pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P,
                                                      P=root, Pg=page.obj, K=mcid)))
    root.K = Array([elements[1], elements[0]] if swapped else elements)
    root.ParentTree = pdf.make_indirect(Dictionary(Nums=Array([0, Array(elements)])))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    pdf.close()


def generate(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    make_fixture(directory / 'approved.pdf')
    make_fixture(directory / 'order-swapped.pdf', swapped=True)
    make_fixture(directory / 'defective.pdf', swapped=True, covered=True)
    make_fixture(directory / 'corrected.pdf')


if __name__ == '__main__':
    generate(Path('fixtures'))
