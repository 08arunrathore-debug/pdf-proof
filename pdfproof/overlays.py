"""Top-level painted-path observations for human review."""
import ctypes
import pypdfium2.raw as raw

from .geometry import normalized_bbox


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
    """Report possible overlaps; clipping, blend modes, and visibility are unresolved."""
    matches = [(f['term_index'], box) for f in page_findings
               if f.get('source') == 'page_text' and f.get('match_mode') in ('exact', 'normalized')
               for box in (f.get('bounds') or [])]
    if not matches:
        return []
    prior_text, output = [], []
    for index, obj in enumerate(page.get_objects(max_depth=1)):
        if index >= 10000:
            raise ValueError('page object limit')
        try:
            if obj.type == raw.FPDF_PAGEOBJ_TEXT:
                prior_text.append(normalized_bbox(obj.get_bounds(), page.get_bbox(), page.get_rotation()))
            elif obj.type == raw.FPDF_PAGEOBJ_PATH and opaque_filled(obj):
                box = normalized_bbox(obj.get_bounds(), page.get_bbox(), page.get_rotation())
                rectangular = rectangle(obj)
                for term_index, target in matches:
                    if overlap(box, target) and any(overlap(text, target) for text in prior_text):
                        output.append({'module': 'privacy', 'rule_id': 'PRIV-OVERLAY-001' if rectangular else 'PRIV-OVERLAY-002',
                                       'result_type': 'review', 'severity': 'high', 'source': 'page_graphics',
                                       'page': page_number, 'term_index': term_index, 'bounds': [box],
                                       'description': ('A later opaque filled rectangle overlaps text containing a supplied term.' if rectangular else
                                                       'The bounding box of a later opaque filled path overlaps text containing a supplied term; the painted shape may not overlap it.'),
                                       'action': 'Review whether text remains recoverable and whether the rectangle obscures it.'})
        except ValueError:
            # Off-page or degenerate objects do not establish an overlap.
            continue
    return output
