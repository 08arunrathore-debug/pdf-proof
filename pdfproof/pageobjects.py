"""Bounded PDFium object traversal and form-relative coordinate conversion."""
import pypdfium2.raw as raw

MAX_DEPTH = 8
MAX_OBJECTS = 10000


def objects(page, *, textpage=None):
    for index, obj in enumerate(page.get_objects(max_depth=MAX_DEPTH, textpage=textpage)):
        if index >= MAX_OBJECTS:
            raise ValueError('page object limit')
        if obj.type == raw.FPDF_PAGEOBJ_FORM and obj.level >= MAX_DEPTH - 1:
            raise ValueError('page form depth limit')
        yield obj


def page_bounds(obj):
    bounds = obj.get_bounds()
    parent = obj.container
    for _ in range(MAX_DEPTH):
        if parent is None:
            return bounds
        bounds = parent.get_matrix().on_rect(*bounds)
        parent = parent.container
    raise ValueError('page form depth limit')


def has_clip(obj):
    for _ in range(MAX_DEPTH + 1):
        if obj is None:
            return False
        clip = raw.FPDFPageObj_GetClipPath(obj.raw)
        if clip and raw.FPDFClipPath_CountPaths(clip) > 0:
            return True
        obj = obj.container
    raise ValueError('page form depth limit')
