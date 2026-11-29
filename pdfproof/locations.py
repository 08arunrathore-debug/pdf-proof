"""Optional locations for exact PDFium matches."""
import pypdfium2.raw as raw

from .geometry import normalized_bbox


def visible_page_bounds(page, boxes):
    """Reject geometrically clipped glyphs; visibility from clipping is not proven."""
    boxes = [box for box in boxes if box[0] < box[2] and box[1] < box[3]]
    if not boxes:
        return None
    bounds = (min(b[0] for b in boxes), min(b[1] for b in boxes),
              max(b[2] for b in boxes), max(b[3] for b in boxes))
    left, bottom, right, top = page.get_bbox()
    if bounds[0] < left or bounds[1] < bottom or bounds[2] > right or bounds[3] > top:
        return None
    # Character geometry alone does not establish visible text. Reject matches
    # overlapping invisible, clip-only, or explicitly clipped text objects.
    # Forms are not mapped reliably here and are treated as unresolved.
    found = False
    for i, obj in enumerate(page.get_objects(max_depth=1)):
        if i >= 10000 or obj.type == raw.FPDF_PAGEOBJ_FORM:
            return None
        if obj.type != raw.FPDF_PAGEOBJ_TEXT:
            continue
        box = obj.get_bounds()
        intersects = max(box[0], bounds[0]) < min(box[2], bounds[2]) and max(box[1], bounds[1]) < min(box[3], bounds[3])
        if not intersects:
            continue
        found = True
        mode = raw.FPDFTextObj_GetTextRenderMode(obj.raw)
        clip = raw.FPDFPageObj_GetClipPath(obj.raw)
        if mode in (raw.FPDF_TEXTRENDERMODE_INVISIBLE, raw.FPDF_TEXTRENDERMODE_CLIP,
                    raw.FPDF_TEXTRENDERMODE_UNKNOWN) or (clip and raw.FPDFClipPath_CountPaths(clip) > 0):
            return None
    if not found:
        return None
    try:
        return normalized_bbox(bounds, (left, bottom, right, top), page.get_rotation())
    except ValueError:
        return None


def exact_locations(page, text_page, term, expected_count, *, max_locations=100):
    """Return normalized bounds only if PDFium search agrees with extracted text.

    None means locations are unavailable or incomplete. No matched text is returned.
    """
    if expected_count > max_locations:
        return None
    locations = []
    search = text_page.search(term, match_case=True)
    try:
        while (match := search.get_next()) is not None:
            start, count = match
            if count <= 0 or len(locations) >= max_locations:
                return None
            boxes = [text_page.get_charbox(i) for i in range(start, start + count)]
            location = visible_page_bounds(page, boxes)
            if location is None:
                return None
            locations.append(location)
    finally:
        search.close()
    return locations if len(locations) == expected_count else None


def normalized_locations(page, text_page, text, term, mapping, expected_count, *, max_locations=100):
    """Map normalized matches back to source ranges when character indexing agrees."""
    from .matching import normalize

    if mapping is None or expected_count > max_locations or text_page.count_chars() != len(text):
        return None
    normalized, spans = mapping
    target = normalize(term)
    locations = []
    offset = 0
    while target:
        pos = normalized.find(target, offset)
        if pos < 0:
            break
        if len(locations) >= max_locations:
            return None
        start, end = spans[pos][0], spans[pos + len(target) - 1][1]
        boxes = []
        for i in range(start, end):
            if text_page.get_text_range(i, 1) != text[i]:
                return None
            box = text_page.get_charbox(i)
            if box[0] < box[2] and box[1] < box[3]:
                boxes.append(box)
        if not boxes:
            return None
        location = visible_page_bounds(page, boxes)
        if location is None:
            return None
        locations.append(location)
        offset = pos + len(target)
    return locations if len(locations) == expected_count else None
