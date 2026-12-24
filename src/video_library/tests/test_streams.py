from pathlib import Path
from unittest import TestCase
from unittest.mock import ANY, Mock, call, patch, sentinel

from video_library.streams import (
    StreamRow,
    StreamTable,
    Track,
    _channel_count,
    _check_writers,
    _track_cell,
    stream_line,
    trusted_lines,
)

SRC = 'video_library.streams'
HEADER = (
    'path\tsize\tcontainer\tduration_s\ttruncated\tvideo_format\t'
    'video_profile\twidth\theight\tbit_depth\thdr_format\ttransfer\t'
    'audio\tsubtitles\terror\n'
)


def fields(**values: str) -> dict[str, str]:
    """Return a stream row with empty cells except `values`."""
    names = HEADER.rstrip('\n').split('\t')
    return {name: values.get(name, '') for name in names}


def row_of(path: str) -> Mock:
    """Return a stream row double of `path`."""
    return Mock(spec=['path'], path=path)


class StreamRowTests(TestCase):
    """Unit tests for video_library.streams.StreamRow."""

    def setUp(t) -> None:
        t.stream_row = StreamRow(fields(container='Matroska'))

    def test_path(t) -> None:
        for label, row_fields, expected in (
            ('gives the path', {'path': 'x/video.mkv'}, 'x/video.mkv'),
            ('is empty in a row that ends before it', {'size': '10'}, ''),
        ):
            with t.subTest(label):
                t.stream_row._fields = row_fields

                ret = t.stream_row.path

                t.assertEqual(ret, expected)

    @patch.object(StreamRow, '_track_faults', new=['c'])
    @patch.object(StreamRow, '_size_faults', new=['b'])
    @patch.object(StreamRow, '_number_faults', new=['a'])
    def test_faults(t) -> None:
        ret = t.stream_row.faults

        t.assertEqual(ret, ['a', 'b', 'c'])

    def test__number_faults(t) -> None:
        for name, value, shown, empty in (
            ('width', '1920 pixels', '1920 pixels', 'width and height'),
            ('height', '-1', '-1', 'width and height'),
            ('bit_depth', '1234567890', '1234567890', 'bit_depth'),
            ('width', '\u0661', '\u0661', 'width and height'),
            ('height', '1080\x1b', '1080\\x1b', 'width and height'),
        ):
            with t.subTest('names a value that is not a number', value=value):
                t.stream_row._fields = fields(path='a\x1b', **{name: value})

                ret = t.stream_row._number_faults

                t.assertEqual(
                    ret,
                    [
                        (
                            f'holds a {name} that is not a number of 1 to 9 '
                            f"digits: '{shown}', for 'a\\x1b'; correct it, or "
                            f'leave {empty} empty'
                        )
                    ],
                )

        with t.subTest('takes numbers and empty fields'):
            t.stream_row._fields = fields(width='1920', height='123456789')

            ret = t.stream_row._number_faults

            t.assertEqual(ret, [])

    def test_each_fault_cuts_a_long_field(t) -> None:
        path, value = 'p' * 201, 'v' * 201
        for name, row_fields in (
            ('_number_faults', {'bit_depth': value}),
            ('_size_faults', {'width': value}),
            ('_track_faults', {'audio': value}),
        ):
            with t.subTest(name):
                t.stream_row = StreamRow(fields(path=path, **row_fields))

                [ret] = getattr(t.stream_row, name)

                t.assertIn(f": '{'v' * 200}'..., for '{'p' * 200}'...; ", ret)

    def test__size_faults(t) -> None:
        for label, width, height, expected in (
            (
                'names a width alone',
                '19\x1b',
                '',
                [
                    (
                        "holds a width without a height: '19\\x1b', for "
                        "'a\\x1b'; "
                        'give both or leave both empty'
                    )
                ],
            ),
            (
                'names a height alone',
                '',
                '1080',
                [
                    (
                        "holds a height without a width: '1080', for "
                        "'a\\x1b'; give "
                        'both or leave both empty'
                    )
                ],
            ),
            ('takes both', '1920', '1080', []),
            ('takes neither', '', '', []),
        ):
            with t.subTest(label):
                t.stream_row._fields = fields(
                    path='a\x1b', width=width, height=height
                )

                ret = t.stream_row._size_faults

                t.assertEqual(ret, expected)

    def test__track_faults(t) -> None:
        with t.subTest('names each track out of form'):
            t.stream_row._fields = fields(path='a\x1b')
            t.stream_row._track_cells = [
                'en:AAC:2:',
                'T\x1b',
                'en:DTS:6 ch:',
                'en:E:AC-3:6:',
                'en:DTS:8 / 6 / 2:',
            ]

            ret = t.stream_row._track_faults

            t.assertEqual(
                ret,
                [
                    (
                        "holds an audio track out of form: 'T\\x1b', for "
                        "'a\\x1b'; give each track as "
                        '<Language>:<Format>:<Channels>:<Title>, with '
                        "<Channels> as 6, as 8 / 6, or empty, and with ' | ' "
                        'only between 2 tracks'
                    ),
                    (
                        "holds an audio track out of form: 'en:DTS:6 ch:', "
                        'for '
                        "'a\\x1b'; give each track as "
                        '<Language>:<Format>:<Channels>:<Title>, with '
                        "<Channels> as 6, as 8 / 6, or empty, and with ' | ' "
                        'only between 2 tracks'
                    ),
                    (
                        "holds an audio track out of form: 'en:E:AC-3:6:', "
                        'for '
                        "'a\\x1b'; give each track as "
                        '<Language>:<Format>:<Channels>:<Title>, with '
                        "<Channels> as 6, as 8 / 6, or empty, and with ' | ' "
                        'only between 2 tracks'
                    ),
                    (
                        "holds an audio track out of form: 'en:DTS:8 / 6 / "
                        "2:', "
                        "for 'a\\x1b'; give each track as "
                        '<Language>:<Format>:<Channels>:<Title>, with '
                        "<Channels> as 6, as 8 / 6, or empty, and with ' | ' "
                        'only between 2 tracks'
                    ),
                ],
            )

        for cell in ('en:DTS:8 / 6:', ':AAC::', 'en:AAC:2:Name: One\r'):
            with t.subTest('takes a track in form', cell=cell):
                t.stream_row._track_cells = [cell]

                ret = t.stream_row._track_faults

                t.assertEqual(ret, [])

    def test__track_cells(t) -> None:
        t.stream_row._fields = fields(audio='en:AAC:2: |  | ja:AAC:2:a|b')

        ret = t.stream_row._track_cells

        t.assertEqual(ret, ['en:AAC:2:', 'ja:AAC:2:a|b'])

    def test_container(t) -> None:
        with t.subTest('returns the container'):
            ret = t.stream_row.container
            t.assertEqual(ret, 'Matroska')

        with t.subTest('keeps a value with a visible character'):
            t.stream_row._fields = fields(container=' \rMPEG-4\x00')
            ret = t.stream_row.container
            t.assertEqual(ret, ' \rMPEG-4\x00')

        for name, container in (
            ('empty', ''),
            ('a carriage return', '\r'),
            ('a NUL', '\x00'),
            ('a space', ' '),
            ('white space and control characters', ' \t\x1b\x7f\x85 '),
        ):
            with t.subTest('returns empty for a value of', value=name):
                t.stream_row._fields = fields(container=container)
                ret = t.stream_row.container
                t.assertEqual(ret, '')

    def test_resolution(t) -> None:
        for width, height, expected in (
            ('3840', '2160', '2160p'),
            ('1920', '800', '1080p'),
            ('1862', '1048', '1080p'),
            ('1280', '720', '720p'),
            ('640', '480', '480p'),
            ('', '', ''),
        ):
            with t.subTest(f'{width}x{height}'):
                t.stream_row._fields = fields(width=width, height=height)
                ret = t.stream_row.resolution
                t.assertEqual(ret, expected)

    def test_video(t) -> None:
        for video_format, depth, expected in (
            ('HEVC', '10', 'HEVC 10-bit'),
            ('AVC', '8', 'AVC'),
            ('', '', ''),
        ):
            with t.subTest(expected or 'empty'):
                t.stream_row._fields = fields(
                    video_format=video_format, bit_depth=depth
                )
                ret = t.stream_row.video
                t.assertEqual(ret, expected)

    def test_hdr(t) -> None:
        for hdr_format, expected in (
            ('Dolby Vision / SMPTE ST 2086', 'Dolby Vision, HDR10'),
            ('SMPTE ST 2094 App 4', 'HDR10+'),
            ('Other Format', 'Other Format'),
            ('', ''),
        ):
            with t.subTest(expected or 'empty'):
                t.stream_row._fields = fields(hdr_format=hdr_format)
                ret = t.stream_row.hdr
                t.assertEqual(ret, expected)

    def test_audio(t) -> None:
        for tracks, expected in (
            (
                [
                    Track('en', 'E-AC-3', 6, ''),
                    Track('ja', 'E-AC-3', 6, ''),
                    Track('en', 'AAC', 2, 'commentary'),
                ],
                'E-AC-3 5.1, AAC 2.0',
            ),
            (
                [
                    Track('en', 'MLP FBA', 8, 'TrueHD 7.1 Atmos'),
                    Track('en', 'AC-3', 1, ''),
                    Track('en', 'DTS', 3, ''),
                ],
                'TrueHD 7.1 Atmos, AC-3 1.0, DTS 3ch',
            ),
            (
                [
                    Track('en', 'AAC', None, ''),
                    Track('en', 'MLP FBA', None, 'Atmos'),
                    Track('en', '', None, ''),
                ],
                'AAC, TrueHD Atmos',
            ),
            ([], ''),
        ):
            with t.subTest(expected or 'empty'):
                t.stream_row._tracks = tracks
                ret = t.stream_row.audio
                t.assertEqual(ret, expected)

    def test_languages(t) -> None:
        t.stream_row._tracks = [
            Track('en-US', 'AAC', 2, ''),
            Track('', 'AAC', 2, ''),
            Track('ja', 'AAC', 2, ''),
            Track('en', 'AAC', 2, ''),
        ]

        ret = t.stream_row.languages

        t.assertEqual(ret, 'en, ja')

    def test__tracks(t) -> None:
        for label, cells, expected in (
            (
                'splits a track at its first 3 colons',
                ['en:E-AC-3:6:Name: One', ':AAC:2:'],
                [
                    Track('en', 'E-AC-3', 6, 'Name: One'),
                    Track('', 'AAC', 2, ''),
                ],
            ),
            (
                'reads the open channel values',
                ['en:AAC::', 'en:DTS:8 / 6:'],
                [Track('en', 'AAC', None, ''), Track('en', 'DTS', 8, '')],
            ),
            ('gives no track without a cell', [], []),
        ):
            with t.subTest(label):
                vars(t.stream_row).pop('_tracks', None)
                t.stream_row._track_cells = cells

                ret = t.stream_row._tracks

                t.assertEqual(ret, expected)


