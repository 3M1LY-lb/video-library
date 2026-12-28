"""CLI tests for the ways out that the printed lines name: each test runs
the printed command as it reads, then the first command again."""

import json
import re
import shlex
from pathlib import Path
from shutil import rmtree
from subprocess import CompletedProcess
from tempfile import mkdtemp
from typing import Any
from unittest import TestCase

from tests.cli.test_cli import run
from tests.integration.test_folder_name import write_library as write_titles
from tests.integration.test_keep_split import rule
from tests.integration.test_lib import listed_inputs
from tests.integration.test_show_title import scratch, show, write_library
from tests.integration.test_tidy import (
    STREAM_HEADER,
    film_document,
    old_info,
    store,
    write_save_file,
)
from tests.integration.text_copies import list_copies

_PIN = re.compile(r'lookup pin(?: --[a-z]+(?: [\w<][\w.<>-]*)?)+')


def pins(printed: str) -> list[str]:
    """Return each `lookup pin` command of the text `printed`."""
    return _PIN.findall(printed)


class WaysOutTests(TestCase):
    """CLI tests for the ways out of video-library identify, tidy and plan."""

    def setUp(t) -> None:
        t.base = scratch(t)

    def enter(t, command: str) -> CompletedProcess[str]:
        """Run the printed command `command` on the cache of the test."""
        return run(*command.split(), '--cache', f'{t.base}/cache')

    def identify(
        t, arrival: str, *flags: str, videos: tuple[str, ...] = ('v.mkv',)
    ) -> CompletedProcess[str]:
        """Run identify on the arrival folder `arrival` with `videos`."""
        folder = t.base / 'drive' / 'in' / arrival
        folder.mkdir(parents=True, exist_ok=True)
        for video in videos:
            (folder / video).write_bytes(b'x')
        return run(
            'identify', str(folder), *flags, '--batch', f'{t.base}/lib.json',
            '--cache', f'{t.base}/cache',
        )  # fmt: skip

    def tidy(t, folder: str, *flags: str) -> CompletedProcess[str]:
        """Run tidy with `flags` on the show folder `folder` into a new
        folder."""
        out = Path(mkdtemp(dir=t.base)) / 'tidy'
        return run(
            'tidy', f'shows/{folder}', '--batch', f'{t.base}/lib.json',
            '--cache', f'{t.base}/cache', '--out', str(out), *flags,
        )  # fmt: skip

    def tidy_film(t, folder: str) -> CompletedProcess[str]:
        """Run tidy on the film folder `folder` into a new folder."""
        out = Path(mkdtemp(dir=t.base)) / 'tidy'
        return run(
            'tidy', f'movies/{folder}', '--batch', f'{t.base}/lib.json',
            '--cache', f'{t.base}/cache', '--out', str(out),
        )  # fmt: skip

    def assert_settled(t, ret: CompletedProcess[str]) -> None:
        """Assert that a command passes without a question."""
        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        t.assertNotIn('question:', ret.stdout)

    def plan(
        t, name: str, files: dict[str, str], catalog: str, missing: str = ''
    ) -> CompletedProcess[str]:
        """Run plan on the listed `files`, each with its text, into the
        folder `name`. The file `missing` has no text copy."""
        base = t.base / name
        base.mkdir()
        inputs = listed_inputs(base, files, list(files), catalog)
        list_copies(inputs['listing'], inputs['texts'])
        if missing:
            (inputs['texts'] / missing).unlink()
        tables = ('listing', 'streams', 'damage', 'crc32', 'texts', 'catalog')
        options = [
            part
            for key in tables
            for part in (f'--{key}', str(inputs[key]))
        ]  # fmt: skip
        return run(
            'plan', *options,
            '--verified-on', '2001-02-03', '--out', f'{base}/plan',
        )  # fmt: skip

    def test_plan_readme(t) -> None:
        show = "show = 'show.y'\nregular_seasons = 1\n"
        film = "movie = 'film.y.2001'\n"
        in_collection = f"{film}collection = 'c'\n"
        for name, old, video, keys, notes, new in (
            ('show', 'shows/show.x', 'show.x.s01e01.mkv', show, show,
             'shows/show.y'),
            ('kept-show', 'shows/show.y', 'show.y.s01e01.mkv', show, show,
             'shows/show.y'),
            ('film', 'movies/film.x', 'film.x.mkv', film, film,
             'movies/film.y.2001'),
            # The catalog refuses readme for a collection alone, so the rule
            # of the release notes names the folder by other.
            ('collection', 'movies/b', 'film.x/film.x.mkv', in_collection,
             "other = 'movies/c'\n", 'movies/c'),
            ('collection-film', 'movies/c/film.x', 'film.x.mkv',
             in_collection, in_collection, 'movies/c/film.y.2001'),
        ):  # fmt: skip
            readme = f'{old}/README.md'
            files = {
                f'{old}/{video}': '',
                readme: 'Old text\n',
                'New/notes.txt': 'New text\n',
            }
            join = f'{notes}readme = true\n'
            catalog = (
                f"[[rule]]\nmatch = '^{old}/'\n{keys}\n"
                f"[[rule]]\nmatch = '^New/'\n{join}\n"
            )
            with t.subTest(name, way='none'):
                ret = t.plan(f'{name}-none', files, catalog)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertIn(
                    f"creates; give {readme} a rule with action = 'remove', "
                    'or a copy of the rule of the new file with readme = '
                    'true, which joins both texts, above each rule that fits '
                    'it\n',
                    ret.stdout,
                )
            joined = f'# New\n\nNew text\n\n# {Path(old).name}\n\nOld text\n'
            for way, first, text in (
                ('remove', "action = 'remove'\n", 'New text\n'),
                ('join', join, joined),
            ):
                with t.subTest(name, way=way):
                    rule = f"[[rule]]\nmatch = '^{readme}$'\n{first}\n"

                    ret = t.plan(f'{name}-{way}', files, rule + catalog)

                    t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
                    preview = t.base / f'{name}-{way}/plan/preview'
                    t.assertEqual(
                        (preview / new / 'README.md').read_text(), text
                    )

    def test_plan_shared_readme(t) -> None:
        film = "movie = '{}.2001'\ncollection = 'c'\n"
        show = "show = 'x'\nregular_seasons = 1\n"
        remove, keep = "action = 'remove'\n", "action = 'keep'\n"
        join = 'readme = true\n'
        in_c = f"other = 'movies/c'\n{join}"
        notes = {'New/notes.txt': 'New text\n'}
        in_a = {'movies/a/f1/f1.mkv': '', 'movies/a/README.md': 'Text 1\n'}
        in_b = {'movies/b/f2/f2.mkv': '', 'movies/b/README.md': 'Text 2\n'}
        held = {'movies/c/f1/f1.mkv': '', 'movies/c/README.md': 'Text 1\n'}
        kept = {'shows/x/x.s01e01.mkv': '', 'shows/x/README.md': 'Text\n'}
        copies = {
            'movies/c/f1.2001/f1.mkv': '',
            'movies/c/f1.2001/README.md': 'Text 1\n',
            'movies/c/f1.hd/f1.mkv': '',
            'movies/c/f1.hd/README.md': 'Text 2\n',
        }
        rule_a = rule('^movies/a/', film.format('f1'))
        rule_b = rule('^movies/b/', film.format('f2'))
        rule_c = rule('^movies/c/', film.format('f1'))
        keep_x = rule('^shows/x/README.md$', keep)
        apart = (
            'give each of these files but 1 a rule with action = '
            "'remove', or with action = 'keep' when its old path is not the "
            'new path, above each rule that fits it'
        )
        for name, files, catalog, line, ways in (
            ('2-old-files-and-notes', in_a | in_b | notes,
             rule_a + rule_b + rule('^New/', in_c),
             ('new path used 3 times: movies/c/README.md; movies/a/README.md '
              "by rule '^movies/a/' and movies/b/README.md by rule "
              "'^movies/b/' and the new file that plan creates; give each of "
              "these old files a rule with action = 'remove', or a copy of "
              'the rule of the new file with readme = true, which joins all '
              'texts, above each rule that fits it'),
             {'remove': rule('^movies/[ab]/README.md$', remove),
              'join': rule('^movies/[ab]/README.md$', in_c),
              'remove-and-join': rule('^movies/a/README.md$', remove)
              + rule('^movies/b/README.md$', in_c)}),
            ('kept-file-and-notes', kept | notes,
             keep_x + rule('^shows/', show) + rule('^New/', show + join),
             ('new path used 2 times: shows/x/README.md; shows/x/README.md '
              "kept by rule '^shows/x/README.md$' and the new file that plan "
              "creates; give shows/x/README.md a rule with action = 'remove', "
              'or a copy of the rule of the new file with readme = true, '
              'which joins both texts, above each rule that fits it'),
             {'remove': rule('^shows/x/README.md$', remove),
              'join': rule('^shows/x/README.md$', show + join)}),
            ('2-collections', in_a | in_b, rule_a + rule_b,
             ('new path used 2 times: movies/c/README.md; movies/a/README.md '
              "by rule '^movies/a/' and movies/b/README.md by rule "
              f"'^movies/b/'; {apart}"),
             {'remove': rule('^movies/b/README.md$', remove),
              'keep': rule('^movies/b/README.md$', keep)}),
            ('a-collection-into-another', held | in_b, rule_c + rule_b,
             ('new path used 2 times: movies/c/README.md; movies/b/README.md '
              "by rule '^movies/b/' and movies/c/README.md kept by rule "
              f"'^movies/c/'; {apart}"),
             {'remove': rule('^movies/b/README.md$', remove),
              'keep': rule('^movies/b/README.md$', keep),
              'remove-the-file-at-the-path':
              rule('^movies/c/README.md$', remove)}),
            ('2-copies-of-a-collection-film', copies,
             rule('^movies/c/f1.2001/', film.format('f1'))
             + rule('^movies/c/f1.hd/',
                    f"{film.format('f1')}label = 'extended'\n"),
             ('new path used 2 times: movies/c/f1.2001/README.md; '
              'movies/c/f1.2001/README.md kept by rule '
              "'^movies/c/f1.2001/' and movies/c/f1.hd/README.md by rule "
              "'^movies/c/f1.hd/'; give each of these files but 1 a rule "
              "with action = 'remove' above each rule that fits it"),
             {'remove': rule('^movies/c/f1.hd/README.md$', remove),
              'remove-the-file-at-the-path':
              rule('^movies/c/f1.2001/README.md$', remove)}),
        ):  # fmt: skip
            with t.subTest(name, way='none'):
                ret = t.plan(f'{name}-none', files, catalog)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertEqual(ret.stdout, f'plan stopped: {line}\n')

            for way, first in ways.items():
                with t.subTest(name, way=way):
                    base = t.base / f'{name}-{way}'

                    planned = t.plan(base.name, files, first + catalog)
                    ret = run(
                        'check', '--listing', f'{base}/listing.tsv',
                        '--plan', f'{base}/plan/plan.tsv',
                        '--catalog', f'{base}/catalog.toml',
                    )  # fmt: skip

                    t.assertEqual(
                        (planned.returncode, ret.returncode),
                        (0, 0),
                        planned.stdout + ret.stdout,
                    )

    def test_plan_shared_image(t) -> None:
        keys = "show = 'x'\nregular_seasons = 2\n"
        posters = [f'in/Season {number}/poster.jpg' for number in (1, 2)]
        files = dict.fromkeys(
            ['in/Season 1/X.S01E01.mkv', 'in/Season 2/X.S02E01.mkv', *posters],
            '',
        )
        catalog = rule('^in/', keys)

        ret = t.plan('none', files, catalog)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            f'plan stopped: new path used 2 times: shows/x/poster.jpg; '
            f"{posters[0]} by rule '^in/' and {posters[1]} by rule '^in/'; "
            "give each of these files but 1 a rule with action = 'remove' "
            'above each rule that fits it\n',
        )
        for poster in posters:
            with t.subTest(poster):
                remove = rule(f'^{poster}$', "action = 'remove'\n")
                t.assert_plan_passes(poster[3:11], files, remove + catalog)

        with t.subTest('a kept image in another case'):
            kept = 'shows/x/Poster.jpg'
            files = dict.fromkeys(
                ['shows/x/x.s01e01.mkv', kept, 'in/poster.jpg'], ''
            )

            ret = t.plan('case', files, rule('^(in|shows)/', keys))

            t.assertEqual(ret.returncode, 1, ret.stderr)
            t.assertEqual(
                ret.stdout,
                'plan stopped: new path used 2 times: shows/x/poster.jpg; '
                "in/poster.jpg by rule '^(in|shows)/' and shows/x/Poster.jpg "
                "by rule '^(in|shows)/'\n",
            )

    def test_plan_left_readme(t) -> None:
        folder = 'movies/tale/film.one.2001'
        readme = f'{folder}/README.md'
        files = {f'{folder}/film.one.2001.mkv': '', readme: 'Old text\n'}
        film = "movie = 'film.one.2001'\n"
        catalog = rule('^movies/', film)

        ret = t.plan('none', files, catalog)

        t.assertEqual(ret.returncode, 1, ret.stderr)
        t.assertEqual(
            ret.stdout,
            'plan stopped: README.md that does not follow its film, because '
            'its rule has no collection, or because its folder is a sub '
            f'folder of a single film: {readme}; give each a rule with '
            "action = 'remove', or a rule with the movie of its film and "
            'readme = true, above each rule that fits it\n',
        )
        for name, keys in (
            ('remove', "action = 'remove'\n"),
            ('readme', f'{film}readme = true\n'),
        ):
            with t.subTest(name):
                first = rule(f'^{readme}$', keys)
                t.assert_plan_passes(name, files, first + catalog)

    def assert_plan_passes(
        t, name: str, files: dict[str, str], catalog: str
    ) -> None:
        """Assert that plan and check pass on the listed `files`."""
        base = t.base / name

        planned = t.plan(name, files, catalog)
        ret = run(
            'check', '--listing', f'{base}/listing.tsv',
            '--plan', f'{base}/plan/plan.tsv',
            '--catalog', f'{base}/catalog.toml',
        )  # fmt: skip

        t.assertEqual(
            (planned.returncode, ret.returncode),
            (0, 0),
            planned.stdout + ret.stdout,
        )

    def test_plan_joined_readme_copy(t) -> None:
        readme = 'shows/x/README.md'
        files = {
            'shows/x/x.s01e01.mkv': '',
            readme: 'Old text\n',
            'New/notes.txt': 'New text\n',
        }
        show = "show = 'x'\nregular_seasons = 1\n"
        join = f'{show}readme = true\n'
        catalog = (
            rule(f'^{readme}$', join)
            + rule('^shows/', show)
            + rule('^New/', join)
        )

        # Two cycles, because the way out adds the copy.
        stopped = t.plan('stopped', files, catalog, missing=readme)

        t.assertEqual(
            (stopped.returncode, stopped.stdout),
            (
                1,
                (
                    f'plan stopped: no file {readme}, or no text copy of it: '
                    'copy the file from the drive to that path below the '
                    'folder of --texts, or scan the drive again when it does '
                    'not hold the file\n'
                ),
            ),
        )

        ret = t.plan('settled', files, catalog)

        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)

    def test_identify_pin(t) -> None:
        shows = [show(7, 'Show X', 2001), show(8, 'Show X', 2011)]
        write_library(t.base, ['show.x'], shows)
        arrival = ('Show.X.2001', '--type', 'series')

        # Two cycles, because the printed command changes the cache.
        asked = t.identify(*arrival)
        [command] = pins(asked.stdout)
        typed = t.enter(command)

        t.assertEqual(typed.returncode, 0, typed.stdout + typed.stderr)

        ret = t.identify(*arrival)

        t.assert_settled(ret)

    def test_identify_season(t) -> None:
        write_library(t.base, ['show.y'], [show(7, 'Show X', 2001)])
        videos = ('x.s05e01.mkv', 'x.s05e02.mkv')
        for name in ('Show.X.S05.1080p-GRP', 'Show X (Season 5)'):
            with t.subTest(name):
                ret = t.identify(name, '--type', 'series', videos=videos)

                t.assert_settled(ret)

    def test_identify_videos(t) -> None:
        write_library(t.base, ['show.y'], [show(7, 'Show X', 2001)])
        for label, videos in (
            ('videos with a code', ('x.s05e01.mkv', 'x.s05e02.mkv')),
            ('videos without a code', ('a.mkv', 'b.mkv')),
        ):
            with t.subTest(label):
                name = label.replace(' ', '-')
                arrival = f'Show.X.S05.{name}'

                # Two cycles, because the printed flag changes the command.
                asked = t.identify(arrival, videos=videos)
                [flag] = re.findall(
                    r'videos in the folder: .*(--type \w+)', asked.stdout
                )
                ret = t.identify(arrival, *flag.split(), videos=videos)

                t.assert_settled(ret)

    def assert_film_way(
        t,
        folders: list[str],
        way: str,
        *flags: str,
        joins: bool = False,
        facts: dict[str, Any] | None = None,
    ) -> None:
        """Assert that identify asks for the step `way` on a library of
        `folders`, with `--label` too unless the copy `joins` a folder, and
        that add then writes no plan. The cache holds the film of `facts`."""
        t.write_films(folders, [film_document(facts)])
        labelled = ('--label', 'extended', *flags)

        # Two cycles, because the label changes the command.
        asked = t.identify('Film.X.2001', *flags)
        ret = t.identify('Film.X.2001', *labelled)

        t.assertIn(way, asked.stdout)
        if joins:
            t.assert_settled(ret)
            return
        t.assertIn(way, ret.stdout)
        t.assertNotIn('--label <word>', asked.stdout + ret.stdout)

        added = t.add('Film.X.2001', *labelled)

        t.assertEqual(added.returncode, 1, added.stdout + added.stderr)
        t.assertIn('1 arrival with a question; no plan', added.stdout)
        t.assertFalse(Path(added.args[-1]).exists())

    def write_films(
        t, folders: list[str], films: list[dict[str, Any]]
    ) -> None:
        """Write a library of `folders` with the cache entries `films`, and
        the video of each folder on the drive, which `add` reads."""
        write_titles(t.base, folders, films)
        rmtree(t.base / 'drive' / 'movies', ignore_errors=True)
        for name in folders:
            folder = t.base / 'drive' / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'x.s01e01.mkv').write_bytes(b'x')

    def assert_film_settled(
        t,
        folders: list[str],
        *flags: str,
        facts: dict[str, Any] | None = None,
    ) -> None:
        """Assert that a label settles the film of `facts` on a library of
        `folders`, that identify asks for it, and that add then writes the
        plan."""
        t.write_films(folders, [film_document(facts)])

        # Two cycles, because the label changes the command.
        asked = t.identify('Film.X.2001', *flags)
        ret = t.add('Film.X.2001', '--label', 'extended', *flags)

        t.assertIn('holds the title: --label <word>\t', asked.stdout)
        t.assert_settled(ret)
        t.assertTrue(Path(ret.args[-1]).exists())

    def add(t, arrival: str, *flags: str) -> CompletedProcess[str]:
        """Run add on the arrival folder `arrival` into a new folder."""
        out = Path(mkdtemp(dir=t.base)) / 'plan'
        return run(
            'add', '--plan', f'{t.base}/drive/in/{arrival}', *flags,
            '--batch', f'{t.base}/lib.json', '--cache', f'{t.base}/cache',
            '--out', str(out),
        )  # fmt: skip

    def test_identify_film_tidy(t) -> None:
        t.assert_film_way(
            ['movies/Film X (2001)'], 'another name: run tidy on it first\t'
        )

        ret = t.tidy_film('Film X (2001)')

        t.assert_settled(ret)
        t.assert_film_settled(['movies/film.x.2001'])

    def test_identify_film_merge(t) -> None:
        t.assert_film_way(
            ['movies/Film X (2001)', 'movies/film.x.2001'],
            'another name: merge its 2 folders by hand\t',
            joins=True,
        )
        t.assert_film_way(
            ['movies/Film X (2001)', 'movies/Film.X.2001'],
            'another name: merge its 2 folders by hand\t',
        )
        t.assert_film_settled(['movies/film.x.2001'])

    def test_identify_film_collection_merge(t) -> None:
        t.assert_film_way(
            ['movies/c/Film X (2001)', 'movies/c/film.x.2001'],
            'another name: merge its 2 folders by hand\tpath=movies/c/Film X',
        )
        t.assert_film_settled(
            ['movies/c/film.x.2001'], '--custom-collection', 'c'
        )

    def test_identify_film_collection(t) -> None:
        for folder, flags in (
            ('movies/c/film.x.2001', ()),
            ('movies/c/010.0.film.x.2001', ('--order', '010.0')),
        ):
            with t.subTest(folder):
                t.assert_film_way(
                    [folder],
                    'in a collection: give the --custom-collection of its '
                    'path, and the --order where its name has one\t',
                )
                t.assert_film_settled(
                    [folder], '--custom-collection', 'c', *flags
                )

    def test_identify_film_collection_name(t) -> None:
        t.assert_film_way(
            ['movies/My C/film.x.2001'],
            'in a collection: rename the collection folder by hand to dotted '
            'words of a-z and 0-9\t',
        )
        t.assert_film_settled(
            ['movies/my.c/film.x.2001'], '--custom-collection', 'my.c'
        )

    def test_identify_film_rename(t) -> None:
        way = 'another name: rename its folder by hand to film.x.2001\t'
        for label, folders, renamed, flags in (
            (
                'a folder of a collection',
                ['movies/c/Film X (2001)'],
                ['movies/c/film.x.2001'],
                ('--custom-collection', 'c'),
            ),
            (
                'a folder of 2 videos',
                ['movies/Film X (2001)', 'movies/Film X (2001)/cd1'],
                ['movies/film.x.2001', 'movies/film.x.2001/cd1'],
                (),
            ),
            (
                'a name of another letter case',
                ['movies/Film.X.2001'],
                ['movies/film.x.2001'],
                (),
            ),
        ):
            with t.subTest(label):
                t.assert_film_way(folders, way)
                t.assert_film_settled(renamed, *flags)

        with t.subTest('a year that the cache lacks'):
            ident = ('--id', '1001')
            facts = {'title': 'Film X'}
            t.assert_film_way(
                ['movies/Film X (2001)'], way, *ident, facts=facts
            )
            t.assert_film_settled(['movies/film.x.2001'], *ident, facts=facts)

    def test_identify_film_names(t) -> None:
        facts = {'title': 'Film X', 'original_title': 'Film Y', 'year': 2001}
        t.enter('lookup pin --kind film --name old.name --id 1001')
        for name in ('Film.X.2001.1080p', 'film.y.2001', 'old.name.2001'):
            with t.subTest(name):
                t.assert_film_way(
                    [f'movies/{name}'],
                    f'another name: run tidy on it first\tpath=movies/{name}\t',
                    facts=facts,
                )

                ret = t.tidy_film(name)

                t.assert_settled(ret)
                t.assert_film_settled(['movies/film.x.2001'], facts=facts)

    def test_identify_film_year_word(t) -> None:
        films = [film_document({'title': 'Film 2049', 'year': 2001})]
        arrival = ('Film.2049.2001', '--label', 'extended')
        for name in ('film.2049', 'Film.2049.1080p'):
            with t.subTest(name):
                t.write_films([f'movies/{name}'], films)

                asked = t.identify(*arrival)
                refused = t.add(*arrival)

                t.assertIn(
                    'another name: rename its folder by hand to '
                    f'film.2049.2001\tpath=movies/{name}\t',
                    asked.stdout,
                )
                t.assertIn(
                    '1 arrival with a question; no plan', refused.stdout
                )

        t.write_films(['movies/film.2049.2001'], films)
        ret = t.add(*arrival)

        t.assert_settled(ret)

    def test_identify_film_year_word_without_a_year(t) -> None:
        films = [film_document({'title': 'Film 2049'})]
        t.write_films(['movies/film.2049'], films)
        flags = ('--id', '1001', '--label', 'extended')

        # Two cycles, because the remedy changes the arrival.
        asked = t.identify('Film.2049.2001', *flags)
        refused = t.add('Film.2049.2001', *flags)

        t.assertIn(
            'question: the library holds the film at another name: leave the '
            'year out of the arrival name\tpath=movies/film.2049\t',
            asked.stdout,
        )
        t.assertIn('1 arrival with a question; no plan', refused.stdout)

        t.identify('Film.2049')
        ret = t.add('Film.2049', *flags)

        t.assert_settled(ret)
        t.assertTrue(Path(ret.args[-1]).exists())

    def test_identify_film_year_word_of_another_name(t) -> None:
        films = [
            film_document({'title': 'Film X', 'original_title': 'Old 2049'})
        ]
        t.write_films(['movies/old.2049'], films)

        # Two cycles, because the remedy changes the library.
        asked = t.identify('Film.X')

        t.assertEqual(
            re.findall('question: .*: (.*)\tpath=', asked.stdout),
            ['rename its folder by hand to film.x'],
        )

        t.write_films(['movies/film.x'], films)
        ret = t.identify('Film.X', '--label', 'extended')

        t.assert_settled(ret)

    def test_identify_film_year_word_of_its_year(t) -> None:
        films = [film_document({'title': 'Film 2049', 'year': 2049})]
        t.write_films(['movies/film.2049'], films)
        arrival = ('Film.2049.2049', '--label', 'extended')

        # Two cycles, because the remedy changes the library.
        asked = t.identify(*arrival)
        refused = t.add(*arrival)

        t.assertIn(
            'question: the library holds the film at another name: rename '
            'its folder by hand to film.2049.2049\tpath=movies/film.2049\t',
            asked.stdout,
        )
        t.assertIn('1 arrival with a question; no plan', refused.stdout)

        t.write_films(['movies/film.2049.2049'], films)
        ret = t.add(*arrival)

        t.assert_settled(ret)

    def test_identify_film_pinned_name(t) -> None:
        films = [film_document({'title': 'Film X', 'year': 2001})]
        t.write_films(['movies/old.name.2002'], films)
        t.enter('lookup pin --kind film --name old.name --id 1001')
        arrival = ('Film.X.2001', '--label', 'extended')

        # Two cycles, because the remedy changes the library.
        asked = t.identify(*arrival)
        refused = t.add(*arrival)

        t.assertIn(
            'another name: rename its folder by hand to film.x.2001\t'
            'path=movies/old.name.2002\t',
            asked.stdout,
        )
        t.assertIn('1 arrival with a question; no plan', refused.stdout)

        t.write_films(['movies/film.x.2001'], films)
        ret = t.add(*arrival)

        t.assert_settled(ret)

    def test_identify_film_pinned_whole_name(t) -> None:
        t.enter('lookup pin --kind film --name old.name.2001 --id 1001')
        t.assert_film_way(
            ['movies/old.name.2001'],
            'question: the library holds the film at another name: run tidy '
            'on it first\tpath=movies/old.name.2001\t',
        )

        ret = t.tidy_film('old.name.2001')

        t.assert_settled(ret)
        t.assert_film_settled(['movies/film.x.2001'])

    def test_identify_film_article(t) -> None:
        for title, arrival, name, pinned in (
            ('The Film X', 'The.Film.X.2001', 'film.x.2001', 'film.x.2001'),
            ('Film X', 'Film.X.2001', 'the.film.x.2001', 'the.film.x.2001'),
            (
                'The Film X',
                'The.Film.X.2001',
                'Film X, The (2001)',
                'film.x.the.2001',
            ),
            (
                'Film X',
                'Film.X.2001',
                'Film X, The (2001)',
                'film.x.the.2001',
            ),
        ):
            for ident, step in (('1001', 'run tidy on it first'), ('9', '')):
                with t.subTest(name, ident=ident):
                    (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)
                    t.write_films(
                        [f'movies/{name}'],
                        [film_document({'title': title, 'year': 2001})],
                    )

                    # Two cycles, because the printed command changes the
                    # cache.
                    asked = t.identify(arrival)
                    refused = t.add(arrival, '--label', 'extended')

                    t.assertEqual(
                        re.findall('question: .*', asked.stdout),
                        [
                            (
                                'question: only an article tells a folder from '
                                'this title: lookup pin --kind film --name '
                                f'{pinned} --id 1001 for the same title (for '
                                'another title, its id), then --id 1001\t'
                                f'path=movies/{name}'
                            )
                        ],
                    )
                    t.assertNotIn('\nnew\t', asked.stdout)
                    t.assertIn(
                        '1 arrival with a question; no plan', refused.stdout
                    )

                    [command] = pins(asked.stdout)
                    t.enter(command.replace('--id 1001', f'--id {ident}'))
                    ret = t.identify(arrival)

                    t.assertEqual(
                        re.findall('question: .*: (.*)\tpath=', ret.stdout),
                        [step] if step else [],
                    )

    def test_identify_film_without_an_entry(t) -> None:
        t.write_films(['movies/film.y.2001'], [])

        ret = t.identify('Film.X.2001')

        t.assertEqual(
            re.findall('question: .*', ret.stdout),
            [
                (
                    'question: no cache entry: lookup take --answer <file> or '
                    '--id <id>'
                )
            ],
        )

    def test_identify_film_final_letter(t) -> None:
        t.write_films(
            ['movies/plan.2001'],
            [film_document({'title': 'Plan A', 'year': 2001})],
        )

        ret = t.identify('Plan.A.2001')

        t.assert_settled(ret)

    def test_identify_show_article(t) -> None:
        arrival = ('The.Show.X.S02', '--type', 'series')
        for ident, step in (('7', 'run tidy on it first'), ('9', '')):
            with t.subTest(ident):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)
                write_library(
                    t.base, ['show.x'], [show(7, 'The Show X', 2001)]
                )

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                refused = t.add(*arrival)

                t.assertEqual(
                    re.findall('question: .*', asked.stdout),
                    [
                        (
                            'question: only an article tells a folder from this '
                            'title: lookup pin --kind tv --name show.x --id 7 for '
                            'the same title (for another title, its id), then '
                            '--id 7\tpath=shows/show.x'
                        )
                    ],
                )
                t.assertNotIn('\nnew\t', asked.stdout)
                t.assertIn(
                    '1 arrival with a question; no plan', refused.stdout
                )

                [command] = pins(asked.stdout)
                t.enter(command.replace('--id 7', f'--id {ident}'))
                ret = t.identify(*arrival)

                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout),
                    [step] if step else [],
                )

    def test_identify_film_joined(t) -> None:
        facts = {'title': 'Word$Word', 'year': 2001}
        arrival = ('Word.Word.2001', '--label', 'extended')
        for name in ('wordword.2001', 'Wordword'):
            with t.subTest(name):
                t.write_films([f'movies/{name}'], [film_document(facts)])

                # Two cycles, because the remedy changes the library.
                asked = t.identify(*arrival)
                refused = t.add(*arrival)
                tidied = t.tidy_film(name)

                t.assertIn(
                    f'another name: run tidy on it first\tpath=movies/{name}\t',
                    asked.stdout,
                )
                t.assertIn(
                    '1 arrival with a question; no plan', refused.stdout
                )
                t.assertFalse(Path(refused.args[-1]).exists())
                t.assert_settled(tidied)

                t.write_films(
                    ['movies/word.word.2001'], [film_document(facts)]
                )
                ret = t.add(*arrival)

                t.assert_settled(ret)

    def test_identify_show_joined(t) -> None:
        shows = [show(7, 'Word$Word', 2001)]
        write_library(t.base, ['wordword'], shows)
        arrival = ('Word.Word.S02', '--type', 'series')

        # Two cycles, because the remedy changes the library.
        asked = t.identify(*arrival)
        tidied = t.tidy('wordword')

        t.assertIn(
            'another name: run tidy on it first\tpath=shows/wordword',
            asked.stdout,
        )
        t.assert_settled(tidied)

        write_library(t.base, ['word.word'], shows)
        ret = t.identify(*arrival)

        t.assert_settled(ret)

    def test_joined_name_of_2_films(t) -> None:
        films = [
            film_document({'title': 'Word Word', 'year': 2001}, 1001),
            film_document({'title': 'Wor Dword', 'year': 2001}, 1002),
        ]
        write_titles(t.base, ['movies/wordword.2001'], films)
        arrival = ('Word.Word.2001', '--label', 'extended')
        for ident, step in (('1001', 'run tidy on it first'), ('1002', '')):
            with t.subTest(ident):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                [same] = pins(t.tidy_film('wordword.2001').stdout)
                t.enter(command.replace('1001', ident))
                ret = t.identify(*arrival)

                t.assertEqual(same, command.replace('1001', '<id>'))
                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout),
                    [step] if step else [],
                )
                t.assert_settled(t.tidy_film('wordword.2001'))

    def test_joined_name_of_2_films_and_1_year(t) -> None:
        films = [
            film_document({'title': 'Word Word'}, 1001),
            film_document({'title': 'Wor Dword', 'year': 2001}, 1002),
        ]
        write_titles(t.base, ['movies/wordword.2001'], films)
        arrival = ('Word.Word.2001', '--id', '1001')
        rename = 'rename its folder by hand to word.word.2001'
        for ident, step in (('1001', rename), ('1002', '')):
            with t.subTest(ident):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                [same] = pins(t.tidy_film('wordword.2001').stdout)
                t.enter(command.replace('1001', ident))
                ret = t.identify(*arrival)

                t.assertEqual(same, command.replace('1001', '<id>'))
                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout),
                    [step] if step else [],
                )

    def test_joined_name_of_2_shows(t) -> None:
        shows = [show(7, 'Word Word', 2001), show(8, 'Wor Dword', 2001)]
        write_library(t.base, ['wordword'], shows)
        arrival = ('Word.Word.S02', '--type', 'series')
        for ident, step in (('7', 'run tidy on it first'), ('8', '')):
            with t.subTest(ident):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                [same] = pins(t.tidy('wordword').stdout)
                t.enter(command.replace('--id 7', f'--id {ident}'))
                ret = t.identify(*arrival)

                t.assertEqual(same, command.replace('--id 7', '--id <id>'))
                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout),
                    [step] if step else [],
                )
                t.assert_settled(t.tidy('wordword'))

    def test_identify_show_suffix(t) -> None:
        shows = [show(7, 'Show X', 2001)]
        write_library(t.base, ['Show.X.2001.1080p'], shows)
        arrival = ('Show.X.S02', '--type', 'series')

        # A cycle per step, because each step changes the cache or the library.
        asked = t.identify(*arrival)
        [command] = pins(asked.stdout)
        t.enter(command)
        named = t.identify(*arrival)
        tidied = t.tidy('Show.X.2001.1080p')

        t.assertIn('another name: run tidy on it first\t', named.stdout)
        t.assert_settled(tidied)

        write_library(t.base, ['show.x'], shows)
        ret = t.identify(*arrival)

        t.assert_settled(ret)

    def test_identify_film_year(t) -> None:
        films = [film_document({'title': 'Film X'})]
        give = 'give the arrival name the year of the folder'
        leave = 'leave the year out of the arrival name'
        for folder, arrival, way, remedy, flags in (
            ('movies/film.x.2001', 'Film.X', give, 'Film.X.2001', ()),
            ('movies/film.x', 'Film.X.2001', leave, 'Film.X', ()),
            (
                'movies/c/film.x.2001',
                'Film.X',
                give,
                'Film.X.2001',
                ('--custom-collection', 'c'),
            ),
        ):
            with t.subTest(folder):
                t.write_films([folder], films)
                labelled = ('--id', '1001', '--label', 'extended', *flags)

                # Two cycles, because the remedy changes the arrival.
                asked = t.identify(arrival, *labelled)
                refused = t.add(arrival, *labelled)

                t.assertIn(
                    f'another name: {way}\tpath={folder}\t', asked.stdout
                )
                t.assertIn(
                    '1 arrival with a question; no plan', refused.stdout
                )
                t.assertFalse(Path(refused.args[-1]).exists())

                ret = t.identify(remedy, *labelled)
                added = t.add(remedy, *labelled)

                t.assert_settled(ret)
                t.assert_settled(added)

    def test_identify_film_pin_without_a_year(t) -> None:
        plain = {'title': 'Film X'}
        films = [
            film_document(plain, 1001),
            film_document({'title': 'Film X', 'year': 2011}, 1002),
        ]
        folders = ['movies/Film X (2001)']
        flags = ('--id', '1001', '--label', 'extended')
        with t.subTest('1 film that fits the year'):
            write_titles(t.base, folders, films)
            t.enter('lookup pin --kind film --name film.x --id 1002')

            # Two cycles, because the remedy changes the library.
            asked = t.identify('Film.X.2001', *flags)

            t.assertIn(
                'rename its folder by hand to film.x.2001', asked.stdout
            )
            t.assertEqual(pins(asked.stdout), [])

            write_titles(t.base, ['movies/film.x.2001'], films)
            ret = t.identify('Film.X.2001', *flags)

            t.assert_settled(ret)

        films.append(film_document(plain, 1003))
        give = 'give the arrival name the year of the folder'
        for ident, step in (('1001', give), ('1003', '')):
            with t.subTest(f'2 films that fit the year, and id {ident}'):
                write_titles(t.base, ['movies/film.x.2001'], films)
                (t.base / 'cache' / 'pins.json').unlink()
                t.enter('lookup pin --kind film --name film.x --id 1002')

                # Two cycles, because the printed command changes the cache.
                asked = t.identify('Film.X', *flags)
                [command] = pins(asked.stdout)
                typed = t.enter(command.replace('--id 1001', f'--id {ident}'))
                ret = t.identify('Film.X', *flags)

                t.assertEqual(typed.returncode, 0, typed.stdout)
                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout),
                    [step] if step else [],
                )

    def test_identify_film_pin(t) -> None:
        facts = {'title': 'Film X', 'year': 2001}
        films = [film_document(facts, 1001), film_document(facts, 1002)]
        arrival = ('Film.X.2001', '--id', '1001', '--label', 'extended')
        other = (
            'run tidy on the folder, and answer its question or apply its '
            'plan, then run identify again'
        )
        for ident, step in (('1001', 'run tidy on it first'), ('1002', other)):
            with t.subTest(ident):
                write_titles(t.base, ['movies/Film X (2001)'], films)
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                typed = t.enter(command.replace('1001', ident))
                ret = t.identify(*arrival)

                t.assertEqual(typed.returncode, 0, typed.stdout)
                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout), [step]
                )

    def test_identify_film_pin_of_another_year(t) -> None:
        films = [
            film_document({'title': 'Film X', 'year': 2001}, 1001),
            film_document({'title': 'Film X', 'year': 2011}, 1002),
        ]
        folders = ['movies/Film X (2001)', 'movies/film.x']
        write_titles(t.base, folders, films)
        arrival = ('Film.X.2001', '--id', '1001', '--label', 'extended')

        # A cycle per step, because each step changes the cache or the library.
        asked = t.identify(*arrival)
        [command] = pins(asked.stdout)
        t.enter(command.replace('1001', '1002'))
        ret = t.identify(*arrival)

        t.assertEqual(
            re.findall('question: .*', ret.stdout),
            [
                (
                    'question: the library holds the film at another name: '
                    'run tidy on it first\tpath=movies/Film X (2001)\t'
                    'holds=Film X (2001)'
                )
            ],
        )

        [remove] = pins(t.tidy_film('Film X (2001)').stdout)
        t.enter(remove)

        t.assert_settled(t.tidy_film('Film X (2001)'))

        write_titles(t.base, ['movies/film.x.2001', 'movies/film.x'], films)
        t.enter(command.replace('1001', '1002'))
        ret = t.identify(*arrival)

        t.assert_settled(ret)

        with t.subTest('a film of a collection'):
            write_titles(t.base, ['movies/c/film.x.2001'], films)

            asked = t.identify(*arrival)
            ret = t.identify(*arrival, '--custom-collection', 'c')

            t.assertIn('give the --custom-collection of its', asked.stdout)
            t.assert_settled(ret)

    def test_identify_film_bad_pins(t) -> None:
        write_titles(t.base, ['movies/Film X (2001)'], [film_document()])
        pin_file = t.base / 'cache' / 'pins.json'
        pin_file.write_text('{')
        arrival = ('Film.X.2001', '--id', '1001', '--label', 'extended')

        # Two cycles, because the remedy changes the cache.
        asked = t.identify(*arrival)

        t.assertIn('question: the name or the cache stops: ', asked.stdout)
        t.assertIn('\tstop=bad pin file ', asked.stdout)

        pin_file.unlink()
        ret = t.identify(*arrival)

        t.assertIn('another name: run tidy on it first\t', ret.stdout)

    def add_beside(t, name: str, stem: str, *arrival: str) -> str:
        """Return the target of the video that add plans for `arrival`
        beside the film folder `name` with the video `stem`."""
        t.tidy_3d(name, stem)
        rmtree(t.base / 'drive' / 'movies', ignore_errors=True)
        video = t.base / 'drive' / 'movies' / name / f'{stem}.mkv'
        video.parent.mkdir(parents=True)
        video.write_bytes(b'x')

        ret = t.add(*arrival)

        t.assert_settled(ret)
        rows = Path(ret.args[-1], 'plan.tsv').read_text().splitlines()
        [target] = [
            row.split('\t')[2]
            for row in rows
                if row.startswith('move\tin/')
        ]  # fmt: skip
        return target

    def test_identify_film_3d_title(t) -> None:
        facts = {'title': '3D Tab Tale', 'year': 2001}
        store(t.base / 'cache', film_document(facts))
        t.enter('lookup pin --kind film --name tale --id 1001')
        with t.subTest('a 3D copy with a name by hand'):
            t.tidy_3d('tale.2001', 'tale.2001.3d.hsbs')

            # Two cycles, because the label changes the command.
            asked = t.identify('Tale.2001.1080p')
            ret = t.add_beside(
                'tale.2001', 'tale.2001.3d.hsbs',
                'Tale.2001.1080p', '--label', 'extended',
            )  # fmt: skip

            t.assertEqual(
                re.findall('question: .*', asked.stdout),
                [
                    (
                        'question: the library holds the title: --label <word>'
                        '\tpath=movies/tale.2001\tholds=tale 2001'
                    )
                ],
            )
            t.assertEqual(ret, 'movies/tale.2001/tale.2001.extended.mkv')

        with t.subTest('a plain copy, which tidy renames'):
            out, _ = t.tidy_3d('tale.2001', 'tale.2001')
            asked = t.identify('Tale.2001.1080p')

            t.assertIn('another name: run tidy on it first\t', asked.stdout)
            t.assertIn(
                'movie = "3d.tab.tale.2001"\n',
                (out / 'catalog.toml').read_text(),
            )

    def test_identify_film_misread_name(t) -> None:
        for title, reading in (
            ('Tab-3D Tale', "'tab' 2001 from it"),
            ('Tale Opus', "'tale' 2001 from it"),
            ('Tale Sample', 'nothing from it, because of the word sample'),
        ):
            with t.subTest(title):
                facts = {'title': title, 'year': 2001}
                t.write_films(['movies/other.2001'], [film_document(facts)])
                arrival = ('Tale.2001.1080p', '--id', '1001')

                # Two cycles, because the way out changes the library.
                asked = t.identify(*arrival)
                refused = t.add(*arrival)

                name = title.lower().replace(' ', '.')
                t.assertEqual(
                    re.findall('question: .*', asked.stdout),
                    [
                        (
                            f"question: the database title '{title}' gives the "
                            f'film the name {name}.2001, and Kodi reads {reading}'
                            ': write the rule of the film by hand, '
                            'with a movie name that holds the year and no 3D '
                            'part, and that Kodi reads whole, then pin that name '
                            "with 'lookup pin --kind film --id 1001 --name "
                            "<movie>'"
                        )
                    ],
                )
                t.assertIn(
                    '1 arrival with a question; no plan', refused.stdout
                )
                t.assertFalse(Path(refused.args[-1]).exists())

                [pin] = re.findall("'(lookup pin .*)'", asked.stdout)
                hand = 'tale.by.hand.2001'
                t.enter(pin.replace('<movie>', hand))
                ret = t.add_beside(hand, hand, *arrival, '--label', 'extended')

                t.assertEqual(ret, f'movies/{hand}/{hand}.extended.mkv')

    def test_identify_film_misread_label(t) -> None:
        refusal = 'question: the catalog refuses the rule: change the flag\t'
        by_hand = 'write the rule of the film by hand, with label = "{}" and '
        for title, label, question in (
            ('Tale 3D', 'Extended Cut', refusal),
            ('Tale 3D', '3d', refusal),
            ('Tale 3D', 'extended', by_hand),
            ('3D Tab Tale 3D', '3d.hsbs', by_hand),
        ):
            with t.subTest(title, label=label):
                facts = {'title': title, 'year': 2001}
                t.write_films(['movies/other.2001'], [film_document(facts)])

                ret = t.identify(
                    'Tale.2001.1080p', '--id', '1001', '--label', label
                )

                [asked] = re.findall('question: .*', ret.stdout)
                t.assertIn(question.format(label), asked)

    def test_identify_film_misread_article(t) -> None:
        facts = {'title': 'Tale Opus', 'year': 2001}
        films = [film_document(facts), film_document(ident=1002)]
        held = 'movies/The Tale Opus (2001)'
        hand = 'tale.by.hand.2001'
        arrival = ('Tale.2001.1080p', '--id', '1001')
        article = (
            'question: only an article tells a folder from this title: '
            'lookup pin --kind film --name the.tale.opus.2001 --id 1001 for '
            'the same title (for another title, its id), then --id 1001\t'
            f'path={held}'
        )
        refusal = (
            'question: the catalog refuses the rule: change the flag\t'
            "refusal=bad label: 'Extended Cut'; rule "
            "'^in/Tale\\\\\\\\.2001\\\\\\\\.1080p/'; a text of words of a-z and "
            '0-9, with one dot between words'
        )
        t.write_films([held], films)

        # Each cycle follows the way out of the question before it.
        asked = [
            command(*arrival, '--label', 'Extended Cut').stdout
            for command in (t.identify, t.add)
        ]
        t.enter('lookup pin --kind film --name the.tale.opus.2001 --id 1002')
        refused = [
            command(*arrival, '--label', 'Extended Cut').stdout
            for command in (t.identify, t.add)
        ]
        extended = (*arrival, '--label', 'extended')
        renamed = t.identify(*extended).stdout
        [pin] = pins(renamed)
        t.enter(pin.replace('<movie>', hand))
        ret = t.add_beside(hand, hand, *extended)

        for printed in asked:
            t.assertEqual(re.findall('question: .*', printed), [article])
            t.assertNotIn('Extended Cut', printed)
        for printed in refused:
            t.assertEqual(re.findall('question: .*', printed), [refusal])
        [question] = re.findall('question: .*', renamed)
        t.assertIn('by hand, with label = "extended" and a movie', question)
        t.assertEqual(ret, f'movies/{hand}/{hand}.extended.mkv')

    def test_identify_film_misread_videos(t) -> None:
        facts = {'title': 'Tale Opus', 'year': 2001}
        arrival = ('Tale.2001.1080p', '--id', '1001')
        t.write_films(['movies/other.2001'], [film_document(facts)])

        # Two cycles, because the way out changes the arrival.
        asked = [
            t.identify(*arrival, videos=('v.mkv', 'w.mkv')).stdout,
            t.add(*arrival).stdout,
        ]
        (t.base / 'drive' / 'in' / arrival[0] / 'w.mkv').unlink()
        renamed = t.identify(*arrival).stdout

        for printed in asked:
            t.assertEqual(
                re.findall('question: .*', printed),
                [
                    (
                        'question: 2 videos in the folder: give a folder with '
                        '1 video, or --type series for a season folder'
                    )
                ],
            )
        [question] = re.findall('question: .*', renamed)
        t.assertIn("'Tale Opus' gives the film the name", question)

    def test_identify_film_misread_folder(t) -> None:
        facts = {'title': 'Tale Extended', 'year': 2001}
        arrival = ('Tale.2001.1080p', '--id', '1001')
        hand = 'tale.by.hand.2001'
        label = ('--label', 'extended')
        for held, flags in (
            ('tale.extended.2001', ()),
            ('tale.extended.2001', label),
            ('tale.extended.2001', ('--replace',)),
            ('Tale Extended (2001)', label),
        ):
            with t.subTest(held, flags=flags):
                t.write_films([f'movies/{held}'], [film_document(facts)])
                t.enter(
                    'lookup pin --kind film --name tale.extended.2001 --id 1001'
                )

                # Three cycles, because the way out changes the library.
                asked = t.identify(*arrival, *flags)
                _, printed = t.tidy_3d(held, 'v')

                t.assertEqual(
                    re.findall('(question: .*)\tholds=', asked.stdout),
                    [
                        (
                            'question: the library holds the film, and Kodi '
                            'does not read its library name whole: run tidy '
                            'on the folder and answer its question, then run '
                            f'identify again\tpath=movies/{held}'
                        )
                    ],
                )
                t.assertEqual(asked.stdout.count('question: '), 1)

                [pin] = re.findall("'(lookup pin .*)'", printed)
                t.enter(pin.replace('<movie>', hand))
                ret = t.add_beside(hand, hand, *arrival, *label)

                t.assertEqual(ret, f'movies/{hand}/{hand}.extended.mkv')

    def test_identify_film_cut_folder(t) -> None:
        folder = 'tale.extended.2001'
        tale = film_document({'title': 'Tale', 'year': 2001}, 1002)
        arrival = ('Tale.2001.1080p', '--label', 'b')
        t.write_films([f'movies/{folder}'], [tale])

        # Each cycle follows the way out of the question before it.
        asked = t.identify(*arrival)
        refused = t.add(*arrival)

        t.assertIn(
            'question: the cache does not tell the film of the folder: lookup '
            f'pin --kind film --name {folder} --id 1002 for this film ',
            asked.stdout,
        )
        t.assertIn('1 arrival with a question; no plan', refused.stdout)

        [command] = pins(asked.stdout)
        t.enter(command)
        renamed = t.identify(*arrival)
        planned = t.tidy_film(folder)

        t.assertIn('another name: run tidy on it first\t', renamed.stdout)
        t.assert_settled(planned)

        t.write_films(['movies/tale.2001'], [tale])
        ret = t.add(*arrival)

        t.assert_settled(ret)

    def test_identify_film_cut_folder_of_2_films(t) -> None:
        films = [
            film_document({'title': 'Tale Extended', 'year': 2001}, 1001),
            film_document({'title': 'Tale', 'year': 2001}, 1002),
        ]
        for folder in ('tale.extended.2001', 'Tale.Extended.2001.1080p-GRP'):
            with t.subTest(folder):
                t.write_films([f'movies/{folder}'], films)

                same = t.identify(
                    'Tale.2001.1080p', '--id', '1001', '--label', 'b'
                )
                other = t.identify('Tale.2001.1080p', '--id', '1002')

                t.assertIn(
                    'whole: run tidy on the folder and answer its question, '
                    f'then run identify again\tpath=movies/{folder}\t',
                    same.stdout,
                )
                t.assertEqual(same.stdout.count('question:'), 1, same.stdout)
                t.assert_settled(other)
                t.assertIn('path=movies/tale.2001/', other.stdout)

    def test_identify_film_cut_arrival(t) -> None:
        arrival = 'Tale.Extended.2001.1080p-GRP'
        tale = film_document({'title': 'Tale', 'year': 2001}, 1002)
        t.write_films(['movies/other.2001'], [tale])

        # Each cycle follows 1 way out of the question.
        asked = t.identify(arrival)
        refused = t.add(arrival)
        [flag] = re.findall(r'(--id \d+) for that title', asked.stdout)
        ret = t.add(arrival, *flag.split())

        t.assertEqual(asked.stdout.count('question:'), 1, asked.stdout)
        t.assertIn('1 arrival with a question; no plan', refused.stdout)
        t.assert_settled(ret)
        t.assertIn('path=movies/tale.2001/', ret.stdout)

        facts = {'title': 'Tale Extended', 'year': 2001}
        store(t.base / 'cache', film_document(facts))
        ret = t.identify(arrival)

        t.assertIn('id=1001\ttitle=Tale Extended\t', ret.stdout)
        t.assertNotIn('Kodi cuts words', ret.stdout)

    def test_identify_folder_of_another_film(t) -> None:
        for ident, title in ((1001, 'Tale Extended'), (1002, 'Tale')):
            facts = {'title': title, 'year': 2001}
            store(t.base / 'cache', film_document(facts, ident))
        pin = 'lookup pin --kind film --name tale.2001 --replace --id'
        arrival = ('Tale.2001.1080p', '--id', '1002')
        for held, flags in (
            ('tale.2001', ()),
            ('tale.2001', ('--label', 'extended')),
            ('tale.2001', ('--replace',)),
            ('Tale.2001', ('--label', 'extended')),
        ):
            with t.subTest(held, flags=flags):
                t.enter(f'{pin} 1001')
                _, printed = t.tidy_3d(held, held)

                # Two cycles, because the way out changes the cache.
                asked = t.identify(*arrival, *flags)
                refused = t.add(*arrival, *flags)

                t.assertEqual(
                    re.findall('(question: .*)\tholds=', asked.stdout),
                    [
                        (
                            'question: another film holds the folder of this '
                            'name: run tidy on the folder, and answer its '
                            'question or apply its plan, then run identify '
                            f'again\tpath=movies/{held}'
                        )
                    ],
                )
                t.assertEqual(asked.stdout.count('question: '), 1)
                t.assertIn(
                    '1 arrival with a question; no plan', refused.stdout
                )
                t.assertFalse(Path(refused.args[-1]).exists())

                [give] = re.findall(f"'({pin} 1002)'", printed)
                t.enter(give)
                t.tidy_3d('tale.2001', 'tale.2001')
                ret = t.identify(*arrival, '--label', 'extended')

                t.assert_settled(ret)

    def test_identify_whole_title(t) -> None:
        facts = {'title': 'Tale Extended', 'year': 2001}
        store(t.base / 'cache', film_document(facts, 1001))
        store(t.base / 'cache', film_document({'title': 'Tale 2001'}, 1002))
        arrival = ('Tale.2001.1080p', '--id', '1002')
        for pinned in ('tale', 'tale.2001'):
            for flags in (('--label', 'b'), ('--replace',)):
                with t.subTest(pinned, flags=flags):
                    (t.base / 'cache/pins.json').unlink(missing_ok=True)
                    pin = f'lookup pin --kind film --name {pinned}'
                    t.enter(f'{pin} --id 1001')
                    _, printed = t.tidy_3d('tale.2001', 'tale.2001')

                    # Two cycles, because the way out changes the cache.
                    asked = t.identify(*arrival, *flags)
                    refused = t.add(*arrival, *flags)
                    t.enter(re.findall("'(lookup pin [^']*)'", printed)[0])
                    ret = t.identify(*arrival, '--label', 'b')

                    t.assertIn(
                        'question: another film holds the folder of this '
                        'name: ',
                        asked.stdout,
                    )
                    t.assertIn('no plan written', refused.stdout)
                    t.assertFalse(Path(refused.args[-1]).exists())
                    t.assert_settled(ret)

    def test_identify_name_of_2_films(t) -> None:
        for ident, facts in (
            (1002, {'title': 'Tale', 'year': 2001}),
            (1003, {'title': 'Tale 2001'}),
        ):
            store(t.base / 'cache', film_document(facts, ident))
        pin = 'lookup pin --kind film --name tale.2001'
        for ident, other in ((1002, 1003), (1003, 1002)):
            for flags in (('--label', 'b'), ('--replace',)):
                with t.subTest(ident, flags=flags):
                    arrival = ('Tale.2001.1080p', '--id', str(ident), *flags)
                    (t.base / 'cache/pins.json').unlink(missing_ok=True)
                    t.tidy_3d('tale.2001', 'tale.2001')

                    # Three cycles, because each pin changes the cache.
                    asked = t.identify(*arrival)
                    refused = t.add(*arrival)
                    [command] = pins(asked.stdout)
                    t.enter(command)
                    ret = t.identify(*arrival)
                    t.enter(f'{pin} --replace --id {other}')
                    told = t.identify(*arrival)

                    t.assertEqual(command, f'{pin} --id {ident}')
                    t.assertIn('no plan written', refused.stdout)
                    t.assert_settled(ret)
                    t.assertIn(
                        'question: another film holds the folder of this '
                        'name: ',
                        told.stdout,
                    )

    def test_tidy_name_of_2_films(t) -> None:
        for one, other in (
            ({'title': 'Tale', 'year': 2001}, {'title': 'Tale 2001'}),
            ({'title': 'Tale', 'year': 2001}, {'title': 'Tale'}),
            ({'title': 'Tale 2001'}, {'title': 'Tale 2001'}),
        ):
            with t.subTest(one=one, other=other):
                store(t.base / 'cache', film_document(one, 1002))
                store(t.base / 'cache', film_document(other, 1003))
                (t.base / 'cache/pins.json').unlink(missing_ok=True)

                # Three cycles, because each pin changes the cache.
                _, asked = t.tidy_3d('tale.2001', 'tale.2001')
                [command] = re.findall("'(lookup pin [^']*)'", asked)
                t.enter(command.replace('<id>', '1002'))
                _, first = t.tidy_3d('tale.2001', 'tale.2001')
                t.enter(command.replace('<id>', '1003 --replace'))
                _, second = t.tidy_3d('tale.2001', 'tale.2001')

                t.assertIn('question: the folder can hold the film ', asked)
                t.assertNotIn('question: ', first)
                t.assertNotIn('question: ', second)

    def test_tidy_pin_beside_the_film_of_the_year(t) -> None:
        store(t.base / 'cache', film_document({'title': 'Tale 2001'}, 1007))
        for ident, year in ((1002, 2001), (1003, 2005)):
            facts = {'title': 'Tale', 'year': year}
            store(t.base / 'cache', film_document(facts, ident))
        pin = 'lookup pin --kind film --name tale.2001 --replace --id'
        with t.subTest('a film whose title is the whole name'):
            t.enter(f'{pin} 1007')

            _, printed = t.tidy_3d('tale.2001', 'tale.2001')

            t.assertNotIn('question: ', printed)

        with t.subTest('a film of another year'):
            t.enter(f'{pin} 1003')

            # Two cycles, because the printed command changes the cache.
            _, asked = t.tidy_3d('tale.2001', 'tale.2001')
            _, renamed = t.tidy_3d('tale.2005', 'tale.2005')
            [command] = re.findall("'(lookup pin [^']*)'", asked)
            t.enter(command)
            _, printed = t.tidy_3d('tale.2001', 'tale.2001')

            t.assertIn(
                "question: a pin gives the folder to the film 'Tale' of 2005, "
                "and the cache holds the film 'Tale' of 2001: ",
                asked,
            )
            t.assertIn('; else rename the folder by hand to tale.2005', asked)
            t.assertEqual(command, f'{pin} 1002')
            t.assertNotIn('question: ', renamed)
            t.assertNotIn('question: ', printed)

    def test_identify_title_with_an_order(t) -> None:
        films = [
            film_document({'title': title, 'year': 2001}, ident)
            for ident, title in ((1002, 'Tale'), (1003, '101.5 Tale'))
        ]
        t.write_films(['movies/c/101.5.tale.2001'], films)
        flags = ('--id', '1003', '--custom-collection', 'c', '--label', 'b')

        ret = t.identify('X.2001', *flags)

        t.assertIn(
            'question: another film holds the folder of this name: ',
            ret.stdout,
        )

    def test_identify_pinned_name_with_an_order(t) -> None:
        films = [
            film_document({'title': title, 'year': 2001}, ident)
            for ident, title in ((1001, 'Tale Extended'), (1003, '101.5 Tale'))
        ]
        t.write_films(['movies/c/101.5.tale.2001'], films)
        pin = 'lookup pin --kind film --name tale.2001 --replace --id'
        t.enter(f'{pin} 1001')
        arrival = ('X.2001', '--id', '1003', '--custom-collection', 'c')
        for flags in (('--label', 'b'), ('--replace',)):
            with t.subTest(flags=flags):
                asked = t.identify(*arrival, *flags)
                refused = t.add(*arrival, *flags)

                t.assertIn(
                    'question: another film holds the folder of this name: ',
                    asked.stdout,
                )
                t.assertIn('no plan written', refused.stdout)

        with t.subTest('a pin of the name without its order'):
            t.enter(f'{pin} 1003')

            ret = t.identify(*arrival, '--label', 'b')

            t.assert_settled(ret)

    def test_identify_pin_of_another_title(t) -> None:
        for ident, title in ((1001, 'Tale Extended'), (1002, 'Tale')):
            facts = {'title': title, 'year': 2001}
            store(t.base / 'cache', film_document(facts, ident))
        write_library(t.base, ['other'], [show(7, 'Show X', 2001)])
        film = ('Tale.2001.1080p', '--id', '1002')
        series = ('Show.X.S01', '--type', 'series', '--id', '7')
        for kind, pinned, other, arrival, name, ident in (
            ('film', 'tale', 1001, film, 'tale.2001', 1002),
            ('film', 'tale.2001', 1001, film, 'tale.2001', 1002),
            ('tv', 'show.x', 8, series, 'show.x', 7),
        ):
            with t.subTest(pinned):
                pin = f'lookup pin --kind {kind} --replace --name'
                t.enter(f'{pin} {name} --id {other}')
                t.enter(f'{pin} {pinned} --id {other}')
                side = 'movies' if kind == 'film' else 'shows'

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                typed = t.enter(command)
                ret = t.identify(*arrival)

                t.assertIn(
                    'question: a pin gives this name to another title: lookup '
                    f'pin --kind {kind} --name {name} --replace --id {ident} '
                    'for the arriving title, then run identify again'
                    f'\tpath={side}/{name}\n',
                    asked.stdout,
                )
                t.assertEqual(typed.returncode, 0, typed.stdout)
                t.assert_settled(ret)
                t.assertIn(f'new\tpath={side}/{name}', ret.stdout)

    def test_identify_film_3d_title_of_another_year(t) -> None:
        facts = {'title': '3D Tab Tale', 'year': 2001}
        store(t.base / 'cache', film_document(facts))
        t.enter('lookup pin --kind film --name tale --id 1001')
        named = '3d.tab.tale.2001'

        def hold(name: str) -> None:
            video = f'movies/{name}/{name}.3d.hsbs.mkv'
            write_save_file(
                t.base / 'lib.json',
                t.base / 'drive',
                [('d', f'movies/{name}'), ('f', video)],
            )

        # Two cycles, because the remedy changes the library.
        hold('tale.2002')
        asked = t.identify('Tale.2001.1080p')

        t.assertEqual(
            re.findall('question: .*: (.*)\tpath=', asked.stdout),
            [f'rename its folder by hand to {named}'],
        )

        hold(named)
        ret = t.identify('Tale.2001.1080p', '--label', 'extended')

        t.assert_settled(ret)

    def test_identify_show_cut_arrival(t) -> None:
        arrival = ('Show.X.Extended.S01', '--type', 'series')
        write_library(t.base, ['other'], [show(7, 'Show X', 2001)])

        # Each cycle follows 1 way out of the question.
        asked = t.identify(*arrival)
        [flag] = re.findall(r'(--id \d+) for that title', asked.stdout)
        ret = t.identify(*arrival, *flag.split())

        t.assertEqual(asked.stdout.count('question:'), 1, asked.stdout)
        t.assertEqual(asked.returncode, 1)
        t.assert_settled(ret)
        t.assertIn('path=shows/show.x\t', ret.stdout)

        store(t.base / 'cache', show(8, 'Show X Extended', 2001))
        asked = t.identify(*arrival)
        video = 'shows/show.story/show.story.s01e01.mkv'
        write_save_file(
            t.base / 'lib.json',
            t.base / 'drive',
            [('d', 'shows/show.story'), ('f', video)],
        )
        t.enter('lookup pin --kind tv --name show.story --id 8')
        ret = t.identify(*arrival)

        t.assertIn(
            '\ttitle=Show X Extended\tname=show.x.extended\treads=show x\n',
            asked.stdout,
        )
        t.assert_settled(ret)
        t.assertIn('path=shows/show.story\t', ret.stdout)

    def test_identify_show_bad_pins(t) -> None:
        write_library(t.base, ['show.x.2001'], [show(7, 'Show X', 2001)])
        pin_file = t.base / 'cache' / 'pins.json'
        pin_file.write_text('{')

        ret = t.identify('Show.X.S02', '--type', 'series', '--id', '7')

        t.assertIn(
            'question: the name or the cache stops: fix what the stop names\t'
            f'stop=bad pin file {pin_file}: ',
            ret.stdout,
        )
        t.assertNotIn('\nmatch\t', ret.stdout)

    def test_identify_show_tidy(t) -> None:
        shows = [show(7, 'Show X', 2001)]
        write_library(t.base, ['Show X (2001)'], shows)
        arrival = ('Show.X.2001.S02', '--type', 'series')

        # Two cycles, because the remedy changes the library.
        asked = t.identify(*arrival)
        tidied = t.tidy('Show X (2001)')

        t.assertIn('another name: run tidy on it first\t', asked.stdout)
        t.assert_settled(tidied)

        write_library(t.base, ['show.x'], shows)
        ret = t.identify(*arrival)

        t.assert_settled(ret)

    def test_identify_show_case(t) -> None:
        shows = [show(7, 'Show X', 2001)]
        write_library(t.base, ['Show.X'], shows)
        arrival = ('Show.X.S02', '--type', 'series')

        # Two cycles, because the remedy changes the library.
        asked = t.identify(*arrival)

        t.assertIn(
            'another name: rename its folder by hand to show.x\t',
            asked.stdout,
        )
        t.assertNotIn('run tidy', asked.stdout)

        write_library(t.base, ['show.x'], shows)
        ret = t.identify(*arrival)

        t.assert_settled(ret)

    def test_identify_show_season_year(t) -> None:
        shows = [show(7, 'Show X', None)]
        arrival = ('Show.X.2002.S02', '--type', 'series', '--id', '7')
        for label, commands in (
            ('the id alone', []),
            ('a pin', ['lookup pin --kind tv --name show.x --id 7']),
        ):
            with t.subTest(label):
                write_library(t.base, ['show.x.2001'], shows)
                for command in commands:
                    t.enter(command)

                # Two cycles, because the remedy changes the library.
                asked = t.identify(*arrival)
                tidied = t.tidy('show.x.2001')

                t.assertIn(
                    'another name: run tidy on it first\tpath=shows/show.x.2001',
                    asked.stdout,
                )
                t.assert_settled(tidied)

                write_library(t.base, ['show.x'], shows)
                ret = t.identify(*arrival)

                t.assert_settled(ret)

    def test_identify_show_without_a_year(t) -> None:
        shows = [show(7, 'Show X', 2001)]
        later = show(8, 'Show X', 2011)
        arrival = ('Show.X.S02', '--type', 'series')
        question = (
            'question: the library holds a show of this title and another '
            'year: lookup pin --kind tv --name show.x.2002 --id 7 for the '
            'same show (for another show, its id), then --id 7\t'
            'path=shows/show.x.2002'
        )
        pin = 'lookup pin --kind tv --name show.x --id 7'
        for label, entries, commands, flags in (
            ('no flag', shows, [], []),
            ('an id', shows, [], ['--id', '7']),
            ('a pin of the title', shows, [pin], []),
            ('an id of 2 entries', [*shows, later], [], ['--id', '7']),
        ):
            with t.subTest(label):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)
                write_library(t.base, ['show.x.2002'], entries)
                for command in commands:
                    t.enter(command)

                # Two cycles, because the way out changes the cache.
                asked = t.identify(*arrival, *flags)
                refused = t.add(*arrival, *flags)

                t.assertEqual(
                    re.findall('question: .*', asked.stdout), [question]
                )
                t.assertNotIn('\nnew\t', asked.stdout)
                t.assertIn(
                    '1 arrival with a question; no plan', refused.stdout
                )

                t.enter('lookup pin --kind tv --name show.x.2002 --id 9')
                ret = t.identify(*arrival, '--id', '7')

                t.assert_settled(ret)
                t.assertIn(
                    '\nnew\tpath=shows/show.x.2001\tfree=yes\n', ret.stdout
                )

    def test_identify_show_held_at_another_year(t) -> None:
        shows = [show(7, 'Show X', 2001)]
        for name in ('Show.X.S02', 'Show.X.2002.S02'):
            with t.subTest(name):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)
                write_library(t.base, ['show.x.2002'], shows)
                arrival = (name, '--type', 'series')

                # Three cycles, because the printed command changes the
                # cache, and tidy changes the library.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                t.enter(command)
                pinned = t.identify(*arrival, '--id', '7')

                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', pinned.stdout),
                    ['run tidy on it first'],
                )

                t.assert_settled(t.tidy('show.x.2002'))
                write_library(t.base, ['show.x'], shows)
                ret = t.identify(*arrival, '--id', '7')

                t.assert_settled(ret)
                t.assertIn('\nnew\tpath=shows/show.x\tfree=no\n', ret.stdout)

    def test_identify_show_beside_the_year_of_its_name(t) -> None:
        write_library(t.base, ['show.x.2002'], [show(7, 'Show X', 2001)])
        arrival = ('Show.X.2002.S02', '--type', 'series', '--id', '7')

        # Two cycles, because the printed command changes the cache.
        asked = t.identify(*arrival)
        [command] = pins(asked.stdout)
        t.enter(command.replace('--id 7', '--id 9'))
        ret = t.identify(*arrival)

        t.assertNotIn('\nnew\t', asked.stdout)
        t.assert_settled(ret)
        t.assertIn('\nnew\tpath=shows/show.x.2001\tfree=yes\n', ret.stdout)

    def test_identify_show_years(t) -> None:
        shows = [show(7, 'Show X', None)]
        write_library(t.base, ['show.x.2001', 'show.x.2011'], shows)
        t.enter('lookup pin --kind tv --name show.x --id 7')
        flags = ('--type', 'series', '--id', '7')

        # Two cycles, because the remedy changes the arrival.
        asked = t.identify('Show.X.2002.S02', *flags)

        t.assertEqual(
            re.findall('another name: (.*)\tpath=shows/(.*)', asked.stdout),
            [
                ('give the arrival name the year of the folder', folder)
                for folder in ('show.x.2001', 'show.x.2011')
            ],
        )

        ret = t.identify('Show.X.2001.S02', *flags)

        t.assert_settled(ret)

    def test_identify_show_pin(t) -> None:
        shows = [show(7, 'Show X', None), show(8, 'Show X', None)]
        write_library(t.base, ['show.x.2001'], shows)
        arrival = ('Show.X.2002.S02', '--type', 'series', '--id', '7')
        new = (
            'lookup pin --kind tv --name show.x.2002 --replace --id 7 for the '
            'arriving title, then run identify again'
        )
        for ident, step in (('7', 'run tidy on it first'), ('8', new)):
            with t.subTest(ident):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                t.enter(command.replace('--id 7', f'--id {ident}'))
                ret = t.identify(*arrival)

                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout), [step]
                )

        # The pin of the new name leaves the held folder to the other show.
        [command] = pins(ret.stdout)
        t.enter(command)
        settled = t.identify(*arrival)

        t.assert_settled(settled)

    def test_identify_show_pin_of_another_year(t) -> None:
        shows = [
            show(7, 'Show X', None),
            show(8, 'Show X', 2011),
            show(9, 'Show X', None),
        ]
        write_library(t.base, ['show.x.2001'], shows)
        arrival = ('Show.X.S02', '--type', 'series', '--id', '7')
        for ident, step in (('7', 'run tidy on it first'), ('9', '')):
            with t.subTest(ident):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)
                t.enter('lookup pin --kind tv --name show.x --id 8')

                # Two cycles, because the printed command changes the cache.
                asked = t.identify(*arrival)
                [command] = pins(asked.stdout)
                typed = t.enter(command.replace('--id 7', f'--id {ident}'))
                ret = t.identify(*arrival)

                t.assertEqual(typed.returncode, 0, typed.stdout)
                t.assertEqual(
                    re.findall('question: .*: (.*)\tpath=', ret.stdout),
                    [step] if step else [],
                )

    def test_identify_show_merge(t) -> None:
        shows = [show(7, 'Show X', 2001)]
        folders = ['Show X', 'show.x.2001']
        write_library(t.base, folders, shows)
        arrival = ('Show.X.S02', '--type', 'series')

        # Two cycles, because the remedy changes the library.
        asked = t.identify(*arrival)

        t.assertEqual(
            re.findall('another name: (.*)\tpath=shows/(.*)', asked.stdout),
            [('merge its 2 folders by hand', folder) for folder in folders],
        )

        write_library(t.base, ['show.x'], shows)
        ret = t.identify(*arrival)

        t.assert_settled(ret)

    def test_identify_show_year(t) -> None:
        shows = [show(7, 'Show X', None), show(8, 'Show X', 2011)]
        for label, folders, pinned, arrival, way, remedy in (
            (
                'give the year',
                ['show.x.2001', 'show.x.2011'],
                {'show.x': 7},
                'Show.X.S02',
                'give the arrival name the year of the folder',
                'Show.X.2001.S02',
            ),
            (
                'leave out the year',
                ['show.x', 'show.x.2011'],
                {'show.x': 7, 'show.x.2011': 8},
                'Show.X.2001.S02',
                'leave the year out of the arrival name',
                'Show.X.S02',
            ),
        ):
            with t.subTest(label):
                write_library(t.base, folders, shows)
                for name, ident in pinned.items():
                    t.enter(f'lookup pin --kind tv --name {name} --id {ident}')

                # Two cycles, because the remedy changes the arrival.
                asked = t.identify(arrival, '--type', 'series')

                t.assertIn(f'another name: {way}\t', asked.stdout)
                t.assertNotIn('run tidy', asked.stdout)

                ret = t.identify(remedy, '--type', 'series')

                t.assert_settled(ret)

    def test_tidy_pin(t) -> None:
        shows = [show(7, 'Show X', 2001), show(8, 'Show X', 2011)]
        write_library(t.base, ['show.x'], shows)

        # Two cycles, because the printed command changes the cache.
        asked = t.tidy('show.x')
        [command] = pins(asked.stdout)
        typed = t.enter(command.replace('<id>', '7'))

        t.assertEqual(typed.returncode, 0, typed.stdout + typed.stderr)

        ret = t.tidy('show.x')

        t.assert_settled(ret)

    def test_tidy_namesake(t) -> None:
        shows = [show(7, 'Show X', 2001), show(8, 'Show Y', 2011)]
        write_library(t.base, ['show.x', 'show.x.2001'], shows)

        # Two cycles, because the printed commands change the cache.
        asked = t.tidy('show.x')
        own, other = pins(asked.stdout)
        typed = [
            t.enter(own.replace('<id>', '8')).returncode,
            t.enter(other.replace('<id>', '7')).returncode,
        ]

        t.assertEqual(typed, [0, 0])

        ret = t.tidy('show.x')

        t.assert_settled(ret)

    def test_tidy_rename(t) -> None:
        shows = [show(7, 'Show X', 2001)]
        write_library(t.base, ['あ'], shows)

        # Two cycles, because the remedy changes the library.
        asked = t.tidy('あ')

        t.assertIn('rename the folder', asked.stdout)
        t.assertEqual(pins(asked.stdout), [])

        write_library(t.base, ['show.x'], shows)
        ret = t.tidy('show.x')

        t.assert_settled(ret)

    def test_tidy_damaged_entry(t) -> None:
        shows = [show(7, 'Show 2001', 2000), show(9, 'Show', 1999)]
        write_library(t.base, ['show.2001'], shows)
        damaged = t.base / 'cache' / 'tv' / '9.json'
        damaged.write_text('{}')

        # Two cycles, because the remedy changes the cache.
        asked = t.tidy('show.2001')

        t.assertIn('question:', asked.stdout)
        t.assertIn('skipped: tv/9.json: ', asked.stderr)

        damaged.unlink()
        ret = t.tidy('show.2001')

        t.assert_settled(ret)

    def test_tidy_year_word(t) -> None:
        write_library(t.base, ['show.2001'], [show(7, 'Show 2001', 2000)])

        # Two cycles, because the printed command changes the cache.
        ret = t.tidy('show.2001')

        t.assert_settled(ret)

        t.enter('lookup pin --kind tv --name show --id 7')
        stopped = t.tidy('show.2001')
        [command] = pins(stopped.stdout)
        t.enter(command)
        ret = t.tidy('show.2001')

        t.assertEqual(stopped.returncode, 1, stopped.stdout)
        t.assert_settled(ret)

    def test_year_word_of_2_shows(t) -> None:
        shows = [show(7, 'Show 2001', 2000), show(8, 'Show', 2001)]
        write_library(t.base, ['show.2001'], shows)
        arrival = ('Show.2001.2000.S02', '--type', 'series')

        words, whole = pins(t.tidy('show.2001').stdout)
        asked = t.identify(*arrival)

        t.assertEqual(pins(asked.stdout), [words, whole])

        for command in (words, whole):
            with t.subTest(command):
                (t.base / 'cache' / 'pins.json').unlink(missing_ok=True)
                typed = t.enter(command)
                ret = t.tidy('show.2001')

                t.assertEqual(typed.returncode, 0, typed.stdout)
                t.assert_settled(ret)

        with t.subTest('identify after the pin of the words'):
            (t.base / 'cache' / 'pins.json').unlink()
            t.enter(words)

            ret = t.identify(*arrival)

            t.assert_settled(ret)

    def test_tidy_titles(t) -> None:
        folder = 'shows/show.x'
        entries = [
            ('d', folder),
            ('f', f'{folder}/INFO.yaml'),
            ('f', f'{folder}/show.x.s01e01.a.tale.mkv'),
        ]
        write_save_file(t.base / 'lib.json', t.base / 'drive', entries)
        store(t.base / 'cache', show(7, 'Show X', 2001))
        info = t.base / 'texts' / folder / 'INFO.yaml'
        info.parent.mkdir(parents=True)
        info.write_text('held_titles: true\n')
        list_copies(t.base / 'lib.json', t.base / 'texts')

        asked = t.tidy('show.x')
        ways = re.findall(r'--titles \w+|--texts', asked.stdout)

        t.assertEqual(asked.returncode, 0, asked.stdout)
        t.assertEqual(ways, ['--texts', '--titles held', '--titles database'])

        for way in ways:
            with t.subTest(way):
                value = [f'{t.base}/texts'] if way == '--texts' else []

                ret = t.tidy('show.x', *way.split(), *value)

                t.assert_settled(ret)
                out = Path(ret.args[ret.args.index('--out') + 1])
                catalog = (out / 'catalog.toml').read_text()
                held = way != '--titles database'
                t.assertEqual('title = "a.tale"\n' in catalog, held)
                t.assertEqual('held_titles = true\n' in catalog, held)

    def test_tidy_text_copy(t) -> None:
        folder = 'shows/show.x'
        path = f'{folder}/INFO.yaml'
        held = 'held_titles: true\n'
        entries = [
            ('d', folder), ('f', path),
            ('f', f'{folder}/show.x.s01e01.a.tale.mkv'),
        ]  # fmt: skip
        store(t.base / 'cache', show(7, 'Show X', 2001))
        copy = t.base / 'texts' / path
        copy.parent.mkdir(parents=True)

        def scan(text: str) -> None:
            """Write `text` to the copy, and list its size."""
            copy.write_text(text)
            write_save_file(t.base / 'lib.json', t.base / 'drive', entries)
            list_copies(t.base / 'lib.json', t.base / 'texts')

        again = (
            'copy the file from the drive again, or scan the drive again '
            'when the file changed'
        )
        line_way = (
            'write the line held_titles: true 1 time, or remove it, in the '
            'file and each copy of it, then scan the drive again'
        )
        for label, listed, text, reason in (
            (
                'an empty copy',
                held,
                '',
                (
                    'text copy of 0 bytes, where the listing holds 18: '
                    f'{path}; {again}'
                ),
            ),
            (
                'a copy of another size',
                held,
                'files:\n',
                (
                    'text copy of 7 bytes, where the listing holds 18: '
                    f'{path}; {again}'
                ),
            ),
            (
                'an empty file',
                '',
                '',
                (
                    f'empty file {path}, or empty text copy of it: copy the '
                    'file from the drive again, or remove an empty file '
                    'from the drive and scan the drive again'
                ),
            ),
            (
                'no copy',
                held,
                None,
                (
                    f'no file {path}, or no text copy of it: copy the file '
                    'from the drive to that path below the '
                    'folder of --texts, or scan the drive again when it '
                    'does not hold the file'
                ),
            ),
            (
                'a file over the limit',
                'x' * 1_048_577,
                '=',
                (
                    f'old INFO.yaml over 1048576 bytes: {path}; shorten the '
                    'old file and its copy under the limit, then scan the '
                    'drive again'
                ),
            ),
            (
                'a bad TMDb id',
                'tmdb: 07\n',
                '=',
                (
                    f"cannot read line 1 of {path}: 'tmdb: 07'; correct the "
                    'line in the old file and its copy, then scan the drive '
                    'again'
                ),
            ),
            (
                'the value false',
                'held_titles: false\n',
                '=',
                (
                    f"cannot read line 1 of {path}: 'held_titles: false'; "
                    f'{line_way}'
                ),
            ),
            (
                'the value yes',
                'held_titles: yes\n',
                '=',
                (
                    f"cannot read line 1 of {path}: 'held_titles: yes'; "
                    f'{line_way}'
                ),
            ),
            (
                'the line 2 times',
                held * 2,
                '=',
                (
                    f"cannot read line 2 of {path}: 'held_titles: true'; "
                    f'{line_way}'
                ),
            ),
        ):
            with t.subTest(label):
                scan(listed)
                if text is None:
                    copy.unlink()
                elif text != '=':
                    copy.write_text(text)

                ret = t.tidy('show.x', '--texts', f'{t.base}/texts')

                t.assertEqual(
                    (ret.returncode, ret.stdout),
                    (1, f'tidy stopped: {reason}\n'),
                )
                out = Path(ret.args[ret.args.index('--out') + 1])
                t.assertFalse(out.exists())

                # The step of the text, and no step that it leaves out.
                if 'remove an empty file' in ret.stdout:
                    copy.unlink()
                    write_save_file(
                        t.base / 'lib.json',
                        t.base / 'drive',
                        [entry for entry in entries if entry[1] != path],
                    )
                else:
                    copy.write_text(held)
                    if 'scan the drive again' in ret.stdout:
                        scan(held)

                ret = t.tidy('show.x', '--texts', f'{t.base}/texts')

                t.assert_settled(ret)

    def test_plan_old_file(t) -> None:
        folder = 'shows/show.x'
        video = f'{folder}/x.s01e01.a.tale.mkv'
        entries = [('d', folder), ('f', f'{folder}/INFO.yaml'), ('f', video)]
        store(t.base / 'cache', show(7, 'Show X', 2001))
        copy = t.base / 'texts' / folder / 'INFO.yaml'
        copy.parent.mkdir(parents=True)
        text = old_info(video)
        crc32 = "  x.s01e01.a.tale.mkv: '00000001'\n"
        copy.write_text(text.replace(crc32, crc32 * 2))
        write_save_file(t.base / 'lib.json', t.base / 'drive', entries)
        list_copies(t.base / 'lib.json', t.base / 'texts')
        printed = t.tidy('show.x', '--titles', 'held').stdout
        [command] = [
            line
            for line in printed.splitlines()
                if line.startswith('video-library plan ')
        ]  # fmt: skip
        words = shlex.split(command.replace('<texts>', f'{t.base}/texts'))[1:]
        [listing] = [
            Path(word.removeprefix('--listing='))
            for word in words
                if word.startswith('--listing=')
        ]  # fmt: skip

        ret = run(*words)

        t.assertEqual(
            (ret.returncode, ret.stdout),
            (
                1,
                (
                    'plan stopped: crc32 key x.s01e01.a.tale.mkv more than '
                    f'once in {folder}/INFO.yaml: keep one line of it in the '
                    'old file and its copy, then scan the drive again\n'
                ),
            ),
        )

        # The step of the text, and no step that it leaves out.
        copy.write_text(text)
        if 'scan the drive again' in ret.stdout:
            list_copies(listing, t.base / 'texts')

        settled = run(*words)

        t.assertEqual(settled.returncode, 0, settled.stdout)

    def test_tidy_film_pin(t) -> None:
        facts = {'title': 'Film X', 'year': 2001}
        films = [film_document(facts, 1001), film_document(facts, 1002)]
        write_titles(t.base, ['movies/Film X (2001)'], films)

        # Two cycles, because the printed command changes the cache.
        asked = t.tidy_film('Film X (2001)')
        [command] = pins(asked.stdout)
        typed = t.enter(command.replace('<id>', '1002'))
        ret = t.tidy_film('Film X (2001)')

        t.assertEqual(typed.returncode, 0, typed.stdout)
        t.assert_settled(ret)

    def test_tidy_film_pinned_id_without_an_entry(t) -> None:
        tale, other = (
            film_document({'title': title, 'year': 2001}, ident)
            for title, ident in (('Tale', 1001), ('Film One', 1009))
        )
        answer = t.base / 'answer.json'
        answer.write_text(json.dumps(other))
        old = {**other, 'fetched': '2001-01-01T00:00:00Z'}
        absent = ([tale], '1009; hand over the')
        expired = ([tale, old], '1009 expired on 2001-06-30; hand over a new')
        folder = 'tale.2001'
        for pinned, way, (films, miss) in (
            (folder, 'take', absent),
            (folder, 'pin', absent),
            ('tale', 'take', absent),
            ('tale', 'pin', absent),
            (folder, 'take', expired),
        ):
            with t.subTest(pinned=pinned, way=way, miss=miss):
                rmtree(t.base / 'cache', ignore_errors=True)
                t.write_films([f'movies/{folder}'], films)
                t.enter(f'lookup pin --kind film --name {pinned} --id 1009')

                # Two cycles, because each way out changes the cache.
                asked = t.tidy_film(folder)
                [pin] = pins(asked.stdout)
                if way == 'take':
                    t.enter(f'lookup take --answer {answer}')
                else:
                    t.enter(pin.replace('<id>', '1001'))
                ret = t.tidy_film(folder)

                t.assertIn(
                    'question: a pin gives the folder to a film without a '
                    f'valid cache entry: miss: movie {miss} website answer '
                    "with 'lookup take', or pin another film with "
                    f"'lookup pin --kind film --name {pinned} --replace "
                    "--id <id>'",
                    asked.stdout,
                )
                t.assert_settled(ret)

        with t.subTest('a name that Kodi cuts beside a pin of the title'):
            folder = 'tale.extended.2001'
            rmtree(t.base / 'cache', ignore_errors=True)
            t.write_films([f'movies/{folder}'], [tale])
            t.enter('lookup pin --kind film --name tale --id 1009')

            # Each cycle follows the pin of the question before it.
            for question in ('folder to a film without', 'new name of this'):
                asked = t.tidy_film(folder)
                t.assertIn(
                    f'question: a pin gives the {question}', asked.stdout
                )
                t.enter(pins(asked.stdout)[0].replace('<id>', '1001'))
            ret = t.tidy_film(folder)

            t.assert_settled(ret)

    def test_tidy_film_pin_of_a_pinned_name(t) -> None:
        films = [
            film_document({'title': title, 'year': 2001}, ident)
            for ident, title in ((1001, 'Tale'), (1002, 'Film One'))
        ]
        films[0]['facts']['original_title'] = 'Film X'
        for label, folders, pinned, ident in (
            ('a miss', ['tale.2001'], 'tale', '1009'),
            ('2 folders', ['film.x.2001', 'tale.2001'], 'tale.2001', '1001'),
        ):
            with t.subTest(label):
                rmtree(t.base / 'cache', ignore_errors=True)
                t.write_films([f'movies/{name}' for name in folders], films)
                t.enter(f'lookup pin --kind film --name {pinned} --id {ident}')

                # Two cycles, because the printed commands change the cache.
                asked = t.tidy_film(folders[0])
                commands = pins(asked.stdout)
                typed = [
                    t.enter(command.replace('<id>', new)).returncode
                    for command, new in zip(
                        commands, ('1001', '1002'), strict=False
                    )
                ]
                ret = t.tidy_film(folders[0])

                t.assertEqual(typed, [0] * len(folders), commands)
                t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
                t.assertIn(f'--name {pinned} --replace --id', commands[-1])
                t.assertNotIn(commands[-1], ret.stdout)

    def test_tidy_show_pin_of_a_pinned_name(t) -> None:
        for folders, pinned, year in (
            (['Show X', 'show.x.2001'], 'show.x.2001', 2001),
            (['old.name', 'show.x'], 'old.name', None),
        ):
            with t.subTest(pinned=pinned):
                rmtree(t.base / 'cache', ignore_errors=True)
                write_library(t.base, folders, [show(7, 'Show X', year)])
                t.enter(f'lookup pin --kind tv --name {pinned} --id 7')

                asked = t.tidy(folders[0])
                commands = pins(asked.stdout)
                typed = [
                    t.enter(command.replace('<id>', '8')).returncode
                    for command in commands
                ]

                t.assertEqual(typed, [0, 0], commands)
                t.assertIn(
                    f"'lookup pin --kind tv --name {pinned} --replace "
                    "--id <id>'",
                    asked.stdout,
                )

    def test_tidy_film_cut_title(t) -> None:
        folder = 'tale.extended.2001'
        tale = film_document({'title': 'Tale', 'year': 2001}, 1002)
        for label, facts, question in (
            ('the film of the cut title', None, ''),
            (
                'the film of the whole title',
                {'title': 'Tale Extended', 'year': 2001},
                "question: the database title 'Tale Extended' gives the film ",
            ),
        ):
            with t.subTest(label):
                rmtree(t.base / 'cache', ignore_errors=True)
                t.write_films([f'movies/{folder}'], [tale])

                # Two cycles, because the answer changes the cache.
                asked = t.tidy_film(folder)
                [command] = pins(asked.stdout)
                if facts is None:
                    t.enter(command)
                else:
                    store(t.base / 'cache', film_document(facts))
                ret = t.tidy_film(folder)

                t.assertEqual(ret.returncode, 0, ret.stderr)
                t.assertIn(question, ret.stdout)
                t.assertEqual('question:' in ret.stdout, bool(question))

    def test_tidy_film_cut_title_of_a_pinned_name(t) -> None:
        folder = 'tale.extended.2001'
        films = [
            film_document({'title': 'Tale', 'year': 2001}, 1002),
            film_document({'title': 'Other', 'year': 2010}, 1003),
        ]
        t.write_films([f'movies/{folder}'], films)
        t.enter('lookup pin --kind film --name tale.2001 --id 1003')

        # Each cycle follows the first way out of the question before it.
        for question in ('a pin gives the new name ', 'Kodi cuts words of '):
            asked = t.tidy_film(folder)
            t.assertIn(f'question: {question}', asked.stdout)
            t.enter(pins(asked.stdout)[0])
        ret = t.tidy_film(folder)

        t.assert_settled(ret)

    def test_tidy_film_namesake(t) -> None:
        facts = {'title': 'Film X', 'original_title': 'Film Y', 'year': 2001}
        films = [
            film_document(facts, 1001),
            film_document({'title': 'Film Z', 'year': 2001}, 1002),
        ]
        folders = ['movies/Film Y (2001)', 'movies/film.x.2001']
        write_titles(t.base, folders, films)

        # Two cycles, because the printed commands change the cache.
        asked = t.tidy_film('Film Y (2001)')
        own, other = pins(asked.stdout)
        typed = [
            t.enter(own.replace('<id>', '1002')).returncode,
            t.enter(other.replace('<id>', '1001')).returncode,
        ]
        ret = t.tidy_film('Film Y (2001)')

        t.assertEqual(typed, [0, 0])
        t.assert_settled(ret)

    def test_tidy_film_merge(t) -> None:
        films = [film_document()]
        folders = ['movies/Film X (2001)', 'movies/film.x.2001']
        write_titles(t.base, folders, films)

        # Two cycles, because the remedy changes the library.
        asked = t.tidy_film('Film X (2001)')

        t.assertIn('merge the 2 folders by hand', asked.stdout)
        t.assertEqual(pins(asked.stdout), [])

        write_titles(t.base, ['movies/film.x.2001'], films)
        ret = t.tidy_film('film.x.2001')

        t.assert_settled(ret)

    def test_tidy_film_rename(t) -> None:
        films = [film_document()]
        write_titles(t.base, ['movies/あ (2001)'], films)

        # Two cycles, because the remedy changes the library.
        asked = t.tidy_film('あ (2001)')

        t.assertIn('rename the folder', asked.stdout)
        t.assertEqual(pins(asked.stdout), [])

        write_titles(t.base, ['movies/Film X (2001)'], films)
        ret = t.tidy_film('Film X (2001)')

        t.assert_settled(ret)

    def tidy_3d(t, name: str, stem: str) -> tuple[Path, str]:
        """Run tidy on the film folder `name` with the video `stem`, and
        return the output folder and the printed text."""
        video = f'movies/{name}/{stem}.mkv'
        write_save_file(
            t.base / 'lib.json',
            t.base / 'drive',
            [('d', f'movies/{name}'), ('f', video)],
        )
        (t.base / 'streams.tsv').write_text(
            f'{STREAM_HEADER}\n{video}\t1\tMatroska\t60\t\tAVC\t\t1280\t720'
            '\t8\t\t\ten:AAC:2:\t\t\n'
        )
        (t.base / 'streams.tsv').chmod(0o600)
        out = Path(mkdtemp(dir=t.base)) / 'tidy'
        ret = run(
            'tidy', f'movies/{name}', '--batch', f'{t.base}/lib.json',
            '--cache', f'{t.base}/cache', '--out', str(out),
        )  # fmt: skip
        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        return out, ret.stdout

    def assert_planned(t, out: Path, target: str) -> None:
        """Assert that plan and check pass on the tidy folder `out`, and
        that the plan holds the path `target`."""
        (t.base / 'damage.tsv').write_text('')
        (t.base / 'texts').mkdir(exist_ok=True)
        (t.base / 'crc32.tsv').write_text(
            'path\tsize\texpected\tactual\tresult\n'
        )
        (t.base / 'crc32.tsv').chmod(0o600)
        tables = ('--listing', f'{out}/listing.tsv',
                  '--catalog', f'{out}/catalog.toml')  # fmt: skip
        planned = run(
            'plan', *tables, '--streams', f'{t.base}/streams.tsv',
            '--damage', f'{t.base}/damage.tsv',
            '--crc32', f'{t.base}/crc32.tsv', '--texts', f'{t.base}/texts',
            '--verified-on', '2001-02-03', '--out', f'{out}/plan',
        )  # fmt: skip
        checked = run('check', *tables, '--plan', f'{out}/plan/plan.tsv')
        t.assertEqual(planned.returncode, 0, planned.stdout + planned.stderr)
        t.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        rows = (out / 'plan' / 'plan.tsv').read_text().splitlines()
        t.assertIn(target, [row.split('\t')[2] for row in rows])

    def test_tidy_film_layout_note(t) -> None:
        store(t.base / 'cache', film_document())

        # Two cycles, because the way out of the note changes the name.
        out, noted = t.tidy_3d('Film X (2001)', 'Film.X.2001.SBS.1080p-GRP')
        [label] = re.findall('such as (label = "[a-z0-9.]+"), then', noted)
        catalog = (out / 'catalog.toml').read_text()
        rule = 'movie = "film.x.2001"\n'
        (out / 'catalog.toml').write_text(
            catalog.replace(rule, f'{rule}{label}\n')
        )

        t.assertEqual(noted.count('a layout word that stands without 3D'), 1)
        t.assertIn(
            'set the key label of the rule of the film folder in', noted
        )
        t.assert_planned(out, 'movies/film.x.2001/film.x.2001.3d.sbs.mkv')

        out, printed = t.tidy_3d('film.x.2001', 'film.x.2001.3d.sbs')

        t.assertNotIn('layout word', printed)
        t.assert_planned(out, 'movies/film.x.2001/film.x.2001.3d.sbs.mkv')

    def test_tidy_film_layout_note_of_a_folder_title(t) -> None:
        store(t.base / 'cache', film_document())
        t.enter('lookup pin --kind film --name tale.tab.2001 --id 1001')
        for stem, words in (
            ('Tale.Tab.2001', []),
            ('Tale.Tab.2001.SBS.1080p-GRP', ['sbs']),
        ):
            with t.subTest(stem):
                _, printed = t.tidy_3d('Tale Tab (2001)', stem)

                found = re.findall(r'\.mkv \(([a-z.]+)\); to keep', printed)
                t.assertEqual(found, words, printed)

    def test_tidy_film_undated_cut_title(t) -> None:
        films = [
            film_document({'title': 'Tale', 'year': 2001}, 1001),
            film_document({'title': 'Other', 'year': 2001}, 1002),
        ]
        t.write_films(['movies/Tale.Extended'], films)

        # Two cycles, because the pin of the note changes the cache.
        noted = t.tidy_film('Tale.Extended')
        [command] = pins(noted.stdout)

        t.assert_settled(noted)
        t.assertIn(
            'note: the name tale.extended holds more words than the title of '
            "the film 'Tale' of 2001, which tidy takes for the folder: ",
            noted.stdout,
        )

        t.enter(command.replace('<id>', '1002'))
        ret = t.tidy_film('Tale.Extended')

        t.assert_settled(ret)
        t.assertNotIn('holds more words', ret.stdout)

    def test_identify_film_undated_cut_arrival(t) -> None:
        films = [
            film_document({'title': 'Tale', 'year': 2001}, 1001),
            film_document({'title': 'Other', 'year': 2001}, 1002),
        ]
        t.write_films(['movies/x'], films)

        # Two cycles, because the pin of the note changes the cache.
        noted = t.identify('Tale.3D')
        [command] = pins(noted.stdout)

        t.assert_settled(noted)
        t.assertIn(
            'note: the arrival name tale.3d holds more words than the title of '
            "the film 'Tale' of 2001, which identify takes for it: ",
            noted.stdout,
        )
        t.assertIn('movie = "tale.2001"', noted.stdout)

        t.enter(command.replace('<id>', '1002'))
        ret = t.identify('Tale.3D')

        t.assert_settled(ret)
        t.assertNotIn('holds more words', ret.stdout)
        t.assertIn('movie = "other.2001"', ret.stdout)

    def tidy_rules(t, name: str) -> str:
        """Run tidy on the film folder `name`, and return the printed text
        and the rules."""
        out, printed = t.tidy_3d(name, 'v')
        return printed + (out / 'catalog.toml').read_text()

    def test_film_undated_cut_title_of_a_new_film(t) -> None:
        tale, other = (
            film_document({'title': title, 'year': 2001}, ident)
            for title, ident in (('Tale', 1001), ('Film One', 1009))
        )
        answer = t.base / 'answer.json'
        answer.write_text(json.dumps(other))
        for label, printed in (
            ('tidy', t.tidy_rules),
            ('identify', lambda name: t.identify(name).stdout),
        ):
            with t.subTest(label):
                rmtree(t.base / 'cache', ignore_errors=True)
                t.write_films(['movies/x'], [tale])

                # Two cycles, because the steps of the note change the cache.
                noted = printed('Tale.Extended')
                [pin] = pins(noted)
                typed = [
                    t.enter(f'lookup take --answer {answer}').returncode,
                    t.enter(pin.replace('<id>', '1009')).returncode,
                ]
                ret = printed('Tale.Extended')

                t.assertIn("'lookup take', then pin the whole name", noted)
                t.assertEqual(typed, [0, 0])
                t.assertIn('movie = "film.one.2001"', ret)
                t.assertNotIn('holds more words', ret)

    def test_tidy_film_3d_without_a_year(t) -> None:
        for year in (1895, 2001):
            with t.subTest(year=year):
                store(t.base / 'cache', film_document({'title': 'Film One'}))
                facts = {'title': 'Film One', 'year': year}
                stem = f'film.one.{year}.3d.hsbs'

                # Two cycles, because the answer changes the cache.
                _, asked = t.tidy_3d('Film One', 'Film.One.3D.HSBS')
                store(t.base / 'cache', film_document(facts))
                out, printed = t.tidy_3d('Film One', 'Film.One.3D.HSBS')

                t.assertIn('look up the film with its year', asked)
                t.assertNotIn('question:', printed)
                t.assert_planned(out, f'movies/film.one.{year}/{stem}.mkv')

    def test_tidy_film_3d_title(t) -> None:
        facts = {'title': '3D Tab Tale', 'year': 2001}
        store(t.base / 'cache', film_document(facts))
        old = '3d.tab.tale.2001'

        # Two cycles for each name, because the remedy changes the library.
        for held, layout in (
            (f'{old}.3d.hsbs', 'hsbs'),
            (f'{old}.3d.tab', 'tab'),
            ('Tale.3D.1080p', 'hsbs'),
        ):
            with t.subTest(held):
                _, asked = t.tidy_3d(old, held)

                t.assertIn('a movie name that holds the year', asked)
                t.assertIn('for the video name <folder>.<label>', asked)
                t.assertNotIn(f"{old}.3d.hsbs'", asked)

                t.enter('lookup pin --kind film --name tale --id 1001')
                stem = f'tale.2001.3d.{layout}'
                out, printed = t.tidy_3d('tale.2001', stem)

                t.assertNotIn('question:', printed)
                t.assert_planned(out, f'movies/tale.2001/{stem}.mkv')

    def test_tidy_film_name_of_another_film(t) -> None:
        films = [
            film_document({'title': title, 'year': 2001}, ident)
            for ident, title in ((1001, 'Tale Extended'), (1002, 'Tale'))
        ]
        for film in films:
            store(t.base / 'cache', film)
        t.enter('lookup pin --kind film --name tale.2001 --id 1001')
        old, new = 'tale.2001', 'tale.long.2001'

        # Each cycle follows the next step of the printed line.
        out, asked = t.tidy_3d(old, old)
        give, pin = re.findall("'(lookup pin [^']*)'", asked)
        (out / 'catalog.toml').write_text(
            "[[rule]]\nmatch = '^movies/tale\\.2001/'\n"
            f'movie = "{new}"\ntmdb = 1001\n'
        )
        t.assert_planned(out, f'movies/{new}/{new}.mkv')
        typed = [
            t.enter(pin.replace('<movie>', new)).returncode,
            t.enter(give).returncode,
        ]
        _, renamed = t.tidy_3d(new, new)
        arrived = t.identify('Tale.2001.1080p', '--id', '1002')
        _, added = t.tidy_3d(old, old)

        t.assertEqual(typed, [0, 0])
        t.assertNotIn('question:', renamed)
        t.assertIn(f'note: the film keeps the name {new} by hand', renamed)
        t.assert_settled(arrived)
        t.assertIn(f'new\tpath=movies/{old}/{old}.mkv\t', arrived.stdout)
        t.assertNotIn('question:', added)
        t.assertNotIn('note: the film keeps', added)

    def test_tidy_film_name_that_kodi_cuts(t) -> None:
        film = film_document({'title': 'Tale', 'year': 2001}, 1002)
        store(t.base / 'cache', film)
        facts = {'title': 'Tale Extended', 'year': 2005}
        look_up = 'look up the film with its year, hand over the answer with'
        for label, held, new, step in (
            ('a film of another year', facts, 'tale.long.2005', ''),
            (
                'a film without a year',
                {'title': 'Tale Extended'},
                'long.tale.2005',
                look_up,
            ),
        ):
            with t.subTest(label):
                store(t.base / 'cache', film_document(held, 1001))
                t.enter(
                    'lookup pin --kind film --name tale.2001 --replace '
                    '--id 1001'
                )

                # Each cycle follows the next step of the printed line.
                out, asked = t.tidy_3d('tale.2001', 'tale.2001')

                t.assertIn(f'; else {step}', asked)
                t.assertNotIn('rename the folder by hand', asked)

                store(t.base / 'cache', film_document(facts, 1001))
                (out / 'catalog.toml').write_text(
                    "[[rule]]\nmatch = '^movies/tale\\.2001/'\n"
                    f'movie = "{new}"\ntmdb = 1001\n'
                )
                t.assert_planned(out, f'movies/{new}/{new}.mkv')
                _, pin = re.findall("'(lookup pin [^']*)'", asked)
                t.enter(pin.replace('<movie>', new))
                out, renamed = t.tidy_3d(new, new)

                t.assertNotIn('question:', renamed)
                rules = (out / 'catalog.toml').read_text()
                t.assertIn(f'movie = "{new}"\ntmdb = 1001\n', rules)

    def test_tidy_pin_of_the_title_beside_the_film_of_the_year(t) -> None:
        film = film_document({'title': 'Tale', 'year': 2005}, 1002)
        store(t.base / 'cache', film)
        pin = 'lookup pin --kind film --name tale.2005 --replace --id'
        for title, ident in (
            ('Tale', 1002),
            ('Tale', 1001),
            ('Tale 2005', 1002),
            ('Tale 2005', 1001),
        ):
            with t.subTest(title=title, ident=ident):
                store(t.base / 'cache', film_document({'title': title}, 1001))
                (t.base / 'cache/pins.json').unlink(missing_ok=True)
                t.enter('lookup pin --kind film --name tale --id 1001')

                # Two cycles, because the printed command changes the cache.
                _, asked = t.tidy_3d('tale.2005', 'tale.2005')
                commands = re.findall("'(lookup pin [^']*)'", asked)

                t.assertEqual(commands, [f'{pin} 1002', f'{pin} 1001'])

                t.enter(f'{pin} {ident}')
                out, settled = t.tidy_3d('tale.2005', 'tale.2005')

                t.assertNotIn('question:', settled)
                rules = (out / 'catalog.toml').read_text()
                t.assertIn(f'movie = "tale.2005"\ntmdb = {ident}\n', rules)

    def test_tidy_name_of_a_film_without_a_year(t) -> None:
        store(t.base / 'cache', film_document({'title': 'Tale Long'}, 1001))
        t.enter('lookup pin --kind film --name tale.2001 --id 1001')

        # Two cycles, because the remedy changes the library.
        _, asked = t.tidy_3d('tale.2001', 'tale.2001')
        names = re.findall(r'rename the folder by hand to ([\w.]+)', asked)

        t.assertEqual(names, ['tale.long'])

        out, renamed = t.tidy_3d(names[0], names[0])

        t.assertNotIn('question:', renamed)
        t.assertIn('tmdb = 1001\n', (out / 'catalog.toml').read_text())

    def test_tidy_title_with_a_year_word_of_another_year(t) -> None:
        for ident, year in ((1001, 2010), (1002, 2005)):
            facts = {'title': 'Tale 2001', 'year': year}
            store(t.base / 'cache', film_document(facts, ident))
        t.enter('lookup pin --kind film --name tale.2001 --id 1001')

        # Two cycles, because the remedy changes the library.
        _, asked = t.tidy_3d('tale.2001', 'tale.2001')
        names = re.findall(r'rename the folder by hand to ([\w.]+)', asked)

        t.assertEqual(names, ['tale.2001.2010'])

        out, renamed = t.tidy_3d(names[0], names[0])

        t.assertNotIn('question:', renamed)
        t.assertIn('tmdb = 1001\n', (out / 'catalog.toml').read_text())

    def test_tidy_pin_of_another_title(t) -> None:
        for ident, title in ((1002, 'Tale'), (1003, 'Third')):
            facts = {'title': title, 'year': 2001}
            store(t.base / 'cache', film_document(facts, ident))
        t.enter('lookup pin --kind film --name old.name.2001 --id 1002')
        t.enter('lookup pin --kind film --name tale.2001 --id 1003')
        old, new = 'Old Name (2001)', 'tale.long.2001'

        # The rule by hand comes first, because the first command ends the
        # question.
        out, asked = t.tidy_3d(old, 'v')
        give, _ = re.findall("'(lookup pin [^']*)'", asked)
        (out / 'catalog.toml').write_text(
            "[[rule]]\nmatch = '^movies/Old Name \\(2001\\)/'\n"
            f'movie = "{new}"\ntmdb = 1002\n'
        )
        t.assert_planned(out, f'movies/{new}/{new}.mkv')
        typed = t.enter(give)
        _, settled = t.tidy_3d(old, 'v')
        _, renamed = t.tidy_3d('tale.2001', 'tale.2001')

        t.assertIn('question: a pin gives the new name of this folder', asked)
        t.assertEqual(typed.returncode, 0, typed.stdout)
        t.assertNotIn('question:', settled + renamed)

    def test_tidy_show_pin_of_another_title(t) -> None:
        shows = [show(7, 'Show X', 2001), show(8, 'Third', 2001)]
        write_library(t.base, ['old.name'], shows)
        t.enter('lookup pin --kind tv --name old.name --id 7')
        t.enter('lookup pin --kind tv --name show.x --id 8')

        # Two cycles, because the printed command changes the cache.
        asked = t.tidy('old.name')
        give, _ = re.findall("'(lookup pin [^']*)'", asked.stdout)
        t.enter(give)
        ret = t.tidy('old.name')

        t.assertIn(
            'question: a pin gives the new name of this folder', asked.stdout
        )
        t.assert_settled(ret)

    def test_tidy_film_layout(t) -> None:
        facts = {'title': 'Tale & Tab', 'year': 2001}
        store(t.base / 'cache', film_document(facts))
        t.enter('lookup pin --kind film --name tale.and.tab --id 1001')
        folder = 'Tale and Tab (2001)'

        # Two cycles, because the remedy changes the library.
        _, asked = t.tidy_3d(folder, 'Tale.and.Tab.3D.1080p')
        [name] = re.findall(r"such as '([\w.]+)\.3d\.hsbs'", asked)
        out, printed = t.tidy_3d(folder, f'{name}.3d.tab')

        t.assertNotIn('question:', printed)
        t.assert_planned(out, 'movies/tale.tab.2001/tale.tab.2001.3d.tab.mkv')

    def test_tidy_pin_of_another_year(t) -> None:
        shows = [show(7, 'Show X', 2001), show(8, 'Show X', 2011)]
        write_library(t.base, ['show.x.2011'], shows)
        t.enter('lookup pin --kind tv --name show.x --id 7')

        # Two cycles, because the printed command changes the cache.
        stopped = t.tidy('show.x.2011')
        [command] = pins(stopped.stdout)
        typed = t.enter(command)

        t.assertEqual(stopped.returncode, 1, stopped.stdout)
        t.assertNotIn('--year', stopped.stdout)
        t.assertEqual(typed.returncode, 0, typed.stdout + typed.stderr)

        ret = t.tidy('show.x.2011')

        t.assert_settled(ret)

    def test_check_library_width(t) -> None:
        staged = {'staging/X.S01E100.B.mkv': ''}
        videos = {
            'shows/x/x.s01e99.a.mkv': '',
            'shows/x/x.s01e98.mkv': '',
            'shows/x/X.S01E97.mkv': '',
            'shows/x/extras/X.Trailer.mkv': '',
        }
        info = {
            'shows/x/INFO.yaml': 'files:\n  x.s01e99.a.mkv:\n    source: old\n'
        }
        show = "show = 'x'\nregular_seasons = 1\n\n"
        rule = f"[[rule]]\nmatch = '^staging/'\n{show}"
        keep = "action = 'keep'\n\n"
        # Beside the rules of the line, extras/ takes a keep rule.
        for name, held, rules, way_out in (
            ('with an INFO.yaml', info | videos,
             ("[[rule]]\nmatch = '^shows/x/INFO[.]yaml$'\naction = 'remove'\n"
              "kept_entries = ['x.s01e99.a.mkv']\n\n"
              f"[[rule]]\nmatch = '^shows/x/(X|x[.]s01e98)'\n{show}"
              f"[[rule]]\nmatch = '^shows/x/(x[.]s01e99|extras/)'\n{keep}"),
             ('INFO.yaml a remove rule with kept_entries, each video outside '
              'extras/ with a capital letter in its name or without an entry '
              'a rule with the show that also fits its subtitles, .nfo files '
              'and images, and each other file a keep rule')),
            ('without an INFO.yaml', videos,
             (f"[[rule]]\nmatch = '^shows/x/[^/]+$'\n{show}"
              f"[[rule]]\nmatch = '^shows/x/extras/'\n{keep}"),
             ('each file of shows/x outside extras/ a rule with the show, not '
              'a keep rule')),
        ):  # fmt: skip
            library = t.library_of(held)

            with t.subTest(f'refuses 2 widths in a folder {name}'):
                t.plan(f'staged {name}', staged, rule)

                ret = t.check(f'staged {name}', library)

                t.assertEqual(ret.returncode, 1, ret.stderr)
                t.assertIn(
                    '; --library holds videos of 2 digits: list all files of '
                    'shows/x and the new videos in 1 listing, give '
                    f'{way_out}, and run plan again\n',
                    ret.stdout,
                )

            with t.subTest(f'passes the plan of the whole folder {name}'):
                t.plan(f'whole {name}', held | staged, rules + rule)

                ret = t.check(f'whole {name}', library)

                t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)

    def test_check_library_width_of_the_library(t) -> None:
        staged = {'staging/X.S01E02.B.mkv': ''}
        rule = (
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\nregular_seasons = 1\n"
        )
        library = t.library_of({'shows/x/x.s01e001.a.mkv': ''})
        for name, keys, code in (
            ('refuses 2 digits beside 3 digits', '', 1),
            ('passes with episode_digits = 3', 'episode_digits = 3\n', 0),
        ):
            with t.subTest(name):
                t.plan(f'plan-{code}', staged, rule + keys)
                ret = t.check(f'plan-{code}', library)
                t.assertEqual(ret.returncode, code, ret.stdout + ret.stderr)

    def library_of(t, files: dict[str, str]) -> str:
        """Return the path of a new save file that lists `files`."""
        listing = t.base / 'library.tsv'
        listing.write_text(''.join(f'f\t9\t{path}\n' for path in files))
        batch = t.base / 'library.json'
        batch.unlink(missing_ok=True)
        ret = run(
            'inspect', 'import', '--listing', str(listing),
            '--batch', str(batch),
        )  # fmt: skip
        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
        return str(batch)

    def check(t, name: str, library: str) -> CompletedProcess[str]:
        """Run check with the save file `library` on the plan in the folder
        `name`."""
        base = t.base / name
        return run(
            'check', '--listing', f'{base}/listing.tsv',
            '--plan', f'{base}/plan/plan.tsv',
            '--catalog', f'{base}/catalog.toml', '--library', library,
        )  # fmt: skip
