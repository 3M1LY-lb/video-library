"""Unit tests for video_library.episode_name."""

from unittest import TestCase
from unittest.mock import Mock, call, patch

from video_library.episode_name import EpisodeName, episode_words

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
