"""Integration tests for video_library.show_title: the name that the
commands give a show folder, with a save file and a TMDb cache on disk."""

import tomllib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from typing import Any
from unittest import TestCase

from tests.integration.test_extras import Held, plan_and_check
from tests.integration.test_tidy import show_document, store, write_save_file
from video_library.cli import main

HAND_WAY = (
    'write the rule of the show by hand, with another show name that Kodi '
    'reads whole and without the word sample, so that the folder and its '
    'episode files take that name, then pin that name with '
    "'lookup pin --kind tv --name <show> --id 1001'"
)
# The start and the last fields of the question of each show, by its title.
SAMPLE = (
    'question: check refuses the word sample in the library name of the show'
)
SAMPLE_FIELDS = 'title=Tale Sample\tname=tale.sample'
CUT = 'question: Kodi does not read the library name of the show whole'
CUT_FIELDS = 'title=Show 3D\tname=show.3d\treads=show'
UNDATED = (
    'question: the cache holds no year of the show, and Kodi takes the last '
    'word of its library name for the year: look up the show and hand over an '
    "answer that holds its year with 'lookup take', or "
)
UNDATED_FIELDS = (
    'title=Some Show 2021\tname=some.show.2021\treads=some show\tyear=2021'
)


def show(ident: int, title: str, year: int | None) -> dict[str, Any]:
    """Return the cache entry of the show `ident`; without a year for
    None."""
    document = show_document()
    facts = {**document['facts'], 'title': title, 'year': year}
    if year is None:
        del facts['year']
    page = f'https://www.themoviedb.org/tv/{ident}'
    return {**document, 'id': ident, 'pages': [page], 'facts': facts}


def write_library(
    base: Path,
    folders: list[str],
    shows: list[dict[str, Any]],
    *,
    own_names: bool = False,
) -> None:
    """Write below `base` the save file of a library with 1 episode in each
    show folder of `folders`, and the cache entries `shows`. The episode has
    the name of its folder with `own_names`, or else the name `x`."""
    entries = [
        entry
        for folder in folders
        for entry in (
            ('d', f'shows/{folder}'),
            ('d', f'shows/{folder}/s01'),
            (
                'f',
                f'shows/{folder}/s01/{folder if own_names else "x"}.s01e01.mkv',
            ),
        )
    ]
    write_save_file(base / 'lib.json', base / 'drive', entries)
    for document in shows:
        store(base / 'cache', document)


def pin(base: Path, name: str, ident: int, kind: str = 'tv') -> None:
    """Pin the name `name` of `kind` to the TMDb id `ident` in the cache of
    `base`."""
    with redirect_stdout(StringIO()):
        main(
            ['lookup', 'pin', '--kind', kind, '--name', name,
             '--id', str(ident), '--cache', f'{base}/cache']
        )  # fmt: skip


def tidied(base: Path, folder: str) -> str:
    """Return the show name that tidy gives the show folder `folder` of the
    library of `base`, or its printed text without a catalog."""
    out = Path(mkdtemp(dir=base)) / 'tidy'
    with redirect_stdout(StringIO()) as printed:
        main(
            ['tidy', f'shows/{folder}', '--batch', f'{base}/lib.json',
             '--cache', f'{base}/cache', '--out', str(out)]
        )  # fmt: skip
    catalog = out / 'catalog.toml'
    if not catalog.exists():
        return printed.getvalue()
    # The last rule is the show rule of the folder.
    return tomllib.loads(catalog.read_text())['rule'][-1]['show']


def scratch(t: TestCase) -> Path:
    """Return a new folder that `t` removes at its end."""
    folder = TemporaryDirectory()
    t.addCleanup(folder.cleanup)
    return Path(folder.name)


