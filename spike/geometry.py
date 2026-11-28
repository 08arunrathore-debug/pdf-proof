"""Convert PDF user-space rectangles to normalized, displayed page coordinates."""


def normalized_bbox(bbox, crop_box, rotation):
    """Map a PDF rectangle to top-left-origin displayed coordinates in [0, 1].

    Coordinates outside the crop box are clipped. PDF rotations are clockwise.
    Reject degenerate boxes and unsupported rotations instead of guessing.
    """
    x0, y0, x1, y1 = crop_box
    left, bottom, right, top = bbox
    if x1 <= x0 or y1 <= y0 or right <= left or top <= bottom:
        raise ValueError('degenerate rectangle')
    if rotation not in (0, 90, 180, 270):
        raise ValueError('unsupported rotation')
    left, bottom = max(left, x0), max(bottom, y0)
    right, top = min(right, x1), min(top, y1)
    if left >= right or bottom >= top:
        raise ValueError('rectangle outside crop box')
    width, height = x1 - x0, y1 - y0

    def point(x, y):
        if rotation == 0:
            return (x - x0) / width, (y1 - y) / height
        if rotation == 90:
            return (y - y0) / height, (x - x0) / width
        if rotation == 180:
            return (x1 - x) / width, (y - y0) / height
        return (y1 - y) / height, (x1 - x) / width

    points = [point(x, y) for x in (left, right) for y in (bottom, top)]
    return [min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points)]
