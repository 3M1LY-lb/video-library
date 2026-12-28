from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, call, patch, sentinel

from video_library.lib import (
    SaveFile,
    _library_tree,
    _listed,
    check_plan,
    copy_texts,
    drive_run,
    holdings,
    import_listing,
    node_records,
    plan_addition,
    read_guide,
    scan_crc32,
    scan_root,
    scan_streams,
    write_plan,
)

SRC = 'video_library.lib'


class PlanAdditionTests(TestCase):
    """Unit tests for video_library.lib.plan_addition."""

    def setUp(t) -> None:
        targets = (
            'Library', 'Catalog', '_write_plan', 'realpath', 'lexists',
            'Listing', 'escaped', 'RootFolder', 'shown',
        )  # fmt: skip
        for target in targets:
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)
        t.addition = Mock(
            spec=[
                'listing', 'catalog', 'read_text', 'root', 'streams',
                'damage', 'crc32', 'verified_on', 'check_rows',
            ]
        )  # fmt: skip
        t.addition.listing = ['d\t0\tin/f1', 'f\t10\tin/f1/f1.mkv']
        t.addition.catalog = 'k'
        t.addition.root = Path('/r')
        t.realpath.side_effect = str
        t.escaped.return_value = 'shown'
        t.lexists.return_value = False
        t.root = t.RootFolder.return_value.__enter__.return_value
        t.root.holds.return_value = False

    def test_plan_addition(t) -> None:
        with t.subTest('writes the plan, the listing and the catalog'):
            ret = plan_addition(t.addition, Path('out'))

            t.assertIs(ret, t.Library.return_value)
            t.Listing.assert_called_once_with(t.addition.listing)
            t.Library.assert_called_once_with(
                t.Listing.return_value,
                t.Catalog.return_value,
                t.addition.streams,
                t.addition.damage,
                t.addition.crc32,
                t.addition.read_text,
                t.addition.verified_on,
            )
            t.Catalog.assert_called_once_with('k')
            t.addition.check_rows.assert_called_once_with(
                t.Library.return_value.rows
            )
            t._write_plan.assert_called_once_with(
                t.Library.return_value,
                Path('out'),
                {
                    'listing.tsv': 'd\t0\tin/f1\nf\t10\tin/f1/f1.mkv\n',
                    'catalog.toml': 'k',
                },
                new=True,
            )

        for label, out in (
            ('refuses a plan folder in the root', '/r/a'),
            ('refuses the root as the plan folder', '/r'),
            ('refuses a plan folder that holds the root', '/'),
        ):
            with t.subTest(label):
                t.Library.reset_mock()
                t._write_plan.reset_mock()
                t.escaped.reset_mock()

                with t.assertRaises(ValueError) as caught:
                    plan_addition(t.addition, Path(out))

                t.assertEqual(
                    str(caught.exception),
                    '--out lies in the root or holds it: shown; give a plan '
                    'folder outside the root',
                )
                t.escaped.assert_called_once_with(out)
                t.Library.assert_not_called()
                t._write_plan.assert_not_called()

        with t.subTest('refuses an --out that exists'):
            t.Library.reset_mock()
            t._write_plan.reset_mock()
            t.escaped.reset_mock()
            t.lexists.return_value = True

            with t.assertRaises(ValueError) as caught:
                plan_addition(t.addition, Path('out'))

            t.assertEqual(
                str(caught.exception),
                '--out exists: shown; give a new folder',
            )
            t.escaped.assert_called_once_with('out')
            t.Library.assert_not_called()
            t._write_plan.assert_not_called()

    def test_writes_no_plan_with_a_refused_row(t) -> None:
        t.addition.check_rows.side_effect = ValueError('row')

        with t.assertRaisesRegex(ValueError, '^row$'):
            plan_addition(t.addition, Path('out'))

        t._write_plan.assert_not_called()

    def test_refuses_a_plan_folder_below_another_name_of_the_root(t) -> None:
        t.realpath.side_effect = lambda path: f'/real/{path}'
        t.root.holds.return_value = True
        t.shown.return_value = 'cut'

        with t.assertRaises(ValueError) as caught:
            plan_addition(t.addition, Path('second/plan'))

        t.assertEqual(
            str(caught.exception),
            '--out lies in the root by another name: cut; give a plan folder '
            'outside the library',
        )
        t.RootFolder.assert_called_once_with('/real/r')
        t.root.holds.assert_called_once_with(Path('/real/second/plan'))
        t.shown.assert_called_once_with('second/plan', 200)
        t.Library.assert_not_called()
        t._write_plan.assert_not_called()