def identified(base: Path, arrival: str, *flags: str) -> str:
    """Return the show name that identify gives the arrival folder `arrival`
    beside the library of `base`, or its question lines without a rule."""
    folder = base / 'drive' / 'in' / arrival
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'x.s02e01.mkv').write_bytes(b'x')
    with redirect_stdout(StringIO()) as printed:
        main(
            ['identify', str(folder), '--type', 'series',
             '--batch', f'{base}/lib.json', '--cache', f'{base}/cache',
             *flags]
        )  # fmt: skip
    records, _, table = printed.getvalue().partition('\n\n')
    if table:
        return tomllib.loads(table)['rule'][0]['show']
    return '\n'.join(
        line
        for line in records.splitlines()
            if line.startswith(('question:', 'new'))
    )  # fmt: skip


class ShowTitleTests(TestCase):
    """Integration tests for video_library.show_title.ShowTitle: both
    commands name a show on 1 library."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def test_name(t) -> None:
        show_x = show(1001, 'Show X', 2001)
        for label, folders, shows, arrival, name in (
            (
                'a plain folder of the show',
                ['show.x'],
                [show_x],
                'Show.X.2001.S02',
                'show.x',
            ),
            (
                'a folder of another show with a year',
                ['show.x.2001', 'show.x.2011'],
                [show_x, show(1002, 'Show X', 2011)],
                'Show.X.2001.S02',
                'show.x.2001',
            ),
            (
                'a title that ends in a year word',
                ['show.1999.2001'],
                [show(1003, 'Show 1999', 2001)],
                'Show.1999.2001.S02',
                'show.1999.2001',
            ),
            (
                'a title with a symbol between 2 words',
                ['show.x'],
                [show(1001, 'Show\u221eX', 2001)],
                'Show.X.2001.S02',
                'show.x',
            ),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()
                write_library(base, folders, shows)

                ret = (identified(base, arrival), tidied(base, name))

                t.assertEqual(ret, (name, name))

        with t.subTest('a pinned show without a year in the cache'):
            base = t.base / 'pinned'
            base.mkdir()
            write_library(
                base,
                ['show.x.2001', 'show.x.2011'],
                [show(1001, 'Show X', None)],
            )
            pin(base, 'show.x', 1001)

            ret = (
                identified(base, 'Show.X.2001.S02'),
                tidied(base, 'show.x.2001'),
            )

            t.assertEqual(ret, ('show.x.2001', 'show.x.2001'))


class IdentityShowTests(TestCase):
    """Integration tests for the show questions of
    video_library.identity.Identity."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def test__show_hand_name(t) -> None:
        with t.subTest('joins the folder with a name by hand'):
            base = t.base / 'hand'
            base.mkdir()
            write_library(
                base,
                ['tale.specimen'],
                [show(1001, 'Tale Sample', 2001)],
                own_names=True,
            )
            pin(base, 'tale.specimen', 1001)

            ret = identified(base, 'Tale.Sample.S02')

            t.assertEqual(ret, 'tale.specimen')

        with t.subTest('asks for the year between 2 names by hand'):
            base = t.base / 'years'
            base.mkdir()
            names = ['tale.specimen.2001', 'tale.specimen.2011']
            write_library(
                base,
                names,
                [show(1001, 'Tale Sample', None)],
                own_names=True,
            )
            for name in names:
                pin(base, name, 1001)

            # Two cycles, because the remedy changes the arrival.
            question = identified(base, 'Tale.Sample.S02')

            text = (
                'question: the library holds the show at another name: give '
                'the arrival name the year of the folder\tpath=shows/'
            )
            t.assertEqual(
                question, '\n'.join(f'{text}{name}' for name in names)
            )

            ret = identified(base, 'Tale.Sample.2011.S02', '--id', '1001')

            t.assertEqual(ret, 'tale.specimen.2011')

    def test__hand_question(t) -> None:
        for title, year, arrival, start, fields in (
            ('Tale Sample', 2001, 'Tale.Sample', f'{SAMPLE}: ', SAMPLE_FIELDS),
            ('Show 3D', 2001, 'Show.3D', f'{CUT}: ', CUT_FIELDS),
            (
                'Some Show 2021',
                None,
                'Some.Show.2021',
                UNDATED,
                UNDATED_FIELDS,
            ),
        ):
            with t.subTest('asks for the name of an arrival', title=title):
                base = t.base / arrival
                base.mkdir()
                write_library(base, ['show.x'], [show(1001, title, year)])

                ret = identified(base, f'{arrival}.S02', '--id', '1001')

                t.assertEqual(
                    ret.splitlines()[1:], [f'{start}{HAND_WAY}\t{fields}']
                )

    def test__held_show_question(t) -> None:
        for folder in ('Tale Sample (2001)', 'tale.sample'):
            with t.subTest('asks what tidy asks', folder=folder):
                base = t.base / folder
                base.mkdir()
                write_library(
                    base, [folder], [show(1001, 'Tale Sample', 2001)]
                )

                ret = identified(base, 'Tale.Sample.S02')

                t.assertEqual(
                    ret,
                    f'{SAMPLE}: {HAND_WAY}\tpath=shows/{folder}\t'
                    f'{SAMPLE_FIELDS}',
                )
                t.assertIn(f'{ret}\n', tidied(base, folder))

        with t.subTest('asks for the merge of 2 folders first'):
            base = t.base / 'merge'
            base.mkdir()
            write_library(
                base,
                ['tale.sample', 'tale.sample.2001'],
                [show(1001, 'Tale Sample', 2001)],
            )

            ret = identified(base, 'Tale.Sample.S02')

            t.assertEqual(
                ret,
                'question: the library holds the show at another name: merge '
                'its 2 folders by hand\tpath=shows/tale.sample.2001',
            )

    def test_hand_note(t) -> None:
        held = show(1001, 'Tale Sample', 2001)
        held['facts']['original_title'] = 'Tale Specimen'
        write_library(
            t.base,
            ['tale.specimen', 'show.x'],
            [held, show(1002, 'Show X', 2001)],
            own_names=True,
        )
        note = (
            'note: the show keeps the name tale.specimen by hand, because the '
            'show cannot take the library name of the database title '
            "'Tale Sample'"
        )
        for arrival, expected in (
            ('Tale.Sample.S02', [note]),
            ('Show.X.S02', []),
        ):
            with t.subTest(arrival):
                folder = t.base / 'drive' / 'in' / arrival
                folder.mkdir(parents=True)
                (folder / 'x.s02e01.mkv').write_bytes(b'x')
                with redirect_stdout(StringIO()) as printed:
                    ret = main(
                        ['identify', str(folder), '--type', 'series',
                         '--batch', f'{t.base}/lib.json',
                         '--cache', f'{t.base}/cache']
                    )  # fmt: skip

                notes = [
                    line
                    for line in printed.getvalue().splitlines()
                        if line.startswith('note:')
                ]  # fmt: skip
                t.assertEqual((ret, notes), (0, expected))

    def test__show_questions(t) -> None:
        shows = [show(1001, 'Show X', 2001)]
        for label, folder in (
            ('a folder with a year', 'show.x.2001'),
            ('a folder that is no slug', 'Show X (2001)'),
        ):
            with t.subTest(label):
                base = t.base / label.replace(' ', '-')
                base.mkdir()
                write_library(base, [folder], shows)

                # Two cycles, because the remedy changes the library: identify
                # asks for the tidy, and takes the name that tidy gives.
                question = identified(base, 'Show.X.2001.S02')
                name = tidied(base, folder)

                t.assertEqual(
                    question,
                    'question: the library holds the show at another name: '
                    'run tidy on it first'
                    f'\tpath=shows/{folder}',
                )
                t.assertEqual(name, 'show.x')

                write_library(base, [name], shows)
                ret = identified(base, 'Show.X.2001.S02')

                t.assertEqual(ret, 'show.x')

        with t.subTest('2 folders of 1 show'):
            base = t.base / 'merge'
            base.mkdir()
            write_library(base, ['show.x', 'show.x.2001'], shows)

            # Two cycles, because the remedy changes the library.
            question = identified(base, 'Show.X.2001.S02')

            t.assertEqual(
                question,
                'question: the library holds the show at another name: merge '
                'its 2 folders by hand\tpath=shows/show.x.2001',
            )

            write_library(base, ['show.x'], shows)
            ret = identified(base, 'Show.X.2001.S02')

            t.assertEqual(ret, 'show.x')

        with t.subTest('a show without a year at a name with a year'):
            base = t.base / 'no-year'
            base.mkdir()
            write_library(
                base,
                ['show.x.2001', 'show.x.2011'],
                [show(1001, 'Show X', None)],
            )
            pin(base, 'show.x', 1001)

            # Two cycles, because the remedy changes the arrival.
            question = identified(base, 'Show.X.S02', '--id', '1001')

            text = (
                'question: the library holds the show at another name: give '
                'the arrival name the year of the folder\tpath=shows/show.x.'
            )
            names = (tidied(base, 'show.x.2001'), tidied(base, 'show.x.2011'))
            t.assertEqual(question, f'{text}2001\n{text}2011')
            t.assertEqual(names, ('show.x.2001', 'show.x.2011'))

            ret = identified(base, 'Show.X.2001.S02', '--id', '1001')

            t.assertEqual(ret, 'show.x.2001')

        for label, held, name in (
            ('a plain folder of the show', 1001, 'show.x'),
            ('a plain folder of another show', 1002, 'show.x.2001'),
        ):
            with t.subTest(label):
                base = t.base / f'plain-{held}'
                base.mkdir()
                write_library(
                    base, ['show.x'], [*shows, show(1002, 'Show X', 2011)]
                )

                # Two cycles, because the remedy changes the cache.
                question = identified(base, 'Show.X.2001.S02')

                t.assertEqual(
                    question,
                    'question: the cache does not tell the show of a folder '
                    'of this name: lookup pin --kind tv --name show.x --id '
                    '1001 for this show (for another show, its id), then '
                    '--id 1001'
                    '\tpath=shows/show.x',
                )

                pin(base, 'show.x', held)
                ret = (
                    identified(base, 'Show.X.2001.S02', '--id', '1001'),
                    tidied(base, 'show.x'),
                )

                t.assertEqual(ret, (name, 'show.x'))

        with t.subTest('a folder whose name can end in the year or not'):
            base = t.base / 'year-word'
            base.mkdir()
            shows_1999 = [show(1003, 'Show 1999', 2001)]
            write_library(base, ['show.1999'], shows_1999)

            # Two cycles, because the remedy changes the library.
            question = identified(base, 'Show.1999.2001.S02')
            name = tidied(base, 'show.1999')

            t.assertEqual(
                question,
                'question: the library holds the show at another name: run '
                'tidy on it first\tpath=shows/show.1999',
            )
            t.assertEqual(name, 'show.1999.2001')

            write_library(base, ['show.1999.2001'], shows_1999)
            ret = identified(base, 'Show.1999.2001.S02')

            t.assertEqual(ret, 'show.1999.2001')

        with t.subTest('an arrival whose name can end in the year or not'):
            base = t.base / 'year-arrival'
            base.mkdir()
            shows_1999 = [show(1003, 'Show 1999', 2001)]
            write_library(base, ['show.y'], shows_1999)

            # Two cycles, because the second show changes the cache.
            ret = identified(base, 'Show.1999.S02')

            t.assertEqual(ret, 'show.1999.2001')

            write_library(
                base, ['show.y'], [*shows_1999, show(1004, 'Show', 1999)]
            )
            question = identified(base, 'Show.1999.S02')

            t.assertEqual(question, 'question: 2 cache entries: --id <id>')

        with t.subTest('a year word with a show for each reading'):
            base = t.base / 'both'
            base.mkdir()
            write_library(
                base,
                ['show.1999'],
                [show(1003, 'Show 1999', 2001), show(1004, 'Show', 1999)],
            )

            ret = (
                identified(base, 'Show.1999.2001.S02'),
                tidied(base, 'show.1999'),
            )

            text = (
                'question: the year word of a folder does not tell its show: '
                'lookup pin --kind tv --name show --id 1004, or lookup pin '
                '--kind tv --name show.1999 --id 1003'
            )
            line = f'{text}\tpath=shows/show.1999'
            t.assertEqual(ret, (line, f'{line}\n'))

        with t.subTest('a pin of the name before a year word'):
            base = t.base / 'year-pin'
            base.mkdir()
            write_library(base, ['show.1999'], [show(1003, 'Show 1999', 2001)])
            pin(base, 'show', 1003)

            # Two cycles, because the remedy changes the cache.
            question = identified(base, 'Show.1999.2001.S02')

            t.assertEqual(
                question,
                'question: the cache does not tell the show of a folder of '
                'this name: lookup pin --kind tv --name show.1999 --id 1003 '
                'for this show (for another show, its id), then --id 1003'
                '\tpath=shows/show.1999',
            )

            pin(base, 'show.1999', 1003)
            ret = tidied(base, 'show.1999')

            t.assertEqual(ret, 'show.1999.2001')

        with t.subTest('a show without a year at a title with a year word'):
            base = t.base / 'title-without-year'
            base.mkdir()
            write_library(base, ['show.2001'], [show(1007, 'Show 2001', None)])

            for ret in (
                tidied(base, 'show.2001'),
                identified(base, 'Show.2001.S02'),
                identified(base, 'Show.2001.S02', '--id', '1007'),
                identified(base, 'Show.2001.2001.S02', '--id', '1007'),
            ):
                t.assertIn(UNDATED, ret)
                t.assertIn('\tpath=shows/show.2001\t', ret)

        with t.subTest('a second year word on the folder of such a show'):
            base = t.base / 'second-year-word'
            base.mkdir()
            write_library(
                base, ['show.2001.2001'], [show(1007, 'Show 2001', None)]
            )

            asked = identified(base, 'Show.2001.S02', '--id', '1007')
            pin(base, 'show.2001.2001', 1007)
            for ret in (asked, tidied(base, 'show.2001.2001')):
                t.assertIn(UNDATED, ret)
                t.assertIn('\tpath=shows/show.2001.2001\t', ret)

        with t.subTest('such a title that holds a season word'):
            base = t.base / 'season-title-without-year'
            base.mkdir()
            write_library(
                base, ['agents.s5.2004'], [show(1009, 'Agents S5 2004', None)]
            )

            ret = identified(base, 'Agents.S5.2004.S01')

            t.assertIn('\tname=agents.s5.2004\t', ret)

        with t.subTest('a pin of the words to a show of another year'):
            base = t.base / 'words-pin'
            base.mkdir()
            write_library(
                base,
                ['show', 'show.2001'],
                [
                    show(1007, 'Show 2001', 2000),
                    show(1008, 'Show', 2011),
                    show(1009, 'Show', 2001),
                ],
            )
            pin(base, 'show', 1008)

            ret = (
                tidied(base, 'show.2001'),
                identified(base, 'Show.2001.S02'),
            )

            stop = (
                'pin tv:show holds id 1008 of year 2011, not 2001; remove '
                "the pin with 'lookup pin --kind tv --name show --remove'"
            )
            asked = (
                'question: the name or the cache stops: fix what the stop '
                f'names\tstop={stop}'
            )
            t.assertEqual(ret, (f'tidy stopped: {stop}\n', asked))

        for label, entry, asked in (
            (
                'without a year',
                show(1009, 'Show', None),
                'the year word of a folder does not tell its show: ',
            ),
            (
                'that does not load',
                show(1009, 'Show', 2001) | {'facts': {}},
                'the cache holds no single show',
            ),
        ):
            with t.subTest(f'an entry of the words {label}'):
                base = t.base / label.replace(' ', '-')
                base.mkdir()
                write_library(
                    base,
                    ['show.2001'],
                    [show(1007, 'Show 2001', 2000), entry],
                )

                ret = tidied(base, 'show.2001')

                t.assertIn(f'question: {asked}', ret)

        with t.subTest('a title that holds a season word'):
            base = t.base / 'season-title'
            base.mkdir()
            write_library(
                base,
                ['show.y'],
                [
                    show(1008, 'Agents', 1999),
                    show(1009, 'Agents S5', 2004),
                    show(1010, 'Show 10x10', 2004),
                ],
            )
            two = 'question: 2 cache entries: --id <id>'

            ret = {
                name: identified(base, name)
                for name in (
                    'Agents.S5',
                    'Agents.S5.S01',
                    'Agents.S5.2004.S01',
                    'Show 10x10 (2004)',
                )
            }

            t.assertEqual(
                ret,
                {
                    'Agents.S5': two,
                    'Agents.S5.S01': two,
                    'Agents.S5.2004.S01': 'agents.s5',
                    'Show 10x10 (2004)': 'show.10x10',
                },
            )

        with t.subTest('the records of a title that holds a season word'):
            base = t.base / 'season-records'
            base.mkdir()
            write_library(
                base,
                ['show', 'show.10x10'],
                [show(1008, 'Show', 1999), show(1010, 'Show 10x10', 2004)],
            )
            arrival = base / 'drive' / 'in' / 'Show 10x10 (2004)'
            arrival.mkdir(parents=True)
            with redirect_stdout(StringIO()) as printed:
                main(
                    ['identify', str(arrival), '--type', 'series',
                     '--batch', f'{base}/lib.json', '--cache', f'{base}/cache']
                )  # fmt: skip

            t.assertIn('\ttitle=Show 10x10\t', printed.getvalue())
            t.assertIn('\tpath=shows/show.10x10\t', printed.getvalue())
            t.assertNotIn('\tpath=shows/show\t', printed.getvalue())

        with t.subTest('a show of the year beside an expired show'):
            base = t.base / 'expired'
            base.mkdir()
            old = show(1007, 'Show 2001', 2000) | {
                'fetched': '2001-01-01T00:00:00Z'
            }
            write_library(base, ['show.y'], [show(1009, 'Show', 2001), old])

            question = identified(base, 'Show.2001.S02')

            t.assertEqual(
                question,
                'question: no cache entry: lookup take --answer <file> or '
                '--id <id>',
            )

        with t.subTest('a folder of 1 of 2 shows of 1 year'):
            base = t.base / 'same-year'
            base.mkdir()
            write_library(
                base, ['show.x.2001'], [*shows, show(1005, 'Show X', 2001)]
            )

            # Two cycles, because the remedy changes the cache.
            question = identified(base, 'Show.X.2001.S02', '--id', '1005')

            t.assertEqual(
                question,
                'question: the cache does not tell the show of a folder of '
                'this name: lookup pin --kind tv --name show.x --id 1005 '
                'for this show (for another show, its id), then --id 1005'
                '\tpath=shows/show.x.2001',
            )

            pin(base, 'show.x', 1001)
            question = identified(base, 'Show.X.2001.S02', '--id', '1005')

            t.assertEqual(
                question,
                'question: another show holds the folder of this name: write '
                'the rule by hand\tpath=shows/show.x.2001',
            )

        with t.subTest('a cache title without a letter or digit'):
            base = t.base / 'empty'
            base.mkdir()
            entry = show(1006, 'あ', 2001)
            entry['facts']['original_title'] = 'Show X'
            write_library(base, ['show.x'], [entry])

            question = identified(base, 'Show.X.2001.S02')

            t.assertEqual(
                question,
                'question: no letter or digit in the cache title: write the '
                'rule by hand',
            )

        with t.subTest('the folder of another show without a year'):
            base = t.base / 'taken'
            base.mkdir()
            write_library(base, ['show.x'], [show(1001, 'Show X', None)])
            pin(base, 'show.x', 1002)

            question = identified(base, 'Show.X.S02', '--id', '1001')

            t.assertEqual(
                question,
                'question: another show holds the folder of this name: write '
                'the rule by hand\tpath=shows/show.x',
            )


