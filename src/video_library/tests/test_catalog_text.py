from unittest import TestCase
from unittest.mock import Mock, call, patch

from video_library import catalog_text


class EntriesLineTests(TestCase):
    """Unit tests for video_library.catalog_text.entries_line."""

    @patch(
        'video_library.catalog_text.toml_value',
        autospec=True,
        side_effect='<{}>'.format,
    )
    def test_lists_each_key_as_a_toml_text(t, toml_value: Mock) -> None:
        ret = catalog_text.entries_line(['a.mkv', 's01e02'])
        t.assertEqual(ret, 'kept_entries = [<a.mkv>, <s01e02>]')


class RuleTableTests(TestCase):
    """Unit tests for video_library.catalog_text.rule_table."""

    @patch(
        'video_library.catalog_text.toml_value',
        autospec=True,
        side_effect='<{}>'.format,
    )
    @patch(
        'video_library.catalog_text.match_line',
        autospec=True,
        return_value='match',
    )
    def test_rule_table(t, match_line: Mock, toml_value: Mock) -> None:
        for label, ruling, line in (
            ('a rule without a ruling', '', ''),
            ('a rule with a ruling', 'no-code.1', 'ruling = <no-code.1>\n'),
        ):
            with t.subTest(label):
                match_line.reset_mock()

                ret = catalog_text.rule_table('a.mkv', 'keys\n', ruling)

                t.assertEqual(ret, f'[[rule]]\nmatch\nkeys\n{line}')
                match_line.assert_called_once_with('a.mkv')


class MatchLineTests(TestCase):
    """Unit tests for video_library.catalog_text.match_line."""

    @patch(
        'video_library.catalog_text.toml_value',
        autospec=True,
        side_effect='<{}>'.format,
    )
    def test_match_line(t, toml_value: Mock) -> None:
        ret = catalog_text.match_line('shows/x (1)/INFO.yaml')
        t.assertEqual(ret, r'match = <^shows/x\ \(1\)/INFO\.yaml\Z>')


class TomlTests(TestCase):
    """Unit tests for video_library.catalog_text.toml_value."""

    def test__toml(t) -> None:
        for label, value, expected in (
            ('an integer', 1001, '1001'),
            ('a plain text', 'f1.2001', '"f1.2001"'),
            ('a quote and a backslash', 'a"b\\c', '"a\\"b\\\\c"'),
            ('a control character', 'a\x1bb', '"a\\U0000001Bb"'),
            ('a control of text direction', 'a\u202eb', '"a\\U0000202Eb"'),
            ('a letter outside ASCII', 'é', '"é"'),
        ):  # fmt: skip
            with t.subTest(label):
                ret = catalog_text.toml_value(value)

                t.assertEqual(ret, expected)


class TomlCharTests(TestCase):
    """Unit tests for video_library.catalog_text._toml_char."""

    def test__toml_char(t) -> None:
        for label, char, expected in (
            ('a quote', '"', '\\"'),
            ('a backslash', '\\', '\\\\'),
            ('a character that escaped changes', '\x85', '\\U00000085'),
            ('a letter', 'é', 'é'),
        ):
            with t.subTest(label):
                ret = catalog_text._toml_char(char)

                t.assertEqual(ret, expected)


class KeyLinesTests(TestCase):
    """Unit tests for video_library.catalog_text.key_lines."""

    @patch('video_library.catalog_text.toml_value', autospec=True)
    def test_key_lines(t, toml_value: Mock) -> None:
        toml_value.side_effect = ['value 1', 'value 2']

        ret = catalog_text.key_lines({'key1': 'text', 'key2': 2})

        t.assertEqual(ret, 'key1 = value 1\nkey2 = value 2\n')
        toml_value.assert_has_calls([call('text'), call(2)])
