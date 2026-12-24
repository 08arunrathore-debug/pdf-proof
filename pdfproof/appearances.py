"""Inspect native text in detached annotation appearances, without page bounds.

Only an in-memory, single-page copy is opened by PDFium. No form environment,
JavaScript action, embedded payload or external reference is executed.
"""
from io import BytesIO
import math
import unicodedata

import pikepdf
import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .pageobjects import objects

MAX_SERIALIZED = 16 * 1024 * 1024
MAX_TEXT = 1000000


def stream_requirements(stream):
    """Notice invoked content PDFium text extraction may silently omit."""
    issues = set()
    operators = 0
    text_operators = 0

    def walk(obj, inherited, ancestors, depth):
        nonlocal operators, text_operators
        if depth >= 8 or obj.objgen in ancestors:
            raise ValueError('appearance traversal limit')
        resources = obj.get('/Resources', inherited)
        ancestors = ancestors | {obj.objgen}
        for operands, operator in pikepdf.parse_content_stream(obj):
            operators += 1
            if operators > 10000:
                raise ValueError('appearance traversal limit')
            op = str(operator)
            if op in ('Tj', 'TJ', "'", '"'):
                values = list(operands)
                if op == 'TJ' and len(values)==1 and isinstance(values[0],pikepdf.Array):
                    values = list(values[0])
                if any(isinstance(v,pikepdf.String) and bytes(v).strip() for v in values):
                    text_operators += 1
            elif op == 'Tf' and operands:
                font = resources.get('/Font', {}).get(str(operands[0]))
                if not isinstance(font,pikepdf.Dictionary):
                    issues.add('appearance_font_resources_unresolved')
                elif font.get('/Subtype') == pikepdf.Name.Type3:
                    issues.add('appearance_type3_glyph_content_not_inspected')
            elif op == 'Do' and operands:
                child = resources.get('/XObject', {}).get(str(operands[0]))
                if not isinstance(child,pikepdf.Stream):
                    issues.add('appearance_xobject_reference_unresolved')
                elif child.get('/Subtype') == pikepdf.Name.Form:
                    walk(child, resources, ancestors, depth+1)
                elif child.get('/Subtype') == pikepdf.Name.Image:
                    issues.add('appearance_image_content_not_inspected')
                else:
                    issues.add('appearance_xobject_type_not_supported')
            elif op == 'INLINE IMAGE':
                issues.add('appearance_image_content_not_inspected')
            elif op == 'gs' and operands:
                state = resources.get('/ExtGState', {}).get(str(operands[0]), {})
                if state.get('/SMask') not in (None, pikepdf.Name('/None')):
                    issues.add('appearance_soft_mask_content_not_inspected')
            elif op in ('SCN','scn'):
                patterns = resources.get('/Pattern', {})
                if any(isinstance(v,pikepdf.Name) and str(v) in patterns for v in operands):
                    issues.add('appearance_pattern_content_not_inspected')
    walk(stream, {}, set(), 0)
    return issues, text_operators


class BoundedBuffer(BytesIO):
    def write(self, data):
        if self.tell() + len(data) > MAX_SERIALIZED:
            raise ValueError('appearance serialization limit')
        return super().write(data)


def native_appearance(stream):
    """Return text and observed limitations; extracted text has no visible bbox.

    Image-bearing and undecodable appearances can retain native findings while
    remaining partial. Drawing visibility and all appearance states are not
    certified by text extraction.
    """
    limitations, text_operators = stream_requirements(stream)
    box = tuple(float(v) for v in stream.get('/BBox', []))
    if (len(box) != 4 or not all(math.isfinite(v) for v in box)
            or not 0 < box[2] - box[0] <= 14400 or not 0 < box[3] - box[1] <= 14400):
        raise ValueError('invalid appearance bounds')
    with pikepdf.Pdf.new() as isolated:
        page = isolated.add_blank_page(page_size=(box[2] - box[0], box[3] - box[1]))
        page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(
            Appearance=isolated.copy_foreign(stream)))
        page.obj.Contents = isolated.make_stream(b'q /Appearance Do Q')
        with BoundedBuffer() as data:
            isolated.save(data)
            with pdfium.PdfDocument(data.getvalue()) as document:
                parsed_page = document[0]
                try:
                    text_page = parsed_page.get_textpage()
                    try:
                        if text_page.count_chars() > MAX_TEXT:
                            raise ValueError('appearance text limit')
                        text = text_page.get_text_range()
                        if text_operators and not text.strip():
                            limitations.add('appearance_text_mapping_unresolved')
                        if any(unicodedata.bidirectional(char) in ('R', 'AL') for char in text):
                            limitations.add('bidirectional_text_mapping_not_verified')
                        for obj in objects(parsed_page, textpage=text_page):
                            if obj.type == raw.FPDF_PAGEOBJ_IMAGE:
                                limitations.add('appearance_image_content_not_inspected')
                            elif obj.type == raw.FPDF_PAGEOBJ_TEXT:
                                try:
                                    value = obj.extract()
                                except Exception:
                                    limitations.add('appearance_text_mapping_unresolved')
                                    continue
                                if not value or '\ufffd' in value or value not in text:
                                    limitations.add('appearance_text_mapping_unresolved')
                        if '\ufffd' in text:
                            limitations.add('appearance_text_mapping_unresolved')
                        return text, sorted(limitations)
                    finally:
                        text_page.close()
                finally:
                    parsed_page.close()
