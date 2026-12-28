"""Unit tests for video_library.film."""

import re
from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.film import Film, PartSet, Rule

SRC = 'video_library.film'


def rule(**fields: object) -> Rule:
    """Return a catalog rule with the given fields."""
    return Rule(**({'match': re.compile('^')} | fields))


class FilmTests(TestCase):
    """Unit tests for video_library.film.Film."""

    def setUp(t) -> None:
        t.film = Film(
            'f1',
            # Default: label='',
            # Default: collection='',
            # Default: order='',
            # Default: part=None,
        )

    def test___init__(t) -> None:
        with t.subTest('default parameters'):
            ret = Film('f1')
            t.assertEqual(
                vars(ret),
                {
                    '_name': 'f1',
                    '_label': '',
                    '_collection': '',
                    '_order': '',
                    '_part': None,
                },
            )

    def test_of(t) -> None:
        ret = Film.of(
            rule(movie='f1', label='hd', part=2, collection='c', order='010.0')
        )

        t.assertEqual(
            vars(ret),
            {
                '_name': 'f1',
                '_label': 'hd',
                '_collection': 'c',
                '_order': '010.0',
                '_part': 2,
            },
        )

    def test_folder(t) -> None:
        with t.subTest('a film without a collection'):
            ret = t.film.folder
            t.assertEqual(ret, 'movies/f1')

        with t.subTest('a film in a collection without an order'):
            t.film._collection = 'c'
            ret = t.film.folder
            t.assertEqual(ret, 'movies/c/f1')

        with t.subTest('a film with an order in a collection'):
            t.film._collection = 'c'
            t.film._order = '010.0'

            ret = t.film.folder

            t.assertEqual(ret, 'movies/c/010.0.f1')

    def test_collection_folder(t) -> None:
        t.film._collection = 'c'
        ret = t.film.collection_folder
        t.assertEqual(ret, 'movies/c')

    def test_path(t) -> None:
        t.film._collection = 'c'
        t.film._label = 'hd'

        ret = t.film.path('mkv')

        t.assertEqual(ret, 'movies/c/f1/f1.hd.mkv')

    def test_stem(t) -> None:
        with t.subTest('the name for a copy without a label'):
            ret = t.film.stem
            t.assertEqual(ret, 'f1')

        with t.subTest('the name and the label of the copy'):
            t.film._label = 'hd'
            ret = t.film.stem
            t.assertEqual(ret, 'f1.hd')

        with t.subTest('the name and the part of the film'):
            t.film._label = ''
            t.film._part = 2

            ret = t.film.stem

            t.assertEqual(ret, 'f1.cd2')

    def test_picture_path(t) -> None:
        t.film._label = 'hd'
        ret = t.film.picture_path('in/d.x/a-fanart.png', 'jpg')
        t.assertEqual(ret, 'movies/f1/f1.hd-fanart.jpg')

    def test_actor_path(t) -> None:
        ret = t.film.actor_path('A_B.jpg')
        t.assertEqual(ret, 'movies/f1/.actors/A_B.jpg')

    def test_label_of(t) -> None:
        with t.subTest('the end of the stem after the name'):
            ret = t.film.label_of('f1.hd')
            t.assertEqual(ret, 'hd')

        with t.subTest('no label for the plain copy'):
            ret = t.film.label_of('f1')
            t.assertEqual(ret, '')


class PartSetTests(TestCase):
    """Unit tests for video_library.film.PartSet."""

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
