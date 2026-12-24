"""CLI tests for the ways out that the printed lines name: each test runs
the printed command as it reads, then the first command again."""

import re
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import mkdtemp
from unittest import TestCase

from tests.cli.test_cli import run
from tests.integration.test_folder_name import write_library as write_titles
from tests.integration.test_show_title import scratch, show, write_library
from tests.integration.test_tidy import film_document

_PIN = re.compile(r'lookup pin(?: --[a-z]+(?: [\w<][\w.<>-]*)?)+')


def pins(printed: str) -> list[str]:
    """Return each `lookup pin` command of the text `printed`."""
    return _PIN.findall(printed)


class WaysOutTests(TestCase):
    """CLI tests for the ways out of video-library identify and tidy."""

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

    def tidy(t, folder: str) -> CompletedProcess[str]:
        """Run tidy on the show folder `folder` into a new folder."""
        out = Path(mkdtemp(dir=t.base)) / 'tidy'
        return run(
            'tidy', f'shows/{folder}', '--batch', f'{t.base}/lib.json',
            '--cache', f'{t.base}/cache', '--out', str(out),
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
