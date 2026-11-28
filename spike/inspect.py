"""Narrow feasibility probe, not a general tagged-PDF or privacy scanner."""
from pathlib import Path

import pikepdf
import pypdfium2 as pdfium


def locate_term(path: Path, term: str) -> list[dict]:
    """Return PDFium text bounding boxes in unrotated PDF page coordinates."""
    results = []
    pdf = pdfium.PdfDocument(path)
    try:
        for page_number in range(len(pdf)):
            page = pdf[page_number]
            text = page.get_textpage()
            try:
                search = text.search(term, match_case=True)
                try:
                    while (match := search.get_next()) is not None:
                        start, count = match
                        boxes = [text.get_charbox(i) for i in range(start, start + count)]
                        results.append({'page': page_number + 1,
                                        'bbox': [min(b[0] for b in boxes), min(b[1] for b in boxes),
                                                 max(b[2] for b in boxes), max(b[3] for b in boxes)]})
                finally:
                    search.close()
            finally:
                text.close()
                page.close()
    finally:
        pdf.close()
    return results


def tagged_sequence(path: Path) -> list[dict]:
    """Resolve direct page MCIDs with simple Tj text; reject unsupported structures."""
    with pikepdf.open(path) as pdf:
        pages = {page.obj.objgen: i + 1 for i, page in enumerate(pdf.pages)}
        blocks = {}
        for page in pdf.pages:
            current = None
            for operands, operator in pikepdf.parse_content_stream(page):
                op = str(operator)
                if op == 'BDC':
                    if current is not None or len(operands) != 2 or not isinstance(operands[1], pikepdf.Dictionary) or '/MCID' not in operands[1]:
                        raise ValueError('unsupported marked-content nesting or properties')
                    current = int(operands[1].MCID)
                elif op == 'EMC':
                    current = None
                elif op == 'Tj' and current is not None:
                    key = (page.obj.objgen, current)
                    blocks[key] = blocks.get(key, '') + str(operands[0])
                elif op in ('TJ', "'", '"', 'Do') and current is not None:
                    raise ValueError('unsupported text or nested content operator')
        result = []
        root = pdf.Root.get('/StructTreeRoot')
        if root is None:
            raise ValueError('missing structure tree')
        kids = root.get('/K', [])
        if not isinstance(kids, pikepdf.Array):
            kids = [kids]
        for element in kids:
            page = element.get('/Pg')
            mcid = element.get('/K')
            if page is None or not isinstance(mcid, int):
                raise ValueError('unsupported structure element')
            key = (page.objgen, mcid)
            if key not in blocks or page.objgen not in pages:
                raise ValueError('unresolved marked content')
            result.append({'page': pages[page.objgen], 'mcid': mcid, 'text': blocks[key]})
        return result
