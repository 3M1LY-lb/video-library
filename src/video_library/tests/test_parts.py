"""Unit tests for video_library.parts."""

from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.parts import PartName, PartSet

SRC = 'video_library.parts'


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

        with t.subTest('a name in the form of the caller'):
            part_set = PartSet('movies/f', ['f.cd1.avi'], str.upper)

            ret = part_set.problem

            t.assertEqual(
                ret,
                'only 1 part of a film in movies/f: F.CD1.AVI; add its other '
                'parts, take the key part out of its rule, or give the film '
                'another name',
            )
