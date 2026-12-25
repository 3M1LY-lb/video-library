from itertools import product
from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.report import (
    Disagreement,
    Row,
    RulingEntry,
    disagreements_text,
    plan_table,
    plan_text,
    rows_of,
    rulings_text,
)

SRC = 'video_library.report'
ROWS = [
    Row('move', 'Show/Show.S01E01.mkv', 'shows/x/x.s01e01.mkv', ''),
    Row('move', 'Film/Film.mkv', 'movies/film.2001/film.2001.mkv', 'case'),
    Row('keep', 'shows/x/x.s01e02.mkv', 'shows/x/x.s01e02.mkv', ''),
    Row('move', 'Pack/Clip 1.mp4', 'clips/pack/clip.1.mp4', ''),
    Row('remove', 'Show/notes.nfo', '_removed/Show/notes.nfo', ''),
    Row('delete', 'Bad/bad.mkv', '', ''),
    Row('create', '', 'shows/x/INFO.yaml', ''),
    Row('rmdir', 'Show', '', ''),
]
# The tab and the line breaks of str.splitlines.
SEPARATORS = '\t\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029'


class PlanTableTests(TestCase):
    """Unit tests for video_library.report.plan_table."""

    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda text: f'<{text}>'
    )
    def test_plan_table(t, escaped: Mock) -> None:
        with t.subTest('joins the fields of each row'):
            ret = plan_table(ROWS[:2])
            t.assertEqual(
                ret,
                'move\tShow/Show.S01E01.mkv\tshows/x/x.s01e01.mkv\t\n'
                'move\tFilm/Film.mkv\tmovies/film.2001/film.2001.mkv\tcase\n',
            )

        for (number, row), key, character in product(
            enumerate(ROWS), Row._fields, SEPARATORS
        ):
            with t.subTest(
                'raises ValueError on a control character in a field',
                row=number,
                key=key,
                character=character,
            ):
                value = f'{getattr(row, key)}{character}x'
                rows = [ROWS[0], row._replace(**{key: value})]

                with t.assertRaises(ValueError) as caught:
                    plan_table(rows)

                t.assertEqual(
                    str(caught.exception),
                    f'plan row 2 {key} field holds a control character: '
                    f'<{value}>',
                )


class RowsOfTests(TestCase):
    """Unit tests for video_library.report.rows_of."""

    def test_rows_of(t) -> None:
        with t.subTest('reads the rows that plan_table writes'):
            ret = rows_of(['move\ta b\tc\t', 'rmdir\td\t\t'])
            t.assertEqual(
                ret, [Row('move', 'a b', 'c', ''), Row('rmdir', 'd', '', '')]
            )

        for name, line, message in (
            ('an empty line', '',
             ('bad --plan line 2: field count 1, not 4; '
              'action, old, new and ruling, separated by tabs')),
            ('a line of 2 fields', 'move\ta',
             ('bad --plan line 2: field count 2, not 4; '
              'action, old, new and ruling, separated by tabs')),
            ('a line of 3 fields', 'move\ta\tb',
             ('bad --plan line 2: field count 3, not 4; '
              'action, old, new and ruling, separated by tabs')),
            ('a line of 5 fields', 'move\ta\tb\t\tc',
             ('bad --plan line 2: field count 5, not 4; '
              'action, old, new and ruling, separated by tabs')),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on a line of another shape', line=name
            ):
                with t.assertRaises(ValueError) as caught:
                    rows_of(['rmdir\td\t\t', line])

                t.assertEqual(str(caught.exception), message)


