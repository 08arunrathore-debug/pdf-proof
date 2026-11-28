"""Optional locations for exact PDFium matches."""
from .geometry import normalized_bbox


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
            bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                    max(b[2] for b in boxes), max(b[3] for b in boxes))
            try:
                locations.append(normalized_bbox(bbox, page.get_bbox(), page.get_rotation()))
            except ValueError:
                return None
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
        bounds = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                  max(b[2] for b in boxes), max(b[3] for b in boxes))
        try:
            locations.append(normalized_bbox(bounds, page.get_bbox(), page.get_rotation()))
        except ValueError:
            return None
        offset = pos + len(target)
    return locations if len(locations) == expected_count else None
