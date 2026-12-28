from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.names import (
    _lost_symbols,
    broken_name,
    drops_letter,
    holds_sample,
    is_dot_name,
    joined,
    long_names,
    name_size,
    padded,
    slug,
    symbol_note,
    without_article,
)

SRC = 'video_library.names'


class JoinedTests(TestCase):
    """Unit tests for video_library.names.joined."""

    @patch(f'{SRC}.slug', autospec=True, return_value='word.word-x.2')
    def test_joins_the_words_of_a_slug(t, slug: Mock) -> None:
        ret = joined('Word$Word-X 2')

        t.assertEqual(ret, 'wordword-x2')
        slug.assert_called_once_with('Word$Word-X 2')


class WithoutArticleTests(TestCase):
    """Unit tests for video_library.names.without_article."""

    @patch(f'{SRC}.slug', autospec=True, side_effect=lambda text: text)
    def test_article(t, slug: Mock) -> None:
        for text, expected in (
            ('the.film.x', 'filmx'),
            ('a.film.x', 'filmx'),
            ('an.film.x', 'filmx'),
            ('film.x.the', 'filmx'),
            ('film.x.a', 'filmxa'),
            ('film.x.an', 'filmxan'),
            ('film.x', 'filmx'),
            ('theft.x', 'theftx'),
            ('the', 'the'),
        ):
            with t.subTest(text):
                ret = without_article(text)

                t.assertEqual(ret, expected)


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

    def test_letters(t) -> None:
        for small, capital, expected in (
            ('\u00e6', '\u00c6', 'ae'),
            ('\u0153', '\u0152', 'oe'),
            ('\u00f8', '\u00d8', 'o'),
            ('\u00df', '\u1e9e', 'ss'),
            ('\u00f0', '\u00d0', 'd'),
            ('\u00fe', '\u00de', 'th'),
            ('\u0142', '\u0141', 'l'),
            ('\u0111', '\u0110', 'd'),
        ):
            with t.subTest(small):
                ret = slug(f'x{small}x {capital}x')
                t.assertEqual(ret, f'x{expected}x.{expected}x')

        with t.subTest('a letter of the table with an accent'):
            ret = slug('x\u01ffx')
            t.assertEqual(ret, 'xox')

    def test_letters_with_a_capital_form(t) -> None:
        for text, expected in (
            ('x\u2102x', 'xcx'),
            ('x\u1d2cx', 'xax'),
            ('x\u1d2dx', 'xaex'),
            ('Film\u2122', 'film'),
        ):
            with t.subTest(text):
                ret = slug(text)
                t.assertEqual(ret, expected)


class SymbolNoteTests(TestCase):
    """Unit tests for video_library.names.symbol_note."""

    @patch(f'{SRC}._lost_symbols', autospec=True)
    def test_note(t, _lost_symbols: Mock) -> None:
        with t.subTest('is empty for a title that loses no symbol'):
            _lost_symbols.return_value = []

            ret = symbol_note('<title>', '<key>')

            t.assertEqual(ret, '')
            _lost_symbols.assert_called_once_with('<title>')

        with t.subTest('names the escaped title, each symbol and the key'):
            _lost_symbols.return_value = ['$', '\u221e', '\u1160']

            ret = symbol_note('<title>\\\u200b', '<key>')

            t.assertEqual(
                ret,
                "note: the title '<title>\\\\\\u200b' loses $, \u221e, \\u1160 "
                'in its name: to set the words by hand, change the key <key>',
            )


