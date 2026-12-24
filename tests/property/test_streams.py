"""The properties of the stream table that `plan` and `add` read."""

from unittest import TestCase

from hypothesis import example, given
from hypothesis import strategies as st

from video_library.streams import COLUMNS, StreamTable

# A cell of a row that can be in form or out of form.
CELLS = st.one_of(
    st.sampled_from(['', '10', '1920', '1_0', '8 / 6', 'en:AAC:2:', 'x | y']),
    st.lists(
        st.sampled_from(['', 'en', ':', ' | ', '6', ' / ', '\r', '\x1b'])
    ).map(''.join),
    st.text(st.characters(exclude_characters='\t\n')),
)
ROWS = st.lists(CELLS, min_size=len(COLUMNS), max_size=len(COLUMNS))
HEADER = '\t'.join(COLUMNS)


class StreamTableTests(TestCase):
    """Property tests for video_library.streams.StreamTable."""

    @given(rows=st.lists(ROWS))
    @example(rows=[['a', '', '', '', '', '', '', 'x | y']])
    @example(rows=[['a', '', '', '1', '', '', '', '']])
    def test_row(t, rows: list[list[str]]) -> None:
        """Each table gives its rows, or stops with 1 line that prints."""
        table = StreamTable([HEADER, *map('\t'.join, rows)])
        try:
            paths = table.paths
        except ValueError as stop:
            text = str(stop)
            t.assertIn('the streams file', text)
            t.assertIn('; ', text)
            t.assertTrue(text.isprintable(), text)
            return

        ret = [table.row(path) for path in paths]

        t.assertEqual(paths, [cells[0] for cells in rows])
        for row in ret:
            facts = [
                row.container, row.resolution, row.video, row.hdr,
                row.audio, row.languages,
            ]  # fmt: skip
            t.assertEqual([type(fact) for fact in facts], [str] * 6)
