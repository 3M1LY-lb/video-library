"""Integration tests for the labels of the copies of 1 episode, from tidy to
plan and check."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_tidy import (
    SHOW,
    info_run,
    proof_document,
)

CODE = 'show.x.s01e01'
CASE = f'copies-{CODE}'
PAIR = [f'{SHOW}/{CODE}.tale.copy1.mkv', f'{SHOW}/{CODE}.tale.copy2.mkv']


class CopyLabelTests(TestCase):
    """Integration tests for video_library.cli.main: tidy, plan and check on
    the copies of 1 episode."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def result(
        t, name: str, files: list[str], end: str = '', info: str = ''
    ) -> tuple[list[int], str, list[list[str]], str]:
        """Return the `info_run` of `files` in the new folder `name`, with
        the text `end` at the end of the catalog."""
        return info_run(
            t.base / name,
            files,
            info,
            proof_document(),
            edit=lambda catalog: f'{catalog}\n{end}',
            flags=('--titles', 'held'),
        )

    def test_settled_pair(t) -> None:
        for name, pair in (
            ('copy labels', PAIR),
            ('a plain copy',
             [f'{SHOW}/{CODE}.tale.mkv', f'{SHOW}/{CODE}.tale.extended.mkv']),
        ):  # fmt: skip
            with t.subTest(name):
                codes, printed, rows, _ = t.result(name, pair)

                rulings = t.base / name / 'tidy/plan/RULINGS.txt'
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    sorted(row for row in rows if row[1]),
                    sorted(['keep', path, path, ''] for path in pair),
                )
                t.assertNotIn(CASE, rulings.read_text())
