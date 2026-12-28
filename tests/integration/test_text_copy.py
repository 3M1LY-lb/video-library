"""Integration tests of the copy of the text files of a drive."""

import os
from contextlib import suppress
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from unittest import TestCase, skipIf
from unittest.mock import Mock, PropertyMock, patch

from tests.cli.test_cli import listing_of, tree_bytes
from tests.integration.test_wholefile import most_file_bytes
from video_library.drive import Drive
from video_library.listing import Listing
from video_library.nfo import NFO_LIMIT
from video_library.text_copy import TextCopy

INFO = 'shows/show.x/INFO.yaml'
NFO = 'shows/show.x/tvshow.nfo'
SUBTITLE = 'shows/show.x/s01/show.x.s01e01.en.srt'
FILES = {
    INFO: b'files:\n',
    NFO: b'<tvshow/>\n',
    SUBTITLE: b'x' * 5000,
    'shows/show.x/s01/show.x.s01e01.mkv': b'video',
    'movies/film.one.2001/movie.nfo': b'<movie/>\n',
    'movies/film.one.2001/x.txt': b'x',
    '_removed/film.one/x.nfo': b'x',
}
COPIES = {
    INFO: b'files:\n',
    NFO: b'<tvshow/>\n',
    SUBTITLE: b'x' * 4096,
    'movies/film.one.2001/movie.nfo': b'<movie/>\n',
}


