"""Bounded cleanup for the synthetic installed-wheel smoke environment."""
from contextlib import contextmanager
import os
import tempfile
import time

WINDOWS_LOCK_RETRY_DELAYS = (0.1, 0.25, 0.5, 1.0, 2.0)


def cleanup_smoke_directory(directory, *, windows):
    """Retry only Windows access/sharing locks; never accept retained files."""
    delays = WINDOWS_LOCK_RETRY_DELAYS if windows else ()
    for delay in (*delays, None):
        try:
            directory.cleanup()
        except PermissionError as error:
            if delay is None or getattr(error, 'winerror', None) not in (5, 32):
                raise
            time.sleep(delay)
        else:
            if os.path.lexists(directory.name):
                raise RuntimeError('Synthetic smoke directory was not removed')
            return


@contextmanager
def smoke_directory():
    directory = tempfile.TemporaryDirectory(prefix='pdfproof-wheel-')
    try:
        yield directory.name
    finally:
        cleanup_smoke_directory(directory, windows=os.name == 'nt')
