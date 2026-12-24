"""Unit tests for video_library.episode_name."""

from unittest import TestCase
from unittest.mock import Mock, call, patch

from video_library.episode_name import (
    EpisodeName,
    episode_words,
    key_codes,
    name_codes,
)

SRC = 'video_library.episode_name'


class EpisodeNameTests(TestCase):
    """Unit tests for video_library.episode_name.EpisodeName."""

    def test_show(t) -> None:
        for name, expected in (
            ('show.one.s01e99.d.mkv', 'show.one'),
            ('x.s01e02-thumb.jpg', 'x'),
            ('.s01e02.mkv', ''),
            ('s01e02.mkv', ''),
            ('x.title.mkv', ''),
        ):
            with t.subTest(name):
                ret = EpisodeName(name).show
                t.assertEqual(ret, expected)

    def test__code_word(t) -> None:
        for name, expected in (
            ('x.s01e02-thumb.jpg', 's01e02'),
            ('x.s01e2.s01e03.mkv', 's01e2'),
            ('x.title.mkv', None),
        ):
            with t.subTest(name):
                ret = EpisodeName(name)._code_word
                t.assertEqual(ret and ret[0], expected)

    def test__head(t) -> None:
        ret = EpisodeName('x.s01e2e3.title.mkv')._head
        t.assertEqual(ret, 'x.s01')

    def test__tail(t) -> None:
        ret = EpisodeName('x.s01e2e3.title.mkv')._tail
        t.assertEqual(ret, '.title.mkv')

    def test_numbers(t) -> None:
        for name, expected in (
            ('show.one.s01e99.d.mkv', ['99']),
            ('show.one.s01e03e04-thumb.jpg', ['03', '04']),
            ('show.one.s01e099.en.srt', ['099']),
            ('show.one.s01.d.mkv', []),
            ('show.one.s01e99x.mkv', []),
            ('show.one.s01e\u0660\u0661.d.mkv', []),
            ('show.one.s\u0660\u0661e01.d.mkv', []),
            ('show.ones01e99.d.mkv', []),
            ('show.one.s01e2.s01e03.mkv', ['2']),
        ):
            with t.subTest(name):
                ret = EpisodeName(name).numbers
                t.assertEqual(ret, expected)

    @patch(f'{SRC}.episode_words', autospec=True, return_value='<words>')
    def test_padded(t, episode_words: Mock) -> None:
        for name, numbers, expected in (
            ('x.s01e2.mkv', ['2'], 'x.s01<words>.mkv'),
            ('x.s01e02e3.title.mkv', ['02', '3'], 'x.s01<words>.title.mkv'),
            ('x.s01e0150-thumb.jpg', ['0150'], 'x.s01<words>-thumb.jpg'),
            ('x.s01e2.s01e03.mkv', ['2'], 'x.s01<words>.s01e03.mkv'),
        ):
            with t.subTest(name):
                episode_words.reset_mock()

                ret = EpisodeName(name).padded(3)

                t.assertEqual(ret, expected)
                t.assertEqual(episode_words.mock_calls, [call(numbers, 3)])

        with t.subTest('the name of a file without a code'):
            episode_words.reset_mock()

            ret = EpisodeName('x.title.mkv').padded(3)

            t.assertEqual(ret, 'x.title.mkv')
            t.assertEqual(episode_words.mock_calls, [])

    def test_codes(t) -> None:
        for name, expected in (
            ('x.s02e05.mkv', [(2, 5)]),
            ('x.y.s01e02e03.title.mkv', [(1, 2), (1, 3)]),
            ('x.s00e0150.mkv', [(0, 150)]),
            ('x.s01e02.s01e03.mkv', [(1, 2)]),
            ('x.s01e02-e03.s01e04.mkv', [(1, 4)]),
            ('x.s01e02-thumb.jpg', []),
            ('X.S01E02.mkv', []),
            ('s01e02.mkv', []),
            ('x.s01e0\u0662.mkv', []),
            ('x.s01e02a.mkv', []),
        ):
            with t.subTest(name):
                ret = EpisodeName(name).codes
                t.assertEqual(ret, expected)

    def test__video_code(t) -> None:
        for name, expected in (
            ('x.s01e02-e03.s01e04.mkv', 's01e04'),
            ('x.s01e02.s01e03.mkv', 's01e02'),
            ('x.s01e02-thumb.jpg', None),
        ):
            with t.subTest(name):
                ret = EpisodeName(name)._video_code
                t.assertEqual(ret and ret[0], expected)

    def test__season(t) -> None:
        ret = EpisodeName('x.s02e05.mkv')._season
        t.assertEqual(ret, 2)

    def test__video_numbers(t) -> None:
        ret = EpisodeName('x.s01e02e3.mkv')._video_numbers
        t.assertEqual(ret, ['02', '3'])

    def test_code(t) -> None:
        for name, expected in (
            ('x.s01e02e03.title.mkv', 's01e02e03'),
            ('x.s01e02-thumb.jpg', None),
            ('x.title.mkv', None),
        ):
            with t.subTest(name):
                ret = EpisodeName(name).code
                t.assertEqual(ret, expected)

    def test_words(t) -> None:
        for name, expected in (
            ('x.s01e02e03.the.title.mkv', 'the.title'),
            ('x.s01e02.mkv', None),
            ('x.title.mkv', None),
        ):
            with t.subTest(name):
                ret = EpisodeName(name).words
                t.assertEqual(ret, expected)


