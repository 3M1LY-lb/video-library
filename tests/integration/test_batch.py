import json
from io import FileIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tests.cli.test_cli import LISTING, save_file_text, tree_bytes, write_drive
from video_library.batch import (
    SaveFile,
    _write_whole,
)
from video_library.lib import check_plan, write_plan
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


class FullFile(FileIO):
    """A new file whose write fails as on a full disk."""

    def write(self, _data: object) -> int:
        """Fail as on a full disk."""
        raise OSError(28, 'No space left on device')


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


class WriteWholeTests(TestCase):
    """Integration tests for video_library.batch._write_whole."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.path = t.folder / 'batch.json'

    def test_writes_the_file(t) -> None:
        with t.subTest('writes a new file'):
            _write_whole(t.path, b'new\n')

            t.assertEqual(t.path.read_bytes(), b'new\n')
            t.assertEqual(sorted(t.folder.iterdir()), [t.path])

        with t.subTest('replaces an old file'):
            _write_whole(t.path, b'newer\n')

            t.assertEqual(t.path.read_bytes(), b'newer\n')
            t.assertEqual(sorted(t.folder.iterdir()), [t.path])

    def test_keeps_the_old_file_at_a_stop_before_the_replace(t) -> None:
        t.path.write_bytes(b'old\n')
        for label, stop in (
            (
                'stops at the write of the temporary file',
                patch.object(
                    Path,
                    'open',
                    autospec=True,
                    side_effect=lambda path, mode: FullFile(path, 'x'),
                ),
            ),
            (
                'stops at the flush of the temporary file',
                patch(
                    'video_library.batch.os.fsync',
                    autospec=True,
                    side_effect=OSError('stop'),
                ),
            ),
            (
                'stops at the replace',
                patch(
                    'video_library.batch.os.replace',
                    autospec=True,
                    side_effect=OSError('stop'),
                ),
            ),
        ):
            with t.subTest(label):
                with stop, t.assertRaises(OSError):
                    _write_whole(t.path, b'new\n')

                t.assertEqual(t.path.read_bytes(), b'old\n')
                t.assertEqual(sorted(t.folder.iterdir()), [t.path])

    @patch(
        'video_library.batch.os.fsync',
        autospec=True,
        side_effect=[None, OSError('flush')],
    )
    def test_keeps_the_new_file_at_a_stop_in_the_flush_of_the_folder(
        t, fsync: Mock
    ) -> None:
        t.path.write_bytes(b'old\n')

        with t.assertRaises(OSError) as caught:
            _write_whole(t.path, b'new\n')

        t.assertEqual(
            str(caught.exception),
            f'save file written: {t.path}; the flush of its folder failed: '
            'flush',
        )
        t.assertEqual(fsync.call_count, 2)
        t.assertEqual(t.path.read_bytes(), b'new\n')
        t.assertEqual(sorted(t.folder.iterdir()), [t.path])

    def test_names_the_save_file_and_a_missing_folder(t) -> None:
        path = t.folder / 'films' / 'batch.json'

        with t.assertRaises(FileNotFoundError) as caught:
            _write_whole(path, b'new\n')

        t.assertEqual(
            str(caught.exception),
            f'no folder {path.parent} for save file {path}',
        )


class SaveFileListingTests(TestCase):
    """Integration tests for video_library.lib.write_plan and check_plan
    with a SaveFile in place of the listing."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        t.inputs = write_drive(t.root)
        t.batch = t.root / 'batch.json'
        t.batch.write_text(save_file_text(LISTING))

    def test_write_plan(t) -> None:
        write_plan(**t.inputs, verified_on='2001-02-03', out=t.root / 'listed')

        write_plan(
            **{**t.inputs, 'listing': SaveFile(t.batch)},
            verified_on='2001-02-03',
            out=t.root / 'batch',
        )

        t.assertEqual(
            tree_bytes(t.root / 'batch'), tree_bytes(t.root / 'listed')
        )

    def test_check_plan(t) -> None:
        write_plan(**t.inputs, verified_on='2001-02-03', out=t.root / 'plan')

        ret = check_plan(SaveFile(t.batch), t.root / 'plan' / 'plan.tsv')

        t.assertEqual(ret.problems, [])
