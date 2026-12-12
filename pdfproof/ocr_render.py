"""Isolated local PDFium renderer for one OCR page; never modifies the PDF."""
import sys
from pathlib import Path
import pypdfium2 as pdfium


def render(source, page_number, destination):
    with pdfium.PdfDocument(source) as pdf:
        if not 1 <= page_number <= len(pdf):
            raise ValueError('invalid page')
        page = pdf[page_number - 1]
        try:
            width, height = page.get_size()
            if width <= 0 or height <= 0:
                raise ValueError('invalid page size')
            bitmap = page.render(scale=min(4, 2400 / max(width, height)), grayscale=True)
            try:
                bitmap.to_pil().convert('L').save(destination, format='PPM')
            finally:
                bitmap.close()
        finally:
            page.close()


if __name__ == '__main__':
    try:
        render(Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]))
    except Exception:
        # PDF text, input paths and native error messages must not reach logs.
        raise SystemExit(2) from None
