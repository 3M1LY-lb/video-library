from unittest import TestCase

from video_library.streams import StreamRow, StreamTable, Track

HEADER = (
    'path\tsize\tcontainer\tduration_s\ttruncated\tvideo_format\t'
    'video_profile\twidth\theight\tbit_depth\thdr_format\ttransfer\t'
    'audio\tsubtitles\terror\n'
)


def fields(**values: str) -> dict[str, str]:
    """Return a stream row with empty cells except `values`."""
    names = HEADER.rstrip('\n').split('\t')
    return {name: values.get(name, '') for name in names}


class StreamRowTests(TestCase):
    """Unit tests for video_library.streams.StreamRow."""

    def setUp(t) -> None:
        t.stream_row = StreamRow(fields(container='Matroska'))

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
        for audio, expected in (
            (
                'en:E-AC-3:6:Name: One | :AAC:2:',
                [
                    Track('en', 'E-AC-3', 6, 'Name: One'),
                    Track('', 'AAC', 2, ''),
                ],
            ),
            ('', []),
        ):
            with t.subTest(audio or 'empty'):
                t.stream_row._fields = fields(audio=audio)
                t.stream_row.__dict__.pop('_tracks', None)
                ret = t.stream_row._tracks
                t.assertEqual(ret, expected)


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

    def test_paths(t) -> None:
        with t.subTest('raises ValueError on a table out of form'):
            t.stream_table._fault = 'the fault'

            with t.assertRaises(ValueError) as caught:
                _ = t.stream_table.paths

            t.assertEqual(str(caught.exception), 'the fault')

        with t.subTest('returns the last path field of each row'):
            t.stream_table._fault = ''
            t.stream_table._names = ['path', 'x', 'path']
            t.stream_table._fields = [['a', 'b', 'c'], ['d', 'e', 'f', 'g']]

            ret = t.stream_table.paths

            t.assertEqual(ret, ['c', 'f'])

    def test__fault(t) -> None:
        for label, missing, short, expected in (
            (
                'names the columns that the header lacks',
                ['path', 'audio'],
                [3],
                'the streams file lacks the columns: path, audio',
            ),
            (
                'names the first row that lacks a field',
                [],
                [3, 5],
                'line 3 of the streams file lacks a field',
            ),
            ('is empty for a table in form', [], [], ''),
        ):
            with t.subTest(label):
                vars(t.stream_table).pop('_fault', None)
                t.stream_table._missing_columns = missing
                t.stream_table._short_rows = short

                ret = t.stream_table._fault

                t.assertEqual(ret, expected)

    def test__missing_columns(t) -> None:
        t.stream_table._names = ['audio', 'x', 'path', 'width', 'height']

        ret = t.stream_table._missing_columns

        t.assertEqual(
            ret, ['container', 'video_format', 'bit_depth', 'hdr_format']
        )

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

    def test__short_rows(t) -> None:
        t.stream_table._names = ['a', 'b']
        t.stream_table._fields = [['1', '2'], ['1'], ['1', '2', '3'], ['']]

        ret = t.stream_table._short_rows

        t.assertEqual(ret, [3, 5])

    def test__fields(t) -> None:
        t.stream_table._lines = ['a\tb', '1\t2', '']

        ret = t.stream_table._fields

        t.assertEqual(ret, [['1', '2'], ['']])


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
            ret = t.stream_row.disagreements({'languages': 'multi'})
            t.assertEqual(ret, [('languages', 'multi', 'en')])
