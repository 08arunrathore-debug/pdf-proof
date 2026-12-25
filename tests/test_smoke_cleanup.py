"""Synthetic Windows-lock controls; no Windows lock timing is assumed."""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from scripts.smoke_cleanup import cleanup_smoke_directory, smoke_directory, WINDOWS_LOCK_RETRY_DELAYS


def lock_error(winerror):
    error = PermissionError('synthetic lock')
    error.winerror = winerror
    return error


class TestSmokeCleanup(unittest.TestCase):
    @patch('scripts.smoke_cleanup.time.sleep')
    @patch('scripts.smoke_cleanup.os.path.lexists', return_value=False)
    def test_transient_windows_lock_requires_actual_removal(self, exists, sleep):
        directory = Mock(name='directory')
        directory.name = 'synthetic-wheel'
        directory.cleanup.side_effect = [lock_error(5), lock_error(32), None]
        cleanup_smoke_directory(directory, windows=True)
        self.assertEqual(directory.cleanup.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.1, 0.25])
        exists.assert_called_once_with(directory.name)

    @patch('scripts.smoke_cleanup.time.sleep')
    def test_persistent_windows_lock_propagates_after_bounded_retries(self, sleep):
        directory = Mock(name='directory')
        error = lock_error(5)
        directory.cleanup.side_effect = error
        with self.assertRaises(PermissionError) as raised:
            cleanup_smoke_directory(directory, windows=True)
        self.assertIs(raised.exception, error)
        self.assertEqual(directory.cleanup.call_count, len(WINDOWS_LOCK_RETRY_DELAYS) + 1)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], list(WINDOWS_LOCK_RETRY_DELAYS))

    @patch('scripts.smoke_cleanup.time.sleep')
    def test_non_windows_or_other_error_fails_immediately(self, sleep):
        for windows, error in ((False, lock_error(5)), (True, lock_error(3)), (True, OSError('other failure'))):
            with self.subTest(windows=windows, error=error):
                directory = Mock(name='directory')
                directory.cleanup.side_effect = error
                with self.assertRaises(type(error)) as raised:
                    cleanup_smoke_directory(directory, windows=windows)
                self.assertIs(raised.exception, error)
                directory.cleanup.assert_called_once()
        sleep.assert_not_called()

    @patch('scripts.smoke_cleanup.os.path.lexists', return_value=True)
    def test_cleanup_return_with_retained_path_is_not_success(self, exists):
        directory = Mock(name='directory')
        directory.name = 'synthetic-wheel'
        with self.assertRaisesRegex(RuntimeError, 'not removed'):
            cleanup_smoke_directory(directory, windows=True)
        directory.cleanup.assert_called_once()
        exists.assert_called_once_with(directory.name)

    def test_actual_directory_removed_when_body_raises(self):
        with self.assertRaisesRegex(ValueError, 'synthetic failure'):
            with smoke_directory() as temporary:
                root = Path(temporary)
                (root / 'fixture.txt').write_text('synthetic', encoding='utf-8')
                raise ValueError('synthetic failure')
        self.assertFalse(root.exists())


if __name__ == '__main__':
    unittest.main()