class StreamLineTests(TestCase):
    """Unit tests for video_library.streams.stream_line."""

    @patch(f'{SRC}._track_cell', autospec=True, side_effect=['a', 'b\x1bc'])
    def test_stream_line(t, track_cell: Mock) -> None:
        with t.subTest('replaces each character that breaks the form'):
            ret = stream_line(
                path='in/a\tb.mkv',
                container='Matro\nska',
                video_format='A\rVC',
                size=(1920, 1080),
                bit_depth=10,
                hdr_format='x\u2028y\ud800z',
                tracks=[sentinel.first, sentinel.second],
            )

            t.assertEqual(
                ret,
                'in/a b.mkv\tMatro ska\tA VC\t1920\t1080\t10\tx y z\ta | b c',
            )
            t.assertEqual(
                track_cell.mock_calls,
                [call(sentinel.first), call(sentinel.second)],
            )

        with t.subTest('leaves the field of an absent value empty'):
            ret = stream_line(
                path='a.mkv',
                container='',
                video_format='',
                size=None,
                bit_depth=None,
                hdr_format='',
                tracks=[],
            )

            t.assertEqual(ret, 'a.mkv\t\t\t\t\t\t\t')


class TrackCellTests(TestCase):
    """Unit tests for video_library.streams._track_cell."""

    def test__track_cell(t) -> None:
        for label, track, expected in (
            (
                'joins the 4 parts',
                Track('en', 'AAC', 2, 'One: Two'),
                'en:AAC:2:One: Two',
            ),
            (
                'replaces each separator inside a part',
                Track('e:n', 'A:A|C', None, 'One | Two |'),
                'e n:A A/C::One / Two /',
            ),
        ):
            with t.subTest(label):
                ret = _track_cell(track)

                t.assertEqual(ret, expected)


