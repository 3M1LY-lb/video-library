"""The properties of the stream table that `plan` and `add` read."""

from typing import Any
from unittest import TestCase

from hypothesis import example, given
from hypothesis import strategies as st

from video_library.streams import (
    COLUMNS,
    StreamRow,
    StreamTable,
    Track,
    stream_line,
)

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
COUNTS = st.integers(0, 999_999_999)


def videos(
    texts: st.SearchStrategy[str], names: st.SearchStrategy[str]
) -> st.SearchStrategy[dict[str, Any]]:
    """Return a strategy of the values of `stream_line`, with `names` for
    the language and the format of a track and `texts` for each other
    text. The path is never empty and starts with no byte order mark."""
    tracks = st.builds(Track, names, names, st.none() | COUNTS, texts)
    return st.fixed_dictionaries({
        'path': texts.filter(
            lambda text: text and not text.startswith('\ufeff')
        ),
        'container': texts,
        'video_format': texts,
        'size': st.none() | st.tuples(COUNTS, COUNTS),
        'bit_depth': st.none() | COUNTS,
        'hdr_format': texts,
        'tracks': st.lists(tracks),
    })  # fmt: skip


# The pieces that can break a row.
HARD = ['\t', '\n', '\r', '|', ' | ', ':', ' ', '\u2028', '\ud800']
# Each text, with about half of its pieces from `HARD`.
ANY = st.lists(st.sampled_from(HARD) | st.characters()).map(''.join)
# The texts that a row holds without a change.
KEPT = st.characters(
    exclude_categories=['Cc', 'Cf', 'Cs', 'Zl', 'Zp'], exclude_characters='|'
)
NAMES = KEPT.filter(lambda character: character != ':')


def values_of(row: StreamRow) -> dict[str, Any]:
    """Return the values of `stream_line` that `row` holds."""
    texts = row._fields
    numbers = {
        name: int(texts[name]) if texts[name] else None
        for name in ('width', 'height', 'bit_depth')
    }
    size = (numbers['width'], numbers['height'])
    return {
        'path': row.path,
        'container': texts['container'],
        'video_format': texts['video_format'],
        'size': None if None in size else size,
        'bit_depth': numbers['bit_depth'],
        'hdr_format': texts['hdr_format'],
        'tracks': row._tracks,
    }


class StreamLineTests(TestCase):
    """Property tests for video_library.streams.stream_line."""

    @given(video=videos(st.text(KEPT), st.text(NAMES)))
    def test_equal_values(t, video: dict[str, Any]) -> None:
        """The reader gives back each value of a row."""
        line = stream_line(**video)

        [ret] = StreamTable([HEADER, line])._rows

        t.assertEqual(values_of(ret), video)

    @given(video=videos(ANY, ANY))
    def test_any_text(t, video: dict[str, Any]) -> None:
        """A row of any text is 1 line in form, and the values that the
        reader gives back write the same row."""
        line = stream_line(**video)

        [ret] = StreamTable(f'{HEADER}\n{line}'.split('\n'))._rows

        t.assertEqual(stream_line(**values_of(ret)), line)
        t.assertEqual(len(ret._tracks), len(video['tracks']))
        t.assertEqual(line.encode().decode().splitlines(), [line])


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

    @given(cells=ROWS, index=st.integers(0, len(COLUMNS) - 1), text=CELLS)
    @example(cells=['a', 'b', '', '', '', '', '', ''], index=1, text='c')
    def test_tab_in_field(t, cells: list[str], index: int, text: str) -> None:
        """The reader refuses a row that has each field and a raw tab inside
        1 of them. The writer gives no such row, because it writes the tab
        as a space."""
        tabbed = f'{cells[index]}\t{text}'
        row = '\t'.join([*cells[:index], tabbed, *cells[index + 1 :]])
        table = StreamTable([HEADER, row])

        with t.assertRaises(ValueError) as caught:
            _ = table.paths

        t.assertRegex(
            str(caught.exception),
            '^line 2 of the streams file holds (more fields|a carriage)',
        )
