from errno import ENXIO
from os import (
    O_CLOEXEC,
    O_CREAT,
    O_DIRECTORY,
    O_EXCL,
    O_NOCTTY,
    O_NOFOLLOW,
    O_NONBLOCK,
    O_RDONLY,
    O_WRONLY,
)
from pathlib import Path
from stat import S_IFIFO, S_IFREG
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    PropertyMock,
    call,
    patch,
    sentinel,
)

from video_library.batch import (
    ListedFile,
    SaveFile,
    _BadFile,
    _BadMember,
    _entries_of,
    _finite_number,
    _is_utc_time,
    _listing_state_of,
    _members,
    _names_a_listing,
    _read_whole,
    _shown,
    _write_whole,
)

SRC = 'video_library.batch'
DOCUMENT = 'a JSON object with format, version, root, state and files'
ENTRY = 'an object with path, kind, size, mtime_ns and facts'
SIZE = 'a whole number of bytes, 0 or more'
TIME = 'a whole number of nanoseconds, 0 or more, or null'
KIND = 'f for a file or d for a folder'
LONG_PATH = 'a' * 10000
CUT_PATH = f'{"a" * 200}...'
KNOWN_FORMAT = 'format "video-library-batch", version 1'
READS = 'the tool reads format "video-library-batch", version 1'
UTF8 = 'a text that encodes as UTF-8'


def entry(
    path: object, kind: object = 'f', size: object = 10, mtime: object = None
) -> dict[str, object]:
    """Return a save file entry of `path` without facts."""
    return {
        'path': path,
        'kind': kind,
        'size': size,
        'mtime_ns': mtime,
        'facts': {},
    }


def document(*entries: object, **members: object) -> dict[str, object]:
    """Return a save file document of format 1 that holds `entries`, with
    `members` in place of its own."""
    return {
        'format': 'video-library-batch',
        'version': 1,
        'root': None,
        'state': {},
        'files': list(entries),
        **members,
    }


