from unittest import TestCase

from video_library.kodi import clean_title, episodes

SHOW = '/videos/shows/show'


class EpisodesTests(TestCase):
    """Unit tests for video_library.kodi.episodes."""

    def test_season_episode(t) -> None:
        for name, expected in (
            ('show.s01e05.title.mkv', [(1, 5, 0)]),
            ('show.s01e05e06.mkv', [(1, 5, 0), (1, 6, 0)]),
            ('show.s01e05-e06.mkv', [(1, 5, 0), (1, 6, 0)]),
            ('show.s01e05.the.s02e03.show.mkv', [(1, 5, 0), (2, 3, 0)]),
            ('show.s01e05.2.fast.mkv', [(1, 5, 2)]),
            ('show.s01e05b.mkv', [(1, 5, 2)]),
        ):
            with t.subTest(name):
                ret = episodes(f'{SHOW}/{name}')
                t.assertEqual(ret, ('L258 sNNeNN', expected))

    def test_other_expressions(t) -> None:
        for name, expected in (
            ('show.e05.mkv', ('L261 e/ep', [(1, 5, 0)])),
            ('show.1x02.mkv', ('L268 NxN', [(1, 2, 0)])),
            ('show.part.iv.mkv', ('L271 part', [(1, 4, 0)])),
            ('show.105.mkv', ('L278 NNN', [(1, 5, 0)])),
        ):
            with t.subTest(name):
                ret = episodes(f'{SHOW}/{name}')
                t.assertEqual(ret, expected)

    def test_without_episode(t) -> None:
        for name, expected in (
            ('show.2019.05.01.mkv', ('L264 yyyy.mm.dd', [])),
            ('name.special.mkv', ('L274 .special.', [])),
            ('nothing.mkv', ('', [])),
        ):
            with t.subTest(name):
                ret = episodes(f'{SHOW}/{name}')
                t.assertEqual(ret, expected)

    def test_non_ascii_characters(t) -> None:
        for name, expected in (
            ('show.s01e05\u0131.mkv', ('L258 sNNeNN', [(1, 5, 0)])),
            ('show.s01e05\u0130.mkv', ('L258 sNNeNN', [(1, 5, 0)])),
            ('show.\u017f02e03.mkv', ('L261 e/ep', [(1, 3, 0)])),
            ('show.s01e\u0661.mkv', ('', [])),
        ):
            with t.subTest(name):
                ret = episodes(f'{SHOW}/{name}')
                t.assertEqual(ret, expected)


class CleanTitleTests(TestCase):
    """Unit tests for video_library.kodi.clean_title."""

    def test_title_and_year(t) -> None:
        for name, expected in (
            ('film.title.2001', ('film title', '2001')),
            ('film.title.2001.mkv', ('film title', '2001')),
            ('film.title.mkv', ('film title', '')),
            ('film.title.m4v', ('film title', '')),
            ('film.title.wmv', ('film title', '')),
            ('film.title.flv', ('film title', '')),
            ('Name With Spaces 1999', ('Name With Spaces', '1999')),
        ):
            with t.subTest(name):
                ret = clean_title(name)
                t.assertEqual(ret, expected)

    def test_cleanup_token(t) -> None:
        for name, expected in (
            ('film.title.dc.2001', ('film title', '2001')),
            ('first.extended.cut.1999', ('first', '1999')),
            ('dc.title.2001', ('dc title', '2001')),
            ('film.a\u212aa.title.2001', ('film a\u212aa title', '2001')),
        ):
            with t.subTest(name):
                ret = clean_title(name)
                t.assertEqual(ret, expected)