class LostSymbolsTests(TestCase):
    """Unit tests for video_library.names._lost_symbols."""

    def test_symbols(t) -> None:
        for label, text, expected in (
            ('gives a symbol inside a word', 'Word\u221eWord', ['\u221e']),
            (
                'gives each symbol once, in the order of the text',
                '$\u221e Word $',
                ['$', '\u221e'],
            ),
            ('gives the decomposed form', 'Word\uff04', ['$']),
            ('leaves out a joiner', '3.0+1.0', []),
            ('leaves out a dash', 'Word\u2013Word', []),
            ('leaves out punctuation', "owner's word: (a)", []),
            ('leaves out a grave accent', 'owner`s', []),
            ('leaves out an acute accent', 'owner\u00b4s', []),
            ('gives a sign * after a letter', 'The B*** Day', ['*']),
            ('gives a sign * before a letter', '*x', ['*']),
            ('leaves out a sign * beside no letter', '2* * (*)', []),
            (
                'gives each letter without an ASCII form once',
                'x\u0436x$\u0416',
                ['\u0436', '$'],
            ),
            ('leaves out a letter with a spelling', 'x\u00f8x\u00e9', []),
            ('leaves out a modifier letter', 'owner\u02bcs', []),
            ('gives a digit without an ASCII form', 'x\u06631', ['\u0663']),
            ('leaves out a digit with an ASCII form', 'x\u00b2', []),
            ('gives a sign that repeats a letter', 'x\u3005', ['\u3005']),
        ):
            with t.subTest(label):
                ret = _lost_symbols(text)
                t.assertEqual(ret, expected)


class DropsLetterTests(TestCase):
    """Unit tests for video_library.names.drops_letter."""

    def test_letters_and_digits(t) -> None:
        for label, text, expected in (
            ('an accent', 'a.tale.\u00e9.2', False),
            ('a letter without an ASCII form', 'a.\u3042', True),
            ('a digit without an ASCII form', 'a.\u0663', True),
            ('a letter inside a symbol', 'a.\u2f00', True),
            ('a letter with a capital ASCII form', 'a.\u2102', False),
            ('a modifier letter', 'owner\u02bcs', False),
            ('a symbol', 'a$', False),
        ):
            with t.subTest(label):
                ret = drops_letter(text)
                t.assertIs(ret, expected)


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


class BrokenNameTests(TestCase):
    """Unit tests for video_library.names.broken_name."""

    def test_first_name(t) -> None:
        for path, expected in (
            ('shows/x/x.s01e01.one-two.mkv', None),
            ('shows/x/INFO.yaml', None),
            ('movies/x.2001/.actors/A B.jpg', None),
            ('movies/x.2001/extras/.notes', None),
            ('movies/c/x.2001/extras/more/.My Notes', None),
            ('shows/extras/extras/.a', None),
            ('movies/x.2001/extras/.My Notes.txt', '.My Notes.txt'),
            ('movies/x.2001/extras/..', '..'),
            ('other/x/extras/.a', '.a'),
            ('movies/x.2001/extras/.more/a.pdf', '.more'),
            ('movies/x.2001/.notes', '.notes'),
            ('shows/extras/.notes', '.notes'),
            ('movies/x.2001/extras/a.$$$', 'a.$$$'),
            ('movies/X 2001/A B.mkv', 'X 2001'),
            ('X 2001/.actors', 'X 2001'),
            ('movies//a.mkv', ''),
        ):
            with t.subTest(path):
                ret = broken_name(path)
                t.assertEqual(ret, expected)


class IsDotNameTests(TestCase):
    """Unit tests for video_library.names.is_dot_name."""

    def test_name(t) -> None:
        for name, expected in (
            ('.notes', True),
            ('.DS_Store', True),
            ('.a1', True),
            ('.a b', True),
            ('.a-b', True),
            ('.', False),
            ('..', False),
            ('...', False),
            ('.a.b', False),
            ('..x.y', False),
            ('.a  b', False),
            ('.a ', False),
            ('.a$', False),
            ('.NoMedia', False),
            ('.ACTORS', False),
            ('.a\x1bb', False),
            ('.a\n', False),
            ('.\xe9', False),
            ('.\u0661', False),
            ('a', False),
        ):
            with t.subTest(name):
                ret = is_dot_name(name)
                t.assertIs(ret, expected)


class HoldsSampleTests(TestCase):
    """Unit tests for video_library.names.holds_sample."""

    def test_word(t) -> None:
        for path, expected in (
            ('movies/x.2001/x.2001.sample.mkv', True),
            ('other/Sample/x.mkv', True),
            ('movies/x.2001/x.samples.mkv', False),
            ('movies/x.2001/x-sample.mkv', False),
        ):
            with t.subTest(path):
                ret = holds_sample(path)
                t.assertIs(ret, expected)
