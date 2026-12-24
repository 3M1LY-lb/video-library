from unittest import TestCase

from video_library.kodi import (
    STACK_EXPRESSIONS,
    _parts,
    _stack,
    _walk,
    clean_title,
    dated_text,
    episodes,
    holds_sub_episode,
    kept_title,
    spaced,
    stacks,
)

SHOW = '/videos/shows/show'
PART_NUMBER = STACK_EXPRESSIONS[0]
LETTER = STACK_EXPRESSIONS[2]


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


class HoldsSubEpisodeTests(TestCase):
    """Unit tests for video_library.kodi.holds_sub_episode."""

    def test_digit_after_the_code(t) -> None:
        for name, holds in (
            ('show.s01e05.2.fast.mkv', True),
            ('show.s01e05.2nd.tale.mkv', True),
            ('show.s01e05.2.mkv', True),
            ('show.s01e05.20.tales.mkv', False),
            ('show.s01e05.0.tales.mkv', False),
            ('show.s01e05.title.2.mkv', False),
            ('show.s01e05e06.2.fast.mkv', False),
            ('nothing.mkv', False),
        ):
            with t.subTest(name):
                ret = holds_sub_episode(f'{SHOW}/{name}')
                t.assertIs(ret, holds)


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


class DatedTextTests(TestCase):
    """Unit tests for video_library.kodi.dated_text."""

    def test_text_and_year(t) -> None:
        for name, expected in (
            ('Tale.Extended.2001.1080p', ('Tale.Extended', '2001')),
            ('Tale 2049 (2017)', ('Tale 2049', '2017')),
            ('tale.extended', ('tale.extended', '')),
            ('2001', ('2001', '')),
        ):
            with t.subTest(name):
                ret = dated_text(name)

                t.assertEqual(ret, expected)


class KeptTitleTests(TestCase):
    """Unit tests for video_library.kodi.kept_title."""

    def test_cut_words(t) -> None:
        for text, expected in (
            ('Tale.Extended.Two', 'Tale'),
            ('tale.opus', 'tale'),
            ('tale.2049', 'tale 2049'),
            ('extended.tale', 'extended tale'),
        ):
            with t.subTest(text):
                ret = kept_title(text)

                t.assertEqual(ret, expected)


class SpacedTests(TestCase):
    """Unit tests for video_library.kodi.spaced."""

    def test_separators(t) -> None:
        for text, expected in (
            ('Tale.Two', 'Tale Two'),
            ('Mr. Tale_Two ', 'Mr. Tale Two'),
        ):
            with t.subTest(text):
                ret = spaced(text)

                t.assertEqual(ret, expected)


class StacksTests(TestCase):
    """Unit tests for video_library.kodi.stacks."""

    def test_volumes(t) -> None:
        # The cases of xbmc/video/test/TestStacks.cpp at tag 21.3-Omega.
        for names in (
            ['Movie-(2001)A.mp4', 'Movie-(2001)B.mp4'],
            [
                'Movie_(2001)_part1.mkv',
                'Movie_(2001)_part2.mkv',
                'Movie_(2001)_part3.mkv',
            ],
            ['Movie_(2001)_dvd1.iso', 'Movie_(2001)_dvd2.iso'],
        ):
            with t.subTest(names[0]):
                ret = stacks(names)
                t.assertEqual(ret, [names])

    def test_stacked_labels(t) -> None:
        for names in (
            ['film.2001.ar.mkv', 'film.2001.br.mkv'],
            ['film.2001.be.mkv', 'film.2001.de.mkv'],
            ['film.2001.bs.mkv', 'film.2001.cs.mkv'],
            ['film.2001.ca.mkv', 'film.2001.da.mkv'],
        ):
            with t.subTest(names[0]):
                ret = stacks(names)
                t.assertEqual(ret, [names])

    def test_labels_apart(t) -> None:
        for names in (
            ['film.2001.en.mkv', 'film.2001.ja.mkv'],
            ['film.2001.extended.mkv', 'film.2001.theatrical.mkv'],
            ['film.2001.1080p.mkv', 'film.2001.2160p.mkv'],
            ['film.2001.ca.mp4', 'film.2001.da.mkv'],
        ):
            with t.subTest(names[0]):
                ret = stacks(names)
                t.assertEqual(ret, [])

    def test_sort(t) -> None:
        ret = stacks(['film.CD2.mkv', 'film.cd1.mkv'])
        t.assertEqual(ret, [['film.cd1.mkv', 'film.CD2.mkv']])

    def test_several_stacks(t) -> None:
        names = [
            'film.2001.ca.mkv',
            'film.2001.da.mkv',
            'film.cd1.mkv',
            'film.cd2.mkv',
        ]

        ret = stacks(names)

        t.assertEqual(
            ret,
            [
                ['film.2001.ca.mkv', 'film.2001.da.mkv'],
                ['film.cd1.mkv', 'film.cd2.mkv'],
            ],
        )


