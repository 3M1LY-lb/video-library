"""Integration tests for video_library.tidy, with a save file and a TMDb
cache on disk."""

import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.batch import SaveFile
from video_library.tidy import Tidy
from video_library.tmdb import Cache

ENTRIES = [('d', 'shows/x'), ('f', 'shows/x/a.mkv')]


def write_save_file(
    path: Path, root: Path, entries: list[tuple[str, str]]
) -> None:
    """Write at `path` the save file of the library at `root` with
    `entries`, each a kind and a path, with the size 1."""
    files = [
        {'path': entry, 'kind': kind, 'size': 1, 'mtime_ns': None, 'facts': {}}
        for kind, entry in entries
    ]
    document = {
        'format': 'video-library-batch',
        'version': 1,
        'root': str(root),
        'state': {},
        'files': files,
    }
    path.write_text(json.dumps(document))


class TidyTests(TestCase):
    """Integration tests for video_library.tidy.Tidy."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.root = t.base / 'drive'
        write_save_file(t.base / 'lib.json', t.root, ENTRIES)
        t.cache = Cache(t.base / 'cache', datetime.now(UTC))
        t.tidy = Tidy('shows/x', SaveFile(t.base / 'lib.json'), t.cache)

    def test_write(t) -> None:
        with t.subTest('stops when --out exists'):
            out = t.base / 'old'
            out.mkdir()

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out exists: {out}; give a new folder',
            )

        with t.subTest('stops when --out is a dangling link'):
            out = t.base / 'link'
            out.symlink_to(t.base / 'missing')

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out exists: {out}; give a new folder',
            )

        with t.subTest('stops when --out lies inside the library root'):
            out = t.root / 'tidy'

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                f'--out lies inside the library root {t.root}; give a folder '
                'outside it',
            )

        with t.subTest('writes the listing'):
            out = t.base / 'tidy'

            t.tidy.write(out)

            t.assertEqual(
                (out / 'listing.tsv').read_text(),
                'd\t0\tshows/x\nf\t1\tshows/x/a.mkv\n',
            )
