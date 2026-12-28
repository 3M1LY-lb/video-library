import errno
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch, sentinel

from video_library.noreplace import rename

SRC = 'video_library.noreplace'


class RenameTests(TestCase):
    """Unit tests for video_library.noreplace.rename."""

    @patch(f'{SRC}.CDLL', autospec=True)
    def test_renames_by_a_folder_descriptor(t, cdll: Mock) -> None:
        cdll.return_value = Mock(spec=['renameat2'])
        renameat2 = cdll.return_value.renameat2
        renameat2.return_value = 0

        with t.subTest('default parameters'):
            rename(Path('old'), Path('new'))
            renameat2.assert_called_once_with(-100, b'old', -100, b'new', 1)

        with t.subTest('renames from one open folder to another'):
            renameat2.reset_mock()

            rename('old', 'new', sentinel.old_folder, sentinel.new_folder)

            renameat2.assert_called_once_with(
                sentinel.old_folder, b'old', sentinel.new_folder, b'new', 1
            )

    @patch(f'{SRC}.CDLL', autospec=True)
    def test_without_renameat2(t, cdll: Mock) -> None:
        cdll.return_value = object()

        with t.assertRaises(OSError) as caught:
            rename(Path('old'), Path('new'))

        t.assertEqual(caught.exception.errno, errno.ENOSYS)
        t.assertEqual(caught.exception.filename, 'old')
        t.assertEqual(caught.exception.filename2, 'new')
