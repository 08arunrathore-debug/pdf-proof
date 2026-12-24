"""Small deterministic controls for the optional resource benchmark."""
import hashlib
import pikepdf
import pytest

from scripts.resource_benchmark import generate_workloads, percentile95, check_report_masking, verify_input_hashes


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

@pytest.mark.parametrize('report_name', ['report.json', 'report.html'])
def test_report_masking_rejects_raw_sentinel_in_either_format(tmp_path, report_name):
    (tmp_path / 'report.json').write_text('{}', encoding='utf-8')
    (tmp_path / 'report.html').write_text('<html>masked</html>', encoding='utf-8')
    check_report_masking(tmp_path, 'PRIVATE-SENTINEL')
    (tmp_path / report_name).write_text('PRIVATE-SENTINEL', encoding='utf-8')
    with pytest.raises(RuntimeError, match='leaked'):
        check_report_masking(tmp_path, 'PRIVATE-SENTINEL')


@pytest.mark.parametrize('changed', ['ocr-image-only.pdf', 'batch/malformed.pdf', 'batch/copied.pdf'])
def test_hash_gate_detects_changes_in_all_generated_inputs(tmp_path, changed):
    hashes = {}
    for name in ('base.pdf', 'ocr-image-only.pdf', 'batch/malformed.pdf', 'batch/copied.pdf'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    verify_input_hashes(tmp_path, hashes)
    (tmp_path / changed).write_bytes(b'changed')
    with pytest.raises(RuntimeError, match='changed'):
        verify_input_hashes(tmp_path, hashes)


def test_hash_gate_rejects_untracked_generated_pdf(tmp_path):
    (tmp_path / 'new.pdf').write_bytes(b'new')
    with pytest.raises(RuntimeError, match='inventory changed'):
        verify_input_hashes(tmp_path, {})
