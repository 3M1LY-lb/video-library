"""Unit tests for video_library.parts."""

from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.parts import HeldParts, PartMark, PartName, PartSet

SRC = 'video_library.parts'
# The end of each line on the parts of an episode.
NO_PART = (
    '; a file that is no part needs a rule with show, without the key part, '
    'and with a title and a label that do not end in cd1 to cd9'
)


class PartNameTests(TestCase):
    """Unit tests for video_library.parts.PartName."""

    def test_of(t) -> None:
        for name, expected in (
            ('f.cd1.mkv', 1),
            ('f.cd9.mkv', 9),
            ('f.cd0.mkv', None),
            ('f.cd10.mkv', None),
            ('f.mkv', None),
            ('f.cd1.ja.mkv', None),
            ('cd1.mkv', None),
        ):
            with t.subTest(name):
                ret = PartName.of(name)
                t.assertEqual(ret.number, expected)

    def test_word(t) -> None:
        for number, expected in ((1, 'cd1'), (9, 'cd9'), (None, '')):
            with t.subTest(number=number):
                part = PartName(number)
                ret = part.word
                t.assertEqual(ret, expected)


class PartMarkTests(TestCase):
    """Unit tests for video_library.parts.PartMark."""

    def test_number(t) -> None:
        for words, expected in (
            ('Tale.CD1', 1),
            ('Tale Pt.2', 2),
            ('Tale (Part 3)', 3),
            ('cd9', 9),
            ('tale-cd1', 1),
            ('tale.cd1.copy1', 1),
            ('tale.part1.cd2', 2),
            ('tale.cd0', 0),
            ('tale.part10', 0),
            ('tale.cd1st', 0),
            ('apart1', 0),
            ('tale.disc1', 0),
            ('tal\u00e9cd1', 0),
            ('tale.cd1\uff11', 0),
            ('', 0),
        ):
            with t.subTest(words):
                mark = PartMark(words)
                ret = mark.number
                t.assertEqual(ret, expected)

    def test_before(t) -> None:
        for words, expected in (
            ('Tale (Part 3)', 'Tale'),
            ('tale.part1.cd2', 'tale.part1'),
            ('cd9', ''),
            ('tale', 'tale'),
            ('Tal\u00e9.CD1', 'Tal\u00e9'),
            ('tale.\uff11.cd1', 'tale.\uff11'),
        ):
            with t.subTest(words):
                mark = PartMark(words)
                ret = mark.before
                t.assertEqual(ret, expected)

    def test_lead(t) -> None:
        for words, expected in (
            ('Tale (Part 3)', 'Tale ('),
            ('tale+.cd1', 'tale+.'),
            ('tale.part1.cd2', 'tale.part1.'),
            ('cd9', ''),
            ('tale', 'tale'),
        ):
            with t.subTest(words):
                mark = PartMark(words)
                ret = mark.lead
                t.assertEqual(ret, expected)

    def test_after(t) -> None:
        for words, expected in (
            ('Tale (Part 3)', ')'),
            ('tale.cd1.copy1', '.copy1'),
            ('tale.cd1', ''),
            ('tale', ''),
        ):
            with t.subTest(words):
                mark = PartMark(words)
                ret = mark.after
                t.assertEqual(ret, expected)


