from unittest import TestCase

from media_library.names import padded, slug


class SlugTests(TestCase):
    """Unit tests for media_library.names.slug."""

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
    """Unit tests for media_library.names.padded."""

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