class TextCopyTests(TestCase):
    """Integration tests for video_library.text_copy.TextCopy."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.folder = Path(folder.name)
        t.root = t.folder / 'drive'
        t.out = t.folder / 'texts'
        for path, data in FILES.items():
            file = t.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        t.listing = listing_of(t.root)
        t.said: list[str] = []

    def run_copy(t) -> int:
        """Test the space, then copy the text files of the listing from the
        root into the folder."""
        listing = Listing(t.listing.splitlines())
        with Drive(t.root) as drive:
            text_copy = TextCopy(listing, drive, t.out, t.said.append)
            text_copy.check_space()
            return text_copy.run()

    def test_copies_each_text_file(t) -> None:
        (t.root / 'shows/show.x/unlisted.nfo').write_bytes(b'x')
        drive = drive_state(t.root)
        t.addCleanup(os.umask, os.umask(0))

        ret = t.run_copy()

        t.assertEqual(ret, 0)
        t.assertEqual(tree_bytes(t.out), COPIES)
        t.assertEqual(
            t.said,
            [
                f'text copies of {t.root} written to {t.out}',
                'copies: 4; refused: 0',
            ],
        )
        for path in [t.out, *t.out.rglob('*')]:
            mode = 0o700 if path.is_dir() else 0o600
            t.assertEqual(path.stat().st_mode & 0o7777, mode, path)
        t.assertEqual(drive_state(t.root), drive)
        t.assertCountEqual(t.folder.iterdir(), [t.root, t.out])

    def test_copies_a_file_at_the_limit(t) -> None:
        (t.root / NFO).write_bytes(b'x' * NFO_LIMIT)
        t.listing = listing_of(t.root)

        ret = t.run_copy()

        t.assertEqual(ret, 0)
        t.assertEqual((t.out / NFO).stat().st_size, NFO_LIMIT)

    def test_goes_on_after_a_file_without_a_copy(t) -> None:
        file = t.root / NFO
        subtitle = t.root / SUBTITLE
        outside = t.folder / 'outside.nfo'
        outside.write_bytes(FILES[NFO])

        def link() -> None:
            file.unlink()
            file.symlink_to(outside)

        def pipe() -> None:
            file.unlink()
            os.mkfifo(file)
            t.listing = t.listing.replace(f'f\t10\t{NFO}', f'f\t0\t{NFO}')

        def grow() -> None:
            file.write_bytes(b'x' * 11)

        def grow_the_subtitle() -> None:
            subtitle.write_bytes(b'x' * 5001)

        def pass_the_limit() -> None:
            file.write_bytes(b'x' * (NFO_LIMIT + 1))
            t.listing = listing_of(t.root)

        for number, (path, step, cause) in enumerate(
            (
                (
                    NFO,
                    link,
                    (
                        f'path {NFO} is a symbolic link; put the file or the '
                        'folder itself in place of the link, then run the '
                        'command again'
                    ),
                ),
                (
                    NFO,
                    pipe,
                    (
                        f'bad drive file {NFO}: not a regular file; a regular '
                        'file, then run the command again'
                    ),
                ),
                (
                    NFO,
                    file.unlink,
                    'changed since the listing; make a new listing',
                ),
                (NFO, grow, 'changed since the listing; make a new listing'),
                (
                    SUBTITLE,
                    grow_the_subtitle,
                    'changed since the listing; make a new listing',
                ),
                (
                    NFO,
                    pass_the_limit,
                    'more than 1048576 bytes, the most of a copy',
                ),
            )
        ):
            with t.subTest(cause, path=path):
                t.said.clear()
                t.out = t.folder / f'texts-{number}'
                file.unlink(missing_ok=True)
                file.write_bytes(FILES[NFO])
                subtitle.write_bytes(FILES[SUBTITLE])
                t.listing = listing_of(t.root)
                step()

                ret = t.run_copy()

                t.assertEqual(ret, 1)
                t.assertEqual(
                    t.said,
                    [
                        f'refused: {path}: {cause}',
                        f'text copies of {t.root} written to {t.out}',
                        'copies: 3; refused: 1',
                    ],
                )
                copies = {p: d for p, d in COPIES.items() if p != path}
                t.assertEqual(tree_bytes(t.out), copies)

    def test_follows_no_link_in_place_of_a_folder(t) -> None:
        (t.root / 'shows').rename(t.folder / 'moved')
        (t.root / 'shows').symlink_to(t.folder / 'moved')

        ret = t.run_copy()

        t.assertEqual(ret, 3)
        t.assertEqual(
            tree_bytes(t.out),
            {'movies/film.one.2001/movie.nfo': b'<movie/>\n'},
        )
        cause = (
            'folder shows is a symbolic link; put the folder itself in place '
            'of the link, then run the command again'
        )
        t.assertIn(f'refused: {INFO}: {cause}', t.said)

    @skipIf(os.geteuid() == 0, 'the mode of a folder does not bind root')
    def test_names_a_folder_without_search_permission(t) -> None:
        folder = t.root / 'movies/film.one.2001'
        folder.chmod(0o600)
        t.addCleanup(folder.chmod, 0o700)

        ret = t.run_copy()

        t.assertEqual(ret, 1)
        t.assertEqual(
            t.said[0],
            'refused: movies/film.one.2001/movie.nfo: folder '
            'movies/film.one.2001 is not searchable; give the folder search '
            'permission, then run the command again',
        )

    @patch.object(Drive, '_device', new_callable=PropertyMock)
    def test_refuses_a_file_on_another_device(t, device: PropertyMock) -> None:
        device.return_value = -1
        t.listing = f'f\t10\t{NFO}\n'

        ret = t.run_copy()

        t.assertEqual(ret, 1)
        t.assertEqual(
            t.said[0],
            f'refused: {NFO}: on another device than the root; put the file '
            'on the device of the root, then run the command again',
        )
        t.assertEqual(tree_bytes(t.out), {})

    def test_shows_a_hidden_character_in_its_escape_form(t) -> None:
        t.listing += 'f\t5\tshows/show.x/a\u200b.nfo\n'

        ret = t.run_copy()

        t.assertEqual(ret, 1)
        t.assertIn(
            "refused: 'shows/show.x/a\\u200b.nfo': changed since the listing; "
            'make a new listing',
            t.said,
        )

    def test_stops_at_a_folder_that_exists(t) -> None:
        t.out.mkdir()

        with t.assertRaises(OSError) as caught:
            t.run_copy()

        t.assertEqual(
            str(caught.exception),
            f'no new folder at {t.out}: File exists; give another --out',
        )
        t.assertEqual(tree_bytes(t.out), {})

    @patch.object(TextCopy, '_make_folder', autospec=True)
    def test_stops_at_a_folder_of_other_accounts(t, make_folder: Mock) -> None:
        def make(*_: object) -> None:
            t.out.mkdir()
            t.out.chmod(0o750)

        make_folder.side_effect = make

        with t.assertRaises(ValueError) as caught:
            t.run_copy()

        t.assertEqual(
            str(caught.exception),
            f'another account owns or can use the new folder {t.out}; give a '
            'new folder for --out',
        )
        t.assertEqual(tree_bytes(t.out), {})

    def test_stops_at_a_new_folder_below_the_root(t) -> None:
        for path in ('texts', 'shows/show.x/texts'):
            with t.subTest(path):
                t.out = t.root / path

                with t.assertRaises(ValueError) as caught:
                    t.run_copy()

                t.assertEqual(
                    str(caught.exception),
                    f'--out lies in the root or holds it: {t.out}; give a '
                    'folder outside the root',
                )
                t.assertFalse(t.out.exists())

    def test_copies_into_the_folder_that_it_tested(t) -> None:
        above = t.folder / 'above'
        above.mkdir()
        t.out = above / 'texts'
        make_folder = TextCopy._make_folder

        def move(*arguments: object) -> None:
            above.rename(t.folder / 'moved')
            above.symlink_to(t.root / 'shows')
            make_folder(*arguments)

        with patch.object(TextCopy, '_make_folder', move):
            ret = t.run_copy()

        t.assertEqual(ret, 0)
        t.assertEqual(tree_bytes(t.folder / 'moved/texts'), COPIES)
        t.assertFalse((t.root / 'shows/texts').exists())

    def test_stops_at_a_new_folder_in_the_root(t) -> None:
        above = t.folder / 'above'
        above.mkdir()
        t.out = above / 'texts'
        make_folder = TextCopy._make_folder

        def move(*arguments: object) -> None:
            make_folder(*arguments)
            above.rename(t.root / 'moved')

        with (
            patch.object(TextCopy, '_make_folder', move),
            t.assertRaises(ValueError) as caught,
        ):
            t.run_copy()

        t.assertEqual(
            str(caught.exception),
            f'--out lies in the root or holds it: {t.out}; give a folder '
            'outside the root',
        )
        t.assertEqual(tree_bytes(t.root / 'moved/texts'), {})

    def test_takes_its_own_folder_below_a_shared_folder(t) -> None:
        above = t.folder / 'above'
        above.mkdir()
        above.chmod(0o2777)
        t.out = above / 'texts'

        ret = t.run_copy()

        t.assertEqual(ret, 0)
        t.assertEqual(tree_bytes(t.out), COPIES)

    @patch('video_library.text_copy.disk_usage', autospec=True)
    def test_stops_without_the_space_of_the_copies(
        t, disk_usage: Mock
    ) -> None:
        needed = sum(map(len, COPIES.values()))
        disk_usage.return_value = Mock(spec=['free'], free=needed - 1)

        with t.assertRaises(ValueError) as caught:
            t.run_copy()

        t.assertEqual(
            str(caught.exception),
            f'the copies need {needed} bytes, and {t.folder} has '
            f'{needed - 1} free; free space, or give another --out',
        )
        t.assertFalse(t.out.exists())

    @patch('video_library.text_copy.disk_usage', autospec=True)
    def test_stops_without_a_count_of_the_free_space(
        t, disk_usage: Mock
    ) -> None:
        disk_usage.side_effect = OSError(5, 'Input/output error')

        with t.assertRaises(ValueError) as caught:
            t.run_copy()

        t.assertEqual(
            str(caught.exception),
            f'no count of the free space of {t.folder}: Input/output error; '
            'give another --out',
        )
        t.assertFalse(t.out.exists())

    @skipIf(os.geteuid() == 0, 'the mode of a folder does not bind root')
    def test_stops_at_a_folder_that_takes_no_folder(t) -> None:
        above = t.folder / 'above'
        above.mkdir(0o500)
        t.out = above / 'texts'

        with t.assertRaises(OSError) as caught:
            t.run_copy()

        t.assertEqual(
            str(caught.exception),
            f'no new folder at {t.out}: Permission denied; give another --out',
        )

    def test_names_the_folder_after_a_stop_in_the_run(t) -> None:
        way = f'; remove {t.out}, then run the command again'
        with t.subTest('a failed write'):
            with t.assertRaises(ValueError) as caught, most_file_bytes(100):
                t.run_copy()

            t.assertEqual(
                str(caught.exception),
                f"[Errno 27] File too large: '{t.out / SUBTITLE}'{way}",
            )
            t.assertFalse((t.out / SUBTITLE).exists())
        with t.subTest('an interrupt'):
            t.out = t.folder / 'second'
            way = f'; remove {t.out}, then run the command again'
            (t.root / INFO).unlink()
            say = Mock(spec=print, side_effect=KeyboardInterrupt)

            # A KeyboardInterrupt that leaves a test ends the test run.
            with (
                suppress(KeyboardInterrupt),
                t.assertRaises(ValueError) as caught,
                Drive(t.root) as drive,
            ):
                listing = Listing(t.listing.splitlines())
                TextCopy(listing, drive, t.out, say).run()

            t.assertEqual(
                str(caught.exception), f'an interrupt from the keyboard{way}'
            )

    def test_stops_at_a_bad_path_before_the_folder(t) -> None:
        for path, problem in (
            ('shows/show.x/a\x1b.nfo', 'holds a control character'),
            ('shows/../../a.nfo', 'has a . or .. part'),
            ('/a.nfo', 'is absolute'),
        ):
            with t.subTest(problem):
                t.listing = f'f\t5\t{path}'

                with t.assertRaisesRegex(ValueError, problem):
                    t.run_copy()

                t.assertFalse(t.out.exists())

    def test_writes_through_no_link(t) -> None:
        outside = t.folder / 'outside'
        outside.mkdir()
        t.out.mkdir()
        (t.out / 'shows').symlink_to(outside)
        (t.out / 'a.nfo').symlink_to(outside / 'a.nfo')
        out = os.open(t.out, os.O_RDONLY)
        t.addCleanup(os.close, out)
        with Drive(t.root) as drive:
            text_copy = TextCopy(Listing([]), drive, t.out, t.said.append)
        for path, stop in (
            ('shows/b.nfo', 'folder shows is a symbolic link'),
            ('a.nfo', f"File exists: '{t.out}/a.nfo'"),
        ):
            with t.subTest(path):
                with t.assertRaises((ValueError, OSError)) as caught:
                    text_copy._write(PurePosixPath(path), b'x', out)

                t.assertIn(stop, str(caught.exception))
                t.assertEqual(list(outside.iterdir()), [])


def drive_state(root: Path) -> dict[str, tuple[int, int, int]]:
    """Return the mode, the size and the time of the last change of each
    path under `root`."""
    return {
        str(path): (facts.st_mode, facts.st_size, facts.st_mtime_ns)
        for path in root.rglob('*')
            for facts in [path.lstat()]
    }  # fmt: skip