class CheckShowTests(TestCase):
    """Integration tests for the show names of
    video_library.check.PlanCheck."""

    def setUp(t) -> None:
        t.base = scratch(t)
        t.listing = t.base / 'listing.tsv'
        t.plan = t.base / 'plan.tsv'

    def checked(t, *flags: str) -> str:
        """Return the printed text of check on the plan."""
        with redirect_stdout(StringIO()) as printed:
            main(
                ['check', '--listing', str(t.listing), '--plan', str(t.plan),
                 *flags]
            )  # fmt: skip
        return printed.getvalue()

    def test__show_name_problems(t) -> None:
        t.listing.write_text('f\t1\tin/x.mkv\n')
        for name, reading in (
            ('some.show.1080p', "'some show'"),
            ('show.3d.2001', "'show' 2001"),
            ('some.show', ''),
            ('some.show.2021', ''),
        ):
            with t.subTest(name):
                path = f'shows/{name}/{name}.s01e01.mkv'
                t.plan.write_text(f'move\tin/x.mkv\t{path}\t\n')

                ret = t.checked()

                if reading:
                    line = f'Kodi reads {reading} from shows/{name}\n'
                    t.assertEqual(ret.count(line), 1, ret)
                else:
                    t.assertNotIn('Kodi reads', ret)

        with t.subTest('refuses a long name by its size alone'):
            path = f'shows/{"x" * 252}.1080p/x.s01e01.mkv'
            t.plan.write_text(f'move\tin/x.mkv\t{path}\t\n')

            ret = t.checked()

            line = f'new path holds a name of 258 bytes: {path}; '
            t.assertEqual(ret.count(line), 1, ret)
            t.assertNotIn('Kodi reads', ret)

        name = 'some.show.1080p'
        held = f'shows/{name}/{name}.s01e01.mkv'
        t.plan.write_text(
            f'move\tin/x.mkv\tshows/{name}/{name}.s01e02.mkv\t\n'
        )
        with t.subTest('passes a folder of the library'):
            write_save_file(
                t.base / 'lib.json',
                t.base / 'drive',
                [('d', f'shows/{name}'), ('f', held)],
            )

            ret = t.checked('--library', f'{t.base}/lib.json')

            t.assertNotIn('Kodi reads', ret)

        with t.subTest('passes a folder of the listing'):
            t.listing.write_text(f'f\t1\tin/x.mkv\nf\t1\t{held}\n')

            ret = t.checked()

            t.assertNotIn('Kodi reads', ret)


