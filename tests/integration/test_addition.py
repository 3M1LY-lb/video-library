import shlex
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from tests.integration.test_show_title import scratch
from tests.integration.test_tidy import film_document, store
from video_library.addition import Addition, AdditionInputs
from video_library.catalog import Catalog
from video_library.cli import main
from video_library.identity import Identity
from video_library.listing import Listing
from video_library.reading import DriveScan

F1 = 'incoming/F1.2001-GRP'
X = 'incoming/X.2001-GRP'
TWIN = '_removed/incoming/f1.2001-grp'
F1_TABLE = (
    '[[rule]]\nmatch = "^incoming/F1\\\\.2001\\\\-GRP/"\n'
    'movie = "f1.2001"\ntmdb = 1001\n'
)
X_TABLE = (
    '[[rule]]\nmatch = "^incoming/X\\\\.2001\\\\-GRP/"\n'
    'movie = "x.2001"\ntmdb = 1002\nlabel = "extended"\n'
)
VIDEO = 'in/f1/x.[1234ABCD].mkv'
HELD = 'movies/film.one.2001/film.one.2001.mkv'
STREAMS_HEADER = (
    'path\tcontainer\tvideo_format\twidth\theight\tbit_depth\t'
    'hdr_format\taudio\n'
)
EMPTY = '\t' * 6
CRC32_HEADER = 'path\tsize\texpected\tactual\tresult\n'
CRC32_ROW = f'{VIDEO}\t1\t1234ABCD\t1234ABCD\tok\n'
README_RULE = (
    "[[rule]]\nmatch = 'notes'\nmovie = 'film.x.2001'\nreadme = true\n"
)


def identity_of(
    place: str, held: list[str], film_folder: str, table: str
) -> Mock:
    """Return an identity double of the arrival at `place`."""
    identity = Mock(spec=Identity)
    identity.place = place
    identity.held = [Mock(spec=['path'], path=path) for path in held]
    identity.film_folder = film_folder
    identity.table = table
    identity.replaced = ''
    return identity


