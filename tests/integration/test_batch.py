import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.batch import (
    SaveFile,
)
from video_library.listing import (
    ListedFile,
)

UTF8 = 'a text that encodes as UTF-8'


def document(*paths: tuple[str, str, int]) -> str:
    """Return the JSON text of a save file that lists `paths`, each a kind,
    a path and a size."""
    return json.dumps(
        {
            'format': 'video-library-batch',
            'version': 1,
            'root': None,
            'state': {},
            'files': [
                {
                    'path': path,
                    'kind': kind,
                    'size': size,
                    'mtime_ns': None,
                    'facts': {},
                }
                for kind, path, size in paths
            ],
        }
    )


class SaveFileTests(TestCase):
    """Integration tests for video_library.batch.SaveFile."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.path = Path(folder.name) / 'batch.json'
        t.save_file = SaveFile(t.path)

    def test_files(t) -> None:
        with t.subTest('reads the listed files of the save file'):
            t.path.write_text(
                document(('d', 'Film', 4096), ('f', 'Film/film.mkv', 700))
            )

            ret = t.save_file.files

            t.assertEqual(ret, [ListedFile('Film/film.mkv', 700)])

        with t.subTest('refuses a path that leaves the root'):
            t.save_file.__dict__.pop('_document', None)
            t.path.write_text(document(('f', '../film.mkv', 700)))

            with t.assertRaises(ValueError) as caught:
                t.save_file.files

            t.assertEqual(
                str(caught.exception),
                f'bad save file {t.path}: files entry 1: path has a . or .. '
                'part: ../film.mkv; a path inside the root',
            )
        for label, text, line in (
            (
                'refuses a member listed 2 times',
                document().replace(
                    '"version": 1', '"version": 2, "version": 1'
                ),
                'member "version" 2 times; one value per member',
            ),
            (
                'refuses a path that does not encode as UTF-8',
                document(('f', '\udc80.mkv', 700)),
                f'member "path": "\\udc80.mkv"; {UTF8}',
            ),
            (
                'refuses a listing path that does not encode as UTF-8',
                document().replace(
                    '"state": {}', '"state": {"listing": {"path": "\\udc80"}}'
                ),
                f'member "path": "\\udc80"; {UTF8}',
            ),
            (
                'refuses a format that does not encode as UTF-8',
                document().replace('"video-library-batch"', '"\\udc80"'),
                f'member "format": "\\udc80"; {UTF8}',
            ),
        ):
            with t.subTest(label):
                t.save_file.__dict__.pop('_document', None)
                t.path.write_text(text)

                with t.assertRaises(ValueError) as caught:
                    t.save_file.files

                t.assertEqual(
                    str(caught.exception), f'bad save file {t.path}: {line}'
                )

    def test_folders(t) -> None:
        t.path.write_text(
            document(('d', 'Film', 4096), ('f', 'Film/film.mkv', 700))
        )

        ret = t.save_file.folders

        t.assertEqual(ret, ['Film'])
