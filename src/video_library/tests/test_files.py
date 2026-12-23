from errno import ELOOP, ENXIO
from io import BytesIO
from os import O_DIRECTORY, O_NOCTTY, O_NOFOLLOW, O_NONBLOCK, O_RDONLY
from pathlib import Path, PurePosixPath
from stat import S_IFDIR, S_IFIFO, S_IFLNK, S_IFREG
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch

from video_library.files import (
    BadFile,
    LimitError,
    TextCopies,
    _check_inside,
    catalog_text,
    folder_below,
    read_limited,
    read_whole,
    table_lines,
)

SRC = 'video_library.files'


class ReadLimitedTests(TestCase):
    """Unit tests for video_library.files.read_limited."""

    @patch(f'{SRC}.escaped', autospec=True, return_value='<a/b.nfo>')
    def test_read_limited(t, escaped: MagicMock) -> None:
        with t.subTest('reads up to the limit'):
            ret = read_limited(BytesIO(b'notes'), 'a/b.nfo', 5)

            t.assertEqual(ret, 'notes')
        with t.subTest('decodes UTF-16 after its mark'):
            ret = read_limited(BytesIO(b'\xff\xfen\x00'), 'a/b.nfo', 4)

            t.assertEqual(ret, 'n')
        with t.subTest('replaces each byte that does not decode'):
            ret = read_limited(BytesIO(b'n\xff'), 'a/b.nfo', 2)

            t.assertEqual(ret, 'n\N{REPLACEMENT CHARACTER}')
        with t.subTest('stops past the limit with the escaped path'):
            with t.assertRaises(LimitError) as caught:
                read_limited(BytesIO(b'notes'), 'a/b.nfo', 4)

            t.assertEqual(
                str(caught.exception),
                'text copy over 4 bytes: <a/b.nfo>; give it a rule with '
                "action = 'keep' (it stays at its path) or 'remove' "
                '(it moves under _removed/) above each rule that fits it',
            )
            escaped.assert_called_once_with('a/b.nfo')


class TableLinesTests(TestCase):
    """Unit tests for video_library.files.table_lines."""

    @patch(f'{SRC}.read_whole', autospec=True)
    @patch(f'{SRC}.escaped', autospec=True)
    def test_table_lines(t, escaped: MagicMock, read_whole: MagicMock) -> None:
        path = Path('x/listing.tsv')
        read_whole.return_value = b'a\tb\r\nc\n'
        with t.subTest('default parameters'):
            ret = table_lines(path)

            t.assertEqual(ret, ['a\tb\r', 'c'])
            read_whole.assert_called_once_with(
                path, 33_554_432, 'table', O_NOFOLLOW
            )

        with t.subTest('reads up to the limit'):
            read_whole.reset_mock()

            ret = table_lines(path, 7)

            t.assertEqual(ret, ['a\tb\r', 'c'])
            read_whole.assert_called_once_with(path, 7, 'table', O_NOFOLLOW)

        with t.subTest('refuses the file that read_whole refuses'):
            read_whole.side_effect = BadFile('not a regular file')

            with t.assertRaises(BadFile) as caught:
                table_lines(path)

            t.assertEqual(
                str(caught.exception),
                f'bad table {escaped.return_value}: not a regular file',
            )
            escaped.assert_called_once_with('x/listing.tsv')

        with t.subTest('refuses a table that is not UTF-8, by its line'):
            read_whole.side_effect = None
            read_whole.return_value = b'a = 1\n\xff\n'

            with t.assertRaises(BadFile) as caught:
                table_lines(path)

            t.assertEqual(
                str(caught.exception),
                f'bad table {escaped.return_value}: line 2 is not UTF-8; '
                'save the file as UTF-8',
            )


