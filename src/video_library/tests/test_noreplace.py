import errno
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.noreplace import rename

SRC = 'video_library.noreplace'


class RenameTests(TestCase):
    """Unit tests for video_library.noreplace.rename."""

    @patch(f'{SRC}.CDLL', autospec=True)
    def test_without_renameat2(t, cdll: Mock) -> None:
        cdll.return_value = object()

        with t.assertRaises(OSError) as caught:
            rename(Path('old'), Path('new'))

        t.assertEqual(caught.exception.errno, errno.ENOSYS)
        t.assertEqual(caught.exception.filename, 'old')
        t.assertEqual(caught.exception.filename2, 'new')