class EpisodeWordsTests(TestCase):
    """Unit tests for video_library.episode_name.episode_words."""

    def test_pads_each_number_to_the_width(t) -> None:
        for case, numbers, width, expected in (
            ('gains leading zeros', ['5', '6'], 2, 'e05e06'),
            ('loses leading zeros', ['0009'], 3, 'e009'),
            ('keeps each digit that a value needs', ['1234'], 3, 'e1234'),
            ('writes 0 at the width', ['000'], 2, 'e00'),
            ('keeps a digit outside 0 to 9', ['\u0660\u0661'], 3,
             'e0\u0660\u0661'),
        ):  # fmt: skip
            with t.subTest(case):
                ret = episode_words(numbers, width)
                t.assertEqual(ret, expected)


class NameCodesTests(TestCase):
    """Unit tests for video_library.episode_name.name_codes."""

    def test_reads_the_first_word_that_is_a_code(t) -> None:
        for case, name, expected in (
            ('a code between dots', 'x.s01e02.two.mkv', [(1, 2)]),
            ('a code in upper case', 'Show.X.S01E02.Two.mkv', [(1, 2)]),
            ('a hyphen after the code', 'Show.X.S01E02-GRP.mkv', [(1, 2)]),
            ('spaces', 'Show X S01E02 Two.mkv', [(1, 2)]),
            ('a name that starts with the code', 'S01E02.mkv', [(1, 2)]),
            ('2 codes', 'x.s01e02.s01e03.mkv', [(1, 2)]),
            ('a range', 'Show.X.S01E02-E04-GRP.mkv', [(1, 2), (1, 3), (1, 4)]),
            ('a range without the letter e', 'x.s01e02-03.mkv',
             [(1, 2), (1, 3)]),
            ('a range with a version', 'x.s01e02-e03v2.mkv',
             [(1, 2), (1, 3)]),
            ('a number that is no range', 'x.s01e02-1080p.mkv', [(1, 2)]),
            ('a letter after the code', 'x.s01e02a.mkv', []),
            ('no code', 'x.two.mkv', []),
        ):  # fmt: skip
            with t.subTest(case):
                ret = name_codes(name)
                t.assertEqual(ret, expected)


class KeyCodesTests(TestCase):
    """Unit tests for video_library.episode_name.key_codes."""

    def test_reads_a_whole_code(t) -> None:
        for case, key, expected in (
            ('lower case', 's01e02', [(1, 2)]),
            ('upper case', 'S01E02', [(1, 2)]),
            ('2 cases', 'S01e02', [(1, 2)]),
            ('2 episodes', 'S00E02E103', [(0, 2), (0, 103)]),
            ('a range', 's01e02-s01e03', []),
            ('a file name', 'x.s01e02.mkv', []),
            ('a long s', '\u017f01e02', []),
            ('a digit outside 0 to 9', 's01e0\u0662', []),
        ):
            with t.subTest(case):
                ret = key_codes(key)
                t.assertEqual(ret, expected)
