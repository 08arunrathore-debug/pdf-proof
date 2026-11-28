"""Check that the scanned file still matches the fingerprint used in the report."""
import hashlib


def unchanged(path, expected, *, max_bytes=100 * 1024 * 1024):
    try:
        if path.stat().st_size > max_bytes:
            return False
        digest = hashlib.sha256()
        total = 0
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                total += len(chunk)
                if total > max_bytes:
                    return False
                digest.update(chunk)
        return digest.hexdigest() == expected
    except OSError:
        return False
