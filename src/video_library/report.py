"""The plan files: the machine table and the texts for review."""

import re
from textwrap import fill

from .controls import CONTROLS, escaped
from .library import (
    Disagreement,
    Row,
    Ruling,
    RulingEntry,
)
from .paths import REMOVED

WIDTH = 58
PLAN_HEAD = (
    'PLAN\n'
    '\n'
    'Each entry shows the new name.\n'
    'The next line shows the old path after "was:".\n'
    'A line "ruling:" names an open case in RULINGS.txt.\n'
    'The apply step skips that entry until you rule.'
)
RULINGS_HEAD = (
    'RULINGS\n'
    '\n'
    'Each entry is a case that the decisions do not settle.\n'
    'The plan holds the recommended option for now, '
    'unless a case names another one.\n'
    'The plan rows of the listed files carry the entry id.'
)
DISAGREEMENTS_HEAD = (
    'DISAGREEMENTS\n'
    '\n'
    'The old name and the stream data disagree on these facts.\n'
    'INFO.yaml takes the stream data.'
)
OVERRIDES_HEAD = (
    'DAMAGE RECORD OVERRULED\n'
    '\n'
    'The damage record marks these files as suspect.\n'
    'Their CRC32 test passed, so INFO.yaml marks no damage.'
)
CLEARED_HEAD = (
    'CARRIED DAMAGE MARK CLEARED\n'
    '\n'
    'The old INFO.yaml marks these files as suspect.\n'
    'Their CRC32 test passed, so INFO.yaml marks no damage.'
)
DATES_HEAD = (
    'CRC32 TEST DATES\n'
    '\n'
    'These INFO.yaml files hold CRC32 values of more than one test date.\n'
    'Each file holds the oldest date, or no date when a value has none.'
)
NO_DATE = 'no date'
DELETED = 'none, these files are deleted'
EMPTIED = 'none, these old folders go when they are empty'
NEW_FILE = 'nothing, this is a new file'
KEPT = 'here, this file stays'
# A run of text without ASCII white space.
_UNBROKEN = re.compile(r'\S+', re.ASCII)


def plan_table(rows: list[Row]) -> str:
    """Return `plan.tsv`: action, old path, new path and ruling per row.

    Raises
    ------
    ValueError
        A field holds a control character, which can end its row early.
    """
    for number, row in enumerate(rows, start=1):
        for key, value in row._asdict().items():
            if CONTROLS.search(value):
                raise ValueError(
                    f'plan row {number} {key} field holds a control '
                    f'character: {escaped(value)}'
                )
    return ''.join('\t'.join(row) + '\n' for row in rows)


def rows_of(lines: list[str]) -> list[Row]:
    """Return the rows of the lines of a `plan.tsv`.

    Raises
    ------
    ValueError
        A line does not hold exactly four fields.
    """
    rows = []
    for number, line in enumerate(lines, start=1):
        fields = line.split('\t')
        if len(fields) != len(Row._fields):
            raise ValueError(
                f'bad --plan line {number}: field count {len(fields)}, '
                'not 4; action, old, new and ruling, separated by tabs'
            )
        rows.append(Row(*fields))
    return rows


def plan_text(rows: list[Row]) -> str:
    """Return `PLAN.txt`: the rows grouped by new folder."""
    groups: dict[str, list[str]] = {}
    for row in rows:
        folder, entry = _plan_entry(row)
        groups.setdefault(folder, []).append(entry)
    blocks = [PLAN_HEAD]
    for folder in sorted(groups, key=_folder_rank):
        blocks.append(f'folder: {escaped(folder)}')
        blocks.extend(groups[folder])
    return '\n\n'.join(blocks) + '\n'


def rulings_text(entries: list[RulingEntry], ruled: list[Ruling]) -> str:
    """Return `RULINGS.txt`: each open case with its files, then each
    ruled case with its outcome."""
    blocks = [RULINGS_HEAD, f'entries: {len(entries)}']
    blocks.extend(map(_ruling_block, entries))
    if not entries:
        blocks.append('No case is open.')
    if ruled:
        outcomes = (
            f'{escaped(ruling.id)}: {_visible(ruling.outcome)}'
            for ruling in ruled
        )
        blocks.append('\n'.join([f'ruled cases: {len(ruled)}', *outcomes]))
    return '\n\n'.join(blocks) + '\n'


