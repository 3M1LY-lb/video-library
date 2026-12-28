import json
import os
import re
from io import FileIO
from pathlib import Path
from socket import AF_UNIX, socket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipIf
from unittest.mock import Mock, patch

from tests.cli.test_cli import (
    LISTING,
    run,
    save_file_text,
    tree_bytes,
    write_drive,
)
from tests.integration.text_copies import list_copies, write_plan
from video_library.batch import (
    ListingFile,
    SaveFile,
)
from video_library.lib import check_plan
from video_library.listing import (
    ListedFile,
)
from video_library.wholefile import write_whole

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


IMPORT_LISTING = 'd\t4096\t\nf\t700\tFilm/film.mkv\nd\t4096\tFilm\n'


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
            (
                'refuses NaN in facts',
                document(('f', 'a', 7)).replace(
                    '"facts": {}', '"facts": {"crc32": NaN}'
                ),
                'value NaN; a finite number',
            ),
            (
                'refuses a size of 30 digits',
                document(('f', 'a', 10**29)),
                (
                    'files entry 1: size of a: '
                    '100000000000000000000000000000; a whole number of '
                    'bytes, at most 9223372036854775807'
                ),
            ),
            (
                'refuses a time above 2**63 - 1',
                document(('f', 'a', 7)).replace(
                    '"mtime_ns": null', '"mtime_ns": 9223372036854775808'
                ),
                (
                    'files entry 1: mtime_ns of a: 9223372036854775808; a '
                    'whole number of nanoseconds, at most 9223372036854775807'
                ),
            ),
            (
                'refuses a root that is no text',
                document().replace('"root": null', '"root": 1'),
                'root; null or a text',
            ),
            (
                'refuses a number that reads as an infinity',
                document().replace('"root": null', '"root": 1e999'),
                'value 1e999; a finite number',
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

        listener = socket(AF_UNIX)
        t.addCleanup(listener.close)
        listener.bind(str(t.path.with_name('socket.json')))
        t.path.with_name('folder.json').mkdir()
        for label, path in (
            ('refuses a folder', t.path.with_name('folder.json')),
            ('refuses a socket', t.path.with_name('socket.json')),
            ('refuses a device', Path('/dev/null')),
        ):
            with t.subTest(label):
                with t.assertRaises((ValueError, OSError)) as caught:
                    SaveFile(path).files

                t.assertEqual(
                    str(caught.exception),
                    f'bad save file {path}: not a regular file; a regular '
                    'file',
                )
                t.assertIsInstance(caught.exception, ValueError)

        with t.subTest('refuses a save file above the bound'):
            t.path.touch()
            os.truncate(t.path, 268435457)

            with t.assertRaises(ValueError) as caught:
                SaveFile(t.path).files

            t.assertEqual(
                str(caught.exception),
                f'bad save file {t.path}: more than 268435456 bytes; a save '
                'file of at most 268435456 bytes',
            )

    def test_make(t) -> None:
        listing = t.path.with_name('listing.tsv')
        listing.write_text('d\t4096\t\nf\t700\tFilm/film.mkv\nd\t4096\tFilm\n')
        os.utime(listing, (86400, 86400))
        with t.subTest('writes the save file of a listing'):
            t.save_file.make(ListingFile(listing))

            t.assertEqual(
                t.path.read_bytes(),
                (
                    '{\n  "format": "video-library-batch",\n  "version": 1,\n'
                    '  "root": null,\n  "state": {\n    "listing": {\n'
                    f'      "path": "{listing}",\n'
                    '      "modified": "1970-01-02T00:00:00Z"\n    }\n  },\n'
                    '  "files": [\n'
                    '    {\n      "path": "Film",\n      "kind": "d",\n'
                    '      "size": 4096,\n      "mtime_ns": null,\n'
                    '      "facts": {}\n    },\n    {\n'
                    '      "path": "Film/film.mkv",\n      "kind": "f",\n'
                    '      "size": 700,\n      "mtime_ns": null,\n'
                    '      "facts": {}\n    }\n  ]\n}\n'
                ).encode(),
            )

        with t.subTest('refuses a save file that exists'):
            with t.assertRaises(FileExistsError) as caught:
                SaveFile(t.path).make(ListingFile(listing))

            t.assertEqual(
                str(caught.exception),
                f'save file exists: {t.path}; import writes a new save file '
                'only',
            )
        for label, target in (
            ('refuses a link to no file', 'missing.json'),
            ('refuses a link to a file', 'batch.json'),
        ):
            with t.subTest(label):
                link = t.path.with_name(f'link-to-{target}')
                link.symlink_to(target)

                with t.assertRaises(ValueError) as caught:
                    SaveFile(link).make(
                        ListingFile(t.path.with_name('no-listing.tsv'))
                    )

                t.assertEqual(
                    str(caught.exception),
                    f'save file is a symbolic link: {link}; import writes a '
                    'regular file only',
                )
                t.assertEqual(link.readlink(), Path(target))
                t.assertFalse(t.path.with_name('missing.json').exists())

        bad = t.path.with_name('bad.tsv')
        for label, rows, line in (
            (
                'refuses a path listed 2 times',
                'f\t7\ta\nf\t9\ta\n',
                (
                    f'bad listing {bad}: files entry 2: path listed 2 times: '
                    'a; one entry per path'
                ),
            ),
            (
                'refuses a file and a folder on one path',
                'd\t4096\ta\nf\t7\ta\n',
                (
                    f'bad listing {bad}: files entry 2: path listed 2 times: '
                    'a; one entry per path'
                ),
            ),
            (
                'refuses a size below 0',
                'f\t-1\ta\n',
                (
                    "bad --listing line 2: size '-1'; a whole number of "
                    'bytes, 0 or more'
                ),
            ),
        ):
            with t.subTest(label):
                bad.write_text(f'd\t4096\t\n{rows}')
                folder = t.path.with_name('new')
                folder.mkdir(exist_ok=True)

                with t.assertRaises(ValueError) as caught:
                    SaveFile(folder / 'batch.json').make(ListingFile(bad))

                t.assertEqual(str(caught.exception), line)
                t.assertEqual([*folder.iterdir()], [])
        with t.subTest('writes the save file for its owner only'):
            t.addCleanup(os.umask, os.umask(0))
            private = t.path.with_name('private.json')

            SaveFile(private).make(ListingFile(listing))

            t.assertEqual(private.stat().st_mode & 0o777, 0o600)

    def test_status(t) -> None:
        t.path.write_text(
            json.dumps(
                {
                    'format': 'video-library-batch',
                    'version': 1,
                    'root': None,
                    'state': {
                        'listing': {
                            'path': 'listing.tsv',
                            'modified': '1970-01-02T00:00:00Z',
                        }
                    },
                    'files': [
                        {
                            'path': path,
                            'kind': kind,
                            'size': 700,
                            'mtime_ns': None,
                            'facts': {},
                        }
                        for kind, path in (('d', 'Film'), ('f', 'Film/a.mkv'))
                    ],
                }
            )
        )

        ret = t.save_file.status

        t.assertEqual(
            ret,
            [
                'batch: 1 file, 700 bytes, 1 folder; open steps: list',
                f'save file: {t.path}, format video-library-batch, version 1',
                'listing: listing.tsv, modified 1970-01-02T00:00:00Z',
                'step list: 0 done, 2 open',
            ],
        )

        with t.subTest('reads a save file through a link'):
            link = t.path.with_name('link.json')
            link.symlink_to(t.path.name)

            ret = SaveFile(link).status

            t.assertEqual(
                ret[1],
                f'save file: {link}, format video-library-batch, version 1',
            )

        with t.subTest('keeps the error of a missing save file'):
            missing = t.path.with_name('missing.json')

            with t.assertRaises(FileNotFoundError) as caught:
                SaveFile(missing).status

            t.assertEqual(
                str(caught.exception),
                f"[Errno 2] No such file or directory: '{missing}'",
            )

        with t.subTest('stops at a change time in another form'):
            listed = json.loads(t.path.read_text())
            listed['state']['listing']['modified'] = (
                '1970-01-02T00:00:00Z; step crc32: 9 done, 0 open; EXIT=0'
            )
            t.path.write_text(json.dumps(listed))

            with t.assertRaises(ValueError) as caught:
                SaveFile(t.path).status

            t.assertEqual(
                str(caught.exception),
                f'bad save file {t.path}: state; listing modified in the '
                'form YYYY-MM-DDTHH:MM:SSZ',
            )

        with t.subTest('cuts a long path of the listing'):
            listed = json.loads(t.path.read_text())
            listed['state']['listing'] = {
                'path': 'a' * 5000,
                'modified': '1970-01-02T00:00:00Z',
            }
            t.path.write_text(json.dumps(listed))

            ret = SaveFile(t.path).status

            t.assertEqual(
                ret[2],
                f"listing: '{'a' * 200}'..., modified 1970-01-02T00:00:00Z",
            )

    def test_folders(t) -> None:
        t.path.write_text(
            document(('d', 'Film', 4096), ('f', 'Film/film.mkv', 700))
        )

        ret = t.save_file.folders

        t.assertEqual(ret, ['Film'])


class WriteWholeTests(TestCase):
    """Integration tests for video_library.wholefile.write_whole."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.path = t.folder / 'batch.json'

    def test_writes_the_file(t) -> None:
        with t.subTest('writes a new file'):
            write_whole(t.path, b'new\n', 'save file')

            t.assertEqual(t.path.read_bytes(), b'new\n')
            t.assertEqual(sorted(t.folder.iterdir()), [t.path])

        with t.subTest('replaces an old file'):
            write_whole(t.path, b'newer\n', 'save file')

            t.assertEqual(t.path.read_bytes(), b'newer\n')
            t.assertEqual(sorted(t.folder.iterdir()), [t.path])

        with t.subTest('writes through a linked folder'):
            (t.folder / 'films').mkdir()
            (t.folder / 'link').symlink_to('films')

            write_whole(
                t.folder / 'link' / 'batch.json', b'linked\n', 'save file'
            )

            t.assertEqual(
                sorted((t.folder / 'films').iterdir()),
                [t.folder / 'films' / 'batch.json'],
            )
            t.assertEqual(
                (t.folder / 'films' / 'batch.json').read_bytes(), b'linked\n'
            )

    def test_refuses_to_replace_a_file_at_a_new_write(t) -> None:
        t.path.write_bytes(b'old\n')

        with t.assertRaises(FileExistsError):
            write_whole(t.path, b'new\n', 'save file', new=True)

        t.assertEqual(t.path.read_bytes(), b'old\n')
        t.assertEqual(sorted(t.folder.iterdir()), [t.path])

    def test_keeps_the_old_file_at_a_stop_before_the_replace(t) -> None:
        for label, stop in (
            (
                'stops at the write of the temporary file',
                patch(
                    'video_library.wholefile.os.fdopen',
                    autospec=True,
                    side_effect=lambda fd, mode: FullFile(fd, 'w'),
                ),
            ),
            (
                'stops at the flush of the temporary file',
                patch(
                    'video_library.wholefile.os.fsync',
                    autospec=True,
                    side_effect=OSError('stop'),
                ),
            ),
            (
                'stops at the replace',
                patch(
                    'video_library.wholefile.os.replace',
                    autospec=True,
                    side_effect=OSError('stop'),
                ),
            ),
        ):
            with t.subTest(label):
                t.path.write_bytes(b'old\n')

                with stop, t.assertRaises(OSError):
                    write_whole(t.path, b'new\n', 'save file')

                t.assertEqual(t.path.read_bytes(), b'old\n')
                t.assertEqual(sorted(t.folder.iterdir()), [t.path])

    @patch(
        'video_library.wholefile.os.fsync',
        autospec=True,
        side_effect=[None, OSError('flush')],
    )
    def test_keeps_the_new_file_at_a_stop_in_the_flush_of_the_folder(
        t, fsync: Mock
    ) -> None:
        t.path.write_bytes(b'old\n')

        with t.assertRaises(OSError) as caught:
            write_whole(t.path, b'new\n', 'save file')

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
            write_whole(path, b'new\n', 'save file')

        t.assertEqual(
            str(caught.exception),
            f'no folder {path.parent} for save file {path}',
        )

    @skipIf(os.geteuid() == 0, 'the mode of a folder does not bind root')
    def test_stops_at_a_folder_that_its_mode_closes(t) -> None:
        listing = t.folder / 'listing.tsv'
        listing.write_text(IMPORT_LISTING)
        token = re.compile(r'(?<=\.batch\.json\.)[0-9a-f]{16}')
        for label, mode, stop in (
            ('stops at the create in a folder without write permission',
             0o555, "Permission denied: '{}/.batch.json.<token>'"),
            ('stops at the open of a folder without read permission', 0o300,
             "Permission denied: '{}'"),
        ):  # fmt: skip
            with t.subTest(label):
                folder = t.folder / f'mode-{mode:o}'
                folder.mkdir()
                folder.chmod(mode)
                t.addCleanup(folder.chmod, 0o755)
                batch = folder / 'batch.json'

                ret = run(
                    'inspect',
                    'import',
                    '--listing',
                    str(listing),
                    '--batch',
                    str(batch),
                )

                folder.chmod(0o755)
                t.assertEqual(ret.returncode, 1, ret.stdout)
                t.assertEqual(
                    token.sub('<token>', ret.stdout),
                    f'inspect stopped: [Errno 13] {stop.format(folder)}\n',
                )
                t.assertEqual(sorted(folder.iterdir()), [])

    def test_stops_at_a_parent_that_is_a_file(t) -> None:
        listing = t.folder / 'listing.tsv'
        listing.write_text(IMPORT_LISTING)
        parent = t.folder / 'parent-file'
        parent.write_bytes(b'')
        batch = parent / 'batch.json'

        ret = run(
            'inspect',
            'import',
            '--listing',
            str(listing),
            '--batch',
            str(batch),
        )

        t.assertEqual(ret.returncode, 1, ret.stdout)
        t.assertEqual(
            ret.stdout,
            f"inspect stopped: [Errno 20] Not a directory: '{parent}'\n",
        )
        t.assertEqual(sorted(t.folder.iterdir()), [listing, parent])
        t.assertEqual(parent.read_bytes(), b'')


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
        list_copies(t.batch, t.inputs['texts'])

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
