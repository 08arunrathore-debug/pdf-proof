"""Small deterministic controls for the optional resource benchmark."""
import hashlib
import pikepdf

from scripts.resource_benchmark import generate_workloads, percentile95


def test_resource_workloads_are_bounded_labeled_and_valid(tmp_path):
    inputs = tmp_path / 'inputs'
    rows = generate_workloads(inputs, scale=1, image_edge=256)
    assert {row['name'] for row in rows} == {
        'small-native', 'high-page-count', 'table-heavy', 'tagged-two-column', 'image-heavy'}
    assert all(row['pages'] > 0 and row['kind'] for row in rows)
    assert len({row['name'] for row in rows}) == len(rows)
    hashes = {}
    for row in rows:
        path = inputs / row['file']
        with pikepdf.open(path) as pdf:
            assert len(pdf.pages) == row['pages']
            if row['name'] == 'tagged-two-column':
                assert '/StructTreeRoot' in pdf.Root
                assert '/ParentTree' in pdf.Root.StructTreeRoot
        hashes[row['name']] = hashlib.sha256(path.read_bytes()).hexdigest()
    image = next(inputs / row['file'] for row in rows if row['name'] == 'image-heavy')
    assert image.stat().st_size >= 256 * 256 * 3
    assert all(hashlib.sha256((inputs / row['file']).read_bytes()).hexdigest() == hashes[row['name']]
               for row in rows)


def test_percentile_uses_nearest_rank():
    assert percentile95([1, 2, 3, 4, 5]) == 5
    assert percentile95([2, 5]) == 5