class WritePlanTests(TestCase):
    """Unit tests for video_library.lib.write_plan."""

    library: MagicMock
    plan_folder: MagicMock

    def setUp(t) -> None:
        targets = (
            'Library', 'Listing', 'Catalog', 'StreamTable', 'DamageRecord',
            'Crc32Table', 'TextCopies', 'PlanFolder', 'plan_table',
            'plan_text', 'rulings_text', 'disagreements_text', 'table_lines',
        )  # fmt: skip
        for target in targets:
            patcher = patch(f'{SRC}.{target}', autospec=True)
            setattr(t, target, patcher.start())
            t.addCleanup(patcher.stop)

    @patch(f'{SRC}.trusted_lines', autospec=True)
    @patch(f'{SRC}.catalog_text', autospec=True)
    def test_write_plan(t, catalog_text: Mock, trusted_lines: Mock) -> None:
        library = t.Library.return_value
        library.rows = sentinel.rows
        library.rulings = sentinel.rulings
        library.ruled = sentinel.ruled
        library.disagreements = sentinel.disagreements
        library.overrides = sentinel.overrides
        library.cleared_suspects = sentinel.cleared_suspects
        library.crc32_dates = sentinel.crc32_dates
        library.created = sentinel.created
        t.table_lines.side_effect = {
            sentinel.listing: sentinel.listing_lines,
            sentinel.damage: sentinel.damage_lines,
        }.get
        trusted_lines.side_effect = [
            sentinel.stream_lines, sentinel.crc32_lines
        ]  # fmt: skip

        ret = write_plan(
            listing=sentinel.listing,
            streams=sentinel.streams,
            damage=sentinel.damage,
            crc32=sentinel.crc32,
            texts=sentinel.texts,
            catalog=sentinel.catalog,
            verified_on='2001-02-03',
            out=sentinel.out,
        )

        t.assertIs(ret, library)
        t.Library.assert_called_once_with(
            t.Listing.return_value,
            t.Catalog.return_value,
            t.StreamTable.return_value,
            t.DamageRecord.return_value,
            t.Crc32Table.return_value,
            t.TextCopies.return_value.read,
            '2001-02-03',
        )
        t.Listing.assert_called_once_with(sentinel.listing_lines)
        t.StreamTable.assert_called_once_with(sentinel.stream_lines)
        t.assertEqual(
            [found.args for found in trusted_lines.mock_calls],
            [(sentinel.streams,), (sentinel.crc32,)],
        )
        t.assertRegex(
            trusted_lines.call_args.kwargs['stop'], 'of the crc32 file lets'
        )
        t.DamageRecord.assert_called_once_with(sentinel.damage_lines)
        t.Crc32Table.assert_called_once_with(
            sentinel.crc32_lines, sentinel.crc32
        )
        t.TextCopies.assert_called_once_with(sentinel.texts)
        catalog_text.assert_called_once_with(sentinel.catalog)
        t.Catalog.assert_called_once_with(catalog_text.return_value)
        t.PlanFolder.assert_called_once_with(sentinel.out)
        t.PlanFolder.return_value.write.assert_called_once_with(
            {
                'plan.tsv': t.plan_table.return_value,
                'PLAN.txt': t.plan_text.return_value,
                'RULINGS.txt': t.rulings_text.return_value,
                'DISAGREEMENTS.txt': t.disagreements_text.return_value,
            },
            preview=sentinel.created,
            new=False,
        )
        t.rulings_text.assert_called_once_with(
            sentinel.rulings, sentinel.ruled
        )
        t.assertEqual(
            t.disagreements_text.mock_calls,
            [
                call(
                    sentinel.disagreements,
                    sentinel.overrides,
                    sentinel.cleared_suspects,
                    sentinel.crc32_dates,
                )
            ],
        )


