from unittest import TestCase

from media_library.streams import StreamRow, StreamTable, Track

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
    """Unit tests for media_library.streams.StreamRow."""

    def setUp(t) -> None:
        t.stream_row = StreamRow(fields(container='Matroska'))

    def test_container(t) -> None:
        ret = t.stream_row.container
        t.assertEqual(ret, 'Matroska')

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
    """Unit tests for media_library.streams.StreamTable."""

    def setUp(t) -> None:
        t.stream_table = StreamTable(
            HEADER + 'folder/video.mkv\t10\tMatroska' + '\t' * 12 + '\n'
        )

    def test_row(t) -> None:
        with t.subTest('returns the row of a listed path'):
            ret = t.stream_table.row('folder/video.mkv')
            t.assertEqual(ret.container, 'Matroska')

        with t.subTest('returns None for a path without a row'):
            ret = t.stream_table.row('folder/other.mkv')
            t.assertIsNone(ret)
