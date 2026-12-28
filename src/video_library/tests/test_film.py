"""Unit tests for video_library.film."""

import re
from unittest import TestCase

from video_library.film import Film, Rule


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
