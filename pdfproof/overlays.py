"""Bounded painted-path observations checked against local rendered pixels."""
import ctypes
import math
import pypdfium2.raw as raw
from PIL import ImageChops

from .geometry import normalized_bbox
from .pageobjects import objects, page_bounds


def rendered_change(page, obj, target, text_objects):
    """Measure hidden glyph pixels in a matched region; restore all memory state."""
    width, height = page.get_size()
    scale = min(1, 1200 / max(width, height))
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError('invalid render size')
    def snapshot():
        bitmap = page.render(scale=scale)
        try:
            return bitmap.to_pil().convert('RGB')
        finally:
            bitmap.close()
    active = ctypes.c_int()
    if not raw.FPDFPageObj_GetIsActive(obj.raw, ctypes.byref(active)) or not active.value:
        raise ValueError('unresolved object state')
    disabled_text = []
    before = snapshot()
    if not raw.FPDFPageObj_SetIsActive(obj.raw, False):
        raise ValueError('unresolved object state')
    try:
        without_path = snapshot()
        for text_obj in text_objects:
            state = ctypes.c_int()
            if not raw.FPDFPageObj_GetIsActive(text_obj.raw, ctypes.byref(state)) or not state.value:
                raise ValueError('unresolved text state')
            if not raw.FPDFPageObj_SetIsActive(text_obj.raw, False):
                raise ValueError('unresolved text state')
            disabled_text.append(text_obj)
        without_both = snapshot()
        if not raw.FPDFPageObj_SetIsActive(obj.raw, True):
            raise ValueError('unresolved object state')
        without_text = snapshot()
    finally:
        restored = raw.FPDFPageObj_SetIsActive(obj.raw, active.value)
        for text_obj in disabled_text:
            restored = raw.FPDFPageObj_SetIsActive(text_obj.raw, True) and restored
        if not restored:
            raise RuntimeError('unresolved object state restoration')
    box = (max(0, math.floor(target[0] * before.width)),
           max(0, math.floor(target[1] * before.height)),
           min(before.width, math.ceil(target[2] * before.width)),
           min(before.height, math.ceil(target[3] * before.height)))
    glyphs = ImageChops.difference(without_path.crop(box), without_both.crop(box)).convert('L')
    visible = ImageChops.difference(before.crop(box), without_text.crop(box)).convert('L')
    glyph_mask = glyphs.point(lambda value: 255 if value > 4 else 0)
    visible_mask = visible.point(lambda value: 255 if value > 4 else 0)
    hidden = ImageChops.multiply(glyph_mask, ImageChops.invert(visible_mask))
    total = glyph_mask.histogram()[255]
    suppressed = hidden.histogram()[255]
    if not total or not suppressed:
        return None
    return {'reference_glyph_pixels': total, 'suppressed_glyph_pixels': suppressed,
            'suppressed_fraction': round(suppressed / total, 4),
            'method': 'four_state_local_render', 'maximum_dimension': 1200}



def overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def opaque_filled(obj):
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    rgba = [ctypes.c_uint() for _ in range(4)]
    if not raw.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(fill), ctypes.byref(stroke)) or fill.value == raw.FPDF_FILLMODE_NONE:
        return False
    if not raw.FPDFPageObj_GetFillColor(obj.raw, *(ctypes.byref(v) for v in rgba)):
        return False
    return rgba[3].value == 255


def rectangle(obj):
    if not opaque_filled(obj):
        return False
    if raw.FPDFPath_CountSegments(obj.raw) != 5:
        return False
    points = []
    for i in range(5):
        segment = raw.FPDFPath_GetPathSegment(obj.raw, i)
        if not segment or raw.FPDFPathSegment_GetType(segment) != (raw.FPDF_SEGMENT_MOVETO if i == 0 else raw.FPDF_SEGMENT_LINETO):
            return False
        x, y = ctypes.c_float(), ctypes.c_float()
        if not raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y)):
            return False
        points.append((x.value, y.value))
    xs, ys = {p[0] for p in points}, {p[1] for p in points}
    return (points[0] == points[-1] and len(xs) == len(ys) == 2
            and set(points[:-1]) == {(x, y) for x in xs for y in ys}
            and all((a[0] == b[0]) != (a[1] == b[1]) for a, b in zip(points, points[1:])))


def observe(page, page_findings, page_number):
    """Report renderer-observed suppression; general document coverage remains limited."""
    matches = [(f['term_index'], box) for f in page_findings
               if f.get('source') == 'page_text' and f.get('match_mode') in ('exact', 'normalized')
               for box in (f.get('bounds') or [])]
    if not matches:
        return []
    prior_text, output = [], []
    rendered = 0
    for obj in objects(page):
        try:
            if obj.type == raw.FPDF_PAGEOBJ_TEXT:
                prior_text.append((normalized_bbox(page_bounds(obj), page.get_bbox(), page.get_rotation()), obj))
            elif obj.type == raw.FPDF_PAGEOBJ_PATH and opaque_filled(obj):
                box = normalized_bbox(page_bounds(obj), page.get_bbox(), page.get_rotation())
                rectangular = rectangle(obj)
                for term_index, target in matches:
                    if overlap(box, target) and any(overlap(text, target) for text, _ in prior_text):
                        rendered += 1
                        if rendered > 20:
                            raise RuntimeError('overlay render limit')
                        evidence = rendered_change(page, obj, target, [text_obj for text_box, text_obj in prior_text if overlap(text_box, target)])
                        if evidence is None:
                            continue
                        output.append({'module': 'privacy', 'rule_id': 'PRIV-OVERLAY-001' if rectangular else 'PRIV-OVERLAY-002',
                                       'result_type': 'review', 'severity': 'high', 'source': 'page_graphics',
                                       'page': page_number, 'term_index': term_index, 'bounds': [box],
                                       'rendered_pixel_change': True, 'rendered_occlusion': evidence,
                                       'description': ('A later opaque filled rectangle suppresses rendered glyph pixels in a region containing a supplied term.' if rectangular else
                                                       'A later filled path suppresses rendered glyph pixels in a matched region; the painted shape may not overlap every matched glyph.'),
                                       'action': 'Review whether text remains recoverable and whether the rectangle obscures it.'})
        except ValueError:
            # Off-page or degenerate objects do not establish an overlap.
            continue
    return output
