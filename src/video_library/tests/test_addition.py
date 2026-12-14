from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch, sentinel

from video_library import addition
from video_library.reading import RootFolder

SRC = 'video_library.addition'
# The spec of a walk double, taken before a test patches the class.
DRIVE_SCAN = addition.DriveScan


def scan_of(lines: list[str], skipped: list[str] | None = None) -> Mock:
    """Return a walk double that lists `lines` and skips `skipped`."""
    scan = Mock(spec=DRIVE_SCAN)
    scan.lines = lines
    scan.skipped = skipped or []
    return scan


def identity_of(
    place: str, held: list[str], film_folder: str, table: str = ''
) -> Mock:
    """Return an identity double of the arrival at `place`."""
    identity = Mock(spec=addition.Identity)
    identity.place = place
    identity.held = [Mock(spec=['path'], path=path) for path in held]
    identity.film_folder = film_folder
    identity.table = table
    return identity


class AdditionTests(TestCase):
    """Unit tests for video_library.addition.Addition."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.DriveScan', autospec=True)
        t.drive_scan = patcher.start()
        t.addCleanup(patcher.stop)
        t.save_file = Mock(spec=addition.DriveListing)
        t.addition = addition.Addition(t.save_file, [], Path('/r'))

    def test_listing(t) -> None:
        t.addition._lines = {
            'f\t2\tb/x',
            'd\t1\tb',
            'd\t3\ta.b',
            'f\t5\ta/x',
            'd\t4\ta',
        }

        ret = t.addition.listing

        t.assertEqual(
            ret, ['d\t4\ta', 'f\t5\ta/x', 'd\t3\ta.b', 'd\t1\tb', 'f\t2\tb/x']
        )

    def test__lines(t) -> None:
        t.addition._scans = [
            scan_of(['d\t1\tb', 'f\t2\tb/x']),
            scan_of(['d\t1\tb', 'd\t4\ta']),
        ]

        ret = t.addition._lines

        t.assertEqual(ret, {'d\t1\tb', 'f\t2\tb/x', 'd\t4\ta'})

    def test__scans(t) -> None:
        t.addition._arrival_scans = [sentinel.arrival]
        t.addition._candidate_scans = {'m/x': sentinel.x, 'm/f': sentinel.f}
        t.addition._twin_scans = [sentinel.twin]

        ret = t.addition._scans

        t.assertEqual(
            ret, [sentinel.arrival, sentinel.x, sentinel.f, sentinel.twin]
        )

    def test__arrival_scans(t) -> None:
        t.addition._arrivals = ['in/a', 'in/b']
        t.drive_scan.side_effect = [sentinel.a, sentinel.b]

        ret = t.addition._arrival_scans

        t.assertEqual(ret, [sentinel.a, sentinel.b])
        t.assertEqual(
            t.drive_scan.mock_calls, [call('/r', 'in/a'), call('/r', 'in/b')]
        )

    def test__arrivals(t) -> None:
        t.addition._identities = [
            identity_of('in/a', [], ''),
            identity_of('in/b', [], ''),
        ]

        ret = t.addition._arrivals

        t.assertEqual(ret, ['in/a', 'in/b'])

    def test__scan(t) -> None:
        ret = t.addition._scan('in/a')

        t.assertIs(ret, t.drive_scan.return_value)
        t.drive_scan.assert_called_once_with('/r', 'in/a')

    def test__candidate_scans(t) -> None:
        t.addition._candidates = ['m/x', 'm/f']
        t.drive_scan.side_effect = [sentinel.x, sentinel.f]

        ret = t.addition._candidate_scans

        t.assertEqual(ret, {'m/x': sentinel.x, 'm/f': sentinel.f})
        t.assertEqual(
            t.drive_scan.mock_calls, [call('/r', 'm/x'), call('/r', 'm/f')]
        )

    def test__candidates(t) -> None:
        t.addition._named_folders = ['m/x', 'm/c/y', 'm/x']
        t.addition._listed_folders = ['m/C/y', 'm/z']

        ret = t.addition._candidates

        t.assertEqual(ret, ['m/x', 'm/c/y', 'm/C/y'])

    def test__with_variants(t) -> None:
        t.addition._listed_folders = [
            'm/X', 'm/y', 'M/x', 'm/x', '_removed/M/x', '_REMOVED/m/x',
        ]  # fmt: skip

        ret = t.addition._with_variants(['m/x', '_removed/m/x', 'm/x'])

        t.assertEqual(ret, ['m/x', '_removed/m/x', 'm/X'])

    def test__listed_folders(t) -> None:
        t.save_file.folders = ['m/x', 'm/y']

        ret = t.addition._listed_folders

        t.assertEqual(ret, ['m/x', 'm/y'])

    def test__named_folders(t) -> None:
        with t.subTest('lists the held, the film, and the top folders'):
            t.addition._identities = [
                identity_of('in/a', ['m/x', 'm/c/x'], 'm/x'),
                identity_of('in/b', [], 'm/c/f'),
            ]

            ret = t.addition._named_folders

            t.assertEqual(ret, ['m/x', 'm/c/x', 'm/x', 'm/x', 'm/c/f', 'm/c'])
        with t.subTest('leaves out an empty film folder'):
            vars(t.addition).pop('_named_folders', None)
            t.addition._identities = [identity_of('in/s', [], '')]

            ret = t.addition._named_folders

            t.assertEqual(ret, [])

    def test__twin_scans(t) -> None:
        t.addition._twins = ['_removed/in/a', '_removed/m/x']
        t.drive_scan.side_effect = [sentinel.a, sentinel.x]

        ret = t.addition._twin_scans

        t.assertEqual(ret, [sentinel.a, sentinel.x])
        t.assertEqual(
            t.drive_scan.mock_calls,
            [call('/r', '_removed/in/a'), call('/r', '_removed/m/x')],
        )

    def test__twins(t) -> None:
        t.addition._arrivals = ['in/a']
        t.addition._touched = ['m/x']
        t.addition._listed_folders = ['_removed/In/a', 'in/a', '_removed/m/x']

        ret = t.addition._twins

        t.assertEqual(ret, ['_removed/in/a', '_removed/m/x'])

    def test__touched(t) -> None:
        t.addition._candidate_scans = {
            'm/x': scan_of(['d\t1\tm/x']),
            'm/f': scan_of([]),
        }

        ret = t.addition._touched

        t.assertEqual(ret, ['m/x'])

    def test_skipped(t) -> None:
        t.addition._scans = [
            scan_of([], ['skip: link: a/l']),
            scan_of([], ['skip: link: m/l', 'skip: link: m/f/l']),
            scan_of([], ['skip: link: m/f/l']),
        ]

        ret = t.addition.skipped

        t.assertEqual(
            ret, ['skip: link: a/l', 'skip: link: m/l', 'skip: link: m/f/l']
        )

    def test_catalog(t) -> None:
        t.addition._keep_tables = ['[[rule]]\nk = 1\n']
        t.addition._arrival_tables = ['[[rule]]\na = 1\n', '[[rule]]\nb = 1\n']

        ret = t.addition.catalog

        t.assertEqual(
            ret, '[[rule]]\nk = 1\n\n[[rule]]\na = 1\n\n[[rule]]\nb = 1\n'
        )

    @patch(f'{SRC}._keep_table', autospec=True)
    def test__keep_tables(t, keep_table: MagicMock) -> None:
        keep_table.side_effect = ['k1', 'k2']
        t.addition._touched = ['m/x', 'm/y']

        ret = t.addition._keep_tables

        t.assertEqual(ret, ['k1', 'k2'])
        t.assertEqual(keep_table.mock_calls, [call('m/x'), call('m/y')])

    def test__arrival_tables(t) -> None:
        t.addition._identities = [
            identity_of('in/a', [], '', 'ta'),
            identity_of('in/b', [], '', 'tb'),
        ]

        ret = t.addition._arrival_tables

        t.assertEqual(ret, ['ta', 'tb'])

    @patch(f'{SRC}.RootFolder', autospec=True)
    def test_read_text(t, root_folder: MagicMock) -> None:
        t.addition._readable = ('in/a/', 'm/x/')
        root = Mock(spec=RootFolder)
        root_folder.return_value.__enter__.return_value = root
        root.text.return_value = 'notes'
        with t.subTest('default parameters'):
            ret = t.addition.read_text('in/a/a.nfo')

            t.assertEqual(ret, 'notes')
            root_folder.assert_called_once_with('/r')
            root.text.assert_called_once_with('in/a/a.nfo', None)
        with t.subTest('reads a file of a touched folder up to the limit'):
            root.text.reset_mock()

            ret = t.addition.read_text('m/x/INFO.yaml', 9)

            t.assertEqual(ret, 'notes')
            root.text.assert_called_once_with('m/x/INFO.yaml', 9)
        with t.subTest('refuses a path outside the scope of the add'):
            root_folder.reset_mock()

            with t.assertRaises(ValueError) as caught:
                t.addition.read_text('m/q/q.nfo')

            t.assertEqual(
                str(caught.exception),
                'the add reads no file outside the arrivals and the touched '
                'folders: m/q/q.nfo',
            )
            root_folder.assert_not_called()

    def test__readable(t) -> None:
        t.addition._arrivals = ['in/a']
        t.addition._touched = ['m/x']

        ret = t.addition._readable

        t.assertEqual(ret, ('in/a/', 'm/x/'))


class WalkKeyTests(TestCase):
    """Unit tests for video_library.addition._walk_key."""

    def test__walk_key(t) -> None:
        ret = addition._walk_key('f\t2\ta/b c/x')
        t.assertEqual(ret, ['a', 'b c', 'x'])


class VariantKeyTests(TestCase):
    """Unit tests for video_library.addition._variant_key."""

    def test__variant_key(t) -> None:
        for path, expected in (
            ('m/X/Y', ('m', 'x/y')),
            ('M/x', ('M', 'x')),
            (
                'movie\N{LATIN SMALL LETTER LONG S}/F',
                ('movie\N{LATIN SMALL LETTER LONG S}', 'f'),
            ),
            (
                '_removed/movie\N{LATIN SMALL LETTER LONG S}/F',
                ('_removed/movie\N{LATIN SMALL LETTER LONG S}', 'f'),
            ),
            ('m', ('m', '')),
        ):
            with t.subTest(path):
                ret = addition._variant_key(path)

                t.assertEqual(ret, expected)


class HeldPathsTests(TestCase):
    """Unit tests for video_library.addition._held_paths."""

    def test__held_paths(t) -> None:
        ret = addition._held_paths(identity_of('in/a', ['m/x', 'm/y'], ''))
        t.assertEqual(ret, ['m/x', 'm/y'])


class TopFolderTests(TestCase):
    """Unit tests for video_library.addition._top_folder."""

    def test__top_folder(t) -> None:
        with t.subTest('a film folder in a collection'):
            ret = addition._top_folder('movies/c/x.2001')
            t.assertEqual(ret, 'movies/c')
        with t.subTest('a film folder'):
            ret = addition._top_folder('movies/x.2001')
            t.assertEqual(ret, 'movies/x.2001')


class KeepTableTests(TestCase):
    """Unit tests for video_library.addition._keep_table."""

    @patch(f'{SRC}.toml_value', autospec=True, return_value='"q"')
    def test__keep_table(t, toml_value: MagicMock) -> None:
        ret = addition._keep_table('movies/x.2001')

        t.assertEqual(ret, '[[rule]]\nmatch = "q"\naction = "keep"\n')
        toml_value.assert_called_once_with('^movies/x\\.2001/')