class TidyShowTests(TestCase):
    """Integration tests for the show name of video_library.tidy.Tidy."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def test_question(t) -> None:
        for title, year, folder, start, fields in (
            (
                'Tale Sample',
                2001,
                'Tale Sample (2001)',
                f'{SAMPLE}: ',
                SAMPLE_FIELDS,
            ),
            ('Show 3D', 2001, 'show.3d', f'{CUT}: ', CUT_FIELDS),
            (
                'Some Show 2021',
                None,
                'some.show.2021',
                UNDATED,
                UNDATED_FIELDS,
            ),
        ):
            with t.subTest('asks at the library name', title=title):
                base = t.base / folder
                base.mkdir()
                write_library(base, [folder], [show(1001, title, year)])

                ret = tidied(base, folder)

                t.assertEqual(
                    ret.splitlines()[0],
                    f'{start}{HAND_WAY}\tpath=shows/{folder}\t{fields}',
                )

        for folder, own_names, fault in (
            ('Tale Specimen', True, 'it is not dotted words of a-z and 0-9'),
            ('tale.1080p', True, 'Kodi does not read it whole'),
            ('other.sample', True, 'check refuses the word sample in it'),
            ('show.x', True, 'it is the library name of another show'),
            (
                'tale.specimen.1999',
                True,
                'its year word is not the year of the show',
            ),
            (
                'tale.specimen',
                False,
                'no episode file name starts with it and an episode code',
            ),
        ):
            with t.subTest('names the fault of a name by hand', folder=folder):
                base = t.base / f'fault-{folder}'
                base.mkdir()
                write_library(
                    base,
                    [folder],
                    [
                        show(1001, 'Tale Sample', 2001),
                        show(1002, 'Show X', 2011),
                    ],
                    own_names=own_names,
                )
                pin(base, folder, 1001)

                ret = tidied(base, folder)

                t.assertEqual(
                    ret.splitlines()[0],
                    f'{SAMPLE}; tidy does not keep the folder name, because '
                    f'{fault}: {HAND_WAY}\tpath=shows/{folder}\t'
                    f'{SAMPLE_FIELDS}',
                )

    def test_held_label_with_sample(t) -> None:
        video = 'show.x.s01e01.pilot.one.sample.3d.hsbs.mkv'
        path = f'shows/show.x/{video}'
        write_save_file(
            t.base / 'lib.json',
            t.base / 'drive',
            [('d', 'shows/show.x'), ('f', path)],
        )
        store(t.base / 'cache', show(1001, 'Show X', 2001))
        out = t.base / 'tidy'
        with redirect_stdout(StringIO()):
            ret = main(
                ['tidy', 'shows/show.x', '--batch', f'{t.base}/lib.json',
                 '--cache', f'{t.base}/cache', '--out', str(out)]
            )  # fmt: skip
        inputs = {
            'listing': out / 'listing.tsv',
            'catalog': out / 'catalog.toml',
            'texts': t.base / 'texts',
        } | {
            key: out / f'no-{key}.tsv'
            for key in ('streams', 'damage', 'crc32')
        }
        inputs['texts'].mkdir()

        rows, _, code = plan_and_check(
            inputs, t.base, Held('shows/show.x', video, '')
        )

        t.assertEqual((ret, code), (0, 0))
        t.assertIn('label = "sample.3d.hsbs"', inputs['catalog'].read_text())
        t.assertEqual(
            [row for row in rows if row[0] == 'keep'], [['keep', path, path]]
        )

    def test_title_notes(t) -> None:
        write_library(
            t.base,
            ['tale.specimen'],
            [show(1001, 'Tale Sample', 2001)],
            own_names=True,
        )
        pin(t.base, 'tale.specimen', 1001)

        with redirect_stdout(StringIO()) as printed:
            ret = main(
                ['tidy', 'shows/tale.specimen', '--batch',
                 f'{t.base}/lib.json', '--cache', f'{t.base}/cache',
                 '--out', f'{t.base}/tidy']
            )  # fmt: skip

        t.assertEqual(ret, 0)
        t.assertIn(
            '\nnote: the show keeps the name tale.specimen by hand, because '
            'the show cannot take the library name of the database title '
            "'Tale Sample'"
            '\n',
            printed.getvalue(),
        )

    def test__show(t) -> None:
        with t.subTest('takes the year of the folder name'):
            base = t.base / 'folder-year'
            base.mkdir()
            write_library(
                base,
                ['show.x.2001', 'show.x.2011'],
                [show(1001, 'Show X', None)],
            )
            pin(base, 'show.x', 1001)

            ret = tidied(base, 'show.x.2001')

            t.assertEqual(ret, 'show.x.2001')

        with t.subTest('keeps the year of a folder name with a pin'):
            base = t.base / 'whole-pin'
            base.mkdir()
            write_library(
                base, ['show.x', 'show.x.2001'], [show(1001, 'Show X', None)]
            )
            pin(base, 'show.x.2001', 1001)

            ret = tidied(base, 'show.x.2001')

            t.assertEqual(ret, 'show.x.2001')

        for title, name in (
            ('Tale Sample', 'tale.specimen'),
            ('Show 3D', 'show'),
        ):
            with t.subTest('keeps a name by hand', title=title):
                base = t.base / name
                base.mkdir()
                write_library(
                    base, [name], [show(1001, title, 2001)], own_names=True
                )
                pin(base, name, 1001)

                ret = tidied(base, name)

                t.assertEqual(ret, name)

        with t.subTest('asks for a show with an expired entry'):
            base = t.base / 'expired'
            base.mkdir()
            old = show(1004, 'Show', 1999) | {
                'fetched': '2001-01-01T00:00:00Z'
            }
            write_library(
                base, ['show.1999'], [show(1003, 'Show 1999', 2001), old]
            )

            ret = tidied(base, 'show.1999')

            t.assertIn('question: the cache holds no single show', ret)

        with t.subTest('reads back a title that ends in a year word'):
            base = t.base / 'title-year'
            base.mkdir()
            write_library(
                base, ['show.1999.2001'], [show(1003, 'Show 1999', 2001)]
            )

            ret = tidied(base, 'show.1999.2001')

            t.assertEqual(ret, 'show.1999.2001')