class StackTests(TestCase):
    """Unit tests for video_library.kodi._stack."""

    def test_first_walk_that_joins(t) -> None:
        ret = _stack(['film.cd1.mkv', 'film.cd2.mkv', 'other.mkv'])
        t.assertEqual(ret, ['film.cd1.mkv', 'film.cd2.mkv'])

    def test_next_expression(t) -> None:
        ret = _stack(['film.2001.ca.mkv', 'film.2001.da.mkv'])
        t.assertEqual(ret, ['film.2001.ca.mkv', 'film.2001.da.mkv'])

    def test_next_offset(t) -> None:
        ret = _stack(['a.film.2001.ca.mkv', 'a.film.2001.da.mkv'])
        t.assertEqual(ret, ['a.film.2001.ca.mkv', 'a.film.2001.da.mkv'])

    def test_first_name_alone(t) -> None:
        ret = _stack(['film.2001.en.mkv', 'film.2001.ja.mkv'])
        t.assertEqual(ret, ['film.2001.en.mkv'])


class WalkTests(TestCase):
    """Unit tests for video_library.kodi._walk."""

    def test_joins(t) -> None:
        with t.subTest('joins each name to the end'):
            names = ['film.cd1.mkv', 'film.cd2.mkv', 'film.cd3.mkv']
            ret = _walk(PART_NUMBER, names, 0)
            t.assertEqual(ret, (names, None))

        with t.subTest('keeps the joined names at a stop'):
            names = [
                'film.2001.ca.mkv',
                'film.2001.da.mkv',
                'film.2001.en.mkv',
            ]

            ret = _walk(LETTER, names, 0)

            t.assertEqual(ret, (names[:2], None))

    def test_stops(t) -> None:
        for label, names in (
            ('a name without a match',
             ['film.2001.ca.mkv', 'film.2001.en.mkv']),
            ('another title',
             ['film.2001.extended.mkv', 'film.2001.theatrical.mkv']),
            ('another extension of another volume',
             ['film.2001.ca.mp4', 'film.2001.da.mkv']),
            ('another extension of one volume',
             ['film.2001.ca.mkv', 'film.2001.ca.mp4']),
        ):  # fmt: skip
            with t.subTest(label):
                ret = _walk(LETTER, names, 0)
                t.assertEqual(ret, (names[:1], None))

    def test_offset(t) -> None:
        names = ['a.film.2001.ca.mkv', 'a.film.2001.da.mkv']

        with t.subTest('returns the third group of one volume'):
            ret = _walk(LETTER, names, 0)
            t.assertEqual(ret, (names[:1], 1))

        with t.subTest('walks from the offset'):
            ret = _walk(LETTER, names, 1)
            t.assertEqual(ret, (names, None))

    def test_first_name_without_a_match(t) -> None:
        names = ['film.2001.ca.mkv', 'film.2001.da.mkv']
        ret = _walk(PART_NUMBER, names, 0)
        t.assertEqual(ret, (names[:1], None))


class PartsTests(TestCase):
    """Unit tests for video_library.kodi._parts."""

    def test_case(t) -> None:
        for name, expected in (
            ('Film.CD1.MKV', ('film', '.cd1', '', '.mkv')),
            ('film.\u212a.cd1.mkv', ('film.\u212a', '.cd1', '', '.mkv')),
        ):
            with t.subTest(name):
                match = PART_NUMBER.search(name)
                ret = _parts(match)
                t.assertEqual(ret, expected)

    def test_title_from_the_start(t) -> None:
        match = LETTER.search('a.film.2001.ca.mkv', 1)
        ret = _parts(match)
        t.assertEqual(ret, ('a.film.2001', '.c', 'a', '.mkv'))