class CheckPlanTests(TestCase):
    """Unit tests for video_library.lib.check_plan."""

    @patch(f'{SRC}.catalog_text', autospec=True)
    @patch(f'{SRC}.Catalog', autospec=True)
    @patch(f'{SRC}.resolve_preview', autospec=True)
    @patch(f'{SRC}.table_lines', autospec=True)
    @patch(f'{SRC}.Listing', autospec=True)
    @patch(f'{SRC}.PlanCheck', autospec=True)
    def test_check_plan(
        t,
        plan_check: Mock,
        listing: Mock,
        table_lines: Mock,
        resolve_preview: Mock,
        catalog: Mock,
        catalog_text: Mock,
    ) -> None:
        plan = MagicMock(spec=Path)
        plan.is_dir.return_value = False
        plan.parent.__truediv__.return_value = sentinel.preview
        table_lines.side_effect = {
            sentinel.listing: sentinel.listing_lines,
            plan: sentinel.plan_lines,
        }.get

        with t.subTest('default parameters'):
            ret = check_plan(sentinel.listing, plan)

            t.assertIs(ret, plan_check.return_value)
            listing.assert_called_once_with(sentinel.listing_lines)
            plan_check.assert_called_once_with(
                listing.return_value,
                sentinel.plan_lines,
                sentinel.preview,
                None,
                None,
                '--listing',
                None,
            )
            plan.parent.__truediv__.assert_called_once_with('preview')

        with t.subTest('passes the resolved preview folder of another plan'):
            plan_check.reset_mock()

            ret = check_plan(sentinel.listing, plan, sentinel.second)

            t.assertIs(ret, plan_check.return_value)
            resolve_preview.assert_called_once_with(
                sentinel.second, sentinel.preview
            )
            plan_check.assert_called_once_with(
                listing.return_value,
                sentinel.plan_lines,
                sentinel.preview,
                resolve_preview.return_value,
                None,
                '--listing',
                None,
            )

        with t.subTest('passes the catalog that the plan read'):
            plan_check.reset_mock()

            ret = check_plan(sentinel.listing, plan, None, sentinel.catalog)

            t.assertIs(ret, plan_check.return_value)
            catalog_text.assert_called_once_with(sentinel.catalog)
            catalog.assert_called_once_with(catalog_text.return_value)
            catalog.return_value.parse.assert_called_once_with()
            plan_check.assert_called_once_with(
                listing.return_value,
                sentinel.plan_lines,
                sentinel.preview,
                None,
                catalog.return_value,
                '--listing',
                None,
            )

        with t.subTest('stops at a refused preview folder before a read'):
            table_lines.reset_mock()
            resolve_preview.side_effect = ValueError('a stop')

            with t.assertRaises(ValueError):
                check_plan(sentinel.listing, plan, sentinel.second)

            table_lines.assert_not_called()

        with t.subTest('names --batch for a save file'):
            plan_check.reset_mock()
            save_file = Mock(spec=SaveFile)

            ret = check_plan(save_file, plan)

            t.assertIs(ret, plan_check.return_value)
            plan_check.assert_called_once_with(
                save_file,
                sentinel.plan_lines,
                sentinel.preview,
                None,
                None,
                '--batch',
                None,
            )

    @patch(f'{SRC}.table_rows', autospec=True)
    @patch(f'{SRC}.PlanRows', autospec=True)
    @patch(f'{SRC}.Standing', autospec=True)
    @patch(f'{SRC}.table_lines', autospec=True)
    @patch(f'{SRC}.PlanCheck', autospec=True)
    def test_counts_the_files_of_a_library(
        t,
        plan_check: Mock,
        table_lines: Mock,
        standing: Mock,
        plan_rows: Mock,
        table_rows: Mock,
    ) -> None:
        plan = MagicMock(spec=Path)
        plan.is_dir.return_value = False
        save_file = Mock(spec=SaveFile)
        library = Mock(spec=SaveFile)
        library.files = [Mock(spec=['path'], path='Shows/x/a.mkv')]

        ret = check_plan(save_file, plan, library=library)

        t.assertIs(ret, plan_check.return_value)
        t.assertIs(plan_check.call_args.args[6], standing.return_value)
        standing.assert_called_once_with(library, plan_rows.return_value)
        plan_rows.assert_called_once_with(table_rows.return_value)
        table_rows.assert_called_once_with(table_lines.return_value)

    @patch(f'{SRC}.table_lines', autospec=True)
    def test_refuses_a_save_file_without_a_library(
        t, table_lines: Mock
    ) -> None:
        plan = MagicMock(spec=Path)
        plan.is_dir.return_value = False
        table_lines.return_value = []
        library = Mock(spec=SaveFile)
        library.name = 'library.json'
        library.files = [
            Mock(spec=['path'], path='staging/a.mkv'),
            Mock(spec=['path'], path='shows'),
        ]

        with t.assertRaises(ValueError) as caught:
            check_plan(Mock(spec=SaveFile), plan, library=library)

        t.assertEqual(
            str(caught.exception),
            '--library: no file below shows/ or movies/: library.json; make '
            'the save file from the folder that holds shows/ and movies/',
        )

    @patch(f'{SRC}.table_lines', autospec=True)
    def test_names_the_option_at_a_refused_library(
        t, table_lines: Mock
    ) -> None:
        plan = MagicMock(spec=Path)
        plan.is_dir.return_value = False
        table_lines.return_value = []
        library = Mock(spec=SaveFile)
        for error in (OSError('a stop'), ValueError('a stop')):
            with t.subTest(type(error).__name__):
                type(library).files = PropertyMock(side_effect=error)

                with t.assertRaises(ValueError) as caught:
                    check_plan(Mock(spec=SaveFile), plan, library=library)

                t.assertEqual(str(caught.exception), '--library: a stop')

    @patch(f'{SRC}.table_lines', autospec=True)
    def test_plan_folder(t, table_lines: Mock) -> None:
        plan = MagicMock(spec=Path)
        plan.is_dir.return_value = True
        plan.__truediv__.return_value = 'p/plan.tsv'

        with t.assertRaises(IsADirectoryError) as caught:
            check_plan(sentinel.listing, plan)

        t.assertEqual(
            str(caught.exception), 'plan table is a folder: use p/plan.tsv'
        )
        plan.__truediv__.assert_called_once_with('plan.tsv')
        table_lines.assert_not_called()


