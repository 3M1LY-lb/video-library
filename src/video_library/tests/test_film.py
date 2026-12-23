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
        t.film = Film(rule(movie='f1'))

    def test_folder(t) -> None:
        with t.subTest('a film without a collection'):
            t.film._rule = rule(movie='f1')
            ret = t.film.folder
            t.assertEqual(ret, 'movies/f1')

        with t.subTest('a film in a collection without an order'):
            t.film._rule = rule(movie='f1', collection='c')
            ret = t.film.folder
            t.assertEqual(ret, 'movies/c/f1')

        with t.subTest('a film with an order in a collection'):
            t.film._rule = rule(movie='f1', collection='c', order='010.0')
            ret = t.film.folder
            t.assertEqual(ret, 'movies/c/010.0.f1')

    def test_path(t) -> None:
        t.film._rule = rule(movie='f1', collection='c', label='hd')
        ret = t.film.path('mkv')
        t.assertEqual(ret, 'movies/c/f1/f1.hd.mkv')

    def test_stem(t) -> None:
        with t.subTest('the movie for a copy without a label'):
            t.film._rule = rule(movie='f1')
            ret = t.film.stem
            t.assertEqual(ret, 'f1')

        with t.subTest('the movie and the label of the copy'):
            t.film._rule = rule(movie='f1', label='hd')
            ret = t.film.stem
            t.assertEqual(ret, 'f1.hd')

    def test_picture_path(t) -> None:
        t.film._rule = rule(movie='f1', label='hd')
        ret = t.film.picture_path('in/d.x/a-fanart.png', 'jpg')
        t.assertEqual(ret, 'movies/f1/f1.hd-fanart.jpg')

    def test_label_of(t) -> None:
        with t.subTest('the end of the stem after the movie'):
            t.film._rule = rule(movie='f1')
            ret = t.film.label_of('f1.hd')
            t.assertEqual(ret, 'hd')

        with t.subTest('no label for the plain copy'):
            t.film._rule = rule(movie='f1')
            ret = t.film.label_of('f1')
            t.assertEqual(ret, '')
