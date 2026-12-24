from unittest import TestCase
from unittest.mock import Mock

from video_library.standing import Standing


class StandingTests(TestCase):
    """Unit tests for video_library.standing.Standing."""

    def setUp(t) -> None:
        t.library = Mock(spec=['files'])
        t.own = Mock(spec=['library_paths', 'paths'])
        t.standing = Standing(t.library, t.own)

    def test_paths(t) -> None:
        t.library.files = [
            Mock(spec=['path'], path=path)
            for path in (
                'shows/x/x.s01e01.mkv',
                'shows/x/s02/x.s02e01.mkv',
                'shows/x/x.s01e02.mkv',
                'shows/x/X.S01E03.mkv',
                'shows/y/y.s01e01.mkv',
                'staging/a.mkv',
            )
        ]
        t.own.library_paths = ['shows/x/x.s01e02.mkv', 'other/a.mkv']
        t.own.paths = ['a.mkv', 'shows/x/x.s01e02.mkv', 'shows/x/x.s01e03.mkv']

        ret = t.standing.paths

        t.assertEqual(
            ret, ['shows/x/x.s01e01.mkv', 'shows/x/s02/x.s02e01.mkv']
        )

    def test_holds(t) -> None:
        t.library.files = [Mock(spec=['path'], path='shows/X/INFO.yaml')]
        for path, expected in (
            ('shows/x/INFO.yaml', True),
            ('shows/y/INFO.yaml', False),
        ):
            with t.subTest(path):
                ret = t.standing.holds(path)
                t.assertIs(ret, expected)

    def test__files(t) -> None:
        t.library.files = [Mock(spec=['path'], path='a.mkv')]
        ret = t.standing._files
        t.assertEqual(ret, ['a.mkv'])

    def test__folders(t) -> None:
        t.own.library_paths = [
            'shows/x/s01/x.s01e01.mkv',
            'movies/f.2001/f.2001.mkv',
            'other/a.mkv',
        ]

        ret = t.standing._folders

        t.assertEqual(ret, {'shows/x', 'movies/f.2001'})

    def test__row_paths(t) -> None:
        t.own.paths = ['', 'Old/A.mkv', 'shows/x/a.mkv']
        ret = t.standing._row_paths
        t.assertEqual(ret, {'', 'old/a.mkv', 'shows/x/a.mkv'})