class PlanTextTests(TestCase):
    """Unit tests for video_library.report.plan_text."""

    def test_plan_text(t) -> None:
        ret = plan_text(ROWS)
        t.assertEqual(
            ret,
            'PLAN\n'
            '\n'
            'Each entry shows the new name.\n'
            'The next line shows the old path after "was:".\n'
            'A line "ruling:" names an open case in RULINGS.txt.\n'
            'The apply step skips that entry until you rule.\n'
            '\n'
            'folder: shows/x\n'
            '\n'
            'x.s01e01.mkv\n'
            'was: Show/Show.S01E01.mkv\n'
            '\n'
            'x.s01e02.mkv\n'
            'was: here, this file stays\n'
            '\n'
            'INFO.yaml\n'
            'was: nothing, this is a new file\n'
            '\n'
            'folder: movies/film.2001\n'
            '\n'
            'film.2001.mkv\n'
            'was: Film/Film.mkv\n'
            'ruling: case\n'
            '\n'
            'folder: clips/pack\n'
            '\n'
            'clip.1.mp4\n'
            'was: Pack/Clip 1.mp4\n'
            '\n'
            'folder: _removed/Show\n'
            '\n'
            'notes.nfo\n'
            'was: Show/notes.nfo\n'
            '\n'
            'folder: none, these files are deleted\n'
            '\n'
            'bad.mkv\n'
            'was: Bad/bad.mkv\n'
            '\n'
            'folder: none, these old folders go when they are empty\n'
            '\n'
            'was: Show\n',
        )

    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda text: f'<{text}>'
    )
    def test_plan_text_hidden_characters(t, escaped: Mock) -> None:
        rows = [
            Row('move', 'Pack/a\U000e0041.mkv', 'shows/b/\u3000/a\u200b.mkv',
                'case\u200b'),
            Row('move', 'Pack/b.mkv', 'shows/b/b.mkv', ''),
            Row('delete', 'Bad/b\u200bad.mkv', '', ''),
            Row('rmdir', 'Pack\u3000', '', ''),
        ]  # fmt: skip

        ret = plan_text(rows)

        t.assertEqual(
            ret,
            'PLAN\n'
            '\n'
            'Each entry shows the new name.\n'
            'The next line shows the old path after "was:".\n'
            'A line "ruling:" names an open case in RULINGS.txt.\n'
            'The apply step skips that entry until you rule.\n'
            '\n'
            'folder: <shows/b>\n'
            '\n'
            '<b.mkv>\n'
            'was: <Pack/b.mkv>\n'
            '\n'
            'folder: <shows/b/\u3000>\n'
            '\n'
            '<a\u200b.mkv>\n'
            'was: <Pack/a\U000e0041.mkv>\n'
            'ruling: <case\u200b>\n'
            '\n'
            'folder: <none, these files are deleted>\n'
            '\n'
            '<b\u200bad.mkv>\n'
            'was: <Bad/b\u200bad.mkv>\n'
            '\n'
            'folder: <none, these old folders go when they are empty>\n'
            '\n'
            'was: <Pack\u3000>\n',
        )
        escaped.assert_any_call('shows/b/\u3000')


class RulingsTextTests(TestCase):
    """Unit tests for video_library.report.rulings_text."""

    def test_rulings_text(t) -> None:
        entry = RulingEntry(
            Mock(
                spec=['id', 'case', 'options', 'recommendation'],
                id='case',
                case='A long case text that needs more than one line to '
                'hold all of its words in a short line.',
                options=('a: one way.', 'b: another way.'),
                recommendation='a, because it is short.',
            ),
            ('Film/Film.mkv', 'Film/Film.srt'),
        )

        ret = rulings_text([entry], [])

        t.assertEqual(
            ret,
            'RULINGS\n'
            '\n'
            'Each entry is a case that the decisions do not settle.\n'
            'The plan holds the recommended option for now, '
            'unless a case names another one.\n'
            'The plan rows of the listed files carry the entry id.\n'
            '\n'
            'entries: 1\n'
            '\n'
            'id: case\n'
            'case: A long case text that needs more than one line to\n'
            '  hold all of its words in a short line.\n'
            'option a: one way.\n'
            'option b: another way.\n'
            'recommendation: a, because it is short.\n'
            'files: 2\n'
            '  Film/Film.mkv\n'
            '  Film/Film.srt\n',
        )

    def test_rulings_text_settled(t) -> None:
        ruled = [
            Mock(spec=['id', 'outcome'], id='case', outcome='a, as ruled.')
        ]

        ret = rulings_text([], ruled)

        t.assertEqual(
            ret,
            'RULINGS\n'
            '\n'
            'Each entry is a case that the decisions do not settle.\n'
            'The plan holds the recommended option for now, '
            'unless a case names another one.\n'
            'The plan rows of the listed files carry the entry id.\n'
            '\n'
            'entries: 0\n'
            '\n'
            'No case is open.\n'
            '\n'
            'ruled cases: 1\n'
            'case: a, as ruled.\n',
        )

    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda text: f'<{text}>'
    )
    def test_rulings_text_hidden_characters(t, escaped: Mock) -> None:
        entry = RulingEntry(
            Mock(
                spec=['id', 'case', 'options', 'recommendation'],
                id='case\u200b',
                case='The notes\u200b file of the film may hold release '
                'notes.',
                options=(
                    'a: keep the notes\u3000file as the README.md of film.',
                    'b: another way.',
                ),
                recommendation='a\U000e0041, because the file holds release '
                'notes.',
            ),
            ('Film/Film\u200b.mkv',),
        )
        ruled = [
            Mock(
                spec=['id', 'outcome'],
                id='done\u200b',
                outcome='a\u3000as ruled.',
            ),
        ]

        ret = rulings_text([entry], ruled)

        t.assertEqual(
            ret,
            'RULINGS\n'
            '\n'
            'Each entry is a case that the decisions do not settle.\n'
            'The plan holds the recommended option for now, '
            'unless a case names another one.\n'
            'The plan rows of the listed files carry the entry id.\n'
            '\n'
            'entries: 1\n'
            '\n'
            'id: <case\u200b>\n'
            '<case:> <The> <notes\u200b> <file> <of> <the> <film> <may> '
            '<hold> <release> <notes.>\n'
            '<option> <a:> <keep> <the> <notes\u3000file> <as> <the> '
            '<README.md> <of> <film.>\n'
            '<option> <b:> <another> <way.>\n'
            '<recommendation:> <a\U000e0041,> <because> <the> <file> '
            '<holds> <release> <notes.>\n'
            'files: 1\n'
            '  <Film/Film\u200b.mkv>\n'
            '\n'
            'ruled cases: 1\n'
            '<done\u200b>: <a\u3000as> <ruled.>\n',
        )
        escaped.assert_any_call('a\u3000as')

    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda text: f'<{text}>'
    )
    def test_rulings_text_white_space(t, escaped: Mock) -> None:
        word = 50 * 'x' + '\U000e0041' + 6 * 'y'
        for name, text, case, outcome in (
            ('a line feed', 'one\ntwo', '<case:> <one> <two>',
             '<done>: <one>\n<two>'),
            ('a tab', 'one\ttwo', '<case:> <one>' + 7 * ' ' + '<two>',
             '<done>: <one>\t<two>'),
            ('a hidden character beside a space', 'one \u200btwo',
             '<case:> <one> <\u200btwo>', '<done>: <one> <\u200btwo>'),
            ('a long word with a hidden character', word,
             '<case:>\n  <' + 50 * 'x' + '\U000e0041' + 5 * 'y' + '>\n  <y>',
             f'<done>: <{word}>'),
        ):  # fmt: skip
            with t.subTest('keeps white space out of the escape', text=name):
                entry = RulingEntry(
                    Mock(
                        spec=['id', 'case', 'options', 'recommendation'],
                        id='case',
                        case=text,
                        options=(),
                        recommendation='a',
                    ),
                    (),
                )
                ruled = [Mock(spec=['id', 'outcome'], id='done', outcome=text)]

                ret = rulings_text([entry], ruled)

                t.assertIn(
                    f'id: <case>\n{case}\n<recommendation:> <a>\nfiles: 0\n',
                    ret,
                )
                t.assertIn(f'ruled cases: 1\n{outcome}\n', ret)
        escaped.assert_any_call(50 * 'x' + '\U000e0041' + 5 * 'y')


