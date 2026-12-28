"""The properties of the catalog lines that `plan` prints."""

import re
import tomllib
from unittest import TestCase

from hypothesis import example, given
from hypothesis import strategies as st

from video_library.catalog_text import (
    entries_line,
    key_lines,
    match_line,
    rule_table,
)
from video_library.controls import escaped

# A text of a file name or a key. TOML holds no lone surrogate.
TEXTS = st.text(st.characters(exclude_categories=['Cs']))


class CatalogTextTests(TestCase):
    """Property tests for video_library.catalog_text."""

    @given(keys=st.lists(TEXTS))
    def test_entries_line(t, keys: list[str]) -> None:
        """TOML reads the printed line back as its keys."""
        line = escaped(entries_line(keys))

        ret = tomllib.loads(line)

        t.assertEqual(ret, {'kept_entries': keys})
        t.assertEqual(line.splitlines(), [line])

    @given(path=TEXTS, before=TEXTS, after=TEXTS)
    @example(path='a', before='', after='\n')
    def test_match_line(t, path: str, before: str, after: str) -> None:
        """The pattern of the printed line fits its path and no text around
        it."""
        line = escaped(match_line(path))

        ret = re.compile(tomllib.loads(line)['match'])

        t.assertIsNotNone(ret.search(path))
        t.assertEqual(
            ret.search(f'{before}{path}{after}') is not None,
            before == after == '',
        )
        t.assertEqual(line.splitlines(), [line])

    @given(path=TEXTS, title=TEXTS)
    @example(path='a', title='"\n[[rule]]\n')
    def test_rule_table(t, path: str, title: str) -> None:
        """TOML reads the table back as 1 rule with its path and its title,
        and the escape form of each line is the line."""
        table = rule_table(path, key_lines({'title': title}), '')
        lines = table.splitlines()

        ret = tomllib.loads(table)

        match = f'^{re.escape(path)}\\Z'
        t.assertEqual(ret, {'rule': [{'match': match, 'title': title}]})
        t.assertEqual(len(lines), 3)
        t.assertEqual([*map(escaped, lines)], lines)
