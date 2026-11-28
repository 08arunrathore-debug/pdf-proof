import hashlib
from pdfproof.integrity import unchanged


def test_unchanged_checks_content_missing_and_size_limit(tmp_path):
    path = tmp_path / 'document.pdf'
    path.write_bytes(b'original')
    digest = hashlib.sha256(b'original').hexdigest()
    assert unchanged(path, digest)
    assert not unchanged(path, digest, max_bytes=2)
    path.write_bytes(b'modified')
    assert not unchanged(path, digest)
    path.unlink()
    assert not unchanged(path, digest)
