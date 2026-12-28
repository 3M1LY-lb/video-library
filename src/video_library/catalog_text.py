"""Values in the TOML text of a catalog."""

import re
from collections.abc import Iterable

from .controls import escaped

_TOML_ESCAPES = {'"': '\\"', '\\': '\\\\'}


def entries_line(keys: Iterable[str]) -> str:
    """Return the `kept_entries` line of a rule that lists `keys`."""
    return f'kept_entries = [{", ".join(map(toml_value, keys))}]'


def rule_table(path: str, keys: str, ruling: str) -> str:
    """Return the `[[rule]]` table that matches only `path`, with `keys`,
    and with the ruling id `ruling` when it is not empty."""
    ruled = f'ruling = {toml_value(ruling)}\n' if ruling else ''
    return f'[[rule]]\n{match_line(path)}\n{keys}{ruled}'


def match_line(path: str) -> str:
    """Return the `match` line of a rule that fits only `path`."""
    return f'match = {toml_value(f"^{re.escape(path)}\\Z")}'


def key_lines(keys: dict[str, str | int]) -> str:
    """Return the lines of `keys` in a table, 1 line for each key."""
    return ''.join(
        f'{key} = {toml_value(value)}\n' for key, value in keys.items()
    )


def toml_value(value: str | int) -> str:
    """Return `value` as a TOML value: an integer as it is, and a text as a
    basic string, so that the escape form of the table is the table."""
    if isinstance(value, int):
        return str(value)
    return '"' + ''.join(_toml_char(char) for char in value) + '"'


def _toml_char(char: str) -> str:
    """Return 1 character of a TOML basic string: a quote and a backslash
    with a backslash before it, each character that `escaped` changes in
    its `\\U` form, and each other character as it is."""
    if char in _TOML_ESCAPES:
        return _TOML_ESCAPES[char]
    if escaped(char) != char:
        return f'\\U{ord(char):08X}'
    return char
