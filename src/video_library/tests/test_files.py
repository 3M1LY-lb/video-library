from errno import EACCES, EIO, ELOOP, ENXIO
from io import BytesIO
from os import (
    O_CLOEXEC,
    O_DIRECTORY,
    O_NOCTTY,
    O_NOFOLLOW,
    O_NONBLOCK,
    O_PATH,
    O_RDONLY,
)
from pathlib import Path, PurePosixPath
from stat import S_IFDIR, S_IFIFO, S_IFLNK, S_IFREG
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch, sentinel

from video_library.files import (
    BadFile,
    FlushError,
    LimitError,
    PlanFolder,
    TextCopies,
    _check_inside,
    catalog_text,
    check_below,
    check_search,
    folder_below,
    is_folder_at,
    lies_in,
    missing_copy,
    other_device,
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
        with t.subTest('decodes a code page'):
            ret = read_limited(
                BytesIO(b'\xdb\xb2'), 'a/b.nfo', 2, encoding='cp437'
            )

            t.assertEqual(ret, '\u2588\u2593')
        with t.subTest('replaces a byte that the code page does not define'):
            ret = read_limited(
                BytesIO(b'n\x81'), 'a/b.nfo', 2, encoding='cp1252'
            )

            t.assertEqual(ret, 'n\N{REPLACEMENT CHARACTER}')
        with (
            t.subTest('raises on a byte that does not decode'),
            t.assertRaises(UnicodeDecodeError),
        ):
            read_limited(BytesIO(b'n\xff'), 'a/b.nfo', 2, errors='strict')
        for mark, data in (
            ('UTF-8', b'\xef\xbb\xbf\xc3\xa9'),
            ('UTF-16', b'\xff\xfe\xe9\x00'),
        ):
            with t.subTest('a byte order mark wins', mark=mark):
                ret = read_limited(
                    BytesIO(data), 'a/b.nfo', 5, encoding='cp437'
                )

                t.assertEqual(ret.removeprefix('\ufeff'), '\xe9')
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
        with t.subTest('reads a file of the listed size'):
            ret = read_limited(BytesIO(b'notes'), 'a/b.nfo', 5, 5)

            t.assertEqual(ret, 'notes')
        with t.subTest('stops at another size with the escaped path'):
            with t.assertRaises(ValueError) as caught:
                read_limited(BytesIO(b'notes'), 'a/b.nfo', 5, 4)

            t.assertEqual(
                str(caught.exception),
                'text copy of 5 bytes, where the listing holds 4: <a/b.nfo>; '
                'copy the file from the drive again, or scan the drive again '
                'when the file changed',
            )
        with t.subTest('cuts the text at the limit'):
            stream = BytesIO(b'notes')

            ret = read_limited(stream, 'a/b.nfo', 4, cut=True)

            t.assertEqual(ret, 'note')
            t.assertEqual(stream.tell(), 4)
        with t.subTest('cuts a file of any size'):
            ret = read_limited(BytesIO(b'notes'), 'a/b.nfo', 4, 5, cut=True)

            t.assertEqual(ret, 'note')
        with t.subTest('takes cut by keyword only'), t.assertRaises(TypeError):
            read_limited(BytesIO(b'notes'), 'a/b.nfo', 4, 5, True)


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
                path, 33_554_432, 'table', O_NOFOLLOW, None, None
            )

        with t.subTest('reads up to the limit'):
            read_whole.reset_mock()

            ret = table_lines(path, 7, sentinel.check)

            t.assertEqual(ret, ['a\tb\r', 'c'])
            read_whole.assert_called_once_with(
                path, 7, 'table', O_NOFOLLOW, sentinel.check, None
            )

        with t.subTest('reads the last name of the path in an open folder'):
            read_whole.reset_mock()

            ret = table_lines(path, folder=3)

            t.assertEqual(ret, ['a\tb\r', 'c'])
            read_whole.assert_called_once_with(
                Path('listing.tsv'), 33_554_432, 'table', O_NOFOLLOW, None, 3
            )

        with t.subTest('refuses the file that read_whole refuses'):
            read_whole.side_effect = BadFile('not a regular file')

            with t.assertRaises(BadFile) as caught:
                table_lines(path)

            t.assertEqual(
                str(caught.exception),
                f'bad table {escaped.return_value}: not a regular file',
            )
            escaped.assert_called_once_with('x/listing.tsv')

        with t.subTest('names the whole path of a file in an open folder'):
            escaped.reset_mock()

            with t.assertRaises(BadFile):
                table_lines(path, folder=3)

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

    @patch(f'{SRC}.regular_file', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_checks_the_open_file_before_the_read(
        t, os: Mock, regular_file: MagicMock
    ) -> None:
        file = regular_file.return_value.__enter__.return_value
        file.read.return_value = b'data'
        check = Mock(spec=[], side_effect=ValueError('refused'))

        with t.assertRaises(ValueError) as caught:
            read_whole(Path('table.tsv'), 9, 'table', check=check)

        t.assertIs(caught.exception, check.side_effect)
        os.fstat.assert_called_once_with(file.fileno.return_value)
        check.assert_called_once_with(os.fstat.return_value)
        file.read.assert_not_called()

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

        ret = read_whole(
            Path('batch.json'), 9, 'save file', flags=O_NOFOLLOW, folder=3
        )

        t.assertEqual(ret, b'data')
        os.stat.assert_called_once_with(
            Path('batch.json'), dir_fd=3, follow_symlinks=False
        )
        os.open.assert_called_once_with(
            Path('batch.json'),
            O_RDONLY | O_NOCTTY | O_NONBLOCK | O_NOFOLLOW,
            dir_fd=3,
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
                path, 33_554_432, 'catalog', O_NOFOLLOW, None, None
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

    @patch(f'{SRC}.check_search', autospec=True)
    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.os', autospec=True)
    def test_read(
        t, os: Mock, escaped: MagicMock, check_search: MagicMock
    ) -> None:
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
            t.assertEqual(
                check_search.mock_calls,
                [
                    call(7, PurePosixPath()),
                    call(4, PurePosixPath('a')),
                    call(5, PurePosixPath('a/b')),
                ],
            )

        with t.subTest('reads the start of a copy'):
            os.reset_mock()
            os.stat.side_effect = [Mock(spec=['st_mode'], st_mode=S_IFREG)]
            os.open.side_effect = [3, 6]
            file.read.return_value = b'no'

            ret = text_copies.read('notes.txt', 2, cut=True)

            t.assertEqual(ret, 'no')
            file.read.assert_called_once_with(2)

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
    def test_refuses_a_folder_without_read_permission(
        t, os: Mock, escaped: MagicMock
    ) -> None:
        os.dup.return_value = 4
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFDIR)
        os.fstat.return_value = Mock(spec=['st_dev'], st_dev=1)
        os.open.side_effect = [5, PermissionError(EACCES, 'Permission denied')]

        with (
            t.assertRaises(BadFile) as caught,
            folder_below(3, PurePosixPath('a/b')),
        ):
            pass

        t.assertEqual(
            str(caught.exception),
            'folder <a/b> does not open: Permission denied; give the folder '
            'read permission',
        )
        t.assertEqual(os.close.mock_calls, [call(4), call(5)])

    @patch(f'{SRC}.check_search', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_folder_without_search_permission(
        t, os: Mock, check_search: MagicMock
    ) -> None:
        os.dup.return_value = 4
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFDIR)
        os.fstat.return_value = Mock(spec=['st_dev'], st_dev=1)
        os.open.side_effect = [5, 6]
        check_search.side_effect = [None, BadFile('no search')]

        with (
            t.assertRaises(BadFile) as caught,
            folder_below(3, PurePosixPath('a/b')),
        ):
            pass

        t.assertEqual(str(caught.exception), 'no search')
        t.assertEqual(
            check_search.mock_calls,
            [call(4, PurePosixPath()), call(5, PurePosixPath('a'))],
        )
        t.assertEqual(os.close.mock_calls, [call(4), call(5)])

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


class PlanFolderTests(TestCase):
    """Unit tests for video_library.files.PlanFolder."""

    def setUp(t) -> None:
        t.path = MagicMock(spec=Path)
        t.plan_folder = PlanFolder(t.path)

    @patch(f'{SRC}._check_inside', autospec=True)
    @patch.object(PlanFolder, '_remove_folder', autospec=True)
    @patch.object(PlanFolder, '_fill', autospec=True)
    @patch.object(PlanFolder, '_make', autospec=True)
    def test_write(
        t,
        _make: MagicMock,
        _fill: MagicMock,
        _remove_folder: MagicMock,
        _check_inside: MagicMock,
    ) -> None:
        files, preview = {'plan.tsv': 'a'}, {'x/INFO.yaml': 'b'}
        with t.subTest('default parameters'):
            t.plan_folder.write(files, preview)

            t.assertEqual(
                _check_inside.mock_calls,
                [call('plan.tsv', 'plan'), call('x/INFO.yaml', 'plan')],
            )
            _make.assert_called_once_with(t.plan_folder, False)
            _fill.assert_called_once_with(
                t.plan_folder, files, preview, _make.return_value, False
            )

        with t.subTest('makes a new folder with new'):
            _make.reset_mock()
            _fill.reset_mock()

            t.plan_folder.write(files, preview, new=True)

            _make.assert_called_once_with(t.plan_folder, True)
            _fill.assert_called_once_with(
                t.plan_folder, files, preview, _make.return_value, True
            )

        with t.subTest('makes no folder for a path that leaves it'):
            _make.reset_mock()
            _check_inside.side_effect = ValueError('x')

            with t.assertRaises(ValueError):
                t.plan_folder.write(files, preview)

            _make.assert_not_called()
            _check_inside.side_effect = None

        for label, stop in (
            ('removes a new folder after an OSError', OSError('full')),
            ('removes a new folder after a ValueError', ValueError('x')),
            ('removes a new folder after an interrupt', KeyboardInterrupt()),
        ):
            with t.subTest(label):
                _remove_folder.reset_mock()
                _fill.side_effect = stop

                with t.assertRaises(type(stop)):
                    t.plan_folder.write(files, preview, new=True)

                _remove_folder.assert_called_once_with(t.plan_folder, stop)

        with t.subTest('keeps the folder after a stop without new'):
            _remove_folder.reset_mock()

            with t.assertRaises(KeyboardInterrupt):
                t.plan_folder.write(files, preview)

            _remove_folder.assert_not_called()

    def test__make(t) -> None:
        with t.subTest('returns True for a folder that it makes'):
            ret = t.plan_folder._make(True)

            t.assertIs(ret, True)
            t.path.mkdir.assert_called_once_with()

        with t.subTest('returns False for a folder that exists'):
            t.path.mkdir.side_effect = FileExistsError()
            t.path.is_dir.return_value = True

            ret = t.plan_folder._make(False)

            t.assertIs(ret, False)

        for label, new, is_dir in (
            ('raises FileExistsError at a folder with new', True, True),
            ('raises FileExistsError at a file', False, False),
        ):
            with t.subTest(label):
                t.path.is_dir.return_value = is_dir

                with t.assertRaises(FileExistsError):
                    t.plan_folder._make(new)

    @patch(f'{SRC}.escaped', autospec=True, return_value='<plan>')
    @patch(f'{SRC}.open_folder', autospec=True)
    @patch.object(PlanFolder, '_remove', autospec=True)
    @patch.object(PlanFolder, '_write', autospec=True)
    @patch.object(PlanFolder, '_check_preview', autospec=True)
    @patch.object(PlanFolder, '_check_folders', autospec=True)
    @patch.object(PlanFolder, '_check_owner', autospec=True)
    @patch.object(PlanFolder, '_share', autospec=True)
    def test__fill(
        t,
        _share: MagicMock,
        _check_owner: MagicMock,
        _check_folders: MagicMock,
        _check_preview: MagicMock,
        _write: MagicMock,
        _remove: MagicMock,
        open_folder: MagicMock,
        escaped: MagicMock,
    ) -> None:
        open_folder.return_value.__enter__.return_value = 3
        steps = Mock(
            spec=[
                '_share',
                '_check_owner',
                '_check_folders',
                '_check_preview',
                '_write',
                '_remove',
            ]
        )
        steps.attach_mock(_check_preview, '_check_preview')
        steps.attach_mock(_remove, '_remove')
        steps.attach_mock(_share, '_share')
        steps.attach_mock(_check_owner, '_check_owner')
        steps.attach_mock(_check_folders, '_check_folders')
        steps.attach_mock(_write, '_write')
        files, preview = {'plan.tsv': 'a'}, {'x/INFO.yaml': 'b'}
        with t.subTest('shares a folder that this run made'):
            t.plan_folder._fill(files, preview, True, True)

            open_folder.assert_called_once_with(t.path, O_NOFOLLOW)
            t.assertEqual(
                steps.mock_calls,
                [
                    call._share(t.plan_folder, 3),
                    call._check_folders(t.plan_folder, 3, preview),
                    call._check_preview(t.plan_folder, 3),
                    call._write(t.plan_folder, 3, files, preview),
                ],
            )

        with t.subTest('keeps the mode of a folder that exists'):
            open_folder.reset_mock()
            steps.mock_calls.clear()

            t.plan_folder._fill(files, preview, False, False)

            open_folder.assert_called_once_with(t.path, 0)
            t.assertEqual(
                steps.mock_calls,
                [
                    call._check_owner(t.plan_folder, 3),
                    call._check_folders(t.plan_folder, 3, preview),
                    call._check_preview(t.plan_folder, 3),
                    call._write(t.plan_folder, 3, files, preview),
                ],
            )

        with t.subTest('names the plan folder in the stop of a refusal'):
            _write.side_effect = BadFile('x')

            with t.assertRaises(BadFile) as caught:
                t.plan_folder._fill(files, preview, True, False)

            t.assertEqual(str(caught.exception), 'bad plan folder <plan>: x')
            _remove.assert_not_called()

        for label, step in (
            ('removes its files after a stop of the mode change', _share),
            ('removes its files after a stop of the write', _write),
        ):
            with t.subTest(label):
                _remove.reset_mock()
                step.side_effect = KeyboardInterrupt()

                with t.assertRaises(KeyboardInterrupt):
                    t.plan_folder._fill(files, preview, True, True)

                _remove.assert_called_once_with(t.plan_folder, 3)
                step.side_effect = None

    @patch(f'{SRC}.escaped', autospec=True, return_value='<plan>')
    def test__remove_folder(t, escaped: MagicMock) -> None:
        for label, error in (
            ('removes an empty folder', None),
            ('gives no note on a folder that is gone', OSError(2, 'gone')),
        ):
            with t.subTest(label):
                t.path.reset_mock()
                t.path.rmdir.side_effect = error
                stop = ValueError('x')

                t.plan_folder._remove_folder(stop)

                t.assertEqual(t.path.mock_calls, [call.rmdir()])
                t.assertFalse(hasattr(stop, '__notes__'))

        with t.subTest('notes that a folder that holds a file stays'):
            t.path.rmdir.side_effect = OSError(39, 'Directory not empty')
            stop = ValueError('x')

            t.plan_folder._remove_folder(stop)

            t.assertEqual(
                stop.__notes__,
                [
                    (
                        'note: the folder <plan> stays, because it holds '
                        'another file; give the next run a new folder'
                    )
                ],
            )
            escaped.assert_called_once_with(str(t.path))

    @patch(f'{SRC}.os', autospec=True)
    def test__share(t, os: Mock) -> None:
        with t.subTest('adds the shared mode to an empty folder'):
            os.listdir.return_value = []
            os.fstat.return_value = Mock(spec=['st_mode'], st_mode=0o42700)

            t.plan_folder._share(3)

            t.assertEqual(
                os.mock_calls,
                [call.listdir(3), call.fstat(3), call.fchmod(3, 0o42775)],
            )

        with t.subTest('refuses a folder that holds an entry'):
            os.reset_mock()
            os.listdir.return_value = ['letter.txt']

            with t.assertRaises(BadFile) as caught:
                t.plan_folder._share(3)

            t.assertEqual(
                str(caught.exception),
                'another folder took its place; give a new folder',
            )
            t.assertEqual(os.mock_calls, [call.listdir(3)])

    @patch(f'{SRC}.folder_below', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test__check_owner(t, os: Mock, folder_below: MagicMock) -> None:
        enter = folder_below.return_value.__enter__
        os.geteuid.return_value = 1000
        ours = Mock(spec=['st_uid'], st_uid=1000)
        other = Mock(spec=['st_uid'], st_uid=1001)
        for label, folders in (
            ('passes the folders of the account', [4, 5]),
            ('passes a folder without preview',
             [4, FileNotFoundError(2, 'No such file or directory')]),
        ):  # fmt: skip
            with t.subTest(label):
                folder_below.reset_mock()
                enter.side_effect = folders
                os.fstat.side_effect = [ours, ours]

                t.plan_folder._check_owner(3)

                t.assertEqual(
                    folder_below.call_args_list,
                    [
                        call(3, PurePosixPath()),
                        call(3, PurePosixPath('preview')),
                    ],
                )

        for noun, owners in (
            ('folder', [other, ours]),
            ('preview folder', [ours, other]),
        ):
            with t.subTest(f'raises BadFile at the {noun} of another account'):
                enter.side_effect = [4, 5]
                os.fstat.side_effect = owners

                with t.assertRaises(BadFile) as caught:
                    t.plan_folder._check_owner(3)

                t.assertEqual(
                    str(caught.exception),
                    f'another account owns the {noun}; give a new folder',
                )

    @patch(f'{SRC}.os', autospec=True)
    def test__check_preview(t, os: Mock) -> None:
        for label, names in (
            ('an empty folder', []),
            ('a plan folder', ['plan.tsv', 'preview']),
            ('a folder without preview', ['letter.txt']),
        ):
            with t.subTest(label):
                os.reset_mock()
                os.listdir.return_value = names

                t.plan_folder._check_preview(3)

                t.assertEqual(os.mock_calls, [call.listdir(3)])

        with t.subTest('raises BadFile at a preview without plan.tsv'):
            os.listdir.return_value = ['PLAN.txt', 'preview']

            with t.assertRaises(BadFile) as caught:
                t.plan_folder._check_preview(3)

            t.assertEqual(
                str(caught.exception),
                'a preview folder without plan.tsv; give a new folder, or '
                'remove the preview folder',
            )

    @patch(f'{SRC}.shutil', autospec=True)
    @patch.object(PlanFolder, '_file', autospec=True)
    @patch.object(PlanFolder, '_folder', autospec=True)
    def test__write(
        t, _folder: MagicMock, _file: MagicMock, shutil: Mock
    ) -> None:
        steps = Mock(spec=['_folder', '_file', 'rmtree'])
        steps.attach_mock(_folder, '_folder')
        steps.attach_mock(_file, '_file')
        steps.attach_mock(shutil.rmtree, 'rmtree')
        preview = PurePosixPath('preview')

        t.plan_folder._write(3, {'plan.tsv': 'a'}, {'x/INFO.yaml': 'b'})

        t.assertEqual(
            steps.mock_calls,
            [
                call.rmtree(preview, ignore_errors=True, dir_fd=3),
                call._file(
                    t.plan_folder, 3, PurePosixPath('plan.tsv'), 'a',
                    'plan file',
                ),
                call._folder(t.plan_folder, 3, preview),
                call._folder(t.plan_folder, 3, preview),
                call._folder(t.plan_folder, 3, preview / 'x'),
                call._file(
                    t.plan_folder, 3, preview / 'x/INFO.yaml', 'b',
                    'preview file',
                ),
            ],
        )  # fmt: skip

    @patch(f'{SRC}.folder_below', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test__folder(t, os: Mock, folder_below: MagicMock) -> None:
        folder_below.return_value.__enter__.return_value = 4
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=0o40700)
        path = PurePosixPath('preview/x')
        with t.subTest('shares and records a folder that it makes'):
            t.plan_folder._folder(3, path)

            t.assertEqual(t.plan_folder._added, [(os.rmdir, path)])
            t.assertEqual(
                os.mock_calls,
                [
                    call.mkdir('x', dir_fd=4),
                    call.fstat(4),
                    call.fchmod(4, 0o40775),
                ],
            )

        with t.subTest('keeps the mode of a folder that exists'):
            os.reset_mock()
            t.plan_folder._added = []
            os.mkdir.side_effect = FileExistsError()

            t.plan_folder._folder(3, path)

            t.assertEqual(os.mock_calls, [call.mkdir('x', dir_fd=4)])
            t.assertEqual(t.plan_folder._added, [])

    @patch(f'{SRC}.write_whole', autospec=True)
    @patch(f'{SRC}.folder_below', autospec=True)
    @patch(f'{SRC}.os', autospec=True)
    def test__file(
        t, os: Mock, folder_below: MagicMock, write_whole: MagicMock
    ) -> None:
        folder_below.return_value.__enter__.return_value = 4
        path = PurePosixPath('plan.tsv')
        with t.subTest('records a file after its write'):
            t.plan_folder._file(3, path, 'a', 'plan file')

            t.assertEqual(t.plan_folder._added, [(os.unlink, path)])
            write_whole.assert_called_once_with(
                t.path / path, b'a', 'plan file', folder=4
            )

        with t.subTest('records no file of a failed write'):
            t.plan_folder._added = []
            write_whole.side_effect = OSError('full')

            with t.assertRaises(OSError):
                t.plan_folder._file(3, path, 'a', 'plan file')

            t.assertEqual(t.plan_folder._added, [])

        with t.subTest('records a file after a failed flush of its folder'):
            write_whole.side_effect = FlushError('flush')

            with t.assertRaises(FlushError):
                t.plan_folder._file(3, path, 'a', 'plan file')

            t.assertEqual(t.plan_folder._added, [(os.unlink, path)])

    @patch(f'{SRC}.folder_below', autospec=True)
    def test__remove(t, folder_below: MagicMock) -> None:
        folder_below.return_value.__enter__.return_value = 4
        remove = Mock(spec=['file', 'folder'])
        t.plan_folder._added = [
            (remove.file, PurePosixPath('plan.tsv')),
            (remove.folder, PurePosixPath('preview')),
            (remove.file, PurePosixPath('preview/INFO.yaml')),
        ]
        # The folder holds a file of another program.
        remove.folder.side_effect = OSError(39, 'Directory not empty')

        t.plan_folder._remove(3)

        t.assertEqual(
            remove.mock_calls,
            [
                call.file('INFO.yaml', dir_fd=4),
                call.folder('preview', dir_fd=4),
                call.file('plan.tsv', dir_fd=4),
            ],
        )
        t.assertEqual(
            folder_below.call_args_list,
            [
                call(3, PurePosixPath('preview')),
                call(3, PurePosixPath()),
                call(3, PurePosixPath()),
            ],
        )

        with t.subTest('keeps a file below a folder that the walk refuses'):
            remove.reset_mock()
            folder_below.side_effect = BadFile('no search')

            t.plan_folder._remove(3)

            t.assertEqual(remove.mock_calls, [])


class CheckSearchTests(TestCase):
    """Unit tests for video_library.files.check_search."""

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.os', autospec=True)
    def test_check_search(t, os: Mock, escaped: MagicMock) -> None:
        with t.subTest('passes a folder with search permission'):
            ret = check_search(3, PurePosixPath('a/b'))

            t.assertIsNone(ret)
            os.stat.assert_called_once_with('.', dir_fd=3)

        with t.subTest('refuses a folder without search permission'):
            os.stat.side_effect = PermissionError(EACCES, 'error text')

            with t.assertRaises(BadFile) as caught:
                check_search(3, PurePosixPath('a/b'))

            t.assertEqual(
                str(caught.exception),
                'folder <a/b> is not searchable; give the folder search '
                'permission',
            )

        with t.subTest('raises each other error'):
            os.stat.side_effect = OSError(EIO, 'error text')

            with t.assertRaises(OSError) as caught:
                check_search(3, PurePosixPath('a/b'))

            t.assertIs(caught.exception, os.stat.side_effect)


class CheckBelowTests(TestCase):
    """Unit tests for video_library.files.check_below."""

    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    def test_check_below(t, escaped: MagicMock) -> None:
        for path in ('/a', '..', 'a/..', 'a/../b'):
            with t.subTest('refuses a path that leaves the root', path=path):
                with t.assertRaises(BadFile) as caught:
                    check_below(PurePosixPath(path))

                t.assertEqual(
                    str(caught.exception),
                    f'path leaves the root: <{path}>; a path below the root',
                )

        with t.subTest('passes a path below the root'):
            ret = check_below(PurePosixPath('a/b..c'))
            t.assertIsNone(ret)


class OtherDeviceTests(TestCase):
    """Unit tests for video_library.files.other_device."""

    def test_other_device(t) -> None:
        ret = other_device('a/b')

        t.assertIsInstance(ret, BadFile)
        t.assertEqual(
            str(ret),
            'other device: a/b; put the folder on the device of the folder '
            'above it',
        )


class MissingCopyTests(TestCase):
    """Unit tests for video_library.files.missing_copy."""

    def test_message(t) -> None:
        ret = missing_copy('a\t/one.txt')

        t.assertIsInstance(ret, ValueError)
        t.assertEqual(
            str(ret),
            'no file a\\t/one.txt, or no text copy of it: copy the file from '
            'the drive to that path below the folder of --texts, or scan the '
            'drive again when it does not hold the file',
        )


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


class IsFolderAtTests(TestCase):
    """Unit tests for video_library.files.is_folder_at."""

    @patch(f'{SRC}.samestat', autospec=True)
    @patch(f'{SRC}.os.fstat', autospec=True)
    @patch(f'{SRC}.os.stat', autospec=True)
    def test_compares_the_2_folders(
        t, stat: Mock, fstat: Mock, samestat: Mock
    ) -> None:
        for same in (True, False):
            with t.subTest(same=same):
                samestat.return_value = same

                ret = is_folder_at(Path('a'), 7)

                t.assertIs(ret, same)
                stat.assert_called_with(Path('a'))
                fstat.assert_called_with(7)
                samestat.assert_called_with(
                    stat.return_value, fstat.return_value
                )
        samestat.return_value = True
        for error in (FileNotFoundError, NotADirectoryError):
            with t.subTest('gives False without a folder', error=error):
                stat.side_effect = error
                ret = is_folder_at(Path('a'), 7)
                t.assertIs(ret, False)


class LiesInTests(TestCase):
    """Unit tests for video_library.files.lies_in."""

    @patch(f'{SRC}.os.close', autospec=True)
    @patch(f'{SRC}.os.open', autospec=True)
    @patch(f'{SRC}.os.fstat', autospec=True)
    @patch(f'{SRC}.os.dup', autospec=True, return_value=10)
    def test_walks_up_from_the_folder(
        t, dup: Mock, fstat: Mock, open_above: Mock, close: Mock
    ) -> None:
        root = Mock(spec=['st_dev', 'st_ino'], st_dev=5, st_ino=1)
        # The descriptor 10 is the folder, 11 the folder above it, and 12 the
        # folder above that. A folder is its own parent at the top.
        for label, inodes, ret_expected, opened in (
            ('the folder itself', {10: 1}, True, []),
            ('a folder below the root', {10: 3, 11: 1}, True, [11]),
            (
                'a folder outside the root',
                {10: 3, 11: 2, 12: 2},
                False,
                [11, 12],
            ),
        ):
            with t.subTest(label):
                close.reset_mock()
                fstat.side_effect = lambda descriptor, inodes=inodes: Mock(
                    spec=['st_dev', 'st_ino'],
                    st_dev=5,
                    st_ino=inodes[descriptor],
                )
                open_above.side_effect = opened

                ret = lies_in(7, root)

                t.assertIs(ret, ret_expected)
                t.assertEqual(
                    close.mock_calls,
                    [call(number) for number in (10, *opened)],
                )
        dup.assert_called_with(7)
        open_above.assert_called_with(
            '..', O_PATH | O_DIRECTORY | O_CLOEXEC, dir_fd=11
        )
        with t.subTest('closes the folder after a failed open'):
            close.reset_mock()
            open_above.side_effect = PermissionError

            with t.assertRaises(PermissionError):
                lies_in(7, root)

            close.assert_called_once_with(10)
