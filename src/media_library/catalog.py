"""The catalog: what each release on the drive is, and the open cases.

The catalog is a TOML text. Each `[[rule]]` table matches old paths by
a regular expression, and the first matching rule decides a file. Each
`[[ruling]]` table holds one case that the plan cannot settle alone.
"""

import re
from functools import cached_property
from typing import NamedTuple


class Rule(NamedTuple):
    match: re.Pattern[str]
    show: str = ''
    movie: str = ''
    other: str = ''
    action: str = ''
    season: int | None = None
    episode: int | None = None
    episode_offset: int = 0
    pattern: re.Pattern[str] | None = None
    extra: bool = False
    pad: int = 0
    language: str = ''
    group: str = ''
    edition: str = ''
    readme: bool = False
    ruling: str = ''


class Ruling(NamedTuple):
    id: str
    case: str
    options: tuple[str, ...]
    recommendation: str


class Catalog:
    """The rules and the rulings of one drive."""

    def __init__(self, text: str) -> None:
        self._text = text

    def rule(self, path: str) -> Rule | None:
        """Return the first rule whose match fits `path`, or None."""
        raise NotImplementedError

    @cached_property
    def rules(self) -> list[Rule]:
        """The rules, in catalog order.

        Raises
        ------
        ValueError
            A rule holds an unknown key or names an unknown ruling.
        """
        raise NotImplementedError

    @cached_property
    def rulings(self) -> dict[str, Ruling]:
        """The rulings by id."""
        raise NotImplementedError