class AdditionTests(TestCase):
    """Integration tests for video_library.addition.Addition."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)
        files = {
            f'{F1}/F1.2001-GRP.mkv': b'f1-video',
            f'{X}/X.2001-GRP.mkv': b'x-video-uhd',
            'movies/x.2001/x.2001.mkv': b'x-video',
            'movies/q.1999/q.1999.mkv': b'q',
            '_removed/movies/x.2001/INFO.yaml': b'old',
            'movies/G.1999/g.1999.mkv': b'g',
            f'{TWIN}/F1.2001-GRP.nfo': b'o',
        }
        for path, data in files.items():
            (t.root / path).parent.mkdir(parents=True, exist_ok=True)
            (t.root / path).write_bytes(data)
        (t.root / F1 / 'link.mkv').symlink_to('F1.2001-GRP.mkv')
        (t.root / 'movies/x.2001/link.mkv').symlink_to('x.2001.mkv')
        scan = DriveScan(str(t.root))
        t.identities = [
            identity_of(F1, [], 'movies/g.1999/f1.2001', F1_TABLE),
            identity_of(X, ['movies/x.2001'], 'movies/x.2001', X_TABLE),
        ]
        t.addition = Addition(
            Listing(scan.lines), t.identities, t.root, AdditionInputs()
        )

    def test_listing(t) -> None:
        folders = (
            TWIN,
            '_removed/movies/x.2001',
            F1,
            X,
            'movies/G.1999',
            'movies/x.2001',
        )
        sizes = [(t.root / path).lstat().st_size for path in folders]

        ret = t.addition.listing

        t.assertEqual(
            ret,
            [
                f'd\t{sizes[0]}\t{TWIN}',
                f'f\t1\t{TWIN}/F1.2001-GRP.nfo',
                f'd\t{sizes[1]}\t_removed/movies/x.2001',
                'f\t3\t_removed/movies/x.2001/INFO.yaml',
                f'd\t{sizes[2]}\t{F1}',
                f'f\t8\t{F1}/F1.2001-GRP.mkv',
                f'd\t{sizes[3]}\t{X}',
                f'f\t11\t{X}/X.2001-GRP.mkv',
                f'd\t{sizes[4]}\tmovies/G.1999',
                'f\t1\tmovies/G.1999/g.1999.mkv',
                f'd\t{sizes[5]}\tmovies/x.2001',
                'f\t7\tmovies/x.2001/x.2001.mkv',
            ],
        )

        for label, path, change in (
            ('stops on a missing file', 'movies/x.2001/x.2001.mkv', unlink),
            ('stops on an added file', 'movies/G.1999/n.mkv', grow),
            ('stops on a changed size', 'movies/G.1999/g.1999.mkv', grow),
            ('stops on a changed kind', 'movies/G.1999/g.1999.mkv', to_folder),
        ):
            with t.subTest(label):
                saved = Listing(DriveScan(str(t.root)).lines)
                change(t.root / path)
                added = Addition(saved, t.identities, t.root, AdditionInputs())

                with t.assertRaises(ValueError) as caught:
                    added.listing

                t.assertEqual(
                    str(caught.exception),
                    f'the save file differs from the drive at {path}; run '
                    'inspect scan or inspect import again',
                )

        with t.subTest('passes a save file without folder rows'):
            (t.root / 'movies/x.2001/sub').mkdir()
            (t.root / 'movies/x.2001/sub/e.mkv').write_bytes(b'e')
            lines = DriveScan(str(t.root)).lines
            saved = Listing([line for line in lines if line.startswith('f')])
            added = Addition(saved, t.identities, t.root, AdditionInputs())

            ret = added.listing

            t.assertIn('f\t1\tmovies/x.2001/sub/e.mkv', ret)

    def test_skipped(t) -> None:
        ret = t.addition.skipped
        t.assertEqual(
            ret,
            [
                f'skip: link: {F1}/link.mkv',
                'skip: link: movies/x.2001/link.mkv',
            ],
        )

    def test_catalog(t) -> None:
        ret = t.addition.catalog

        kept = Catalog(ret).rule('movies/x.2001/x.2001.mkv')
        filed = Catalog(ret).rule(f'{X}/X.2001-GRP.mkv')
        t.assertEqual(
            ret,
            '[[rule]]\nmatch = "^movies/x\\\\.2001/"\naction = "keep"\n'
            '\n[[rule]]\nmatch = "^movies/G\\\\.1999/"\naction = "keep"\n'
            f'\n{F1_TABLE}rest = "remove"\n'
            f'\n{X_TABLE}rest = "remove"\n',
        )
        t.assertEqual(kept.action, 'keep')
        t.assertEqual((filed.movie, filed.label), ('x.2001', 'extended'))

    def test_catalog_file(t) -> None:
        file = t.root / 'own.toml'
        file.write_text('[[rule]]\nmatch = "."\naction = "remove"')
        added = Addition(
            t.addition._save_file,
            t.identities,
            t.root,
            AdditionInputs(catalog=file),
        )

        ret = Catalog(added.catalog)

        kept = ret.rule('movies/x.2001/x.2001.mkv')
        filed = ret.rule(f'{X}/X.2001-GRP.mkv')
        t.assertEqual(kept.action, 'keep')
        t.assertEqual((filed.match.pattern, filed.action), ('.', 'remove'))

    def test_side_variant(t) -> None:
        side = 'movie\N{LATIN SMALL LETTER LONG S}'
        (t.root / side / 'x.2001').mkdir(parents=True)
        (t.root / side / 'x.2001' / 'k.mkv').write_bytes(b'k')
        added = Addition(
            Listing(DriveScan(str(t.root)).lines),
            [identity_of(X, ['movies/x.2001'], 'movies/x.2001', X_TABLE)],
            t.root,
            AdditionInputs(),
        )
        with t.subTest('gives a folder outside the sides no keep rule'):
            ret = added.catalog

            t.assertNotIn(side, ret)
        with t.subTest('reads no file of a folder outside the sides'):
            with t.assertRaises(ValueError) as caught:
                added.read_text(f'{side}/x.2001/k.mkv')

            t.assertEqual(
                str(caught.exception),
                'the add reads no file outside the arrivals and the touched '
                f'folders: {side}/x.2001/k.mkv',
            )

    def test_read_text(t) -> None:
        (t.root / F1 / 'F1.2001-GRP.nfo').write_bytes(b'notes')
        with t.subTest('reads a file of an arrival'):
            ret = t.addition.read_text(f'{F1}/F1.2001-GRP.nfo', 99)

            t.assertEqual(ret, 'notes')
        with t.subTest('reads a file of a touched folder'):
            ret = t.addition.read_text('movies/x.2001/x.2001.mkv')

            t.assertEqual(ret, 'x-video')
        with t.subTest('refuses a link'):
            with t.assertRaises(ValueError) as caught:
                t.addition.read_text(f'{F1}/link.mkv')

            t.assertEqual(
                str(caught.exception),
                f'drive read refused: link: {F1}/link.mkv',
            )
        with t.subTest('refuses a file of an untouched folder'):
            with t.assertRaises(ValueError) as caught:
                t.addition.read_text('movies/q.1999/q.1999.mkv')

            t.assertEqual(
                str(caught.exception),
                'the add reads no file outside the arrivals and the touched '
                'folders: movies/q.1999/q.1999.mkv',
            )
        with t.subTest('refuses a path with a .. part'):
            path = f'{F1}/../../movies/q.1999/q.1999.mkv'

            with t.assertRaises(ValueError) as caught:
                t.addition.read_text(path)

            t.assertEqual(
                str(caught.exception), f'drive read refused: bad path: {path}'
            )


def unlink(path: Path) -> None:
    """Remove the file at `path`."""
    path.unlink()


def grow(path: Path) -> None:
    """Write 2 bytes to the file at `path`."""
    path.write_bytes(b'gg')


def to_folder(path: Path) -> None:
    """Replace the file at `path` with an empty folder."""
    path.unlink()
    path.mkdir()


class AddPlanTests(TestCase):
    """Integration tests for video_library.cli._add_plan, through main."""

    def test_symbol_note(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        base = Path(folder.name)
        arrival = base / 'root/in/Film.X.2001-GRP'
        arrival.mkdir(parents=True)
        (arrival / 'x.mkv').write_bytes(b'x')
        unknown = base / 'root/in/Film.Z.2001-GRP'
        unknown.mkdir()
        (unknown / 'z.mkv').write_bytes(b'z')
        store(
            base / 'cache',
            film_document({'title': 'Film\u221eX', 'year': 2001}),
        )
        with redirect_stdout(StringIO()):
            main(['inspect', 'scan', '--root', f'{base}/root',
                  '--batch', f'{base}/batch.json'])  # fmt: skip

        note = (
            "note: the title 'Film\u221eX' loses \u221e in its name: to set "
            'the words by hand, change the key movie of the rule'
        )
        for label, folders, expected, notes in (
            ('prints the note of a plan', [arrival], 0, [note]),
            (
                'prints no note while another arrival has a question',
                [arrival, unknown],
                1,
                [],
            ),
        ):
            with t.subTest(label):
                with redirect_stdout(StringIO()) as printed:
                    code = main(
                        ['add', '--plan', *map(str, folders),
                         '--batch', f'{base}/batch.json',
                         '--cache', f'{base}/cache', '--out', f'{base}/out']
                    )  # fmt: skip

                found = [
                    line
                    for line in printed.getvalue().splitlines()
                        if line.startswith('note: the title')
                ]  # fmt: skip
                t.assertEqual(code, expected, printed.getvalue())
                t.assertEqual(found, notes)

    def test_web_text_note(t) -> None:
        for label, names, notes in (
            ('no note without a web address', ('notes.txt',), []),
            (
                'names the first of 2 text files',
                ('notes.txt', 'www.b.txt', 'www.a.txt', 'www.c.jpg'),
                [
                    (
                        'note: plan removes 2 text files with a web address '
                        'in their names, such as in/f1/www.a.txt; plan.tsv '
                        'holds the full list'
                    )
                ],
            ),
        ):
            with t.subTest(label):
                base = scratch(t)
                arrival = base / 'root/in/f1'
                arrival.mkdir(parents=True)
                for name in ('x.mkv', *names):
                    (arrival / name).write_bytes(name.encode())
                store(base / 'cache', film_document())
                with redirect_stdout(StringIO()):
                    main(['inspect', 'scan', '--root', f'{base}/root',
                          '--batch', f'{base}/batch.json'])  # fmt: skip

                with redirect_stdout(StringIO()) as printed:
                    code = main(
                        ['add', '--plan', str(arrival), '--id', '1001',
                         '--batch', f'{base}/batch.json',
                         '--cache', f'{base}/cache', '--out', f'{base}/out']
                    )  # fmt: skip

                found = [
                    line
                    for line in printed.getvalue().splitlines()
                        if 'web address' in line
                ]  # fmt: skip
                t.assertEqual(code, 0, printed.getvalue())
                t.assertEqual(found, notes)

    def test_held_info(t) -> None:
        base = scratch(t)
        film = 'movies/film.x.2001'
        info = 'tmdb: 1001\nfiles:\n  film.x.2001.mkv:\n    source: DVD\n'

        # 2 execute steps: check and preflight read the plan that add writes.
        code, printed = add_copy(base, info, {})
        plan = {
            f'--{option}': f'{base}/out/{name}'
            for option, name in (
                ('listing', 'listing.tsv'),
                ('plan', 'plan.tsv'),
                ('catalog', 'catalog.toml'),
            )
        }
        drive = {'--root': f'{base}/root', '--journal': f'{base}/journal'}
        check, checked = run(['check'], plan)
        preflight, tested = run(['preflight'], {**plan, **drive})

        t.assertEqual(code, 0, printed)
        t.assertEqual(check, 0, checked)
        t.assertEqual(preflight, 0, tested)
        t.assertEqual(
            (base / 'out/preview' / film / 'INFO.yaml').read_text(),
            'tmdb: 1001\nfiles:\n  film.x.2001.extended.mkv:\n'
            '    group: GRP\n  film.x.2001.mkv:\n    source: DVD\n',
        )
        t.assertIn(
            f'remove\t{film}/INFO.yaml\t_removed/{film}/INFO.yaml\t\n',
            (base / 'out/plan.tsv').read_text(),
        )

    def test_held_crc32(t) -> None:
        base = scratch(t)
        info = (
            'tmdb: 1001\nfiles:\n  film.x.2001.mkv:\n    source: DVD\n'
            "crc32:\n  film.x.2001.extended.mkv: '0000000A'\n"
        )

        code, printed = add_copy(base, info, {})

        t.assertEqual(code, 1, printed)
        t.assertEqual(
            printed.splitlines()[-1],
            'plan stopped: kept entries cover new files: '
            'film.x.2001.extended.mkv; folder movies/film.x.2001: crc32 '
            'film.x.2001.extended.mkv; take each of these crc32 lines out of '
            'the old file and its copy, then scan the drive again',
        )
        t.assertFalse((base / 'out').exists())

    def test_info_without_entries(t) -> None:
        for info in ('files:\n', 'collection: coll.x\n'):
            with t.subTest(info):
                base = scratch(t)
                catalog = base / 'remove.toml'
                catalog.write_text(
                    "[[rule]]\nmatch = '^in/f1/'\naction = 'remove'\n"
                )
                catalog.chmod(0o600)

                code, printed = add_copy(
                    base, info, {'--catalog': str(catalog)}
                )

                t.assertEqual(code, 1, printed)
                t.assertEqual(
                    printed.splitlines()[-1],
                    'plan stopped: the plan removes '
                    'movies/film.x.2001/INFO.yaml and makes no new INFO.yaml '
                    'there; correct the rules of the --catalog file, so that '
                    'they place a video in that folder',
                )
                t.assertFalse((base / 'out').exists())

    def test_marked_row(t) -> None:
        base = scratch(t)
        arrival = base / 'root/in/f1'
        arrival.mkdir(parents=True)
        (arrival / 'x.mkv').write_bytes(b'x')
        store(base / 'cache', film_document())
        (base / 'streams.tsv').write_text(
            'path\tcontainer\tvideo_format\twidth\theight\tbit_depth\t'
            'hdr_format\taudio\n'
            '\ufeffin/f1/x.mkv\t\t\t\t\t\t\t\n'
        )
        with redirect_stdout(StringIO()):
            main(['inspect', 'scan', '--root', f'{base}/root',
                  '--batch', f'{base}/batch.json'])  # fmt: skip

        with redirect_stdout(StringIO()) as printed:
            code = main(
                ['add', '--plan', str(arrival), '--id', '1001',
                 '--batch', f'{base}/batch.json',
                 '--cache', f'{base}/cache',
                 '--streams', f'{base}/streams.tsv', '--out', f'{base}/out']
            )  # fmt: skip

        t.assertEqual(code, 1, printed.getvalue())
        t.assertEqual(
            printed.getvalue().splitlines()[-1],
            'plan stopped: line 2 of the streams file holds a path that '
            'starts with a byte order mark; save the table again without '
            'the mark, or make it again with inspect streams',
        )
        t.assertFalse((base / 'out').exists())


class AddInputsTests(TestCase):
    """Integration tests for the plan inputs of video_library.cli._add_plan,
    through main."""

    def setUp(t) -> None:
        t.base = scratch(t)
        for path in (VIDEO, 'in/f1/notes.txt', HELD):
            (t.base / 'root' / path).parent.mkdir(parents=True, exist_ok=True)
            (t.base / 'root' / path).write_text(path)
        store(t.base / 'cache', film_document())
        with redirect_stdout(StringIO()):
            main(['inspect', 'scan', '--root', f'{t.base}/root',
                  '--batch', f'{t.base}/batch.json'])  # fmt: skip

    def file(t, name: str, text: str) -> str:
        """Write `text` to the file `name` of the base, which only its
        account can write, and return its path."""
        file = t.base / name
        file.write_text(text)
        file.chmod(0o600)
        return str(file)

    def add(t, out: Path, options: dict[str, str]) -> tuple[int, str]:
        """Run add with `options` into the folder `out`, and return its exit
        code and its output."""
        return run(
            ['add', '--plan', f'{t.base}/root/in/f1', '--id', '1001'],
            {
                '--batch': f'{t.base}/batch.json',
                '--cache': f'{t.base}/cache',
                '--out': str(out),
                **options,
            },
        )

    def test_equal_to_plan(t) -> None:
        no_rows = {
            '--streams': t.file('no-streams.tsv', STREAMS_HEADER),
            '--damage': t.file('no-damage.tsv', ''),
            '--crc32': t.file('no-crc32.tsv', CRC32_HEADER),
            '--verified-on': '2001-02-03',
            '--texts': f'{t.base}/root',
        }
        streams = {
            '--streams': t.file(
                'streams.tsv', f'{STREAMS_HEADER}{VIDEO}\tMatroska{EMPTY}\n'
            )
        }
        damage = {
            '--damage': t.file('damage.tsv', f'{VIDEO}\t1\tpath\tTRUNCATED\n')
        }
        crc32 = {
            '--crc32': t.file('crc32.tsv', f'{CRC32_HEADER}{CRC32_ROW}'),
            '--verified-on': '2001-02-03',
        }
        catalog = {'--catalog': t.file('own.toml', README_RULE)}
        info = 'preview/movies/film.x.2001/INFO.yaml'
        damaged = (info, 'damaged: truncated')
        verified = (info, 'crc32_verified: 2001-02-03')
        readme = ('plan.tsv', 'create\t\tmovies/film.x.2001/README.md\t')
        for name, options, facts in (
            ('damage', damage, [damaged]),
            ('crc32', crc32, [verified]),
            ('catalog', catalog, [readme]),
            (
                'all',
                {**streams, **damage, **crc32, **catalog},
                [damaged, verified, readme],
            ),
        ):
            with t.subTest(name):
                added = t.base / f'{name}-add'
                planned = t.base / f'{name}-plan'

                # 2 execute steps: plan reads the files that add writes.
                code, printed = t.add(added, options)
                plan_code, plan_printed = run(
                    ['plan'],
                    {
                        **no_rows,
                        **options,
                        '--listing': f'{added}/listing.tsv',
                        '--catalog': f'{added}/catalog.toml',
                        '--out': str(planned),
                    },
                )

                t.assertEqual(code, 0, printed)
                t.assertEqual(plan_code, 0, plan_printed)
                files = plan_files(added)
                t.assertEqual(files, plan_files(planned))
                for file, text in facts:
                    t.assertIn(text, files[file])

    def test_unplaced_note(t) -> None:
        note = (
            'note: the plan places no video of the arrival in its film '
            'folder: if the film belongs there, correct the rules of the '
            '--catalog file, then run add again with a new --out\tplace=in/f1'
        )
        remove = t.file(
            'remove.toml', "[[rule]]\nmatch = '^in/f1/'\naction = 'remove'\n"
        )
        for label, options, expected in (
            ('prints the note of a removed film', {'--catalog': remove},
             [note]),
            ('prints no note of a placed film', {}, []),
        ):  # fmt: skip
            with t.subTest(label):
                code, printed = t.add(t.base / f'out{len(options)}', options)

                found = [
                    line
                    for line in printed.splitlines()
                        if 'places no video' in line
                ]  # fmt: skip
                t.assertEqual(code, 0, printed)
                t.assertEqual(found, expected)

    def test_stops(t) -> None:
        crc32 = f'{CRC32_HEADER}{CRC32_ROW}'
        rule = "[[rule]]\nmatch = 'notes'\n"
        for label, options, expected in (
            (
                'a damage row of a library file',
                {
                    '--damage': t.file(
                        'damage.tsv', f'{HELD}\t1\tpath\tsuspect\n'
                    )
                },
                (
                    'the damage file names a path that is not a file of an '
                    f'arrival: {HELD}'
                ),
            ),
            (
                'a crc32 file without a date',
                {'--crc32': t.file('crc32.tsv', crc32)},
                (
                    '--crc32 stands without --verified-on; add --verified-on '
                    '<date of the CRC32 test>'
                ),
            ),
            (
                'a key above the tables of the catalog',
                {'--catalog': t.file('key.toml', 'rest = "remove"\n')},
                (
                    "unknown top-level key in the catalog: 'rest'; the top "
                    'level takes only [[rule]], [[ruling]] and [[collection]] '
                    'tables'
                ),
            ),
            (
                'a rule for another film folder',
                {
                    '--catalog': t.file(
                        'other.toml',
                        f"{rule}movie = 'film.one.2001'\nreadme = true\n",
                    )
                },
                (
                    'the plan makes a file outside the film folders of the '
                    'arrivals: movies/film.one.2001/README.md; give its rule '
                    'in the --catalog file the movie and any collection and '
                    'order of its arrival'
                ),
            ),
            (
                'a rule without the collection of an ordered film',
                {
                    '--custom-collection': 'coll.x',
                    '--order': '020.0',
                    '--catalog': t.file('plain.toml', README_RULE),
                },
                (
                    'the plan makes a file outside the film folders of the '
                    'arrivals: movies/film.x.2001/README.md; give its rule in '
                    'the --catalog file the movie and any collection and '
                    'order of its arrival'
                ),
            ),
            (
                'a rule with a path in the key language',
                {
                    '--catalog': t.file(
                        'language.toml', f"{rule}language = 'en/../ja'\n"
                    )
                },
                (
                    "bad language in the rule 'notes': 'en/../ja'; write a "
                    'language code of 2 or 3 lowercase letters that is no '
                    'role, such as ja'
                ),
            ),
            (
                'a match with a repetition that is too large',
                {
                    '--catalog': t.file(
                        'large.toml',
                        f"[[rule]]\nmatch = 'a{{{'9' * 20}}}'\n",
                    )
                },
                (
                    f"bad match in the rule 'a{{{'9' * 20}}}': the repetition "
                    'number is too large; write a smaller number'
                ),
            ),
            (
                'a ruling with a number in options',
                {
                    '--catalog': t.file(
                        'options.toml', "[[ruling]]\nid = 'r1'\noptions = 5\n"
                    )
                },
                "bad options in the ruling 'r1': 5; a list of texts",
            ),
            (
                'a rule that deletes',
                {
                    '--catalog': t.file(
                        'delete.toml', f"{rule}action = 'delete'\n"
                    )
                },
                (
                    'add deletes nothing, and the plan deletes '
                    'in/f1/notes.txt; give its rule in the --catalog file the '
                    'action remove'
                ),
            ),
            (
                'a rule with a path in other that check refuses',
                {
                    '--catalog': t.file(
                        'path.toml',
                        f"{rule}action = 'remove'\n"
                        "[[rule]]\nmatch = '^in/f1/'\n"
                        "other = 'movies/film.x.2001/\ufffe'\n",
                    )
                },
                (
                    'the plan gives a file a path that check refuses: '
                    'movies/film.x.2001/\\ufffe/x.1234abcd.mkv; correct its '
                    'rule in the --catalog file'
                ),
            ),
            (
                'a rule for the place of another folder in _removed',
                {
                    '--catalog': t.file(
                        'twin.toml',
                        f"{rule}action = 'remove'\n"
                        "[[rule]]\nmatch = '^in/f1/'\n"
                        "other = '_removed/movies/film.y.2001'\n",
                    )
                },
                (
                    'the plan removes a file to the place of another folder: '
                    '_removed/movies/film.y.2001/x.1234abcd.mkv; give its '
                    'rule in the --catalog file the action remove in place of '
                    'other'
                ),
            ),
        ):
            with t.subTest(label):
                code, printed = t.add(t.base / 'out', options)

                t.assertEqual(code, 1, printed)
                t.assertEqual(
                    printed.splitlines()[-1], f'plan stopped: {expected}'
                )
                t.assertFalse((t.base / 'out').exists())


def add_copy(
    base: Path, info: str, options: dict[str, str]
) -> tuple[int, str]:
    """Run add with a label and `options` for an arrival whose film folder
    holds the INFO.yaml text `info`, and return its exit code and its
    output."""
    film = 'movies/film.x.2001'
    for path, text in (
        ('in/f1/Film.X.2001.1080p-GRP.mkv', 'new'),
        (f'{film}/film.x.2001.mkv', 'old'),
        (f'{film}/INFO.yaml', info),
    ):
        (base / 'root' / path).parent.mkdir(parents=True, exist_ok=True)
        (base / 'root' / path).write_text(text)
    store(base / 'cache', film_document())
    with redirect_stdout(StringIO()):
        main(['inspect', 'scan', '--root', f'{base}/root',
              '--batch', f'{base}/batch.json'])  # fmt: skip
    return run(
        ['add', '--plan', f'{base}/root/in/f1', '--id', '1001'],
        {
            '--label': 'extended',
            '--batch': f'{base}/batch.json',
            '--cache': f'{base}/cache',
            '--out': f'{base}/out',
            **options,
        },
    )


def run(words: list[str], options: dict[str, str]) -> tuple[int, str]:
    """Run the command `words` with `options`, and return its exit code and
    its output."""
    pairs = [word for option in options.items() for word in option]
    with redirect_stdout(StringIO()) as printed:
        code = main([*words, *pairs])
    return code, printed.getvalue()


def plan_files(folder: Path) -> dict[str, str]:
    """Return the text of each file of the plan folder `folder` by its path,
    without the 2 inputs that only add writes."""
    return {
        str(path.relative_to(folder)): path.read_text()
        for path in folder.rglob('*')
            if path.is_file()
            and path.name not in ('listing.tsv', 'catalog.toml')
    }  # fmt: skip


class NextCommandsTests(TestCase):
    """Integration tests for video_library.cli._next_commands, through
    main: add prints the commands, and check, preflight and the dry apply
    run them as printed, with a journal in place of `<journal>`."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test__next_commands(t) -> None:
        root = t.base / 'root'
        (root / 'in/f1').mkdir(parents=True)
        (root / 'in/f1/x.mkv').write_bytes(b'x')
        store(t.base / 'cache', film_document())
        with redirect_stdout(StringIO()):
            main(['inspect', 'scan', '--root', str(root),
                  '--batch', f'{t.base}/batch.json'])  # fmt: skip
        add = ['add', '--plan', f'{root}/in/f1', '--id', '1001',
               '--batch', f'{t.base}/batch.json',
               '--cache', f'{t.base}/cache']  # fmt: skip
        journal = f'{t.base}/plan.journal'

        with t.subTest('check, preflight and the dry apply run the lines'):
            # 2 execute steps: the second runs the lines that add prints.
            with redirect_stdout(StringIO()) as printed:
                codes = [main([*add, '--out', f'{t.base}/out'])]
                lines = [
                    line
                    for line in printed.getvalue().splitlines()
                        if line.startswith('video-library ')
                ]  # fmt: skip
                commands = [
                    [word.replace('<journal>', journal) for word in words]
                    for words in map(shlex.split, lines)
                ]
                codes += [main(words[1:]) for words in commands]

            t.assertEqual(
                [words[1] for words in commands],
                ['check', 'preflight', 'apply'],
                printed.getvalue(),
            )
            t.assertEqual(codes, [0, 0, 0, 0], printed.getvalue())
            t.assertNotIn('--real', '\n'.join(lines))

        for label, out in (
            (
                'prints the note for an --out with a no-break space',
                f'{t.base}/o\xa0ut',
            ),
            (
                'prints the note for an --out with a backslash',
                f'{t.base}/o\\x',
            ),
        ):
            with t.subTest(label):
                with redirect_stdout(StringIO()) as printed:
                    code = main([*add, '--out', out])

                t.assertEqual(code, 0, printed.getvalue())
                t.assertEqual(
                    printed.getvalue().splitlines()[-1],
                    'note: --out or the root holds a backslash or a hidden '
                    'character: add prints no next command',
                )