class DriveRunTests(TestCase):
    """Unit tests for video_library.lib.drive_run."""

    @patch(f'{SRC}.table_lines', autospec=True)
    @patch(f'{SRC}.rows_of', autospec=True)
    @patch(f'{SRC}.Listing', autospec=True)
    @patch(f'{SRC}.DriveRun', autospec=True)
    @patch(f'{SRC}.Drive', autospec=True)
    def test_drive_run(
        t,
        drive: Mock,
        run: Mock,
        listing: Mock,
        rows_of: Mock,
        table_lines: Mock,
    ) -> None:
        listing.return_value.files = [Mock(spec=['path', 'size'], path='a',
                                           size=3)]  # fmt: skip

        plan = Path('plans/plan.tsv')
        table_lines.side_effect = {
            sentinel.listing: sentinel.listing_lines,
            plan: sentinel.plan_lines,
        }.get

        with drive_run(
            sentinel.listing,
            plan,
            sentinel.root,
            sentinel.journal,
            scope='shows/x',
        ) as ret:
            drive.return_value.__exit__.assert_not_called()
            run.return_value.check_start.assert_called_once_with()

        t.assertIs(ret, run.return_value)
        drive.assert_called_once_with(sentinel.root)
        drive.return_value.__exit__.assert_called_once_with(None, None, None)
        listing.assert_called_once_with(sentinel.listing_lines)
        rows_of.assert_called_once_with(sentinel.plan_lines)
        run.assert_called_once_with(
            drive.return_value.__enter__.return_value,
            rows_of.return_value,
            {'a': 3},
            Path('plans/preview'),
            sentinel.journal,
            scope='shows/x',
        )


