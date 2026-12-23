from unittest import TestCase

from video_library.names import long_names, name_size, padded, slug


class SlugTests(TestCase):
    """Unit tests for video_library.names.slug."""

    def test_separators(t) -> None:
        for text, expected in (
            ('Two Words', 'two.words'),
            ('under_score.dot', 'under.score.dot'),
            ('  many   gaps  ', 'many.gaps'),
            ('one - two', 'one.two'),
            ('', ''),
        ):
            with t.subTest(text):
                ret = slug(text)
                t.assertEqual(ret, expected)

    def test_punctuation(t) -> None:
        for text, expected in (
            ("owner's word", 'owners.word'),
            ('a, b: c!', 'a.b.c'),
            ('(round) [square]', 'round.square'),
            ('x&y', 'x.y'),
            ('3.0+1.0', '3.0.1.0'),
            ('owner\u2019s word', 'owners.word'),
            ('owner`s word', 'owners.word'),
            ('owner\u00b4s word', 'owners.word'),
            ('owner\uff40s word', 'owners.word'),
            ('owner\u1fefs word', 'owners.word'),
            ('Word:Word', 'wordword'),
        ):
            with t.subTest(text):
                ret = slug(text)
                t.assertEqual(ret, expected)

    def test_symbols(t) -> None:
        for text, expected in (
            ('Word\u221eWord', 'word.word'),
            ('Word$Word', 'word.word'),
            ('Word^Word', 'word.word'),
            ('Word\u2665Word', 'word.word'),
        ):
            with t.subTest(text):
                ret = slug(text)
                t.assertEqual(ret, expected)

    def test_dashes(t) -> None:
        for text, expected in (
            ('Word\u2013Word', 'word.word'),
            ('Word\u2014Word', 'word.word'),
            ('Word\uff0dWord', 'word-word'),
        ):
            with t.subTest(text):
                ret = slug(text)
                t.assertEqual(ret, expected)

    def test_hyphens(t) -> None:
        for text, expected in (
            ('inner-word stays', 'inner-word.stays'),
            ('range 1-3', 'range.1-3'),
            ('-edge-', 'edge'),
            ('word- dangling', 'word.dangling'),
        ):
            with t.subTest(text):
                ret = slug(text)
                t.assertEqual(ret, expected)

    def test_accents(t) -> None:
        ret = slug('Accénted Wörd')
        t.assertEqual(ret, 'accented.word')


class PaddedTests(TestCase):
    """Unit tests for video_library.names.padded."""

    def test_padded(t) -> None:
        for name, width, expected in (
            ('name.1.ver.2', 2, 'name.01.ver.02'),
            ('name.10', 2, 'name.10'),
            ('name.4-part.7', 3, 'name.4-part.007'),
            ('name', 2, 'name'),
        ):
            with t.subTest(name):
                ret = padded(name, width)
                t.assertEqual(ret, expected)


class LongNamesTests(TestCase):
    """Unit tests for video_library.names.long_names."""

    def test_limit(t) -> None:
        for label, path, expected in (
            ('returns a name of 256 bytes', f'a/{"x" * 256}/b', ['x' * 256]),
            ('counts a character in UTF-8', f'a/{"é" * 128}', ['é' * 128]),
            (
                'returns each long name in path order',
                f'{"x" * 256}/a/{"y" * 300}',
                ['x' * 256, 'y' * 300],
            ),
            ('returns no name of 255 bytes', f'a/{"x" * 255}', []),
        ):  # fmt: skip
            with t.subTest(label):
                ret = long_names(path)
                t.assertEqual(ret, expected)


class NameSizeTests(TestCase):
    """Unit tests for video_library.names.name_size."""

    def test_utf8(t) -> None:
        for label, name, expected in (
            ('counts 1 byte of an ASCII character', 'x', 1),
            ('counts 2 bytes of a character in UTF-8', 'é', 2),
        ):
            with t.subTest(label):
                ret = name_size(name)
                t.assertEqual(ret, expected)