class SaveFileTests(TestCase):
    """Unit tests for video_library.batch.SaveFile."""

    def setUp(t) -> None:
        t.save_file = SaveFile(Path('batch.json'))

    def test_files(t) -> None:
        t.save_file._document = document(
            entry('b.mkv', size=2),
            entry('a', kind='d'),
            entry('a/c.srt', size=3),
        )

        ret = t.save_file.files

        t.assertEqual(ret, [ListedFile('b.mkv', 2), ListedFile('a/c.srt', 3)])

    def test_folders(t) -> None:
        t.save_file._document = document(
            entry('b.mkv'), entry('a', kind='d'), entry('a/c', kind='d')
        )

        ret = t.save_file.folders

        t.assertEqual(ret, ['a', 'a/c'])

    def test__entries(t) -> None:
        with t.subTest('returns the entries by path'):
            t.save_file._document = document(
                entry('b'), entry('a', kind='d', mtime=0)
            )

            ret = t.save_file._entries

            t.assertEqual(
                ret, {'b': entry('b'), 'a': entry('a', kind='d', mtime=0)}
            )

        with t.subTest('refuses a path listed 2 times'):
            t.save_file._document = document(entry('a'), entry('a', kind='d'))

            with t.assertRaises(ValueError) as caught:
                t.save_file._entries

            t.assertEqual(
                str(caught.exception),
                'bad save file batch.json: files entry 2: path listed 2 '
                'times: a; one entry per path',
            )

        with t.subTest('cuts a long path'):
            t.save_file._document = document(
                entry(LONG_PATH), entry(LONG_PATH, kind='d')
            )

            with t.assertRaises(ValueError) as caught:
                t.save_file._entries

            t.assertEqual(
                str(caught.exception),
                'bad save file batch.json: files entry 2: path listed 2 '
                f'times: {CUT_PATH}; one entry per path',
            )

    @patch.object(SaveFile, '_format', new_callable=PropertyMock)
    @patch.object(SaveFile, '_unknown_members', new_callable=PropertyMock)
    @patch.object(SaveFile, '_missing_members', new_callable=PropertyMock)
    def test__listed_entries(
        t,
        missing_members: PropertyMock,
        unknown_members: PropertyMock,
        format_: PropertyMock,
    ) -> None:
        missing_members.return_value = []
        unknown_members.return_value = []
        format_.return_value = KNOWN_FORMAT
        with t.subTest('returns the files of a document of format 1'):
            t.save_file._document = document(entry('a'))
            ret = t.save_file._listed_entries
            t.assertEqual(ret, [entry('a')])

        with t.subTest('returns the files of a document with a root'):
            t.save_file._document = document(entry('a'), root='r')
            ret = t.save_file._listed_entries
            t.assertEqual(ret, [entry('a')])
        for label, value, line in (
            (
                'refuses a document that is no object',
                [],
                f'not a JSON object; {DOCUMENT}',
            ),
            (
                'refuses files that are no list',
                document(files={}),
                'files; a list of entries',
            ),
            (
                'refuses a state that is no object',
                document(state=[]),
                'state; an object',
            ),
            (
                'refuses a root that is no text',
                document(root=1),
                'root; null or a text',
            ),
        ):
            with t.subTest(label):
                t.save_file._document = value

                with t.assertRaises(ValueError) as caught:
                    t.save_file._listed_entries

                t.assertEqual(
                    str(caught.exception), f'bad save file batch.json: {line}'
                )
        for label, missing, unknown, shown, line in (
            (
                'refuses a document without a member',
                ['files'],
                [],
                KNOWN_FORMAT,
                f'no member files; {DOCUMENT}',
            ),
            (
                'refuses an unknown member',
                [],
                ['extra'],
                KNOWN_FORMAT,
                f'unknown member "extra"; {DOCUMENT}',
            ),
            (
                'refuses another format or version',
                [],
                [],
                'format "other", version 1',
                f'format "other", version 1; {READS}',
            ),
        ):
            with t.subTest(label):
                t.save_file._document = document()
                missing_members.return_value = missing
                unknown_members.return_value = unknown
                format_.return_value = shown

                with t.assertRaises(ValueError) as caught:
                    t.save_file._listed_entries

                t.assertEqual(
                    str(caught.exception), f'bad save file batch.json: {line}'
                )

    @patch(
        f'{SRC}._finite_number',
        autospec=True,
        side_effect=_BadMember('number detail'),
    )
    @patch(f'{SRC}._read_whole', autospec=True)
    @patch(f'{SRC}._members', autospec=True, side_effect=_members)
    def test__document(
        t, members: Mock, read_whole: Mock, finite_number: Mock
    ) -> None:
        t.save_file._path = MagicMock(spec=Path)
        t.save_file._path.__str__.return_value = 'batch.json'
        t.save_file._path.read_bytes.return_value = b'{"read": "direct"}'
        with t.subTest('parses the JSON text of the save file'):
            read_whole.return_value = b'{"files": [1]}'

            ret = t.save_file._document

            t.assertEqual(ret, {'files': [1]})
            read_whole.assert_called_once_with(t.save_file._path)
            t.save_file._path.read_bytes.assert_not_called()
        for label, data, error in (
            (
                'refuses an empty file',
                b'',
                'Expecting value: line 1 column 1 (char 0)',
            ),
            (
                'refuses a file that is no UTF-8',
                b'\xff',
                (
                    "'utf-8' codec can't decode byte 0xff in position 0: "
                    'invalid start byte'
                ),
            ),
        ):
            with t.subTest(label):
                t.save_file.__dict__.pop('_document', None)
                read_whole.return_value = data

                with t.assertRaises(ValueError) as caught:
                    t.save_file._document

                t.assertEqual(
                    str(caught.exception),
                    f'bad save file batch.json: not JSON: {error}; {DOCUMENT}',
                )

        with t.subTest('refuses a file that nests past the depth limit'):
            t.save_file.__dict__.pop('_document', None)
            read_whole.return_value = b'[' * 100000

            with t.assertRaises(ValueError) as caught:
                t.save_file._document

            t.assertRegex(
                str(caught.exception),
                r'^bad save file batch\.json: not JSON: .+; a JSON object '
                r'with format, version, root, state and files$',
            )

        for label, text, argument in (
            ('passes a constant to _finite_number', b'[NaN]', 'NaN'),
            ('passes a number with an exponent to _finite_number',
             b'[1e999]', '1e999'),
        ):  # fmt: skip
            with t.subTest(label):
                t.save_file.__dict__.pop('_document', None)
                read_whole.return_value = text
                finite_number.reset_mock()

                with t.assertRaises(ValueError) as caught:
                    t.save_file._document

                t.assertEqual(
                    str(caught.exception),
                    'bad save file batch.json: number detail',
                )
                finite_number.assert_called_once_with(argument)

        with t.subTest('refuses a member that _members refuses'):
            t.save_file.__dict__.pop('_document', None)
            read_whole.return_value = b'{"a": 1}'
            members.reset_mock()
            members.side_effect = _BadMember('detail')

            with t.assertRaises(ValueError) as caught:
                t.save_file._document

            t.assertEqual(
                str(caught.exception), 'bad save file batch.json: detail'
            )
            members.assert_called_once_with([('a', 1)])

        with t.subTest('refuses a save file that _read_whole refuses'):
            t.save_file.__dict__.pop('_document', None)
            read_whole.side_effect = _BadFile('file detail')

            with t.assertRaises(ValueError) as caught:
                t.save_file._document

            t.assertEqual(
                str(caught.exception), 'bad save file batch.json: file detail'
            )

    def test__stop_head(t) -> None:
        with t.subTest('names the save file'):
            ret = t.save_file._stop_head
            t.assertEqual(ret, 'bad save file batch.json')

        with t.subTest('names the listing of a new save file'):
            t.save_file._source = Path('listing\x1b.tsv')
            ret = t.save_file._stop_head
            t.assertEqual(ret, 'bad listing listing\\x1b.tsv')

    def test__name(t) -> None:
        t.save_file._path = Path('batch\x1b.json')
        ret = t.save_file._name
        t.assertEqual(ret, 'batch\\x1b.json')

    def test__missing_members(t) -> None:
        t.save_file._document = {'format': 1, 'files': [], 'extra': 1}
        ret = t.save_file._missing_members
        t.assertEqual(ret, ['version', 'root', 'state'])

    def test__unknown_members(t) -> None:
        t.save_file._document = document(extra=1, more=2)
        ret = t.save_file._unknown_members
        t.assertEqual(ret, ['extra', 'more'])

    def test__format(t) -> None:
        t.save_file._document = document(format='other', version=True)
        ret = t.save_file._format
        t.assertEqual(ret, 'format "other", version true')

    @patch(f'{SRC}.path_problem', autospec=True, return_value='')
    def test__entry(t, path_problem: Mock) -> None:
        no_facts = entry('a')
        del no_facts['facts']
        with t.subTest('returns a valid entry'):
            ret = t.save_file._entry(1, entry('a', mtime=0))
            t.assertEqual(ret, entry('a', mtime=0))
            path_problem.assert_called_once_with('a')
        for label, value, line in (
            (
                'refuses an entry that is no object',
                'a',
                f'files entry 2; {ENTRY}',
            ),
            (
                'refuses an entry without a member',
                no_facts,
                f'files entry 2; {ENTRY}',
            ),
            (
                'refuses an entry with an unknown member',
                {**entry('a'), 'extra': 1},
                f'files entry 2; {ENTRY}',
            ),
            (
                'refuses a path that is no text',
                entry(5),
                'files entry 2: path 5; a non-empty text',
            ),
            (
                'refuses an empty path',
                entry(''),
                'files entry 2: path ""; a non-empty text',
            ),
            (
                'refuses a kind other than f or d',
                entry('a', kind='x'),
                f'files entry 2: kind of a: "x"; {KIND}',
            ),
            (
                'cuts a long value',
                entry('a', kind='x' * 50),
                f'files entry 2: kind of a: "{"x" * 39}...; {KIND}',
            ),
            (
                'cuts a long path in the line of a kind',
                entry(LONG_PATH, kind='x'),
                f'files entry 2: kind of {CUT_PATH}: "x"; {KIND}',
            ),
            (
                'refuses a size below 0',
                entry('a', size=-1),
                f'files entry 2: size of a: -1; {SIZE}',
            ),
            (
                'refuses a size of true',
                entry('a', size=True),
                f'files entry 2: size of a: true; {SIZE}',
            ),
            (
                'refuses a size of 1.0',
                entry('a', size=1.0),
                f'files entry 2: size of a: 1.0; {SIZE}',
            ),
            (
                'cuts a long path in the line of a size',
                entry(LONG_PATH, size=-1),
                f'files entry 2: size of {CUT_PATH}: -1; {SIZE}',
            ),
            (
                'refuses a time below 0',
                entry('a', mtime=-1),
                f'files entry 2: mtime_ns of a: -1; {TIME}',
            ),
            (
                'refuses a time of text',
                entry('a', mtime='1'),
                f'files entry 2: mtime_ns of a: "1"; {TIME}',
            ),
            (
                'cuts a long path in the line of a time',
                entry(LONG_PATH, mtime=-1),
                f'files entry 2: mtime_ns of {CUT_PATH}: -1; {TIME}',
            ),
            (
                'refuses a size above 2**63 - 1',
                entry('a', size=2**63),
                (
                    'files entry 2: size of a: 9223372036854775808; a whole '
                    'number of bytes, at most 9223372036854775807'
                ),
            ),
            (
                'refuses a time above 2**63 - 1',
                entry('a', mtime=2**63),
                (
                    'files entry 2: mtime_ns of a: 9223372036854775808; a '
                    'whole number of nanoseconds, at most 9223372036854775807'
                ),
            ),
            (
                'refuses facts that are no object',
                {**entry('a'), 'facts': []},
                'files entry 2: facts of a: []; an object',
            ),
            (
                'cuts a long path in the line of facts',
                {**entry(LONG_PATH), 'facts': []},
                f'files entry 2: facts of {CUT_PATH}: []; an object',
            ),
        ):
            with t.subTest(label):
                with t.assertRaises(ValueError) as caught:
                    t.save_file._entry(2, value)

                t.assertEqual(
                    str(caught.exception), f'bad save file batch.json: {line}'
                )

        with t.subTest('refuses a path that path_problem refuses'):
            path_problem.return_value = 'path problem: a'

            with t.assertRaises(ValueError) as caught:
                t.save_file._entry(3, entry('a'))

            t.assertEqual(
                str(caught.exception),
                'bad save file batch.json: files entry 3: path problem: a; '
                'a path inside the root',
            )

        with t.subTest('cuts a long path in the line of a refused path'):
            path_problem.return_value = f'path problem: {LONG_PATH}'

            with t.assertRaises(ValueError) as caught:
                t.save_file._entry(3, entry(LONG_PATH))

            t.assertEqual(
                str(caught.exception),
                'bad save file batch.json: files entry 3: path problem: '
                f'{"a" * 186}...; a path inside the root',
            )

        with t.subTest('returns an entry at 2**63 - 1'):
            path_problem.return_value = ''
            bound = entry('a', size=2**63 - 1, mtime=2**63 - 1)

            ret = t.save_file._entry(1, bound)

            t.assertEqual(ret, entry('a', size=2**63 - 1, mtime=2**63 - 1))

    @patch.object(
        SaveFile,
        '_step_lines',
        new_callable=PropertyMock,
        return_value=['step line'],
    )
    @patch.object(
        SaveFile,
        '_listing_line',
        new_callable=PropertyMock,
        return_value='listing line',
    )
    @patch.object(
        SaveFile,
        '_counts_line',
        new_callable=PropertyMock,
        return_value='counts line',
    )
    def test_status(
        t,
        counts_line: PropertyMock,
        listing_line: PropertyMock,
        step_lines: PropertyMock,
    ) -> None:
        ret = t.save_file.status

        t.assertEqual(
            ret,
            [
                'counts line',
                'save file: batch.json, format video-library-batch, version 1',
                'listing line',
                'step line',
            ],
        )

    @patch(
        f'{SRC}.counted',
        autospec=True,
        side_effect=lambda count, noun: f'[{count} {noun}]',
    )
    def test__counts_line(t, counted: Mock) -> None:
        t.save_file._document = document(
            entry('a', size=2),
            entry('b', size=3, mtime=1),
            entry('c', kind='d'),
        )

        ret = t.save_file._counts_line

        t.assertEqual(
            ret, 'batch: [2 file], [5 byte], [1 folder]; open steps: list'
        )

    def test__size(t) -> None:
        t.save_file._document = document(
            entry('a', size=2), entry('b', size=3), entry('c', kind='d')
        )

        ret = t.save_file._size

        t.assertEqual(ret, 5)

    @patch.object(SaveFile, '_steps', new_callable=PropertyMock)
    def test__open_steps(t, steps: PropertyMock) -> None:
        with t.subTest('names each step with an open entry'):
            steps.return_value = {
                'list': {'done': 1, 'open': 2},
                'read': {'done': 3, 'open': 0},
                'hash': {'done': 0, 'open': 1},
            }
            ret = t.save_file._open_steps
            t.assertEqual(ret, 'list, hash')

        with t.subTest('names no step'):
            steps.return_value = {'list': {'done': 1, 'open': 0}}
            ret = t.save_file._open_steps
            t.assertEqual(ret, 'none')

    @patch.object(
        SaveFile, '_known_times', new_callable=PropertyMock, return_value=1
    )
    @patch.object(
        SaveFile,
        '_entries',
        new_callable=PropertyMock,
        return_value={'a': {}, 'b': {}, 'c': {}},
    )
    def test__steps(
        t, entries: PropertyMock, known_times: PropertyMock
    ) -> None:
        ret = t.save_file._steps
        t.assertEqual(ret, {'list': {'done': 1, 'open': 2}})

    def test__known_times(t) -> None:
        t.save_file._document = document(
            entry('a', mtime=5), entry('b', mtime=0), entry('c')
        )

        ret = t.save_file._known_times

        t.assertEqual(ret, 2)

    @patch.object(SaveFile, '_listing_state', new_callable=PropertyMock)
    def test__listing_line(t, listing_state: PropertyMock) -> None:
        with t.subTest('names the listing and its change time'):
            listing_state.return_value = {
                'path': 'l\x1b.tsv',
                'modified': 'when',
            }

            ret = t.save_file._listing_line

            t.assertEqual(ret, 'listing: l\\x1b.tsv, modified when')

        with t.subTest('cuts a long path of the listing'):
            listing_state.return_value = {
                'path': LONG_PATH,
                'modified': 'when',
            }

            ret = t.save_file._listing_line

            t.assertEqual(ret, f'listing: {CUT_PATH}, modified when')

    @patch(f'{SRC}._is_utc_time', autospec=True)
    @patch(f'{SRC}._names_a_listing', autospec=True)
    def test__listing_state(
        t, names_a_listing: Mock, is_utc_time: Mock
    ) -> None:
        t.save_file._document = document(
            state={'listing': {'path': 'l.tsv', 'modified': 'when'}}
        )
        with t.subTest('returns the listing of the state'):
            names_a_listing.return_value = True
            is_utc_time.return_value = True

            ret = t.save_file._listing_state

            t.assertEqual(ret, {'path': 'l.tsv', 'modified': 'when'})
            names_a_listing.assert_called_once_with(
                {'listing': {'path': 'l.tsv', 'modified': 'when'}}
            )
            is_utc_time.assert_called_once_with('when')

        with t.subTest('refuses a state that names no listing'):
            names_a_listing.reset_mock()
            names_a_listing.return_value = False

            with t.assertRaises(ValueError) as caught:
                t.save_file._listing_state

            t.assertEqual(
                str(caught.exception),
                'bad save file batch.json: state; an object with listing, '
                'an object of the texts path and modified',
            )

        with t.subTest('refuses a change time in another form'):
            names_a_listing.return_value = True
            is_utc_time.return_value = False

            with t.assertRaises(ValueError) as caught:
                t.save_file._listing_state

            t.assertEqual(
                str(caught.exception),
                'bad save file batch.json: state; listing modified in the '
                'form YYYY-MM-DDTHH:MM:SSZ',
            )

    @patch.object(SaveFile, '_steps', new_callable=PropertyMock)
    def test__step_lines(t, steps: PropertyMock) -> None:
        steps.return_value = {
            'list': {'done': 1, 'open': 2},
            'read': {'done': 3, 'open': 0},
        }

        ret = t.save_file._step_lines

        t.assertEqual(
            ret, ['step list: 1 done, 2 open', 'step read: 3 done, 0 open']
        )

    @patch(f'{SRC}._entries_of', autospec=True)
    @patch(f'{SRC}.Listing', autospec=True)
    @patch(f'{SRC}.table_lines', autospec=True)
    @patch(
        f'{SRC}._listing_state_of',
        autospec=True,
        return_value={'path': 'l.tsv', 'modified': 'when'},
    )
    @patch(f'{SRC}._write_whole', autospec=True)
    def test_make(
        t,
        write_whole: Mock,
        listing_state_of: Mock,
        table_lines: Mock,
        listing: Mock,
        entries_of: Mock,
    ) -> None:
        t.save_file._path = MagicMock(spec=Path)
        t.save_file._path.__str__.return_value = 'batch.json'
        t.save_file._path.is_symlink.return_value = False
        t.save_file._path.exists.return_value = False
        with t.subTest('writes a new save file of the listing'):
            entries_of.return_value = [entry('a')]

            t.save_file.make(Path('listing.tsv'))

            t.assertEqual(
                t.save_file._document,
                {
                    'format': 'video-library-batch',
                    'version': 1,
                    'root': None,
                    'state': {'listing': listing_state_of.return_value},
                    'files': [entry('a')],
                },
            )
            listing_state_of.assert_called_once_with(Path('listing.tsv'))
            table_lines.assert_called_once_with(Path('listing.tsv'))
            listing.assert_called_once_with(table_lines.return_value)
            entries_of.assert_called_once_with(listing.return_value)
            write_whole.assert_called_once_with(
                t.save_file._path, t.save_file._data, new=True
            )
        for label, entries, line in (
            (
                'refuses a path listed 2 times',
                [entry('a'), entry('a')],
                'files entry 2: path listed 2 times: a; one entry per path',
            ),
            (
                'refuses a file and a folder on one path',
                [entry('a', kind='d'), entry('a')],
                'files entry 2: path listed 2 times: a; one entry per path',
            ),
            (
                'refuses a size below 0',
                [entry('a', size=-1)],
                f'files entry 1: size of a: -1; {SIZE}',
            ),
        ):
            with t.subTest(label):
                write_whole.reset_mock()
                entries_of.return_value = entries

                with t.assertRaises(ValueError) as caught:
                    t.save_file.make(Path('listing.tsv'))

                t.assertEqual(
                    str(caught.exception), f'bad listing listing.tsv: {line}'
                )
                write_whole.assert_not_called()

        with t.subTest('refuses a save file that appears before the rename'):
            write_whole.reset_mock()
            entries_of.return_value = [entry('a')]
            write_whole.side_effect = FileExistsError(17, 'File exists')

            with t.assertRaises(FileExistsError) as caught:
                t.save_file.make(Path('listing.tsv'))

            t.assertEqual(
                str(caught.exception),
                'save file exists: batch.json; import writes a new save file '
                'only',
            )

        with t.subTest('refuses a save file that exists'):
            write_whole.reset_mock()
            write_whole.side_effect = None
            table_lines.reset_mock()
            t.save_file._path.exists.return_value = True

            with t.assertRaises(FileExistsError) as caught:
                t.save_file.make(Path('listing.tsv'))

            t.assertEqual(
                str(caught.exception),
                'save file exists: batch.json; import writes a new save file '
                'only',
            )
            write_whole.assert_not_called()
            table_lines.assert_not_called()

        with t.subTest('refuses a save path that is a symbolic link'):
            t.save_file._path.is_symlink.return_value = True

            with t.assertRaises(ValueError) as caught:
                t.save_file.make(Path('listing.tsv'))

            t.assertEqual(
                str(caught.exception),
                'save file is a symbolic link: batch.json; import writes a '
                'regular file only',
            )
            write_whole.assert_not_called()
            table_lines.assert_not_called()

    def test__exists_line(t) -> None:
        t.save_file._path = Path('batch\x1b.json')

        ret = t.save_file._exists_line

        t.assertEqual(
            ret,
            'save file exists: batch\\x1b.json; import writes a new save '
            'file only',
        )

    @patch.object(SaveFile, '_valid_document', new_callable=PropertyMock)
    def test__data(t, valid_document: PropertyMock) -> None:
        valid_document.return_value = {
            'format': 'video-library-batch',
            'files': [{'path': 'é', 'mtime_ns': None}],
        }

        ret = t.save_file._data

        t.assertTrue(
            ret.startswith(b'{\n  "format": "video-library-batch",\n')
        )
        t.assertIn(b'\n      "path": "\xc3\xa9",\n', ret)
        t.assertTrue(ret.endswith(b'\n}\n'))

        with t.subTest('refuses a number that JSON does not define'):
            t.save_file._source = Path('listing.tsv')
            valid_document.return_value = {'facts': {'a': float('inf')}}

            with t.assertRaises(ValueError) as caught:
                t.save_file._data

            t.assertEqual(
                str(caught.exception),
                'bad save file batch.json: value NaN or an infinity; a finite '
                'number',
            )

    @patch.object(SaveFile, '_entries', new_callable=PropertyMock)
    def test__valid_document(t, entries: PropertyMock) -> None:
        t.save_file._document = document(entry('a'))
        entries.return_value = {'a': sentinel.entry}

        ret = t.save_file._valid_document

        t.assertEqual(ret, document(sentinel.entry))