class ChannelCountTests(TestCase):
    """Unit tests for video_library.streams._channel_count."""

    def test__channel_count(t) -> None:
        for label, value, expected in (
            ('returns 1 number', '6', 6),
            ('returns the first of 2 numbers', '8 / 6', 8),
            ('returns None for an empty value', '', None),
        ):
            with t.subTest(label):
                ret = _channel_count(value)

                t.assertEqual(ret, expected)


class TrustedLinesTests(TestCase):
    """Unit tests for video_library.streams.trusted_lines."""

    @patch(f'{SRC}._check_writers', autospec=True)
    @patch(f'{SRC}.table_lines', autospec=True)
    def test_tests_the_open_file(
        t, table_lines: Mock, check_writers: Mock
    ) -> None:
        path = Path('s.tsv')
        for arguments, limit, stop in (
            (
                (path,),
                33_554_432,
                (
                    'the owner or the mode of the streams file lets another '
                    'account write it, so its rows can be false; when your '
                    'account owns the file and no other account wrote it, '
                    'take the write access of group and others away with '
                    'chmod go-w, else make a new table with inspect '
                    'streams; the file is'
                ),
            ),
            ((path, 9, 'a stop'), 9, 'a stop'),
        ):
            with t.subTest(limit=limit):
                table_lines.reset_mock()
                check_writers.reset_mock()

                ret = trusted_lines(*arguments)

                t.assertIs(ret, table_lines.return_value)
                table_lines.assert_called_once_with(path, limit, ANY)
                check_writers.assert_not_called()

                # The read gives the status of the open file to its check.
                table_lines.call_args.args[2](sentinel.status)

                check_writers.assert_called_once_with(
                    path, stop, sentinel.status
                )


