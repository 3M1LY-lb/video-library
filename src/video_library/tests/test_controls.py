from unittest import TestCase

from video_library.controls import escaped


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
            ('keeps other text', 'Café \\x1b \ufeff\xa0',
             'Café \\x1b \ufeff\xa0'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = escaped(text)
                t.assertEqual(ret, expected)