class DisagreementsTextTests(TestCase):
    """Unit tests for video_library.report.disagreements_text."""

    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda text: f'<{text}>'
    )
    def test_disagreements_text(t, escaped: Mock) -> None:
        found = [
            Disagreement('a/A.mkv', 'shows/x/x.s01e01.mkv', 'hdr', 'HDR10',
                         'none'),
        ]  # fmt: skip

        ret = disagreements_text(
            found,
            [('b/B.mkv', 'shows/x/x.s01e02.mkv')],
            [('c/C.mkv', 'shows/x/x.s01e03.mkv')],
            [('shows/x/INFO.yaml', '', {'1999-01-01': 2, '2001-02-03': 1})],
        )

        t.assertEqual(
            ret,
            'DISAGREEMENTS\n'
            '\n'
            'The old name and the stream data disagree on these facts.\n'
            'INFO.yaml takes the stream data.\n'
            '\n'
            'file: <shows/x/x.s01e01.mkv>\n'
            'was: <a/A.mkv>\n'
            'fact: hdr\n'
            'old name says: HDR10\n'
            'stream data says: <none>\n'
            '\n'
            'DAMAGE RECORD OVERRULED\n'
            '\n'
            'The damage record marks these files as suspect.\n'
            'Their CRC32 test passed, so INFO.yaml marks no damage.\n'
            '\n'
            'file: <shows/x/x.s01e02.mkv>\n'
            'was: <b/B.mkv>\n'
            '\n'
            'CARRIED DAMAGE MARK CLEARED\n'
            '\n'
            'The old INFO.yaml marks these files as suspect.\n'
            'Their CRC32 test passed, so INFO.yaml marks no damage.\n'
            '\n'
            'file: <shows/x/x.s01e03.mkv>\n'
            'was: <c/C.mkv>\n'
            '\n'
            'CRC32 TEST DATES\n'
            '\n'
            'These INFO.yaml files hold CRC32 values of more than one test '
            'date.\n'
            'Each file holds the oldest date, or no date when a value has '
            'none.\n'
            '\n'
            'file: <shows/x/INFO.yaml>\n'
            'date: no date\n'
            'other date: 1999-01-01, values: 2\n'
            'other date: 2001-02-03, values: 1\n',
        )
