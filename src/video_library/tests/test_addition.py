from pathlib import Path
from unittest import TestCase
from unittest.mock import ANY, MagicMock, Mock, call, patch, sentinel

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
    place: str,
    held: list[str],
    film_folder: str,
    table: str = '',
    replaced: str = '',
) -> Mock:
    """Return an identity double of the arrival at `place`."""
    identity = Mock(spec=addition.Identity)
    identity.place = place
    identity.held = [Mock(spec=['path'], path=path) for path in held]
    identity.film_folder = film_folder
    identity.table = table
    identity.replaced = replaced
    return identity


class AdditionTests(TestCase):
    """Unit tests for video_library.addition.Addition."""

    def setUp(t) -> None:
        patcher = patch(f'{SRC}.DriveScan', autospec=True)
        t.drive_scan = patcher.start()
        t.addCleanup(patcher.stop)
        t.save_file = Mock(spec=addition.DriveListing)
        t.addition = addition.Addition(
            t.save_file, [], Path('/r'), addition.AdditionInputs()
        )

    @patch(f'{SRC}.escaped', autospec=True, return_value='e')
    def test_listing(t, escaped: Mock) -> None:
        with t.subTest('sorts the lines as a walk lists them'):
            t.addition._empty_arrivals = []
            t.addition._changed_paths = []
            t.addition._lines = {
                'f\t2\tb/x',
                'd\t1\tb',
                'd\t3\ta.b',
                'f\t5\ta/x',
                'd\t4\ta',
            }

            ret = t.addition.listing

            t.assertEqual(
                ret,
                ['d\t4\ta', 'f\t5\ta/x', 'd\t3\ta.b', 'd\t1\tb', 'f\t2\tb/x'],
            )

        with t.subTest('stops at an arrival without a file'):
            vars(t.addition).pop('listing', None)
            t.addition._empty_arrivals = ['in/a', 'in/b']

            with t.assertRaises(ValueError) as caught:
                _ = t.addition.listing

            t.assertEqual(
                str(caught.exception),
                'an arrival holds no file: e; give the folder of its files',
            )
            escaped.assert_called_once_with('in/a')

        with t.subTest('raises ValueError on a save file that differs'):
            vars(t.addition).pop('listing', None)
            escaped.reset_mock()
            t.addition._empty_arrivals = []
            t.addition._changed_paths = ['m/x', 'm/y']

            with t.assertRaises(ValueError) as caught:
                t.addition.listing

            t.assertEqual(
                str(caught.exception),
                'the save file differs from the drive at e; run inspect '
                'scan or inspect import again',
            )
            escaped.assert_called_once_with('m/x')

    def test__changed_paths(t) -> None:
        t.addition._saved_entries = {
            ('m/a/x', 1),
            ('m/a/y', 2),
            ('m/a/s', None),
            ('m/a/o', 5),
        }
        t.addition._walked_entries = {
            ('m/a/x', 1),
            ('m/a/y', 3),
            ('m/a/s', 4),
            ('m/a/n', 1),
            ('m/a/d', None),
        }
        for label, lists_folders, expected in (
            ('compares the files and the folders', True, ['m/a/d', 'm/a/n', 'm/a/o', 'm/a/s', 'm/a/y']),
            ('compares the files without folder rows', False, ['m/a/n', 'm/a/o', 'm/a/s', 'm/a/y']),
        ):  # fmt: skip
            with t.subTest(label):
                vars(t.addition).pop('_changed_paths', None)
                t.addition._lists_folders = lists_folders

                ret = t.addition._changed_paths

                t.assertEqual(ret, expected)

    @patch(f'{SRC}._entries', autospec=True)
    def test__saved_entries(t, entries: Mock) -> None:
        t.addition._candidates = ['m/a']

        ret = t.addition._saved_entries

        t.assertIs(ret, entries.return_value)
        entries.assert_called_once_with(t.save_file, ['m/a'])

    @patch(f'{SRC}.Listing', autospec=True)
    @patch(f'{SRC}._entries', autospec=True)
    def test__walked_entries(t, entries: Mock, listing: Mock) -> None:
        t.addition._candidate_lines = ['f\t1\tm/a/x']
        t.addition._candidates = ['m/a']

        ret = t.addition._walked_entries

        t.assertIs(ret, entries.return_value)
        listing.assert_called_once_with(['f\t1\tm/a/x'])
        entries.assert_called_once_with(listing.return_value, ['m/a'])

    def test__lists_folders(t) -> None:
        for label, folders, expected in (
            ('is False without a folder', [], False),
            ('is True with a folder', ['m/a'], True),
        ):
            with t.subTest(label):
                vars(t.addition).pop('_lists_folders', None)
                t.save_file.folders = folders

                ret = t.addition._lists_folders

                t.assertIs(ret, expected)

    def test__candidate_lines(t) -> None:
        t.addition._candidate_scans = {
            'm/a': scan_of(['d\t1\tm/a', 'f\t2\tm/a/x']),
            'm/b': scan_of(['d\t3\tm/b']),
        }

        ret = t.addition._candidate_lines

        t.assertEqual(ret, ['d\t1\tm/a', 'f\t2\tm/a/x', 'd\t3\tm/b'])

    @patch(f'{SRC}.Listing', autospec=True)
    def test__empty_arrivals(t, listing: Mock) -> None:
        t.addition._arrivals = ['in/a', 'in/b']
        t.addition._arrival_scans = [
            scan_of(['d\t0\tin/a']),
            scan_of(['f\t1\tin/b/x']),
        ]
        listing.side_effect = [
            Mock(spec=['files'], files=[]),
            Mock(spec=['files'], files=[sentinel.file]),
        ]

        ret = t.addition._empty_arrivals

        t.assertEqual(ret, ['in/a'])
        t.assertEqual(
            listing.mock_calls, [call(['d\t0\tin/a']), call(['f\t1\tin/b/x'])]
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

    @patch(f'{SRC}._touched_paths', autospec=True)
    def test__named_folders(t, touched_paths: Mock) -> None:
        first = identity_of('in/a', [], 'm/x')
        second = identity_of('in/b', [], 'm/c/f')
        t.addition._identities = [first, second]
        touched_paths.side_effect = [['m/x', 'm/c/x'], ['m/c/f']]

        ret = t.addition._named_folders

        t.assertEqual(ret, ['m/x', 'm/c/x', 'm/c/f'])
        t.assertEqual(touched_paths.mock_calls, [call(first), call(second)])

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
        t.addition._remove_tables = ['[[rule]]\nr = 1\n']
        t.addition._info_tables = ['[[rule]]\ni = 1\n']
        t.addition._keep_tables = ['[[rule]]\nk = 1\n']
        t.addition._file_tables = ['[[rule]]\nf = 1']
        t.addition._arrival_tables = ['[[rule]]\na = 1\n', '[[rule]]\nb = 1\n']

        ret = t.addition.catalog

        t.assertEqual(
            ret,
            '[[rule]]\nr = 1\n\n[[rule]]\ni = 1\n\n[[rule]]\nk = 1\n\n'
            '[[rule]]\nf = 1\n[[rule]]\na = 1\n\n[[rule]]\nb = 1\n',
        )

    @patch(f'{SRC}._rule_table', autospec=True, return_value='r')
    def test__remove_tables(t, rule_table: Mock) -> None:
        t.addition._identities = [
            identity_of('in/a', [], 'm/a', replaced='m/a'),
            identity_of('in/b', [], 'm/b'),
        ]

        ret = t.addition._remove_tables

        t.assertEqual(ret, ['r'])
        rule_table.assert_called_once_with('m/a', 'remove')

    @patch(f'{SRC}.match_line', autospec=True, side_effect=['m1', 'm2'])
    @patch(f'{SRC}.entries_line', autospec=True, side_effect=['e1', 'e2'])
    def test__info_tables(t, entries_line: Mock, match_line: Mock) -> None:
        spec = ['entries', 'crc32']
        t.addition._held_infos = {
            'm/a/INFO.yaml': Mock(
                spec, entries={'a.mkv': 'a'}, crc32={'x.mkv': 'c'}
            ),
            'm/b/INFO.yaml': Mock(spec, entries={}, crc32={'b.mkv': 'c'}),
        }

        ret = t.addition._info_tables

        t.assertEqual(
            ret,
            [
                '[[rule]]\nm1\naction = "remove"\ne1\n',
                '[[rule]]\nm2\naction = "remove"\ne2\n',
            ],
        )
        t.assertEqual(
            match_line.mock_calls,
            [call('m/a/INFO.yaml'), call('m/b/INFO.yaml')],
        )
        t.assertEqual(
            entries_line.mock_calls,
            [call({'a.mkv': 'a'}), call({'b.mkv': 'c'})],
        )

    @patch(f'{SRC}.old_info', autospec=True)
    def test__held_infos(t, old_info: Mock) -> None:
        old_info.side_effect = [sentinel.a, sentinel.b]
        t.addition._info_paths = {'m/a/INFO.yaml', 'm/b/INFO.yaml', 'm/c'}
        t.addition._walked_entries = {
            ('m/b/INFO.yaml', 2),
            ('m/a/INFO.yaml', 1),
            ('m/a', None),
            ('m/x/INFO.yaml', 3),
        }

        ret = t.addition._held_infos

        t.assertEqual(
            ret, {'m/a/INFO.yaml': sentinel.a, 'm/b/INFO.yaml': sentinel.b}
        )
        t.assertEqual(
            old_info.mock_calls,
            [
                call(t.addition.read_text, 'm/a/INFO.yaml', 1),
                call(t.addition.read_text, 'm/b/INFO.yaml', 2),
            ],
        )

    def test__info_paths(t) -> None:
        t.addition._identities = [
            identity_of('in/a', [], 'movies/a'),
            identity_of('in/b', [], 'movies/b', replaced='movies/b'),
            identity_of('in/c', [], 'movies/c/f'),
        ]

        ret = t.addition._info_paths

        t.assertEqual(ret, {'movies/a/INFO.yaml', 'movies/c/f/INFO.yaml'})

    @patch(f'{SRC}._rule_table', autospec=True)
    def test__keep_tables(t, rule_table: MagicMock) -> None:
        rule_table.side_effect = ['k1', 'k2']
        t.addition._touched = ['m/x', 'm/y']

        ret = t.addition._keep_tables

        t.assertEqual(ret, ['k1', 'k2'])
        t.assertEqual(
            rule_table.mock_calls, [call('m/x', 'keep'), call('m/y', 'keep')]
        )

    @patch(f'{SRC}.Catalog', autospec=True)
    def test__file_tables(t, catalog: Mock) -> None:
        with t.subTest('gives no text without a catalog file'):
            ret = t.addition._file_tables
            t.assertEqual(ret, [])

        with t.subTest('gives the text of the file after its test'):
            t.addition._inputs = addition.AdditionInputs(catalog=Path('c'))
            t.addition._file_text = 'f'
            vars(t.addition).pop('_file_tables', None)

            ret = t.addition._file_tables

            t.assertEqual(ret, ['f'])
            t.assertEqual(
                catalog.mock_calls, [call('f'), call('f').check_tables()]
            )

    @patch(f'{SRC}.catalog_text', autospec=True)
    def test__file_text(t, catalog_text: Mock) -> None:
        t.addition._inputs = addition.AdditionInputs(catalog=Path('c.toml'))

        ret = t.addition._file_text

        t.assertIs(ret, catalog_text.return_value)
        catalog_text.assert_called_once_with(Path('c.toml'))

    def test__arrival_tables(t) -> None:
        t.addition._identities = [
            identity_of('in/a', [], '', 'ta\n'),
            identity_of('in/b', [], '', 'tb\n'),
        ]

        ret = t.addition._arrival_tables

        t.assertEqual(ret, ['ta\nrest = "remove"\n', 'tb\nrest = "remove"\n'])

    def test_streams(t) -> None:
        table = Mock(spec=['paths'])
        t.addition._table = table
        t.addition._arrival_files = {'in/a/a.mkv', 'in/a/b.mkv'}
        with t.subTest('stops on a path outside the arrivals, in escape form'):
            table.paths = ['in/a/a.mkv', 'in/b/b\x1b.mkv']

            with t.assertRaises(ValueError) as caught:
                _ = t.addition.streams

            t.assertEqual(
                str(caught.exception),
                'the streams file names a path that is not a file of an '
                'arrival: in/b/b\\x1b.mkv',
            )

        with t.subTest('cuts a long path'):
            table.paths = ['x' * 201]

            with t.assertRaises(ValueError) as caught:
                _ = t.addition.streams

            t.assertEqual(
                str(caught.exception),
                'the streams file names a path that is not a file of an '
                f'arrival: {"x" * 200}...',
            )

        with t.subTest('returns the table of a streams file of arrival files'):
            table.paths = ['in/a/a.mkv', 'in/a/b.mkv']

            ret = t.addition.streams

            t.assertIs(ret, table)

    @patch(f'{SRC}.StreamTable', autospec=True)
    def test__table(t, stream_table: Mock) -> None:
        t.addition._stream_lines = ['path']

        ret = t.addition._table

        t.assertIs(ret, stream_table.return_value)
        stream_table.assert_called_once_with(['path'])

    @patch(f'{SRC}.trusted_lines', autospec=True)
    def test__stream_lines(t, trusted_lines: Mock) -> None:
        with t.subTest('reads the streams file up to 1 MiB'):
            added = addition.Addition(
                t.save_file,
                [],
                Path('/r'),
                addition.AdditionInputs(streams=Path('s.tsv')),
            )

            ret = added._stream_lines

            t.assertIs(ret, trusted_lines.return_value)
            trusted_lines.assert_called_once_with(Path('s.tsv'), 1_048_576)

        with t.subTest('gives the header line alone without a streams file'):
            ret = t.addition._stream_lines

            t.assertEqual(
                ret,
                [
                    (
                        'path\tcontainer\tvideo_format\twidth\theight\t'
                        'bit_depth\thdr_format\taudio'
                    )
                ],
            )

    def test__arrival_files(t) -> None:
        t.addition._arrival_scans = [
            scan_of(['d\t1\tin/a', 'f\t2\tin/a/a.mkv']),
            scan_of(['f\t3\tin/b/b.mkv']),
        ]

        ret = t.addition._arrival_files

        t.assertEqual(ret, {'in/a/a.mkv', 'in/b/b.mkv'})

    def test_damage(t) -> None:
        record = Mock(spec=['reasons'])
        t.addition._damage_record = record
        t.addition._arrival_files = {'in/a/a.mkv'}
        with t.subTest('stops at a path outside the arrivals'):
            record.reasons = {'in/a/a.mkv': 'r', 'in/b/b\x1b.mkv': 'r'}

            with t.assertRaises(ValueError) as caught:
                _ = t.addition.damage

            t.assertEqual(
                str(caught.exception),
                'the damage file names a path that is not a file of an '
                'arrival: in/b/b\\x1b.mkv',
            )

        with t.subTest('returns the record of arrival files'):
            record.reasons = {'in/a/a.mkv': 'r'}
            ret = t.addition.damage
            t.assertIs(ret, record)

    @patch(f'{SRC}.table_lines', autospec=True)
    @patch(f'{SRC}.DamageRecord', autospec=True)
    def test__damage_record(t, damage_record: Mock, table_lines: Mock) -> None:
        with t.subTest('gives an empty record without a damage file'):
            ret = t.addition._damage_record
            t.assertIs(ret, damage_record.return_value)
            damage_record.assert_called_once_with([])

        with t.subTest('reads the damage file'):
            damage_record.reset_mock()
            t.addition._inputs = addition.AdditionInputs(damage=Path('d.tsv'))
            vars(t.addition).pop('_damage_record', None)

            ret = t.addition._damage_record

            t.assertIs(ret, damage_record.return_value)
            damage_record.assert_called_once_with(table_lines.return_value)
            table_lines.assert_called_once_with(Path('d.tsv'))

    def test_crc32(t) -> None:
        table = Mock(spec=['results'])
        t.addition._crc32_table = table
        t.addition._arrival_files = {'in/a/a.mkv'}
        with t.subTest('stops at a path outside the arrivals'):
            table.results = {'in/a/a.mkv': 'ok', 'in/b/b\x1b.mkv': 'ok'}

            with t.assertRaises(ValueError) as caught:
                _ = t.addition.crc32

            t.assertEqual(
                str(caught.exception),
                'the crc32 file names a path that is not a file of an '
                'arrival: in/b/b\\x1b.mkv',
            )

        with t.subTest('returns the table of arrival files'):
            table.results = {'in/a/a.mkv': 'ok'}
            ret = t.addition.crc32
            t.assertIs(ret, table)

    @patch(f'{SRC}.trusted_lines', autospec=True)
    @patch(f'{SRC}.Crc32Table', autospec=True)
    def test__crc32_table(t, crc32_table: Mock, trusted_lines: Mock) -> None:
        with t.subTest('gives the header line alone without a CRC32 file'):
            ret = t.addition._crc32_table

            t.assertIs(ret, crc32_table.return_value)
            crc32_table.assert_called_once_with(
                ['path\tsize\texpected\tactual\tresult'], Path('crc32.tsv')
            )

        with t.subTest('reads the CRC32 file'):
            crc32_table.reset_mock()
            t.addition._inputs = addition.AdditionInputs(crc32=Path('c.tsv'))
            vars(t.addition).pop('_crc32_table', None)

            ret = t.addition._crc32_table

            t.assertIs(ret, crc32_table.return_value)
            crc32_table.assert_called_once_with(
                trusted_lines.return_value, Path('c.tsv')
            )
            trusted_lines.assert_called_once_with(Path('c.tsv'), stop=ANY)
            t.assertRegex(
                trusted_lines.call_args.kwargs['stop'],
                'of the crc32 file lets',
            )

    @patch(f'{SRC}.date', autospec=True)
    def test_verified_on(t, date: Mock) -> None:
        date.today.return_value = Mock(
            spec=['isoformat'], **{'isoformat.return_value': 'today'}
        )
        for label, inputs, expected in (
            ('gives the date of the run', {}, 'today'),
            (
                'gives the date of the call',
                {'crc32': Path('c.tsv'), 'verified_on': '2001-02-03'},
                '2001-02-03',
            ),
            (
                'gives the date of the call without a CRC32 file',
                {'verified_on': '2001-02-03'},
                '2001-02-03',
            ),
        ):
            with t.subTest(label):
                t.addition._inputs = addition.AdditionInputs(**inputs)
                vars(t.addition).pop('verified_on', None)

                ret = t.addition.verified_on

                t.assertEqual(ret, expected)

        with t.subTest('stops at a CRC32 file without a date'):
            t.addition._inputs = addition.AdditionInputs(crc32=Path('c.tsv'))
            vars(t.addition).pop('verified_on', None)

            with t.assertRaises(ValueError) as caught:
                _ = t.addition.verified_on

            t.assertEqual(
                str(caught.exception),
                '--crc32 stands without --verified-on; add --verified-on '
                '<date of the CRC32 test>',
            )

    def test_check_rows(t) -> None:
        t.addition._film_starts = ('movies/x/', 'movies/c/y/')
        t.addition._info_paths = {'movies/x/INFO.yaml'}
        with t.subTest('passes the rows of the film folders'):
            rows = [
                addition.Row('move', 'in/a/a.mkv', 'movies/x/x.mkv', ''),
                addition.Row('create', '', 'movies/c/y/INFO.yaml', ''),
                addition.Row(
                    'remove',
                    'movies/x/INFO.yaml',
                    '_removed/movies/x/INFO.yaml',
                    '',
                ),
                addition.Row(
                    'remove',
                    'movies/replaced/INFO.yaml',
                    '_removed/movies/replaced/INFO.yaml',
                    '',
                ),
                addition.Row('create', '', 'movies/x/INFO.yaml', ''),
                addition.Row('keep', 'movies/z/z.mkv', 'movies/z/z.mkv', ''),
                addition.Row(
                    'remove', 'in/a/n.txt', '_removed/in/a/n.txt', ''
                ),
            ]

            ret = t.addition.check_rows(rows)

            t.assertIsNone(ret)

        for label, row, expected in (
            (
                'stops at a move into another folder of the collection',
                addition.Row('move', 'in/a/a.mkv', 'movies/c/z/z\xa0', ''),
                (
                    'the plan makes a file outside the film folders of the '
                    'arrivals: movies/c/z/z\\xa0; give its rule in the '
                    '--catalog file the movie and any collection and order '
                    'of its arrival'
                ),
            ),
            (
                'stops at a new file outside, and cuts its path',
                addition.Row('create', '', 'z' * 201, ''),
                (
                    'the plan makes a file outside the film folders of the '
                    f'arrivals: {"z" * 200}...; give its rule in the '
                    '--catalog file the movie and any collection and order '
                    'of its arrival'
                ),
            ),
            (
                'stops at a move to a path with a .. part',
                addition.Row('move', 'in/a/a.srt', 'movies/x/../y/\x1b', ''),
                (
                    'the plan gives a file a path that check refuses: '
                    'movies/x/../y/\\x1b; correct its rule in the --catalog '
                    'file'
                ),
            ),
            (
                'stops at a remove to a path with a .. part, and cuts it',
                addition.Row('remove', 'in/a/a.srt', f'../{"z" * 201}', ''),
                (
                    'the plan gives a file a path that check refuses: '
                    f'../{"z" * 197}...; correct its rule in the --catalog '
                    'file'
                ),
            ),
            (
                'stops at a remove to the place of another folder',
                addition.Row('remove', 'in/a/a.mkv', '_removed/b/a\xa0', ''),
                (
                    'the plan removes a file to the place of another folder: '
                    '_removed/b/a\\xa0; give its rule in the --catalog file '
                    'the action remove in place of other'
                ),
            ),
            (
                'stops at a removed INFO.yaml without a new one',
                addition.Row(
                    'remove',
                    'movies/x/INFO.yaml',
                    '_removed/movies/x/INFO.yaml',
                    '',
                ),
                (
                    'the plan removes movies/x/INFO.yaml and makes no new '
                    'INFO.yaml there; correct the rules of the --catalog '
                    'file, so that they place a video in that folder'
                ),
            ),
            (
                'stops at a delete row',
                addition.Row('delete', 'in/a/n\x1b.txt', '', ''),
                (
                    'add deletes nothing, and the plan deletes '
                    'in/a/n\\x1b.txt; give its rule in the --catalog file '
                    'the action remove'
                ),
            ),
        ):
            with t.subTest(label):
                with t.assertRaises(ValueError) as caught:
                    t.addition.check_rows([row])

                t.assertEqual(str(caught.exception), expected)

    def test__film_starts(t) -> None:
        t.addition._identities = [
            identity_of('in/a', [], 'movies/a'),
            identity_of('in/b', [], 'movies/c/b'),
        ]

        ret = t.addition._film_starts

        t.assertEqual(ret, ('movies/a/', 'movies/c/b/'))

    @patch(f'{SRC}.record_fields', autospec=True)
    @patch(f'{SRC}._places_video', autospec=True, side_effect=[True, False])
    def test_unplaced_notes(
        t, places_video: Mock, record_fields: Mock
    ) -> None:
        placed = identity_of('in/a', [], 'movies/a')
        unplaced = identity_of('in/b', [], 'movies/b')
        t.addition._identities = [placed, unplaced]

        ret = t.addition.unplaced_notes([sentinel.row])

        t.assertEqual(ret, [record_fields.return_value])
        record_fields.assert_called_once_with(
            'note: the plan places no video of the arrival in its film '
            'folder: if the film belongs there, correct the rules of the '
            '--catalog file, then run add again with a new --out',
            place='in/b',
        )
        t.assertEqual(
            places_video.mock_calls,
            [call(placed, [sentinel.row]), call(unplaced, [sentinel.row])],
        )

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
            root.text.assert_called_once_with(
                'in/a/a.nfo',
                1_048_576,
                None,
                cut=False,
                encoding='utf-8',
                errors='replace',
            )
        with t.subTest('reads a file of a touched folder up to the limit'):
            root.text.reset_mock()

            ret = t.addition.read_text('m/x/INFO.yaml', 9, 5)

            t.assertEqual(ret, 'notes')
            root.text.assert_called_once_with(
                'm/x/INFO.yaml',
                9,
                5,
                cut=False,
                encoding='utf-8',
                errors='replace',
            )
        with t.subTest('cuts the text at the limit'):
            root.text.reset_mock()

            ret = t.addition.read_text(
                'm/x/x.srt', 9, cut=True, encoding='cp437', errors='strict'
            )

            t.assertEqual(ret, 'notes')
            root.text.assert_called_once_with(
                'm/x/x.srt',
                9,
                None,
                cut=True,
                encoding='cp437',
                errors='strict',
            )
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


class EntriesTests(TestCase):
    """Unit tests for video_library.addition._entries."""

    def test__entries(t) -> None:
        listing = Mock(spec=['files', 'folders'])
        listing.files = [
            ('m/a/x', 1),
            ('m/ab/y', 2),
            ('m/a/s/z', 3),
            ('n/a/x', 4),
        ]
        listing.folders = ['m/a', 'm/a/s', 'm/ab']

        ret = addition._entries(listing, ['m/a', 'n/b'])

        t.assertEqual(ret, {('m/a/x', 1), ('m/a/s/z', 3), ('m/a/s', None)})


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


class TouchedPathsTests(TestCase):
    """Unit tests for video_library.addition._touched_paths."""

    @patch(f'{SRC}._top_folder', autospec=True, return_value='m/c')
    @patch(f'{SRC}._held_paths', autospec=True, return_value=['in/h'])
    def test__touched_paths(t, held_paths: Mock, top_folder: Mock) -> None:
        with t.subTest('lists the held, the film, and the top folders'):
            identity = identity_of('in/f1', [], 'm/c/f1.2001')

            ret = addition._touched_paths(identity)

            t.assertEqual(ret, ['in/h', 'm/c/f1.2001', 'm/c'])
            held_paths.assert_called_once_with(identity)
            top_folder.assert_called_once_with('m/c/f1.2001')

        with t.subTest('leaves out an empty film folder'):
            top_folder.return_value = ''

            ret = addition._touched_paths(identity_of('in/f1', [], ''))

            t.assertEqual(ret, ['in/h'])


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


class RuleTableTests(TestCase):
    """Unit tests for video_library.addition._rule_table."""

    @patch(f'{SRC}.toml_value', autospec=True, return_value='"v"')
    def test__rule_table(t, toml_value: Mock) -> None:
        for action, expected in (
            ('remove', '[[rule]]\nmatch = "v"\naction = "remove"\n'),
            ('keep', '[[rule]]\nmatch = "v"\naction = "keep"\n'),
        ):
            with t.subTest(action):
                toml_value.reset_mock()

                ret = addition._rule_table('m/f1.2001', action)

                t.assertEqual(ret, expected)
                toml_value.assert_called_once_with('^m/f1\\.2001/')


class IsTwinTests(TestCase):
    """Unit tests for video_library.addition._is_twin."""

    def test__is_twin(t) -> None:
        for label, new, expected in (
            ('takes the twin of the old folder', '_removed/in/a/n.txt', True),
            ('takes another file name', '_removed/in/a/n.2.txt', True),
            ('refuses the twin of another folder', '_removed/m/x/n.txt',
             False),
            ('refuses a folder below the twin', '_removed/in/a/b/n.txt',
             False),
            ('refuses the folder _removed', '_removed/n.txt', False),
        ):  # fmt: skip
            with t.subTest(label):
                row = addition.Row('remove', 'in/a/n.txt', new, '')
                ret = addition._is_twin(row)
                t.assertIs(ret, expected)


class PlacesVideoTests(TestCase):
    """Unit tests for video_library.addition._places_video."""

    def test__places_video(t) -> None:
        identity = identity_of('in/a', [], 'movies/x')
        for label, old, new, expected in (
            ('finds a video in the film folder', 'in/a/a.mkv',
             'movies/x/x.mkv', True),
            ('skips a removed video', 'in/a/a.mkv', '_removed/in/a/a.mkv',
             False),
            ('skips another file', 'in/a/a.srt', 'movies/x/x.en.srt', False),
            ('skips a held video', 'movies/x/x.mkv', 'movies/x/x.mkv', False),
            ('skips a video of another arrival', 'in/ab/a.mkv',
             'movies/x/x.mkv', False),
            ('skips a video in another film folder', 'in/a/a.mkv',
             'movies/xy/xy.mkv', False),
        ):  # fmt: skip
            with t.subTest(label):
                rows = [
                    addition.Row('remove', 'in/a/n', '_removed/in/a/n', ''),
                    addition.Row('move', old, new, ''),
                ]

                ret = addition._places_video(identity, rows)

                t.assertIs(ret, expected)


class ArrivalTests(TestCase):
    """Unit tests for video_library.addition.Arrival."""

    def setUp(t) -> None:
        t.identity = identity_of('in/f1', [], 'movies/f1.2001', 'r')
        t.identity.records = [['folder', 'path=in/f1'], ['question: q']]
        t.identity.questions = [['question: q']]
        t.arrival = addition.Arrival(t.identity, [t.identity])

    def test_records(t) -> None:
        t.arrival._add_questions = [['question: a']]

        ret = t.arrival.records

        t.assertEqual(
            ret,
            [['folder', 'path=in/f1'], ['question: q'], ['question: a']],
        )

    def test_questions(t) -> None:
        t.arrival._add_questions = [['question: a']]

        ret = t.arrival.questions

        t.assertEqual(ret, [['question: q'], ['question: a']])

    @patch(f'{SRC}.record_fields', autospec=True)
    @patch(f'{SRC}._refused', autospec=True)
    @patch(f'{SRC}._shadowed', autospec=True, return_value=False)
    def test__add_questions(
        t, shadowed: Mock, refused: Mock, record_fields: Mock
    ) -> None:
        for label, questions, is_refused, film_folder, expected in (
            (
                'asks nothing after a question of the identity',
                [['question: q']],
                True,
                '',
                [],
            ),
            (
                'asks about a refused arrival',
                [],
                True,
                'movies/f1.2001',
                [
                    call(
                        'question: add takes only a free folder below the '
                        'root: give a folder outside the library folders '
                        'and the folders that hold the title',
                        place='in/f1',
                    )
                ],
            ),
            (
                'asks about an arrival that is not a film',
                [],
                False,
                '',
                [
                    call(
                        'question: add plans films only: file a series '
                        'with plan',
                        place='in/f1',
                    )
                ],
            ),
            ('asks nothing about a film', [], False, 'movies/f1.2001', []),
        ):
            with t.subTest(label):
                record_fields.reset_mock()
                t.identity.questions = questions
                t.identity.film_folder = film_folder
                refused.return_value = is_refused

                ret = addition.Arrival(t.identity, [t.identity])._add_questions

                t.assertEqual(record_fields.mock_calls, expected)
                t.assertEqual(
                    ret, [record_fields.return_value] if expected else []
                )

        with t.subTest('asks about an arrival in another arrival'):
            record_fields.reset_mock()
            shadowed.reset_mock()
            t.identity.questions = []
            t.identity.film_folder = 'movies/f1.2001'
            refused.return_value = False
            shadowed.return_value = True

            ret = addition.Arrival(t.identity, [t.identity])._add_questions

            shadowed.assert_called_once_with(t.identity, [t.identity])
            record_fields.assert_called_once_with(
                'question: add takes only an arrival outside each other '
                'arrival and the folders that the add of that arrival '
                'touches: give each arrival in a run of its own',
                place='in/f1',
            )
            t.assertEqual(ret, [record_fields.return_value])


class RefusedTests(TestCase):
    """Unit tests for video_library.addition._refused."""

    def test__refused(t) -> None:
        for label, place, held, table, expected in (
            ('takes a free folder', 'in/f1', ['movies/f1.2001'], 'r', False),
            ('takes a folder beside a held one', 'in/f1', ['in/f10'], 'r',
             False),
            ('refuses an empty place', '', [], 'r', True),
            ('refuses an empty table', 'in/f1', [], '', True),
            ('refuses a library folder', 'movies', [], 'r', True),
            ('refuses a folder below a library folder', '_removed/in/f1', [],
             'r', True),
            ('refuses a case variant of a library folder',
             '_REMOVED/movies/f1', [], 'r', True),
            ('refuses a held folder of 1 part', 'in/f1', ['x'], 'r', True),
            ('refuses a held arrival', 'in/f1', ['in/f1'], 'r', True),
            ('refuses a folder below a held one', 'in/f1/x', ['in/f1'], 'r',
             True),
            ('refuses a case variant of a held folder', 'in/F1', ['in/f1'],
             'r', True),
            ('refuses a folder below a case variant', 'in/F1/x', ['in/f1'],
             'r', True),
        ):  # fmt: skip
            with t.subTest(label):
                ret = addition._refused(identity_of(place, held, '', table))

                t.assertIs(ret, expected)


class ShadowedTests(TestCase):
    """Unit tests for video_library.addition._shadowed."""

    @patch(f'{SRC}._touched_paths', autospec=True, return_value=['in/h'])
    def test__shadowed(t, touched_paths: Mock) -> None:
        for label, place, others, expected in (
            ('takes an arrival apart from the others', 'in/f1', ['in/f2'],
             False),
            ('takes an arrival beside another', 'in/f1', ['in/f10'], False),
            ('skips its own place', 'in/f1', [], False),
            ('refuses an arrival below another', 'in/f1/x', ['in/f1'], True),
            ('refuses an arrival at another', 'in/f1', ['in/f1'], True),
            ('refuses a case variant of another', 'in/F1/x', ['in/f1'],
             True),
            ('refuses an arrival below a touched folder', 'in/h/x',
             ['in/f2'], True),
            ('refuses a case variant of a touched folder', 'in/H',
             ['in/f2'], True),
        ):  # fmt: skip
            with t.subTest(label):
                touched_paths.reset_mock()
                identity = identity_of(place, [], '')
                identities = [identity_of(path, [], '') for path in others]

                ret = addition._shadowed(identity, [identity, *identities])

                t.assertIs(ret, expected)
                t.assertEqual(
                    touched_paths.mock_calls,
                    [call(other) for other in identities],
                )