class CheckWritersTests(TestCase):
    """Unit tests for video_library.streams._check_writers."""

    @patch(f'{SRC}.os.geteuid', autospec=True, return_value=7)
    def test_takes_a_table_of_the_account_alone(t, geteuid: Mock) -> None:
        path = Path(f'o\x1b{"x" * 200}')
        for label, owner, mode in (
            ('another owner', 8, 0o100600),
            ('the group can write', 7, 0o100620),
            ('others can write', 7, 0o100602),
        ):
            with t.subTest('raises ValueError', table=label):
                status = Mock(
                    spec=['st_uid', 'st_mode'], st_uid=owner, st_mode=mode
                )

                with t.assertRaises(ValueError) as caught:
                    _check_writers(path, 'a stop', status)

                t.assertEqual(
                    str(caught.exception), f"a stop: 'o\\x1b{'x' * 198}'..."
                )
        with t.subTest('others can read'):
            status = Mock(
                spec=['st_uid', 'st_mode'], st_uid=7, st_mode=0o100644
            )

            _check_writers(path, 'a stop', status)

            geteuid.assert_called_with()


class StreamTableTests(TestCase):
    """Unit tests for video_library.streams.StreamTable."""

    def setUp(t) -> None:
        t.stream_table = StreamTable(
            [HEADER.rstrip('\n'), 'folder/video.mkv\t10\tMatroska' + '\t' * 12]
        )

    def test_row(t) -> None:
        with t.subTest('returns the row of a listed path'):
            ret = t.stream_table.row('folder/video.mkv')
            t.assertEqual(ret.container, 'Matroska')

        with t.subTest('returns None for a path without a row'):
            ret = t.stream_table.row('folder/other.mkv')
            t.assertIsNone(ret)

        with t.subTest('gives a value of a wrong column, a README limit'):
            # The README states this limit: a raw tab in the container and 1
            # left-out field keep the count of fields.
            t.stream_table = StreamTable(
                [HEADER.rstrip('\n'), 'a.mkv\t10\tMatro\tska' + '\t' * 11]
            )

            ret = t.stream_table.row('a.mkv')

            t.assertEqual(ret.container, 'Matro')

    def test__by_path(t) -> None:
        first, second = row_of('a'), row_of('b')
        t.stream_table._rows = [first, second]

        ret = t.stream_table._by_path

        t.assertEqual(ret, {'a': first, 'b': second})

    def test__rows(t) -> None:
        t.stream_table._unchecked_rows = {3: sentinel.row}
        with t.subTest('raises ValueError on a table out of form'):
            t.stream_table._fault = 'the fault'

            with t.assertRaises(ValueError) as caught:
                _ = t.stream_table._rows

            t.assertEqual(str(caught.exception), 'the fault')

        with t.subTest('returns the rows of a table in form'):
            t.stream_table._fault = ''

            ret = t.stream_table._rows

            t.assertEqual(ret, [sentinel.row])

    def test_paths(t) -> None:
        t.stream_table._rows = [row_of('c'), row_of('f')]

        ret = t.stream_table.paths

        t.assertEqual(ret, ['c', 'f'])

    def test__fault(t) -> None:
        with t.subTest('names the first row without a path, also a short row'):
            t.stream_table._header_fault = ''
            t.stream_table._marked = False
            t.stream_table._return_lines = []
            t.stream_table._missing_columns = []
            t.stream_table._double_columns = []
            t.stream_table._long_rows = []
            t.stream_table._pathless_rows = [3, 5]
            t.stream_table._short_rows = [3]

            ret = t.stream_table._fault

            t.assertEqual(
                ret,
                'line 3 of the streams file holds no path; remove the line, or '
                'give it a path',
            )

        for label, long, expected in (
            (
                'names a long row before a marked path',
                [6],
                (
                    'line 6 of the streams file holds more fields than line 1 '
                    'names columns; remove the extra tab or field'
                ),
            ),
            (
                'names a row without a path before a marked path',
                [],
                (
                    'line 5 of the streams file holds no path; remove the '
                    'line, or give it a path'
                ),
            ),
        ):
            with t.subTest(label):
                vars(t.stream_table).pop('_fault', None)
                t.stream_table._long_rows = long
                t.stream_table._pathless_rows = [5]
                t.stream_table._marked_rows = [3]

                ret = t.stream_table._fault

                t.assertEqual(ret, expected)

        with t.subTest('names the first marked path, also in a short row'):
            vars(t.stream_table).pop('_fault', None)
            t.stream_table._pathless_rows = []
            t.stream_table._marked_rows = [3, 5]
            t.stream_table._short_rows = [3]

            ret = t.stream_table._fault

            t.assertEqual(
                ret,
                'line 3 of the streams file holds a path that starts with a '
                'byte order mark; save the table again without the mark, or '
                'make it again with inspect streams',
            )

        t.stream_table._marked_rows = []
        t.stream_table._double_path_fault = ''
        t.stream_table._row_faults = []
        for label, header, returns, missing, short, expected in (
            (
                'gives the fault of the header line',
                'header fault',
                [1],
                ['path'],
                [2],
                'header fault',
            ),
            (
                'names the first line that holds a carriage return',
                '',
                [2, 4],
                ['path'],
                [2],
                (
                    'line 2 of the streams file holds a carriage return; end '
                    'each line with a line feed alone'
                ),
            ),
            (
                'names the columns that the header lacks',
                '',
                [],
                ['path', 'audio'],
                [3],
                (
                    'the streams file lacks the columns: path, audio; name each '
                    'in line 1 and give each row its field'
                ),
            ),
            (
                'names the first row that lacks a field',
                '',
                [],
                [],
                [3, 5],
                (
                    'line 3 of the streams file lacks a field; give the row a '
                    'field for each column of line 1'
                ),
            ),
            ('is empty for a table in form', '', [], [], [], ''),
        ):
            with t.subTest(label):
                vars(t.stream_table).pop('_fault', None)
                t.stream_table._header_fault = header
                t.stream_table._return_lines = returns
                t.stream_table._missing_columns = missing
                t.stream_table._short_rows = short

                ret = t.stream_table._fault

                t.assertEqual(ret, expected)

        with t.subTest('gives the fault of a double path before a row fault'):
            vars(t.stream_table).pop('_fault', None)
            t.stream_table._double_path_fault = 'double path'
            t.stream_table._row_faults = ['fault 1']

            ret = t.stream_table._fault

            t.assertEqual(ret, 'double path')

        with t.subTest('gives the first fault of a row'):
            vars(t.stream_table).pop('_fault', None)
            t.stream_table._double_path_fault = ''
            t.stream_table._row_faults = ['fault 1', 'fault 2']

            ret = t.stream_table._fault

            t.assertEqual(ret, 'fault 1')

        with t.subTest('names the first long row before a pathless row'):
            vars(t.stream_table).pop('_fault', None)
            t.stream_table._long_rows = [4, 6]
            t.stream_table._pathless_rows = [3]

            ret = t.stream_table._fault

            t.assertEqual(
                ret,
                'line 4 of the streams file holds more fields than line 1 '
                'names columns; remove the extra tab or field',
            )

        for label, missing, expected in (
            (
                'names a missing column before a double one',
                ['path'],
                (
                    'the streams file lacks the columns: path; name each in '
                    'line 1 and give each row its field'
                ),
            ),
            (
                'names each double column before a long row',
                [],
                (
                    "the streams file names a column twice: 'a\\x1b', b; "
                    'keep 1 '
                    'column of each name, and remove each other one from '
                    'line 1 and from each row'
                ),
            ),
        ):
            with t.subTest(label):
                vars(t.stream_table).pop('_fault', None)
                t.stream_table._missing_columns = missing
                t.stream_table._double_columns = ['a\x1b', 'b']
                t.stream_table._long_rows = [4]

                ret = t.stream_table._fault

                t.assertEqual(ret, expected)

        with t.subTest('counts the double columns past 200 characters'):
            vars(t.stream_table).pop('_fault', None)
            t.stream_table._missing_columns = []
            t.stream_table._double_columns = ['x' * 201, 'y', 'z']

            ret = t.stream_table._fault

            t.assertEqual(
                ret,
                'the streams file names a column twice: '
                f"'{'x' * 200}'... and 2 more; keep 1 column of each name, "
                'and remove each other one from line 1 and from each row',
            )

        with t.subTest('names the mark before each other fault'):
            vars(t.stream_table).pop('_fault', None)
            t.stream_table._marked = True
            t.stream_table._header_fault = 'header fault'
            t.stream_table._return_lines = [1]

            ret = t.stream_table._fault

            t.assertEqual(
                ret,
                'the streams file starts with a byte order mark; save the '
                'file as UTF-8 without the mark',
            )

    def test__marked(t) -> None:
        for label, lines, expected in (
            ('finds a mark at the start', ['\ufeffa', 'b'], True),
            (
                'takes one below or inside line 1',
                ['a\ufeff', '\ufeffb'],
                False,
            ),
            ('takes one below an empty line 1', ['', '\ufeffb'], False),
            ('finds none in an empty table', [], False),
        ):
            with t.subTest(label):
                vars(t.stream_table).pop('_marked', None)
                t.stream_table._lines = lines

                ret = t.stream_table._marked

                t.assertIs(ret, expected)

    @patch(f'{SRC}.header_fault', autospec=True)
    def test__header_fault(t, header_fault: Mock) -> None:
        t.stream_table._lines = ['a']

        ret = t.stream_table._header_fault

        t.assertEqual(ret, header_fault.return_value)
        header_fault.assert_called_once_with(
            'streams',
            ['a'],
            (
                'path', 'container', 'video_format', 'width', 'height',
                'bit_depth', 'hdr_format', 'audio',
            ),
        )  # fmt: skip

    def test__return_lines(t) -> None:
        for label, lines, expected in (
            ('takes a line feed at each line end', ['a\tb', 'c\td'], []),
            ('finds each line that ends in one', ['a\r', 'b', 'c\r'], [1, 3]),
            ('finds one inside the header line', ['a\rb'], [1]),
            ('takes one inside a value', ['a\tb', 'c\r\td'], []),
        ):
            with t.subTest(label):
                vars(t.stream_table).pop('_return_lines', None)
                t.stream_table._lines = lines

                ret = t.stream_table._return_lines

                t.assertEqual(ret, expected)

    def test__missing_columns(t) -> None:
        t.stream_table._needed_columns = ('path', 'width', 'audio')
        t.stream_table._names = ['x', 'width']

        ret = t.stream_table._missing_columns

        t.assertEqual(ret, ['path', 'audio'])

    def test__needed_columns(t) -> None:
        for label, rows, expected in (
            (
                'needs each column for a table with a row',
                {2: ['a']},
                (
                    'path', 'container', 'video_format', 'width', 'height',
                    'bit_depth', 'hdr_format', 'audio',
                ),
            ),
            ('needs the path for a header line alone', {}, ('path',)),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.stream_table).pop('_needed_columns', None)
                t.stream_table._fields = rows

                ret = t.stream_table._needed_columns

                t.assertEqual(ret, expected)

    def test__names(t) -> None:
        for label, lines, expected in (
            (
                'returns the names of the header line',
                ['a\tb', 'x'],
                ['a', 'b'],
            ),
            ('returns no name for an empty table', [], []),
        ):
            with t.subTest(label):
                vars(t.stream_table).pop('_names', None)
                t.stream_table._lines = lines

                ret = t.stream_table._names

                t.assertEqual(ret, expected)

    def test__double_columns(t) -> None:
        t.stream_table._name_counts = {'b': 3, 'c': 1, 'a': 2}

        ret = t.stream_table._double_columns

        t.assertEqual(ret, ['b', 'a'])

    def test__name_counts(t) -> None:
        t.stream_table._names = ['b', '', 'a', 'b', '']

        ret = t.stream_table._name_counts

        t.assertEqual(ret, {'b': 2, 'a': 1})

    def test__long_rows(t) -> None:
        t.stream_table._names = ['a', 'b']
        t.stream_table._fields = {
            2: ['1', '2'],
            3: ['1'],
            5: ['1', '2', '3'],
            6: ['', '', '', ''],
        }

        ret = t.stream_table._long_rows

        t.assertEqual(ret, [5, 6])

    def test__pathless_rows(t) -> None:
        t.stream_table._unchecked_rows = {
            2: row_of('a'),
            4: row_of(''),
            5: row_of(''),
        }

        ret = t.stream_table._pathless_rows

        t.assertEqual(ret, [4, 5])

    def test__marked_rows(t) -> None:
        t.stream_table._unchecked_rows = {
            2: row_of('a'),
            3: row_of('\ufeffb'),
            5: row_of('c\ufeff'),
            6: row_of('\ufeff'),
        }

        ret = t.stream_table._marked_rows

        t.assertEqual(ret, [3, 6])

    def test__short_rows(t) -> None:
        t.stream_table._names = ['a', 'b']
        t.stream_table._fields = {
            2: ['1', '2'],
            3: ['1'],
            5: ['1', '2', '3'],
            6: [''],
        }

        ret = t.stream_table._short_rows

        t.assertEqual(ret, [3, 6])

    @patch(f'{SRC}.row_fields', autospec=True)
    def test__fields(t, row_fields: Mock) -> None:
        t.stream_table._lines = ['a', 'b']

        ret = t.stream_table._fields

        t.assertEqual(ret, row_fields.return_value)
        row_fields.assert_called_once_with(['a', 'b'])

    @patch(f'{SRC}.double_path_fault', autospec=True)
    def test__double_path_fault(t, double_path_fault: Mock) -> None:
        t.stream_table._paths_by_line = {2: 'a'}

        ret = t.stream_table._double_path_fault

        t.assertEqual(ret, double_path_fault.return_value)
        double_path_fault.assert_called_once_with('streams', {2: 'a'}, 200)

    def test__paths_by_line(t) -> None:
        t.stream_table._unchecked_rows = {2: row_of('a'), 4: row_of('b')}

        ret = t.stream_table._paths_by_line

        t.assertEqual(ret, {2: 'a', 4: 'b'})

    def test__row_faults(t) -> None:
        t.stream_table._unchecked_rows = {
            2: Mock(spec=['faults'], faults=[]),
            4: Mock(spec=['faults'], faults=['holds x', 'holds y']),
            5: Mock(spec=['faults'], faults=['holds z']),
        }

        ret = t.stream_table._row_faults

        t.assertEqual(
            ret,
            [
                'line 4 of the streams file holds x',
                'line 4 of the streams file holds y',
                'line 5 of the streams file holds z',
            ],
        )

    @patch(f'{SRC}.StreamRow', autospec=True)
    def test__unchecked_rows(t, stream_row: Mock) -> None:
        stream_row.side_effect = [sentinel.first, sentinel.second]
        t.stream_table._names = ['path', 'x', 'path']
        t.stream_table._fields = {
            2: ['a', 'b', 'c'],
            4: ['d', 'e', 'f', 'g'],
        }

        ret = t.stream_table._unchecked_rows

        t.assertEqual(ret, {2: sentinel.first, 4: sentinel.second})
        t.assertEqual(
            stream_row.mock_calls,
            [call({'path': 'c', 'x': 'b'}), call({'path': 'f', 'x': 'e'})],
        )


