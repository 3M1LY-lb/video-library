"""The episode codes that `tidy` and `plan` give a video of 2 or more
episodes."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_tidy import proof_document, store
from video_library.cli import main

FOLDER = 'shows/show.x'
BOTH = 'show.x.s01e01e02.tale'
FIRST = 'show.x.s01e01.tale'
SOURCE = 'Show.X.S01E01E02.DVDRip.Xvid-GRP'
# The ends of the names of a video and of the files that follow it.
TAILS = ('.avi', '.en.srt', '.nfo', '-thumb.jpg')
# The INFO.yaml of a video that holds an episode that its name does not state.
RECORD = f'files:\n  {FIRST}.avi:\n    episodes: s01e01-s01e02\n'


class FirstCodeTests(TestCase):
    """Integration tests for video_library.cli.main: tidy, then plan, on a
    video of 2 episodes and the files that follow it."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.runs = 0
        t.store_titles('Tale (1)', 'Tale (2)')

    def store_titles(t, *titles: str) -> None:
        """Write the cache entry of the show with the episodes of
        `titles`."""
        document = proof_document()
        document['facts']['seasons'][1]['episodes'] = [
            {'number': number, 'title': title}
            for number, title in enumerate(titles, start=1)
        ]
        store(t.base / 'cache', document)

    def run_main(t, *words: str) -> str:
        """Return the printed text of a command."""
        with redirect_stdout(StringIO()) as printed:
            main([*words])
        return printed.getvalue()

    def tidied(t, stem: str, info: str, *flags: str) -> str:
        """Run `tidy` with `flags` on a folder with the video `stem`, its
        followers, and the INFO.yaml `info`, and return the printed text."""
        t.runs += 1
        t.out = t.base / f'tidy{t.runs}'
        t.drive = t.base / f'drive{t.runs}'
        folder = t.drive / FOLDER
        folder.mkdir(parents=True)
        for tail in TAILS:
            text = '<episodedetails></episodedetails>\n'
            (folder / f'{stem}{tail}').write_text(text)
        if info:
            (folder / 'INFO.yaml').write_text(info)
        batch = f'{t.out}.json'
        t.run_main('inspect', 'scan', '--root', str(t.drive), '--batch', batch)
        return t.run_main(
            'tidy', FOLDER, '--batch', batch, '--cache', f'{t.base}/cache',
            '--texts', str(t.drive), '--out', str(t.out), *flags,
        )  # fmt: skip

    def planned(t) -> set[str]:
        """Run `plan` on the files of `tidy`, and return the name of each
        file that it leaves in the folder, without the INFO.yaml."""
        t.said = t.run_main(
            'plan', '--listing', f'{t.out}/listing.tsv',
            '--streams', f'{t.out}/no-streams.tsv',
            '--damage', f'{t.out}/no-damage.tsv',
            '--crc32', f'{t.out}/no-crc32.tsv', '--texts', str(t.drive),
            '--catalog', f'{t.out}/catalog.toml',
            '--verified-on', '2001-02-03', '--out', f'{t.out}/plan',
        )  # fmt: skip
        rows = (t.out / 'plan/plan.tsv').read_text().splitlines()
        return {
            new.rpartition('/')[2]
            for action, _, new, *_ in (row.split('\t') for row in rows)
                if action in ('move', 'keep')
        }  # fmt: skip

    def count_line(t) -> str:
        """Return the lines after the title in the rule of the video."""
        text = (t.out / 'catalog.toml').read_text()
        rule = text.partition('title = ')[2].partition('\n[[')[0]
        return rule.partition('\n')[2].rstrip('\n')

    def test_count_line(t) -> None:
        for name, stem, info, line in (
            ('a library name of 2 codes', BOTH, '', 'episode_count = 2'),
            ('a source name', SOURCE, '', '# episode_count = 2'),
            ('a line episodes', FIRST, RECORD, '# episode_count = 2'),
            ('a video of 1 episode', FIRST, '', ''),
        ):
            with t.subTest(name):
                t.tidied(stem, info)

                ret = t.count_line()

                t.assertEqual(ret, line)

    def test_names(t) -> None:
        """The video and each file that follows it take 1 stem. `tidy`
        writes a `keep` rule only for a follower that keeps its name and is
        no text subtitle."""
        for name, stem, info, new, kept in (
            ('a library name of 2 codes', BOTH, '', BOTH, 2),
            ('a source name', SOURCE, '', FIRST, 0),
            ('a line episodes', FIRST, RECORD, FIRST, 2),
        ):
            with t.subTest(name):
                t.tidied(stem, info)
                catalog = (t.out / 'catalog.toml').read_text()

                ret = t.planned()

                t.assertEqual(ret, {f'{new}{tail}' for tail in TAILS})
                t.assertEqual(catalog.count('"keep"'), kept)

    def test_codes(t) -> None:
        """The choice of `--codes` sets the line and the names, whatever the
        old name states."""
        for choice, stem, info, line, new in (
            ('held', BOTH, '', 'episode_count = 2', BOTH),
            ('first', BOTH, '', '# episode_count = 2', FIRST),
            ('first', SOURCE, '', '# episode_count = 2', FIRST),
            ('first', FIRST, RECORD, '# episode_count = 2', FIRST),
            ('all', BOTH, '', 'episode_count = 2', BOTH),
            ('all', SOURCE, '', 'episode_count = 2', BOTH),
            ('all', FIRST, RECORD, 'episode_count = 2', BOTH),
        ):
            with t.subTest(choice, stem=stem):
                t.tidied(stem, info, '--codes', choice)

                ret = t.planned()

                t.assertEqual(ret, {f'{new}{tail}' for tail in TAILS})
                t.assertEqual(t.count_line(), line)

    def test_notes(t) -> None:
        """`tidy` names the videos that lose codes, and those that keep them
        by their name. `plan` names those that lose codes."""
        lost = f'note: 1 video gets only its first code: {FOLDER}/'
        kept = f'note: 1 video keeps each code of its name: {FOLDER}/'
        for choice, stem, info, start, planned in (
            ('held', BOTH, '', kept, False),
            ('held', SOURCE, '', lost, True),
            ('held', FIRST, RECORD, '', False),
            ('held', FIRST, '', '', False),
            ('first', BOTH, '', lost, True),
            ('all', SOURCE, '', '', False),
        ):
            with t.subTest(choice, stem=stem):
                printed = t.tidied(stem, info, '--codes', choice)
                t.planned()

                ret = [
                    [
                        line.partition(';')[0]
                        for line in text.splitlines()
                            if 'each code' in line
                    ]
                    for text in (printed, t.said)
                ]  # fmt: skip

                notes = [f'{start}{stem}.avi'] if start else []
                t.assertEqual(ret, [notes, notes if planned else []])

    def test_names_of_an_active_line(t) -> None:
        t.tidied(SOURCE, '')
        path = t.out / 'catalog.toml'
        path.write_text(path.read_text().replace('# episode_', 'episode_'))

        ret = t.planned()

        t.assertEqual(ret, {f'{BOTH}{tail}' for tail in TAILS})

    def test_second_tidy(t) -> None:
        t.tidied(SOURCE, '')
        t.planned()
        [info] = t.out.glob('plan/preview/shows/show.x/INFO.yaml')

        ret = t.tidied(FIRST, info.read_text())

        t.assertIn('renamed: 0\n', ret)
        t.assertEqual(t.count_line(), '# episode_count = 2')

    def test_ruling_by_a_line_episodes(t) -> None:
        """The video holds 2 episodes without a shared title, as a name of 2
        codes does, so its title is still a choice."""
        t.store_titles('Tale', 'Other')

        ret = t.tidied(FIRST, RECORD)

        t.assertIn('rulings: 1\n', ret)
        t.assertIn('two-codes.1', ret)