class ListedTests(TestCase):
    """Unit tests for video_library.lib._listed."""

    def test_returns_a_save_file(t) -> None:
        save_file = Mock(spec=SaveFile)
        ret = _listed(save_file)
        t.assertIs(ret, save_file)

    @patch(f'{SRC}.table_lines', autospec=True)
    @patch(f'{SRC}.Listing', autospec=True)
    def test_reads_the_listing_at_a_path(
        t, listing: Mock, table_lines: Mock
    ) -> None:
        ret = _listed(sentinel.path)

        t.assertIs(ret, listing.return_value)
        listing.assert_called_once_with(table_lines.return_value)
        table_lines.assert_called_once_with(sentinel.path)


class ImportListingTests(TestCase):
    """Unit tests for video_library.lib.import_listing."""

    @patch(f'{SRC}.ListingFile', autospec=True)
    @patch(f'{SRC}.SaveFile', autospec=True)
    def test_writes_the_save_file_of_a_listing(
        t, save_file: Mock, listing_file: Mock
    ) -> None:
        ret = import_listing(sentinel.listing, sentinel.batch)

        t.assertIs(ret, save_file.return_value)
        save_file.assert_called_once_with(sentinel.batch)
        listing_file.assert_called_once_with(sentinel.listing)
        ret.make.assert_called_once_with(listing_file.return_value)

    @patch(f'{SRC}.SaveFile', autospec=True)
    def test_raises_the_stop_of_the_save_file(t, save_file: Mock) -> None:
        save_file.return_value.make.side_effect = ValueError('stop')

        with t.assertRaises(ValueError) as caught:
            import_listing(sentinel.listing, sentinel.batch)

        t.assertEqual(str(caught.exception), 'stop')


class ReadGuideTests(TestCase):
    """Unit tests for video_library.lib.read_guide."""

    @patch(f'{SRC}.files', autospec=True)
    def test_read_guide(t, files: Mock) -> None:
        package = Mock(spec=['joinpath'])
        resource = Mock(spec=['read_text'])
        files.return_value = package
        package.joinpath.return_value = resource
        resource.read_text.return_value = (
            '---\nname: guide\n---\n\n# Title\n\n---\n\nThe last line.\n'
        )

        ret = read_guide()

        # The text keeps a rule line of its own.
        t.assertEqual(ret, '# Title\n\n---\n\nThe last line.')
        files.assert_called_once_with('video_library')
        package.joinpath.assert_called_once_with('SKILL.md')
        resource.read_text.assert_called_once_with(encoding='utf-8')


