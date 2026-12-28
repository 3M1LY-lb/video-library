"""The label `copy<n>` that `plan` gives a copy, at the end of a name."""

import re

# The word of the label, with a number from 1. A name of 255 bytes holds at
# most 251 digits after `copy`, and `int` refuses over 4300 digits.
COPY_WORD = 'copy[1-9][0-9]{0,250}'
# The label with each sign before it. The lookbehind starts a match only at
# the first sign of a run, so the search stays linear in the words.
_AT_END = re.compile(rf'(?:^|(?<![\W_])[\W_]+)({COPY_WORD})$', re.IGNORECASE)


class CopyLabel:
    """The copy label at the end of `words`, in any letter case."""

    def __init__(self, words: str) -> None:
        self._words = words

    @property
    def before(self) -> str:
        """The words without the label."""
        return _AT_END.sub('', self._words)

    @property
    def number(self) -> int:
        """The number of the label, or 0 without a label."""
        found = _AT_END.search(self._words)
        return int(found[1].lower().removeprefix('copy')) if found else 0