class HeldPartsTests(TestCase):
    """Unit tests for video_library.parts.HeldParts."""

    def test_numbers(t) -> None:
        for name, words, title, full in (
            ('a full set', ['tale.cd1', '.Tale.CD2. . '], None, True),
            ('3 spellings', ['a (Part 1)', 'a.pt.2', 'A cd3'], 'B', True),
            ('no title', ['cd1', 'cd2'], '', True),
            ('old copies', ['a.cd1.copy1', 'a.cd2.copy2'], 'B', True),
            ('a part in the title', ['a.part.1.cd1', 'a.part.1.cd2'],
             'A, Part 1', True),
            ('2 episodes under 1 code', ['a.part.1', 'a.part.2'],
             'A, Part 1', False),
            ('no first part', ['a.cd2', 'a.cd3'], None, False),
            ('a lone part', ['a.cd1'], None, False),
            ('2 files of 1 part', ['a.cd1', 'a.part1'], None, False),
            ('a whole file', ['a.cd1', 'a.cd2', 'a'], None, False),
            ('2 titles', ['a.cd1', 'b.cd2'], None, False),
            ('words after the number', ['a.cd1.b', 'a.cd2.c'], None, False),
            ('a word 3d', ['a.3d.hsbs.cd1', 'a.3d.hsbs.cd2'], None, False),
            ('no part', ['a', 'b'], None, False),
            ('a title in Tale (1)', ['tale.part1', 'tale.part2'],
             'Tale (1)', False),
            ('a title in Tale, Part One', ['tale.part1', 'tale.part2'],
             'Tale, Part One', False),
            ('a title in Tale Part I', ['tale.part1', 'tale.part2'],
             'Tale Part I', False),
            ('a title that is only Part One', ['part1', 'part2'],
             'Part One', False),
            ('a title that is only Part I', ['cd1', 'cd2'], 'Part I', False),
            ('a title that is only Pt. 1', ['a.cd1', 'a.cd2'], 'Pt. 1',
             False),
            ('the words of a title that is only Part One',
             ['Part.One.cd1', 'Part.One.cd2'], 'Part One', True),
            ('the words of a title in brackets', ['a.1.cd1', 'a.1.cd2'],
             'A (1)', True),
            ('a letter that a name drops', ['\u0416.cd1', '\u0416.cd2'], None,
             False),
            ('a symbol that a name drops', ['a\u2605.cd1', 'a.cd2'], None,
             False),
            ('a sign in 1 of the names', ['a+.cd1', 'a.cd2'], None, False),
            ('an apostrophe in 1 of the names', ["a's.cd1", 'as.cd2'], None,
             False),
            ('a hyphen in 1 of the names', ['a-b.cd1', 'a.b.cd2'], None,
             False),
            ('other signs between the words', ['a.b.cd1', 'A_(b) [cd2]'],
             None, True),
            ('2 letters before the part word', ['\u00c5.cd1', '\u00d6.cd2'],
             None, False),
            ('2 digits before the part word', ['\uff11.cd1', '\uff12.cd2'],
             None, False),
        ):  # fmt: skip
            with t.subTest(name):
                files = {
                    f'{index}.mkv': text
                    for index, text in enumerate(words, start=1)
                }
                held = HeldParts(files, ['Show.X.', 'show x '], title)

                ret = held.numbers

                numbers = {
                    f'{index}.mkv': index for index in range(1, len(words) + 1)
                }
                t.assertEqual(ret, numbers if full else {})

        for name, starts, full in (
            ('no words before the code', ['', ''], True),
            ('another show before the code', ['show.x.', 'other.y.'], False),
            ('a letter that a name drops before the code',
             ['\u0416.', '\u042f.'], False),
        ):  # fmt: skip
            with t.subTest(name):
                held = HeldParts({'1.mkv': 'cd1', '2.mkv': 'cd2'}, starts, '')
                ret = held.numbers
                t.assertEqual(ret, {'1.mkv': 1, '2.mkv': 2} if full else {})

        for name, path, full in (
            ('the word sample before the code', 'x/Sample-x.cd2.mkv', False),
            ('the word sample at the end', 'x/x.cd2.web-SAMPLE.mkv', False),
            ('the word sample in braces', 'x/x.{sample}.cd2.mkv', False),
            ('a longer word', 'x/x.cd2.samples.mkv', True),
            ('the word sample in the folder', 'a.sample/x.cd2.mkv', True),
        ):
            with t.subTest(name):
                held = HeldParts({'1.mkv': 'cd1', path: 'cd2'}, ['', ''], '')
                ret = held.numbers
                t.assertEqual(ret, {'1.mkv': 1, path: 2} if full else {})