class NodeRecordsTests(TestCase):
    """Unit tests for video_library.lib.node_records."""

    @patch(f'{SRC}.page', autospec=True)
    @patch(f'{SRC}._library_tree', autospec=True)
    def test_pages_the_records_of_a_listed_folder(
        t, library_tree: Mock, page: Mock
    ) -> None:
        folder = library_tree.return_value.node.return_value

        ret = node_records(sentinel.listing, sentinel.texts, 'shows/x', 200)

        t.assertIs(ret, page.return_value)
        t.assertEqual(
            library_tree.mock_calls,
            [
                call(sentinel.listing, sentinel.texts),
                call().node('shows/x'),
            ],
        )
        t.assertEqual(page.mock_calls, [call(folder.records, 200)])

    @patch(f'{SRC}._library_tree', autospec=True)
    def test_stops_at_a_folder_that_the_listing_does_not_hold(
        t, library_tree: Mock
    ) -> None:
        library_tree.return_value.node.side_effect = KeyError('shows/y')

        with t.assertRaises(ValueError) as caught:
            node_records(sentinel.listing, None, 'shows/y', 0)

        t.assertEqual(str(caught.exception), 'no listed folder shows/y')

    @patch(f'{SRC}._library_tree', autospec=True)
    def test_stops_at_a_side_folder(t, library_tree: Mock) -> None:
        for path, expected in (
            ('shows', 'side folder shows: give a folder below it'),
            ('movies/', 'side folder movies/: give a folder below it'),
        ):
            with t.subTest(path):
                with t.assertRaises(ValueError) as caught:
                    node_records(sentinel.listing, None, path, 0)

                t.assertEqual(str(caught.exception), expected)
                library_tree.assert_not_called()


class HoldingsTests(TestCase):
    """Unit tests for video_library.lib.holdings."""

    @patch(f'{SRC}.Holdings', autospec=True)
    @patch(f'{SRC}._library_tree', autospec=True)
    def test_finds_a_show_or_a_film(
        t, library_tree: Mock, holdings_class: Mock
    ) -> None:
        listing = Mock(spec=['name'])
        listing.name = 'listing.tsv'
        for label, show, film, side, name in (
            ('a show', 'x', None, 'shows', 'x'),
            ('a film', None, 'f1', 'movies', 'f1'),
        ):
            with t.subTest(label):
                library_tree.reset_mock()
                holdings_class.reset_mock()

                ret = holdings(listing, show, film, 2001)

                t.assertIs(ret, holdings_class.return_value)
                t.assertEqual(library_tree.mock_calls, [call(listing, None)])
                t.assertEqual(
                    holdings_class.mock_calls,
                    [
                        call(
                            library_tree.return_value,
                            side,
                            name,
                            2001,
                            'listing.tsv',
                        )
                    ],
                )


class LibraryTreeTests(TestCase):
    """Unit tests for video_library.lib._library_tree."""

    @patch(f'{SRC}.TextCopies', autospec=True)
    @patch(f'{SRC}.LibraryTree', autospec=True)
    @patch(f'{SRC}._listed', autospec=True)
    def test_builds_the_tree_of_the_listed_paths(
        t, listed: Mock, library_tree: Mock, text_copies: Mock
    ) -> None:
        for label, texts, reader in (
            (
                'reads the text copies of a folder',
                Path('texts'),
                text_copies.return_value.read,
            ),
            ('reads no text copy without a folder', None, None),
        ):
            with t.subTest(label):
                library_tree.reset_mock()

                ret = _library_tree(sentinel.listing, texts)

                t.assertIs(ret, library_tree.return_value)
                t.assertEqual(
                    library_tree.mock_calls,
                    [call(listed.return_value, reader)],
                )


class ScanStreamsTests(TestCase):
    """Unit tests for video_library.lib.scan_streams."""

    @patch(f'{SRC}.StreamScan', autospec=True)
    @patch(f'{SRC}.known_root', autospec=True)
    def test_runs_a_stream_scan(
        t, known_root: Mock, stream_scan: Mock
    ) -> None:
        batch = Mock(spec=['root'], root='/drive')

        scan_streams(
            batch, sentinel.root, sentinel.out, sentinel.folders,
            sentinel.program, sentinel.say,
        )  # fmt: skip

        known_root.assert_called_once_with('/drive', sentinel.root)
        stream_scan.assert_called_once_with(
            batch, known_root.return_value, sentinel.out, sentinel.folders,
            sentinel.program, sentinel.say,
        )  # fmt: skip
        stream_scan.return_value.run.assert_called_once_with()


