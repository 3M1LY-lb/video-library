"""Tests that hold the tables of the decision records in step with the
record files."""

import re
from pathlib import Path
from unittest import TestCase

DECISIONS = Path(__file__).resolve().parents[2] / 'docs' / 'decisions'
RECORD = '[0-9][0-9][0-9][0-9]-*.md'
# The link of a table row, except a link to a folder, which ends in `/`.
ROW_LINK = re.compile(r'^\|.*?\]\(([^)]*[^)/])\)', re.MULTILINE)
# The link and the status of a row of the index, whose last cell is the date.
INDEX_ROW = re.compile(
    r'^\|.*?\]\(([^)]+\.md)\).*\| ([^|]+) \| [^|]+ \|$', re.MULTILINE
)
FILE_STATUS = re.compile(r'^Status: (.+)$', re.MULTILINE)


class DecisionTableTests(TestCase):
    """Integration tests for the tables of docs/decisions."""

    def setUp(t) -> None:
        t.records = sorted(DECISIONS.rglob(RECORD))
        t.index = (DECISIONS / 'README.md').read_text(encoding='utf-8')

    def test_index(t) -> None:
        names = [str(path.relative_to(DECISIONS)) for path in t.records]
        rows = ROW_LINK.findall(t.index)
        t.assertCountEqual(rows, names)

    def test_groups(t) -> None:
        for folder in {path.parent for path in t.records} - {DECISIONS}:
            with t.subTest(folder.name):
                names = [path.name for path in folder.glob(RECORD)]
                table = (folder / 'README.md').read_text(encoding='utf-8')

                rows = ROW_LINK.findall(table)

                t.assertCountEqual(rows, names)

    def test_statuses(t) -> None:
        rows = dict(INDEX_ROW.findall(t.index))
        for path in t.records:
            name = str(path.relative_to(DECISIONS))
            with t.subTest(name):
                text = path.read_text(encoding='utf-8')
                status = FILE_STATUS.findall(text)[0]

                row = rows.get(name, '')

                # The row can add `, superseded in part by <number>`, and
                # the file does not change.
                t.assertEqual(row[: len(status)], status)
