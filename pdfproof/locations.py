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
