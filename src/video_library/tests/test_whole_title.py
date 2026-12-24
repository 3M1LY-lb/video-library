from unittest import TestCase
from unittest.mock import PropertyMock, patch

from video_library import whole_title

SRC = 'video_library.whole_title'


class WholeTitleTests(TestCase):
    """Unit tests for video_library.whole_title.WholeTitle."""

    def setUp(t) -> None:
        t.whole_title = whole_title.WholeTitle(['A (1)', 'A (2)'])

    def test_text(t) -> None:
        for label, titles, text in (
            ('gives the title of equal titles', ['A', 'A'], 'A'),
            ('gives equal titles with their marker', ['A (1)', 'A (1)'],
             'A (1)'),
            ('gives the title of 2 parts', ['A (1)', 'A (2)'], 'A'),
            ('gives the title of 3 parts', ['A (1)', 'A (2)', 'A (3)'], 'A'),
            ('gives the title of 2 later parts', ['A (3)', 'A (4)'], 'A'),
            ('gives the title of the first part', ['A b (1)', 'a B (2)'],
             'A b'),
            ('reads markers of 2 forms', ['A, Part One', 'A (II)'], 'A'),
            ('is empty for episodes without a title', ['', ''], ''),
            ('is None for 2 titles', ['A', 'B'], None),
            ('is None for 1 title of 2 episodes', ['A', ''], None),
            ('is None for parts of 2 titles', ['A (1)', 'B (2)'], None),
            ('is None for an unknown episode', ['A (1)', None], None),
            ('is None for unknown episodes', [None, None], None),
            ('is None for 1 marker', ['A', 'A (1)'], None),
            ('is None for a number of the name', ['A II', 'A III'], None),
            ('is None for a marker alone', ['Part 1', 'Part 2'], None),
            ('is None for 2 numbers in brackets', ['(1)', '(2)'], None),
            ('is None for a title and a marker alone', ['A', 'Part 1'], None),
        ):  # fmt: skip
            with t.subTest(label):
                t.whole_title._titles = titles

                ret = t.whole_title.text

                t.assertEqual(ret, text)

    @patch(f'{SRC}.WholeTitle._parts', new_callable=PropertyMock)
    def test__consecutive(t, _parts: PropertyMock) -> None:
        for label, parts, consecutive in (
            ('is true for a step of 1', [('A', 1), ('A', 2)], True),
            ('ignores the letter case', [('A b', 1), ('a B', 2)], True),
            ('folds a letter to 2 letters', [('\u00df', 1), ('SS', 2)], True),
            ('is false for equal numbers', [('A', 1), ('a', 1)], False),
            ('is false for a gap', [('A', 1), ('A', 3)], False),
            (
                'is false for a gap after a step',
                [('A', 1), ('A', 2), ('A', 4)],
                False,
            ),
            ('is false for falling numbers', [('A', 2), ('A', 1)], False),
        ):
            with t.subTest(label):
                _parts.return_value = [
                    whole_title._Part(*part) for part in parts
                ]

                ret = t.whole_title._consecutive

                t.assertEqual(ret, consecutive)


class PartTests(TestCase):
    """Unit tests for video_library.whole_title._part."""

    def test_marker(t) -> None:
        for title, part in (
            ('A (1)', ('A', 1)),
            ('A (12)', ('A', 12)),
            ('A (IV)', ('A', 4)),
            ('A (three)', ('A', 3)),
            ('A Part 1', ('A', 1)),
            ('A part ix', ('A', 9)),
            ('A Part Ten', ('A', 10)),
            ('A (Part 1)', ('A', 1)),
            ('A (Part II)', ('A', 2)),
            ('A (Part Two)', ('A', 2)),
            ('A Pt. 1', ('A', 1)),
            ('A (Pt. 1)', ('A', 1)),
            ('A, Part 1', ('A', 1)),
            ('A: Part 1', ('A', 1)),
            ('A - Part 1', ('A', 1)),
            ('A \u2013 Part 1', ('A', 1)),
            ('A \u2014 Part 1', ('A', 1)),
        ):
            with t.subTest(title):
                ret = whole_title._part(title)
                t.assertEqual(ret, part)

        for label, numbers in (
            ('Roman numbers', 'I II III IV V VI VII VIII IX X'),
            (
                'number words',
                'One Two Three Four Five Six Seven Eight Nine Ten',
            ),
        ):
            with t.subTest(label):
                titles = [f'A ({number})' for number in numbers.split()]

                ret = [whole_title._part(title) for title in titles]

                t.assertEqual(ret, [('A', n) for n in range(1, 11)])

    def test_no_marker(t) -> None:
        for title in (
            '',
            'A',
            'A 1',
            'A II',
            'A Part',
            'A Counterpart 1',
            'A Part1',
            'A Pt 1',
            'A (100)',
            'A (2001)',
            'A (B)',
            'A (B Part 1)',
            'A (1) B',
            'A Part \u0131',
        ):
            with t.subTest(title):
                ret = whole_title._part(title)
                t.assertEqual(ret, ('', 0))