class ScanCrc32Tests(TestCase):
    """Unit tests for video_library.lib.scan_crc32."""

    @patch(f'{SRC}.Crc32Scan', autospec=True)
    @patch(f'{SRC}.VideoScope', autospec=True)
    @patch(f'{SRC}._listed', autospec=True)
    @patch(f'{SRC}.known_root', autospec=True)
    def test_runs_a_crc32_scan(
        t, known_root: Mock, listed: Mock, video_scope: Mock, scan: Mock
    ) -> None:
        batch = Mock(spec=SaveFile, root='/drive')
        for listing, saved, noun in (
            (Path('listing.tsv'), None, 'listing'),
            (batch, '/drive', 'save file'),
        ):
            with t.subTest(noun):
                ret = scan_crc32(
                    listing, sentinel.root, sentinel.out, sentinel.folders,
                    sentinel.say,
                )  # fmt: skip

                t.assertIs(ret, scan.return_value.run.return_value)
                known_root.assert_called_with(saved, sentinel.root)
                listed.assert_called_with(listing)
                video_scope.assert_called_with(
                    listed.return_value, noun, sentinel.folders
                )
                scan.assert_called_with(
                    video_scope.return_value, known_root.return_value,
                    sentinel.out, sentinel.say,
                )  # fmt: skip


class CopyTextsTests(TestCase):
    """Unit tests for video_library.lib.copy_texts."""

    @patch(f'{SRC}.TextCopy', autospec=True)
    @patch(f'{SRC}.Drive', autospec=True)
    @patch(f'{SRC}._listed', autospec=True)
    @patch(f'{SRC}._check_new_folder', autospec=True)
    @patch(f'{SRC}.known_root', autospec=True)
    def test_runs_a_text_copy(
        t,
        known_root: Mock,
        check_new_folder: Mock,
        listed: Mock,
        drive: MagicMock,
        text_copy: Mock,
    ) -> None:
        batch = Mock(spec=SaveFile, root='/drive')
        files = PropertyMock(spec=[])
        listed.return_value = Mock(spec=['files'])
        type(listed.return_value).files = files
        steps = Mock(spec=[])
        steps.attach_mock(files, 'files')
        steps.attach_mock(text_copy.return_value.check_space, 'space')
        steps.attach_mock(check_new_folder, 'check')
        steps.attach_mock(text_copy.return_value.run, 'run')
        for label, listing, saved in (
            ('a listing', Path('listing.tsv'), None),
            ('a save file', batch, '/drive'),
        ):
            with t.subTest(label):
                known_root.reset_mock()
                text_copy.reset_mock()
                steps.mock_calls.clear()

                ret = copy_texts(
                    listing, sentinel.root, sentinel.out, sentinel.say
                )

                t.assertIs(ret, text_copy.return_value.run.return_value)
                known_root.assert_called_once_with(saved, sentinel.root)
                # Only the tests of the folder come between the work on the
                # listing and the new folder.
                t.assertEqual(
                    steps.mock_calls,
                    [
                        call.files(),
                        call.space(),
                        call.check(
                            sentinel.out, known_root.return_value, 'folder'
                        ),
                        call.run(),
                    ],
                )
                drive.assert_called_with(known_root.return_value)
                listed.assert_called_with(listing)
                text_copy.assert_called_once_with(
                    listed.return_value,
                    drive.return_value.__enter__.return_value,
                    sentinel.out,
                    sentinel.say,
                )


class ScanRootTests(TestCase):
    """Unit tests for video_library.lib.scan_root."""

    @patch(f'{SRC}.DriveScan', autospec=True)
    @patch(f'{SRC}.SaveFile', autospec=True)
    def test_writes_the_save_file_of_a_walk(
        t, save_file: Mock, drive_scan: Mock
    ) -> None:
        drive_scan.return_value.skipped = ['skip: link: a']

        ret = scan_root(Path('root'), sentinel.batch)

        t.assertEqual(ret, (save_file.return_value, ['skip: link: a']))
        drive_scan.assert_called_once_with('root')
        save_file.assert_called_once_with(sentinel.batch)
        save_file.return_value.make.assert_called_once_with(
            drive_scan.return_value
        )
