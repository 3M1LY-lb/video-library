from string import ascii_letters, digits
from sys import maxunicode
from unicodedata import category
from unicodedata import name as unicode_name
from unittest import TestCase

from video_library.controls import (
    controls_escaped,
    escaped,
    quoted,
    quoted_if_needed,
    visible,
)

# Each is a punctuation mark or a symbol with a visible mark, so it shows
# as it stands, although its Unicode name holds FILLER or BLANK.
VISIBLE_MARKS = (
    '\u2422\ua8f9\U00010af6\U0001144e\U00011945\U00011c44\U00011c45\U00011f48'
)


class QuotedIfNeededTests(TestCase):
    """Unit tests for video_library.controls.quoted_if_needed."""

    def test_quoted_if_needed(t) -> None:
        for name, text, expected in (
            ('keeps a plain path', 'shows/tale_1/Tale-1.s01.mkv',
             'shows/tale_1/Tale-1.s01.mkv'),
            ('quotes a name with a space', 'Show X', "'Show X'"),
            ('quotes a name with a semicolon', 'tale;x', "'tale;x'"),
            ('quotes a name with a comma', 'tale,x', "'tale,x'"),
            ('quotes a letter outside ASCII', 'talé', "'talé'"),
            ('quotes a name with a hyphen first', '-tale', "'-tale'"),
            ('quotes an empty name', '', "''"),
            ('quotes a name with a line end last', 'tale\n', "'tale\\n'"),
            ('quotes a name with a quote sign', "tale's", "'tale\\'s'"),
            ('quotes a name with a backslash', 'tale\\x1b',
             "'tale\\\\x1b'"),
        ):  # fmt: skip
            with t.subTest(name):
                ret = quoted_if_needed(text)
                t.assertEqual(ret, expected)

        plain = ascii_letters + digits + '_./'
        for name, start, expected in (
            ('keeps only these ASCII characters first', '', plain),
            ('keeps only these ASCII characters later', 'a', plain + '-'),
        ):
            with t.subTest(name):
                ret = {
                    char
                    for char in map(chr, range(128))
                        if quoted_if_needed(start + char) == start + char
                }  # fmt: skip
                t.assertEqual(ret, set(expected))


class QuotedTests(TestCase):
    """Unit tests for video_library.controls.quoted."""

    def test_quoted(t) -> None:
        for name, text, expected in (
            ('quotes a plain text', 'tale', "'tale'"),
            ('quotes an empty text', '', "''"),
            ('puts a backslash before a quote sign', "a'b", "'a\\'b'"),
            ('keeps a double quote sign', 'a"b', "'a\"b'"),
            ('doubles a backslash before a quote sign', "a\\'b",
             "'a\\\\\\'b'"),
            ('escapes a hidden character', 'a\t\u202eb',
             "'a\\t\\u202eb'"),
        ):  # fmt: skip
            with t.subTest(name):
                ret = quoted(text)
                t.assertEqual(ret, expected)


class VisibleTests(TestCase):
    """Unit tests for video_library.controls.visible."""

    def test_visible(t) -> None:
        for name, text, expected in (
            ('keeps a text of visible characters', "Talé's x", "Talé's x"),
            ('escapes a hidden character', 'a\x1b\u2800', 'a\\x1b\\u2800'),
            ('doubles a backslash', 'a\\x1b', 'a\\\\x1b'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = visible(text)
                t.assertEqual(ret, expected)


class EscapedTests(TestCase):
    """Unit tests for video_library.controls.escaped."""

    def test_escaped(t) -> None:
        for name, text, expected in (
            ('escapes C0', 'a\x00\x1b[2J\x1f', 'a\\x00\\x1b[2J\\x1f'),
            ('escapes TAB, LF and CR', 'a\tb\nc\r', 'a\\tb\\nc\\r'),
            ('escapes DEL and C1', '\x7f\x80\x85\x9b\x9f',
             '\\x7f\\x80\\x85\\x9b\\x9f'),
            ('escapes the bidi controls',
             '\u061c\u200e\u200f\u202a\u202e\u2066\u2069',
             '\\u061c\\u200e\\u200f\\u202a\\u202e\\u2066\\u2069'),
            ('escapes the line and paragraph separators', 'a\u2028b\u2029',
             'a\\u2028b\\u2029'),
            ('escapes the format characters', 'a\u200b\ufeff\xad\u2060b',
             'a\\u200b\\ufeff\\xad\\u2060b'),
            ('escapes the tag characters and private use',
             '\U000e0041\U000e007f\ue000\U000f0000',
             '\\U000e0041\\U000e007f\\ue000\\U000f0000'),
            ('escapes each space but the space', 'a b\xa0\u2003\u3000',
             'a b\\xa0\\u2003\\u3000'),
            ('escapes the fillers and the variation selectors',
             '\u115f\u1160\u3164\uffa0\ufe00\ufe0f\U000e0100\U000e01ef',
             ('\\u115f\\u1160\\u3164\\uffa0\\ufe00\\ufe0f\\U000e0100'
              '\\U000e01ef')),
            ('escapes the other characters that show as nothing or a blank',
             ('\u034f\u17b4\u17b5\u180b\u180c\u180d\u180f\u2800'
              '\U00013441\U00013442\U00016fe4\U0001d159'),
             ('\\u034f\\u17b4\\u17b5\\u180b\\u180c\\u180d\\u180f\\u2800'
              '\\U00013441\\U00013442\\U00016fe4\\U0001d159')),
            ('keeps other text', 'Café e\u0301 \\x1b \\ "\'',
             'Café e\u0301 \\x1b \\ "\''),
        ):  # fmt: skip
            with t.subTest(name):
                ret = escaped(text)
                t.assertEqual(ret, expected)

    def test_escapes_each_filler_and_each_blank(t) -> None:
        named = [
            char
            for char in map(chr, range(maxunicode + 1))
                if 'FILLER' in unicode_name(char, '')
                or 'BLANK' in unicode_name(char, '')
        ]  # fmt: skip
        for char in named:
            with t.subTest(unicode_name(char)):
                ret = escaped(char)
                if char in VISIBLE_MARKS:
                    t.assertEqual(ret, char)
                    t.assertIn(category(char), ('Po', 'So'))
                else:
                    t.assertNotEqual(ret, char)


class ControlsEscapedTests(TestCase):
    """Unit tests for video_library.controls.controls_escaped."""

    def test_controls_escaped(t) -> None:
        for name, text, expected in (
            ('escapes each kind of control character',
             'a\x1b\x7f\x9f\u061c\u202e\u2066\u2028b',
             'a\\x1b\\x7f\\x9f\\u061c\\u202e\\u2066\\u2028b'),
            ('keeps each character that escaped adds',
             'a\u200b\ufeff\xad\xa0\u3000\U000e0041\ue000\u3164\ufe0fb',
             'a\u200b\ufeff\xad\xa0\u3000\U000e0041\ue000\u3164\ufe0fb'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = controls_escaped(text)
                t.assertEqual(ret, expected)
