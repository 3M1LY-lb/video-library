"""Integration tests for video_library.identity, with a save file and a TMDb
cache on disk."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_show_title import show, write_library
from tests.integration.test_tidy import film_document
from video_library.cli import main


class IdentityTests(TestCase):
    """Integration tests for video_library.identity.Identity with
    video_library.cli.main."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_symbol_note(t) -> None:
        film, series = 'Film.X.2001-GRP', 'Show.X.2001.S02'
        for label, arrival, kind, document, table, notes in (
            (
                'a film title without a symbol',
                film,
                'film',
                film_document(),
                'movie = "film.x.2001"',
                [],
            ),
            (
                'a symbol of a film title',
                film,
                'film',
                film_document({'title': 'Film\u221eX', 'year': 2001}),
                'movie = "film.x.2001"',
                [
                    (
                        "note: the title 'Film\u221eX' loses \u221e in its "
                        'name: to set the words by hand, change the key '
                        'movie of the rule'
                    )
                ],
            ),
            (
                'a symbol of a show title',
                series,
                'series',
                show(1001, 'Show\u221eX', 2001),
                'show = "show.x"',
                [
                    (
                        "note: the title 'Show\u221eX' loses \u221e in its "
                        'name: to set the words by hand, change the key '
                        'show of the rule'
                    )
                ],
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                folder = base / 'drive' / 'in' / arrival
                folder.mkdir(parents=True)
                (folder / 'x.s02e01.mkv').write_bytes(b'x')
                write_library(base, ['show.y'], [document])

                with redirect_stdout(StringIO()) as printed:
                    code = main(
                        ['identify', str(folder), '--type', kind,
                         '--batch', f'{base}/lib.json',
                         '--cache', f'{base}/cache']
                    )  # fmt: skip

                lines = printed.getvalue().splitlines()
                found = [
                    line
                    for line in lines
                        if line.startswith('note:')
                ]  # fmt: skip
                t.assertEqual(code, 0, lines)
                t.assertIn(table, lines)
                t.assertEqual(found, notes)