class StreamRowDisagreementsTests(TestCase):
    """Unit tests for video_library.streams.StreamRow.disagreements."""

    def setUp(t) -> None:
        t.stream_row = StreamRow(
            fields(
                container='Matroska',
                video_format='HEVC',
                bit_depth='10',
                width='1920',
                height='1080',
                hdr_format='Dolby Vision / SMPTE ST 2086',
                audio='en:E-AC-3:6: | ja:AAC:2:',
            )
        )

    def test_disagreements(t) -> None:
        for claims, expected in (
            (
                {
                    'resolution': '1080p',
                    'video': 'HEVC',
                    'bit depth': '10-bit',
                    'hdr': 'Dolby Vision, HDR10',
                    'audio': 'E-AC-3, AAC',
                    'channels': '5.1',
                    'languages': 'multi',
                },
                [],
            ),
            ({'resolution': '2160p'}, [('resolution', '2160p', '1080p')]),
            ({'video': 'AVC'}, [('video', 'AVC', 'HEVC 10-bit')]),
            ({'hdr': 'HDR10+'},
             [('hdr', 'HDR10+', 'Dolby Vision, HDR10')]),
            ({'audio': 'AC-3'},
             [('audio', 'AC-3', 'E-AC-3 5.1, AAC 2.0')]),
            ({'channels': '7.1'},
             [('channels', '7.1', 'E-AC-3 5.1, AAC 2.0')]),
            ({'languages': 'ja'}, []),
            ({'languages': 'fr'}, [('languages', 'fr', 'en, ja')]),
        ):  # fmt: skip
            with t.subTest(str(claims)):
                ret = t.stream_row.disagreements(claims)
                t.assertEqual(ret, expected)

        with t.subTest('finds no HDR in a stream without HDR'):
            t.stream_row._fields = fields(container='Matroska')
            ret = t.stream_row.disagreements({'hdr': 'HDR10'})
            t.assertEqual(ret, [('hdr', 'HDR10', 'none')])

        with t.subTest('finds no multi language in one language'):
            t.stream_row._fields = fields(
                container='Matroska', audio='en:AAC:2:'
            )
            t.stream_row.__dict__.pop('_tracks', None)
            t.stream_row.__dict__.pop('_track_cells', None)
            ret = t.stream_row.disagreements({'languages': 'multi'})
            t.assertEqual(ret, [('languages', 'multi', 'en')])