class ListingStateOfTests(TestCase):
    """Unit tests for video_library.batch._listing_state_of."""

    def test_returns_the_path_and_the_change_time(t) -> None:
        source = MagicMock(spec=Path)
        source.__str__.return_value = 'listing.tsv'
        source.stat.return_value = Mock(spec=['st_mtime'], st_mtime=86400.0)

        ret = _listing_state_of(source)

        t.assertEqual(
            ret, {'path': 'listing.tsv', 'modified': '1970-01-02T00:00:00Z'}
        )


class EntriesOfTests(TestCase):
    """Unit tests for video_library.batch._entries_of."""

    def test_returns_an_entry_of_each_listed_path_by_path(t) -> None:
        listing = Mock(
            spec=['rows'],
            rows=[('d', 4096, ''), ('f', 7, 'b.mkv'), ('d', 4096, 'a')],
        )

        ret = _entries_of(listing)

        t.assertEqual(
            ret, [entry('a', kind='d', size=4096), entry('b.mkv', size=7)]
        )


class WriteWholeTests(TestCase):
    """Unit tests for video_library.batch._write_whole."""

    def setUp(t) -> None:
        t.path = MagicMock(spec=Path)
        t.path.name = 'batch.json'
        t.path.__str__.return_value = 'batch.json'
        t.path.parent.__str__.return_value = 'films'

    @patch(f'{SRC}.FILE_MODE', new=sentinel.mode)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_writes_a_temporary_file_and_replaces_the_file(
        t, os: Mock, token_hex: Mock
    ) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]
        file = call.fdopen().__enter__()

        _write_whole(t.path, b'data')

        token_hex.assert_called_once_with(8)
        t.assertEqual(
            os.mock_calls,
            [
                call.open(t.path.parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC),
                call.open(
                    '.batch.json.feed',
                    O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
                    sentinel.mode,
                    dir_fd=sentinel.folder,
                ),
                call.fdopen(sentinel.descriptor, 'wb'),
                call.fdopen().__enter__(),
                call.fchmod(sentinel.descriptor, sentinel.mode),
                file.write(b'data'),
                file.flush(),
                call.fsync(sentinel.descriptor),
                call.fdopen().__exit__(None, None, None),
                call.replace(
                    '.batch.json.feed',
                    'batch.json',
                    src_dir_fd=sentinel.folder,
                    dst_dir_fd=sentinel.folder,
                ),
                call.fsync(sentinel.folder),
                call.close(sentinel.folder),
            ],
        )

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_renames_a_new_file_without_a_replace(
        t, os: Mock, token_hex: Mock, rename: Mock
    ) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]
        os.attach_mock(rename, 'noreplace_rename')

        _write_whole(t.path, b'data', new=True)

        os.replace.assert_not_called()
        t.assertEqual(
            os.mock_calls[-3:],
            [
                call.noreplace_rename(
                    '.batch.json.feed', 'batch.json', sentinel.folder
                ),
                call.fsync(sentinel.folder),
                call.close(sentinel.folder),
            ],
        )

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_cleans_up_at_a_stop(
        t, os: Mock, token_hex: Mock, rename: Mock
    ) -> None:
        file = os.fdopen.return_value.__enter__.return_value
        removal = call('.batch.json.feed', dir_fd=sentinel.folder)
        flush = (
            'save file written: batch.json; the flush of its folder failed: '
            'flush'
        )
        for label, new, stop, effect, removals, text in (
            ('stops at the create of the temporary file', False, os.open,
             [sentinel.folder, OSError('stop')], [], 'stop'),
            ('stops at the mode of the temporary file', False, os.fchmod,
             OSError('stop'), [removal], 'stop'),
            ('stops at the write', False, file.write, OSError('stop'),
             [removal], 'stop'),
            ('stops at the flush of the temporary file', False, os.fsync,
             OSError('stop'), [removal], 'stop'),
            ('stops at the replace', False, os.replace, OSError('stop'),
             [removal], 'stop'),
            ('stops at the rename', True, rename, FileExistsError('stop'),
             [removal], 'stop'),
            ('stops at the flush of the folder', False, os.fsync,
             [None, OSError('flush')], [], flush),
        ):  # fmt: skip
            with t.subTest(label):
                os.reset_mock(side_effect=True)
                file.write.side_effect = rename.side_effect = None
                os.open.side_effect = [sentinel.folder, sentinel.descriptor]
                stop.side_effect = effect

                with t.assertRaises(OSError) as caught:
                    _write_whole(t.path, b'data', new=new)

                t.assertEqual(str(caught.exception), text)
                t.assertEqual(os.unlink.call_args_list, removals)
                os.close.assert_called_once_with(sentinel.folder)

    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_keeps_the_stop_when_the_temporary_file_is_gone(
        t, os: Mock, token_hex: Mock
    ) -> None:
        os.open.side_effect = [sentinel.folder, sentinel.descriptor]
        os.replace.side_effect = OSError('stop')
        os.unlink.side_effect = FileNotFoundError('gone')

        with t.assertRaises(OSError) as caught:
            _write_whole(t.path, b'data')

        t.assertEqual(str(caught.exception), 'stop')
        os.unlink.assert_called_once_with(
            '.batch.json.feed', dir_fd=sentinel.folder
        )
        os.close.assert_called_once_with(sentinel.folder)

    @patch(f'{SRC}.rename', autospec=True)
    @patch(f'{SRC}.token_hex', autospec=True, return_value='feed')
    @patch(f'{SRC}.os', autospec=True)
    def test_names_the_temporary_file_in_its_folder_at_a_stop(
        t, os: Mock, token_hex: Mock, rename: Mock
    ) -> None:
        t.path.parent.__truediv__.side_effect = 'films/{}'.format
        name = '.batch.json.feed'
        denied = "[Errno 13] Permission denied: 'films/.batch.json.feed'"
        for label, new, stop, effect, text in (
            ('stops at the create of the temporary file', False, os.open,
             [sentinel.folder, PermissionError(13, 'Permission denied', name)],
             denied),
            ('stops at the replace', False, os.replace,
             PermissionError(13, 'Permission denied', name, None,
                             'batch.json'),
             f"{denied} -> 'films/batch.json'"),
            ('stops at the rename', True, rename,
             FileExistsError(17, 'File exists', name, None, 'batch.json'),
             ("[Errno 17] File exists: 'films/.batch.json.feed' -> "
              "'films/batch.json'")),
            ('stops at the removal of the temporary file', False, os.unlink,
             PermissionError(13, 'Permission denied', name), denied),
        ):  # fmt: skip
            with t.subTest(label):
                os.reset_mock(side_effect=True)
                rename.side_effect = None
                os.open.side_effect = [sentinel.folder, sentinel.descriptor]
                os.replace.side_effect = OSError('stop')
                stop.side_effect = effect

                with t.assertRaises(OSError) as caught:
                    _write_whole(t.path, b'data', new=new)

                t.assertEqual(str(caught.exception), text)

    @patch(f'{SRC}.os', autospec=True)
    def test_names_the_save_file_and_a_missing_folder(t, os: Mock) -> None:
        os.open.side_effect = FileNotFoundError('folder')

        with t.assertRaises(OSError) as caught:
            _write_whole(t.path, b'data')

        t.assertEqual(
            str(caught.exception), 'no folder films for save file batch.json'
        )
        t.assertIsInstance(caught.exception, FileNotFoundError)
        t.assertEqual(
            os.mock_calls,
            [call.open(t.path.parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC)],
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_keeps_a_stop_at_the_open_of_the_folder(t, os: Mock) -> None:
        stop = PermissionError(13, 'Permission denied', 'films')
        os.open.side_effect = stop

        with t.assertRaises(OSError) as caught:
            _write_whole(t.path, b'data')

        t.assertIs(caught.exception, stop)
        t.assertEqual(
            str(caught.exception), "[Errno 13] Permission denied: 'films'"
        )
        t.assertEqual(
            os.mock_calls,
            [call.open(t.path.parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC)],
        )


class ShownTests(TestCase):
    """Unit tests for video_library.batch._shown."""

    def test_escapes_a_text(t) -> None:
        ret = _shown('a\x1b')
        t.assertEqual(ret, 'a\\x1b')

    def test_cuts_a_long_text(t) -> None:
        with t.subTest('default parameters'):
            ret = _shown('a' * 50)
            t.assertEqual(ret, f'{"a" * 40}...')

        with t.subTest('keeps a text of the cut length'):
            ret = _shown('a' * 200, 200)
            t.assertEqual(ret, 'a' * 200)

        with t.subTest('cuts at the given length'):
            ret = _shown('a' * 201, 200)
            t.assertEqual(ret, f'{"a" * 200}...')

        with t.subTest('cuts the escaped text'):
            ret = _shown('\x1b' * 20)
            t.assertEqual(ret, '\\x1b' * 10 + '...')


class ReadWholeTests(TestCase):
    """Unit tests for video_library.batch._read_whole."""

    @patch(f'{SRC}.os', autospec=True)
    def test_reads_the_regular_file_without_a_block(t, os: Mock) -> None:
        os.O_RDONLY, os.O_NOCTTY = O_RDONLY, O_NOCTTY
        os.O_NONBLOCK = O_NONBLOCK
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        file = os.fdopen.return_value.__enter__.return_value
        file.read.return_value = b'data'

        ret = _read_whole(Path('batch.json'))

        t.assertEqual(ret, b'data')
        os.stat.assert_called_once_with(Path('batch.json'))
        os.open.assert_called_once_with(
            Path('batch.json'), O_RDONLY | O_NOCTTY | O_NONBLOCK
        )
        os.fdopen.assert_called_once_with(
            os.open.return_value, 'rb', closefd=False
        )
        os.fstat.assert_called_once_with(os.open.return_value)
        file.read.assert_called_once_with(268435457)
        os.close.assert_called_once_with(os.open.return_value)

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

                with t.assertRaises(_BadFile) as caught:
                    _read_whole(Path('batch.json'))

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
            _read_whole(Path('batch.json'))

        t.assertEqual(
            str(caught.exception),
            "[Errno 2] No such file or directory: 'batch.json'",
        )

    @patch(f'{SRC}.os', autospec=True)
    def test_refuses_a_file_above_256_mib(t, os: Mock) -> None:
        os.stat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        os.fstat.return_value = Mock(spec=['st_mode'], st_mode=S_IFREG)
        data = MagicMock(spec=bytes)
        os.fdopen.return_value.__enter__.return_value.read.return_value = data
        with t.subTest('keeps a file of 256 MiB'):
            data.__len__.return_value = 268435456
            ret = _read_whole(Path('batch.json'))
            t.assertIs(ret, data)

        with t.subTest('refuses a file of 256 MiB and 1 byte'):
            data.__len__.return_value = 268435457

            with t.assertRaises(_BadFile) as caught:
                _read_whole(Path('batch.json'))

            t.assertEqual(
                str(caught.exception),
                'more than 268435456 bytes; a save file of at most '
                '268435456 bytes',
            )


class MembersTests(TestCase):
    """Unit tests for video_library.batch._members."""

    def test_returns_the_object_of_the_members(t) -> None:
        ret = _members([('a', 1), ('b', ['c'])])
        t.assertEqual(ret, {'a': 1, 'b': ['c']})

    def test_refuses_a_member(t) -> None:
        for label, pairs, line in (
            (
                'refuses a member listed 2 times',
                [('a', 1), ('a', 2)],
                'member "a" 2 times; one value per member',
            ),
            (
                'refuses a key that does not encode as UTF-8',
                [('\udc80', 1)],
                f'member "\\udc80": "\\udc80"; {UTF8}',
            ),
            (
                'refuses a text that does not encode as UTF-8',
                [('a', 'b\udc80')],
                f'member "a": "b\\udc80"; {UTF8}',
            ),
            (
                'refuses a text in a list',
                [('a', ['b', ['\udc80']])],
                f'member "a": "\\udc80"; {UTF8}',
            ),
        ):
            with t.subTest(label):
                with t.assertRaises(_BadMember) as caught:
                    _members(pairs)

                t.assertEqual(str(caught.exception), line)


class FiniteNumberTests(TestCase):
    """Unit tests for video_library.batch._finite_number."""

    def test_returns_a_finite_number(t) -> None:
        ret = _finite_number('-1.5e3')
        t.assertEqual(ret, -1500.0)

    def test_refuses_a_number_that_is_not_finite(t) -> None:
        for text, shown in (
            ('NaN', 'NaN'),
            ('Infinity', 'Infinity'),
            ('-Infinity', '-Infinity'),
            ('1e999', '1e999'),
            ('-1e999', '-1e999'),
            (f'{"1" * 50}e999', f'{"1" * 40}...'),
        ):
            with t.subTest(f'refuses {shown}'):
                with t.assertRaises(_BadMember) as caught:
                    _finite_number(text)

                t.assertEqual(
                    str(caught.exception), f'value {shown}; a finite number'
                )


class NamesAListingTests(TestCase):
    """Unit tests for video_library.batch._names_a_listing."""

    def test_returns_whether_the_state_names_a_listing(t) -> None:
        for label, state, expected in (
            (
                'returns True for a listing of a path and a time',
                {'listing': {'path': 'l', 'modified': 'm'}},
                True,
            ),
            ('returns False for a state that is no object', [], False),
            ('returns False for a state without a listing', {}, False),
            (
                'returns False for a listing that is no object',
                {'listing': 'l'},
                False,
            ),
            (
                'returns False for a listing without a time',
                {'listing': {'path': 'l'}},
                False,
            ),
            (
                'returns False for a path that is no text',
                {'listing': {'path': 1, 'modified': 'm'}},
                False,
            ),
        ):
            with t.subTest(label):
                ret = _names_a_listing(state)
                t.assertIs(ret, expected)


class IsUtcTimeTests(TestCase):
    """Unit tests for video_library.batch._is_utc_time."""

    def test_returns_whether_the_text_is_a_time_in_utc(t) -> None:
        for label, text, expected in (
            ('returns True for a time in UTC', '2001-02-03T04:05:06Z', True),
            ('returns False for a word', 'when', False),
            (
                'returns False for a time with a line feed',
                '2001-02-03T04:05:06Z\n',
                False,
            ),
            (
                'returns False for a time with planted text',
                '2001-02-03T04:05:06Z; step crc32: 9 done, 0 open',
                False,
            ),
            (
                'returns False for a time without its zone',
                '2001-02-03T04:05:06',
                False,
            ),
            (
                'returns False for a time with a space',
                '2001-02-03 04:05:06Z',
                False,
            ),
            (
                'returns False for a digit of another script',
                '2001-02-03T04:05:0\u0666Z',
                False,
            ),
        ):
            with t.subTest(label):
                ret = _is_utc_time(text)
                t.assertIs(ret, expected)
