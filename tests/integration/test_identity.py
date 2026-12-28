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


class LabelTests(TestCase):
    """Integration tests for the label of video_library.identity.Identity,
    which identify and add share."""

    def test_sample(t) -> None:
        with TemporaryDirectory() as folder:
            base = Path(folder)
            arrival = base / 'drive' / 'in' / 'film'
            arrival.mkdir(parents=True)
            (arrival / 'x.mkv').write_bytes(b'x')
            write_library(base, ['show.x'], [film_document()])
            flags = [
                '--batch', f'{base}/lib.json', '--cache', f'{base}/cache',
                '--id', '1001', '--label',
            ]  # fmt: skip
            for command in (
                ['identify', str(arrival)],
                ['add', '--plan', str(arrival), '--out', f'{base}/out'],
            ):
                with t.subTest(command[0]):
                    with redirect_stdout(StringIO()) as printed:
                        ret = main([*command, *flags, 'sample'])

                    t.assertEqual(ret, 1)
                    t.assertIn(
                        '\nquestion: check refuses a new path with the word '
                        'sample: give another --label\n',
                        printed.getvalue(),
                    )

            with t.subTest('takes another label'):
                with redirect_stdout(StringIO()) as printed:
                    ret = main(['identify', str(arrival), *flags, 'specimen'])

                t.assertEqual(ret, 0, printed.getvalue())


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
                    ),
                    (
                        'note: a video keeps the words of its old name, '
                        'because the cache lacks the title of its episode, or '
                        'plan or check refuses that title or its 3D label: '
                        'write the key title in its rule by hand, and the key '
                        'label for a 3D video\tvideos=1\t'
                        'path=in/Show.X.2001.S02/x.s02e01.mkv'
                    ),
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
