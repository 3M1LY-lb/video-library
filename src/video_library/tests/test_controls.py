from unittest import TestCase

from video_library.controls import controls_escaped, escaped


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
            ('keeps other text', 'Café e\u0301 \\x1b \\ "\'',
             'Café e\u0301 \\x1b \\ "\''),
        ):  # fmt: skip
            with t.subTest(name):
                ret = escaped(text)
                t.assertEqual(ret, expected)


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