class PartSetTests(TestCase):
    """Unit tests for video_library.parts.PartSet."""

    @patch(f'{SRC}.stacks', autospec=True)
    def test_problem(t, stacks: Mock) -> None:
        nine = [f'f.cd{number}.avi' for number in range(1, 10)]
        for name, names, stacked, expected in (
            ('no part', ['f.mkv', 'f.ja.mkv', 'f.cd0.mkv', 'f.cd10.mkv'], [],
             ''),
            ('2 parts', ['f.cd2.avi', 'f.cd1.avi'],
             [['f.cd1.avi', 'f.cd2.avi']], ''),
            ('9 parts', nine, [nine], ''),
            ('a gap', ['f.cd4.avi', 'f.cd1.avi'], [],
             ("parts of a film without part 2, 3 in 'movies/a b': f.cd1.avi, "
             'f.cd4.avi; number the parts from 1 without a gap by the key '
             'part of their rules')),
            ('no first part', ['f.cd2.avi', 'f.cd3.avi'], [],
             ("parts of a film without part 1 in 'movies/a b': f.cd2.avi, "
             'f.cd3.avi; number the parts from 1 without a gap by the key '
             'part of their rules')),
            ('a lone part', ['f.cd1.avi'], [],
             ("only 1 part of a film in 'movies/a b': f.cd1.avi; add its "
             'other parts, take the key part out of its rule, or give the '
             'film another name')),
            ('2 files of 1 part', ['f.cd1.mkv', 'f.cd2.avi', 'f.cd1.avi'], [],
             ("2 files of part 1 of a film in 'movies/a b': f.cd1.avi, "
             'f.cd1.mkv; give each file a number of its own by the key part '
             "of its rule, or a rule with action = 'remove'; Kodi joins only "
             'parts with 1 extension')),
            ('a file without a part', ['f.mkv', 'f.cd1.avi', 'f.cd2.avi'], [],
             ('part of a film beside a file without a part in '
             "'movies/a b': f.cd1.avi beside f.mkv; give the other file the "
             "key part, or a rule with action = 'remove'")),
            ('a part of another name', ['f.cd1.avi', 'g\t1.cd2.avi'], [],
             ('part of a film beside a file without a part in '
             "'movies/a b': f.cd1.avi beside 'g\\t1.cd2.avi'; give the other "
             "file the key part, or a rule with action = 'remove'")),
            ('parts of 2 extensions', ['f.cd2.mkv', 'f.cd1.avi'], [],
             ("parts of a film with more than 1 extension in 'movies/a b': "
             'f.cd1.avi, f.cd2.mkv; Kodi joins only parts with 1 extension, '
             'so convert the parts to 1 extension outside the tool, or take '
             'the key part out of their rules and give each file a label')),
        ):  # fmt: skip
            with t.subTest(name):
                stacks.return_value = stacked
                part_set = PartSet('movies/a b', names)
                ret = part_set.problem
                t.assertEqual(ret, expected)

        with t.subTest('walks the names in the order of the parts'):
            stacks.assert_called_with(['f.cd1.avi', 'f.cd2.mkv'])

        stacks.reset_mock()
        stacks.return_value = []
        for name, names, expected in (
            ('no part', ['x.s01e01.mkv', 'x.s01e01.ja.mkv'], ''),
            ('parts of 2 extensions', ['e.cd1.avi', 'e.cd2.mkv'], ''),
            ('a gap', ['e.cd3.avi', 'e.cd1.avi'],
             ('parts of an episode without part 2 in shows/x: e.cd1.avi, '
             'e.cd3.avi; add the missing part, or, only when a file is that '
             'part, give it the number of that part by the key part of its '
             f'rule{NO_PART}')),
            ('a lone part', ['e.cd1.avi'],
             ('only 1 part of an episode in shows/x: e.cd1.avi; add its '
             f'other parts{NO_PART}')),
            ('2 files of 1 part', ['e.cd1.mkv', 'e.cd2.avi', 'e.cd1.avi'],
             ('2 files of part 1 of an episode in shows/x: e.cd1.avi, '
             'e.cd1.mkv; give each file but 1 a rule with action = '
             "'remove', or, only when the file is another part, the number of "
             f'that part by the key part of its rule{NO_PART}')),
            ('a file without a part', ['e.mkv', 'e.cd1.avi', 'e.cd2.avi'],
             ('part of an episode beside a file without a part in shows/x: '
             'e.cd1.avi beside e.mkv; give the other file or each of the '
             "parts a rule with action = 'remove', or, only when the other "
             'file is a part, give it the key part and the same title'
             f'{NO_PART}')),
        ):  # fmt: skip
            with t.subTest('an episode', name=name):
                part_set = PartSet('shows/x', names, noun='an episode')
                ret = part_set.problem
                t.assertEqual(ret, expected)

        with t.subTest('a name in the form of the caller'):
            part_set = PartSet('movies/f', ['f.cd1.avi'], str.upper)

            ret = part_set.problem

            t.assertEqual(
                ret,
                'only 1 part of a film in movies/f: F.CD1.AVI; add its other '
                'parts, take the key part out of its rule, or give the film '
                'another name',
            )