def disagreements_text(
    found: list[Disagreement],
    overrides: list[tuple[str, str]],
    cleared: list[tuple[str, str]],
    dates: list[tuple[str, str, dict[str, int]]],
) -> str:
    """Return `DISAGREEMENTS.txt`: name claims that the streams refute, the
    overruled damage records, the cleared carried suspect marks, and the
    CRC32 test dates of each new INFO.yaml with more than one date."""
    blocks = [DISAGREEMENTS_HEAD]
    blocks.extend(
        f'file: {escaped(item.new)}\n'
        f'was: {escaped(item.old)}\n'
        f'fact: {item.fact}\n'
        f'old name says: {item.claim}\n'
        f'stream data says: {escaped(item.held)}'
        for item in found
    )
    for head, pairs in ((OVERRIDES_HEAD, overrides), (CLEARED_HEAD, cleared)):
        if pairs:
            blocks.append(head)
            blocks.extend(
                f'file: {escaped(new)}\nwas: {escaped(old)}'
                for old, new in pairs
            )
    if dates:
        blocks.append(DATES_HEAD)
        blocks.extend(_dates_block(*entry) for entry in dates)
    return '\n\n'.join(blocks) + '\n'


def _dates_block(path: str, date: str, others: dict[str, int]) -> str:
    """Return the report lines of the CRC32 test dates of one INFO.yaml."""
    lines = [f'file: {escaped(path)}', f'date: {date or NO_DATE}']
    lines.extend(
        f'other date: {other}, values: {count}'
        for other, count in others.items()
    )
    return '\n'.join(lines)


def _plan_entry(row: Row) -> tuple[str, str]:
    """Return the folder and the entry text of one plan row."""
    if row.action == 'rmdir':
        return EMPTIED, f'was: {escaped(row.old)}'
    if row.action == 'delete':
        folder, name = DELETED, row.old.rsplit('/', 1)[-1]
    else:
        folder, _, name = row.new.rpartition('/')
    if row.action == 'keep':
        was = KEPT
    else:
        was = escaped(row.old) or NEW_FILE
    ruling = f'\nruling: {escaped(row.ruling)}' if row.ruling else ''
    return folder, f'{escaped(name)}\nwas: {was}{ruling}'


def _folder_rank(folder: str) -> tuple[int, str]:
    """Return the sort key of a folder group in PLAN.txt."""
    prefixes = ('shows/', 'movies/', '', REMOVED, DELETED, EMPTIED)
    if folder in (DELETED, EMPTIED):
        return prefixes.index(folder), folder
    for rank, prefix in enumerate(prefixes[:4]):
        if prefix and folder.startswith(prefix):
            return rank, folder
    return 2, folder


def _ruling_block(entry: RulingEntry) -> str:
    """Return the text of one RULINGS.txt entry."""
    ruling = entry.ruling
    lines = [f'id: {escaped(ruling.id)}', _wrapped(f'case: {ruling.case}')]
    for option in ruling.options:
        lines.append(_wrapped(f'option {option}'))
    lines.append(_wrapped(f'recommendation: {ruling.recommendation}'))
    lines.append(f'files: {len(entry.paths)}')
    lines.extend(f'  {escaped(path)}' for path in entry.paths)
    return '\n'.join(lines)


def _visible(text: str) -> str:
    """Return `text` with each hidden character in its escape form, and
    with each ASCII white space character as it is."""
    return _UNBROKEN.sub(lambda found: escaped(found[0]), text)


def _wrapped(text: str) -> str:
    """Return `text` in short lines, with an indent after the first. Each
    hidden character takes its escape form after the wrap, so that a line
    break never splits an escape form."""
    return _visible(fill(text, width=WIDTH, subsequent_indent='  '))
