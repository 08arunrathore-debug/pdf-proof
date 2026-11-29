from pdfproof.locations import visible_page_bounds


class Page:
    def get_bbox(self): return (10, 20, 110, 220)
    def get_rotation(self): return 0


def test_clipped_and_offpage_bounds_are_not_reported():
    page = Page()
    assert visible_page_bounds(page, [(5, 50, 20, 60)]) is None
    assert visible_page_bounds(page, [(120, 50, 130, 60)]) is None
    assert visible_page_bounds(page, [(0, 0, 0, 0)]) is None