class ReadWholeTests(TestCase):
    """Unit tests for video_library.files.read_whole."""

    @patch(f'{SRC}.os', autospec=True)
    def test_reads_the_regular_file_without_a_block(t, os: Mock) -> None:
        os.O_RDONLY, os.O_NOCTTY = O_RDONLY, O_NOCTTY
        os.O_NONBLOCK, os.O_NOFOLLOW = O_NONBLOCK, O_NOFOLLOW
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        file = os.fdopen.return_value.__enter__.return_value
        file.read.return_value = b'data'

        ret = read_whole(Path('batch.json'), 256 * 1024 * 1024, 'save file')

        t.assertEqual(ret, b'data')
        os.stat.assert_called_once_with(
            Path('batch.json'), dir_fd=None, follow_symlinks=True
        )
        os.open.assert_called_once_with(
            Path('batch.json'),
            O_RDONLY | O_NOCTTY | O_NONBLOCK,
            dir_fd=None,
        )
        os.fdopen.assert_called_once_with(
            os.open.return_value, 'rb', closefd=False
        )
        os.fstat.assert_called_once_with(os.open.return_value)
        file.read.assert_called_once_with(268435457)
        os.close.assert_called_once_with(os.open.return_value)

    @patch(f'{SRC}.os', autospec=True)
    def test_opens_by_the_flags_of_the_caller(t, os: Mock) -> None:
        os.O_RDONLY, os.O_NOCTTY = O_RDONLY, O_NOCTTY
        os.O_NONBLOCK, os.O_NOFOLLOW = O_NONBLOCK, O_NOFOLLOW
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        file = os.fdopen.return_value.__enter__.return_value
        file.read.return_value = b'data'

        ret = read_whole(Path('batch.json'), 9, 'save file', flags=O_NOFOLLOW)

        t.assertEqual(ret, b'data')
        os.stat.assert_called_once_with(
            Path('batch.json'), dir_fd=None, follow_symlinks=False
        )
        os.open.assert_called_once_with(
            Path('batch.json'),
            O_RDONLY | O_NOCTTY | O_NONBLOCK | O_NOFOLLOW,
            dir_fd=None,
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_file_that_is_not_regular(t, os: Mock) -> None:
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFIFO)
        for label, mode, open_error, opens, closes in (
            ('refuses a FIFO by the stat, before the open', S_IFIFO, None,
             0, []),
            ('refuses a FIFO that replaces the file after the stat',
             S_IFREG, None, 1, [call(os.open.return_value)]),
            ('refuses a socket after the stat, by the ENXIO of its open',
             S_IFREG, OSError(ENXIO, 'No such device or address'), 1, []),
        ):  # fmt: skip
            with t.subTest(label):
                os.reset_mock()
                os.stat.return_value = Mock(spec=['st_mode'], st_mode=mode)
                os.open.side_effect = open_error

                with t.assertRaises(BadFile) as caught:
                    read_whole(
                        Path('batch.json'), 256 * 1024 * 1024, 'save file'
                    )

                t.assertEqual(
                    str(caught.exception), 'not a regular file; a regular file'
                )
                t.assertEqual(os.open.call_count, opens)
                os.fdopen.assert_not_called()
                t.assertEqual(os.close.call_args_list, closes)

    @patch(f'{SRC}.os', autospec=True)
    def test_keeps_another_error_of_the_open(t, os: Mock) -> None:
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.open.side_effect = FileNotFoundError(
            2, 'No such file or directory', 'batch.json'
        )

        with t.assertRaises(FileNotFoundError) as caught:
            read_whole(Path('batch.json'), 256 * 1024 * 1024, 'save file')

        t.assertEqual(
            str(caught.exception),
            "[Errno 2] No such file or directory: 'batch.json'",
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_link(t, os: Mock) -> None:
        os.O_NOFOLLOW = O_NOFOLLOW
        os.open.side_effect = OSError(
            ELOOP, 'Too many levels of symbolic links'
        )
        for label, mode, opens in (
            ('by the stat, before the open', S_IFLNK, 0),
            ('that replaces the file after the stat', S_IFREG, 1),
        ):
            with t.subTest(label):
                os.stat.return_value = Mock(spec=['st_mode'], st_mode=mode)

                with t.assertRaises(BadFile) as caught:
                    read_whole(Path('table.tsv'), 9, 'table', flags=O_NOFOLLOW)

                t.assertEqual(
                    str(caught.exception),
                    'a symbolic link; put the file itself in place of the '
                    'link',
                )
                t.assertEqual(os.open.call_count, opens)
                os.fdopen.assert_not_called()

    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_file_above_256_mib(t, os: Mock) -> None:
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        data = MagicMock(spec=bytes)
        os.fdopen.return_value.__enter__.return_value.read.return_value = data
        with t.subTest('keeps a file of 256 MiB'):
            data.__len__.return_value = 268435456
            ret = read_whole(
                Path('batch.json'), 256 * 1024 * 1024, 'save file'
            )
            t.assertIs(ret, data)

        with t.subTest('refuses a file of 256 MiB and 1 byte'):
            data.__len__.return_value = 268435457

            with t.assertRaises(BadFile) as caught:
                read_whole(Path('batch.json'), 256 * 1024 * 1024, 'save file')

            t.assertEqual(
                str(caught.exception),
                'more than 268435456 bytes; a save file of at most '
                '268435456 bytes',
            )


class CatalogTextTests(TestCase):
    """Unit tests for video_library.files.catalog_text."""

    @patch(f'{SRC}.read_whole', autospec=True)
    @patch(f'{SRC}.escaped', autospec=True)
    def test_catalog_text(
        t, escaped: MagicMock, read_whole: MagicMock
    ) -> None:
        path = Path('x/catalog.toml')
        with t.subTest('reads each CR LF and each CR as a line feed'):
            read_whole.return_value = b'a = 1\r\nb = 2\rc = 3\n'

            ret = catalog_text(path)

            t.assertEqual(ret, 'a = 1\nb = 2\nc = 3\n')
            read_whole.assert_called_once_with(
                path, 33_554_432, 'catalog', O_NOFOLLOW
            )

        with t.subTest('refuses the file that read_whole refuses'):
            read_whole.side_effect = BadFile('not a regular file')

            with t.assertRaises(BadFile) as caught:
                catalog_text(path)

            t.assertEqual(
                str(caught.exception),
                f'bad catalog {escaped.return_value}: not a regular file',
            )
            escaped.assert_called_once_with('x/catalog.toml')

        with t.subTest('refuses a catalog that is not UTF-8, by its line'):
            read_whole.side_effect = None
            read_whole.return_value = b'a = 1\n\xff\n'

            with t.assertRaises(BadFile) as caught:
                catalog_text(path)

            t.assertEqual(
                str(caught.exception),
                f'bad catalog {escaped.return_value}: line 2 is not UTF-8; '
                'save the file as UTF-8',
            )


class TextCopiesTests(TestCase):
    """Unit tests for video_library.files.TextCopies."""

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.os', autospec=True)
    def test_read(t, os: Mock, escaped: MagicMock) -> None:
        os.O_RDONLY, os.O_NOCTTY = O_RDONLY, O_NOCTTY
        os.O_NONBLOCK, os.O_NOFOLLOW = O_NONBLOCK, O_NOFOLLOW
        os.dup.return_value = 7
        text_copies = TextCopies(Path('copies'))
        with t.subTest('opens each part by the descriptor of its folder'):
            os.stat.side_effect = [
                Mock(spec=['st_mode'], st_mode=mode)
                for mode in (S_IFDIR, S_IFDIR, S_IFREG)
            ]
            os.open.side_effect = [3, 4, 5, 6]
            os.fstat.return_value = Mock(
                spec=['st_mode', 'st_dev'], st_mode=S_IFREG, st_dev=1
            )
            file = os.fdopen.return_value.__enter__.return_value
            file.read.return_value = b'notes'

            ret = text_copies.read('a/b/notes.txt')

            t.assertEqual(ret, 'notes')
            below = O_RDONLY | O_DIRECTORY | O_NOFOLLOW
            t.assertEqual(
                os.open.mock_calls,
                [
                    call(Path('copies'), O_RDONLY | O_DIRECTORY),
                    call('a', below, dir_fd=7),
                    call('b', below, dir_fd=4),
                    call(
                        'notes.txt',
                        O_RDONLY | O_NOCTTY | O_NONBLOCK | O_NOFOLLOW,
                        dir_fd=5,
                    ),
                ],
            )
            t.assertEqual(
                os.close.mock_calls,
                [call(7), call(4), call(6), call(5), call(3)],
            )

        with t.subTest('closes each folder at a refusal'):
            os.reset_mock()
            os.stat.side_effect = [
                Mock(spec=['st_mode'], st_mode=mode)
                for mode in (S_IFDIR, S_IFLNK)
            ]
            os.open.side_effect = [3, 4]

            with t.assertRaises(BadFile) as caught:
                text_copies.read('a/b/notes.txt')

            t.assertEqual(
                str(caught.exception),
                'bad text copy <a/b/notes.txt>: folder <a/b> is a symbolic '
                'link; put the folder itself in place of the link',
            )
            t.assertEqual(os.close.mock_calls, [call(7), call(4), call(3)])

        with t.subTest('names the whole path of a copy that does not open'):
            os.stat.side_effect = FileNotFoundError(
                2, 'No such file or directory', 'notes.txt'
            )
            os.open.side_effect = [3]

            with t.assertRaises(FileNotFoundError) as caught:
                text_copies.read('notes.txt')

            t.assertEqual(
                str(caught.exception),
                "[Errno 2] No such file or directory: 'copies/notes.txt'",
            )


class FolderBelowTests(TestCase):
    """Unit tests for video_library.files.folder_below."""

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_folder_on_another_device(
        t, os: Mock, escaped: MagicMock
    ) -> None:
        devices = {3: 1, 5: 1, 6: 2}
        os.dup.return_value = 4
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFDIR)
        os.open.side_effect = [5, 6]
        os.fstat.side_effect = lambda descriptor: Mock(
            spec=['st_dev'], st_dev=devices[descriptor]
        )

        with (
            t.assertRaises(BadFile) as caught,
            folder_below(3, PurePosixPath('a/b')),
        ):
            pass

        t.assertEqual(
            str(caught.exception),
            'other device: <a/b>; put the folder on the device of the '
            'folder above it',
        )
        t.assertEqual(os.close.mock_calls, [call(4), call(5), call(6)])

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_path_that_leaves_the_root(
        t, os: Mock, escaped: MagicMock
    ) -> None:
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFDIR)
        for label, path in (
            ('a path with a .. part', 'a/../b'),
            ('an absolute path', '/a'),
        ):
            with t.subTest(label):
                os.reset_mock()

                with (
                    t.assertRaises(BadFile) as caught,
                    folder_below(3, PurePosixPath(path)),
                ):
                    pass

                t.assertEqual(
                    str(caught.exception),
                    f'path leaves the root: <{path}>; a path below the root',
                )
                t.assertEqual(os.mock_calls, [])


class CheckInsideTests(TestCase):
    """Unit tests for video_library.files._check_inside."""

    @patch(f'{SRC}.escaped', autospec=True)
    def test__check_inside(t, escaped: MagicMock) -> None:
        escaped.return_value = '<escaped>'

        for name, path in (
            ('an absolute path', '/x'),
            ('a path with a .. part', 'x/../y'),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on a path that leaves its folder', path=name
            ):
                escaped.reset_mock()

                with t.assertRaises(ValueError) as caught:
                    _check_inside(path, 'copies')

                t.assertEqual(
                    str(caught.exception), 'path leaves the copies: <escaped>'
                )
                escaped.assert_called_once_with(path)

        with t.subTest('returns None on a path inside its folder'):
            ret = _check_inside('x/y', 'copies')
            t.assertIsNone(ret)
