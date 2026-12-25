"""Property tests for the table that `inspect streams` writes."""

import os
from json import dumps
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Self
from unittest import TestCase
from unittest.mock import patch

from hypothesis import example, given
from hypothesis import strategies as st

from video_library.files import table_lines
from video_library.lib import scan_root, scan_streams
from video_library.stream_reader import Reading, _Failed, _Report
from video_library.stream_scan import _HEADER
from video_library.streams import StreamTable

PATHS = ('movies/a.mkv', 'shows/x/b.avi')
CONTENT = b'video'
TEXTS = st.text(st.characters(exclude_characters='\n', codec='utf-8'))
VALUES = st.one_of(
    st.sampled_from(['', '10', '1920', 'en', 'x | y', 'a:b', '\r', 'Atmos']),
    TEXTS,
)
# The cells of a row in form after its container.
FIT = ['HEVC', '1920', '1080', '10', '', 'en:AAC:2:', '5', '1']
FIT_ROWS = st.builds(
    lambda path, cells: [path, *cells],
    st.sampled_from(PATHS),
    st.sampled_from([['Matroska', *FIT], [*[''] * 7, '5', '1']]),
)
# A line of the present table: a row in form, a row with 1 other cell, or
# any text.
LINES = st.one_of(
    FIT_ROWS.map('\t'.join),
    st.builds(
        lambda cells, place, value: '\t'.join(
            [*cells[:place], value, *cells[place + 1 :]]
        ),
        FIT_ROWS,
        st.integers(0, 9),
        VALUES,
    ),
    TEXTS,
)
TRACKS = st.lists(
    st.fixed_dictionaries(
        {'@type': st.sampled_from(['Video', 'Audio'])},
        optional={
            name: VALUES | st.integers()
            for name in (
                'Format', 'Width', 'Height', 'BitDepth', 'HDR_Format',
                'Language', 'Channels', 'Title',
            )
        },
    ),
    max_size=4,
)  # fmt: skip


class ReportReader:
    """A reader that gives the facts of a report with `tracks`. A report
    without a track names no container."""

    version = '24.01'

    def __init__(self, tracks: list[dict[str, Any]]) -> None:
        self._tracks = tracks

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def test(self) -> None:
        """Pass each test of the reader."""

    def read(self, video: int, extension: str, size: int) -> Reading:
        """Return the facts of the report on the open `video`."""
        general = {'@type': 'General', 'FileSize': str(size)}
        if self._tracks:
            general['Format'] = 'Matroska'
        media = {'@ref': 'video', 'track': [general, *self._tracks]}
        output = dumps({'media': media}).encode()
        try:
            return Reading(cells=_Report(output, 'video', size).cells)
        except _Failed as failed:
            return Reading(cause=failed.cause)


class StreamScanTests(TestCase):
    """Property tests for video_library.stream_scan.StreamScan."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        for path in PATHS:
            video = t.folder / 'drive' / path
            video.parent.mkdir(parents=True)
            video.write_bytes(CONTENT)
            os.utime(video, ns=(1, 1))
        t.save_file, _ = scan_root(t.folder / 'drive', t.folder / 'batch.json')

    @given(
        lines=st.lists(LINES, max_size=4),
        tracks=TRACKS,
        folders=st.sampled_from([[], ['movies']]),
    )
    @example(
        lines=['\t'.join([PATHS[0], 'AVI', *FIT]) + '\r'],
        tracks=[],
        folders=[],
    )
    def test_run(
        t, lines: list[str], tracks: list[dict[str, Any]], folders: list[str]
    ) -> None:
        """Each table that a run writes is in form, whatever the present
        table and the reports hold."""
        out = t.folder / 'streams.tsv'
        out.write_bytes('\n'.join([_HEADER, *lines, '']).encode())
        out.chmod(0o600)
        printed: list[str] = []

        with patch(
            'video_library.stream_scan.StreamReader',
            return_value=ReportReader(tracks),
        ):
            scan_streams(
                t.save_file, None, out, folders, '/reader', printed.append
            )

        table = StreamTable(table_lines(out))
        ret = table.paths
        empty = sum(not table.row(path).container for path in ret)
        shown = sum(line.startswith('unreadable: ') for line in printed[:-1])
        read = printed[2].rpartition(' ')[2]
        t.assertLessEqual(set(ret), set(PATHS))
        t.assertEqual(printed[-2], f'rows: {len(ret)}')
        t.assertEqual(printed[-1], f'unreadable: {empty} of {read}')
        t.assertEqual(shown, empty)
