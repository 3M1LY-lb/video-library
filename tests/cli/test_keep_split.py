"""CLI tests for the `keep` rules that `tidy` writes beside a video of 2
episodes, after an edit of the rule of the video."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.cli.test_cli import recent, run, save_file_text, store, tmdb_show

FOLDER = 'shows/show.x'
OLD = f'{FOLDER}/show.x.s01e01e02.tale'
NEW = f'{FOLDER}/show.x.s01e01.tale'
TAILS = ('-thumb.jpg', '.avi', '.en.srt', '.nfo')


class KeepSplitTests(TestCase):
    """CLI tests for the video-library plan command."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        listing = [('d', 'shows'), ('d', FOLDER)]
        listing += [('f', f'{OLD}{tail}') for tail in TAILS]
        saved = json.loads(save_file_text(listing))
        saved['root'] = str(t.base / 'drive')
        batch = t.base / 'lib.json'
        batch.write_text(json.dumps(saved))
        titles = enumerate(('Tale (1)', 'Tale (2)'), 1)
        episodes = [{'number': n, 'title': title} for n, title in titles]
        season = {'number': 1, 'name': 'Season 1', 'episodes': episodes}
        facts = {'title': 'Show X', 'year': 2001, 'seasons': [season]}
        store(t.base / 'cache', {**tmdb_show(recent()), 'facts': facts})
        copy = t.base / 'texts' / f'{OLD}.nfo'
        copy.parent.mkdir(parents=True)
        copy.write_text('<episodedetails></episodedetails>\n')
        t.tidy = t.base / 'tidy'
        ret = run(
            'tidy', FOLDER, '--batch', str(batch),
            '--cache', str(t.base / 'cache'), '--out', str(t.tidy),
        )  # fmt: skip
        t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)

    def planned(t, catalog: str) -> subprocess.CompletedProcess[str]:
        """Run `plan` on the listing of `tidy` and on `catalog`."""
        path = t.base / 'catalog.toml'
        path.write_text(catalog)
        return run(
            'plan', '--listing', str(t.tidy / 'listing.tsv'),
            '--streams', str(t.tidy / 'no-streams.tsv'),
            '--damage', str(t.tidy / 'no-damage.tsv'),
            '--crc32', str(t.tidy / 'no-crc32.tsv'),
            '--texts', str(t.base / 'texts'), '--catalog', str(path),
            '--verified-on', '2001-02-03', '--out', str(t.base / 'plan'),
        )  # fmt: skip

    def test_video_of_2_episodes_with_1_code(t) -> None:
        title = 'title = "Tale"\n'
        text = (t.tidy / 'catalog.toml').read_text()
        t.assertEqual((text.count(title), text.count('"keep"')), (1, 3))
        catalog = text.replace(title, f'{title}episode_count = 1\n')

        with t.subTest('stops at the keep rules of its files'):
            ret = t.planned(catalog)

            t.assertEqual(
                ret.stdout,
                'plan stopped: keep rule of a file whose video takes a new '
                'name: shows/show.x/show.x.s01e01e02.tale-thumb.jpg of '
                'shows/show.x/show.x.s01e01e02.tale.avi, '
                'shows/show.x/show.x.s01e01e02.tale.en.srt of '
                'shows/show.x/show.x.s01e01e02.tale.avi, '
                'shows/show.x/show.x.s01e01e02.tale.nfo of '
                'shows/show.x/show.x.s01e01e02.tale.avi; '
                'take each of these rules out of the catalog, so that the '
                'file follows its video, or give the video a rule that keeps '
                'its name\n',
            )
            t.assertEqual(ret.returncode, 1)

        with t.subTest('moves each file without those keep rules'):
            tables = catalog.split('\n\n')
            free = [table for table in tables if '"keep"' not in table]

            ret = t.planned('\n\n'.join(free))

            t.assertEqual(ret.returncode, 0, ret.stdout + ret.stderr)
            lines = (t.base / 'plan' / 'plan.tsv').read_text().splitlines()
            t.assertEqual(
                [line.split('\t')[:3] for line in lines],
                [
                    *(['move', f'{OLD}{tail}', f'{NEW}{tail}']
                      for tail in TAILS),
                    ['create', '', f'{FOLDER}/INFO.yaml'],
                ],
            )  # fmt: skip
