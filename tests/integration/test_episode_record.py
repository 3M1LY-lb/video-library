"""The line `episodes` of an entry of an `INFO.yaml`: the episodes that a
video holds and its name does not state."""

import shlex
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_tidy import proof_document, store
from video_library.cli import main

FOLDER = 'shows/show.x'
OLD = 'Show.X.S01E01E02.Tale'
NEW = 'show.x.s01e01.tale'
VALUES = '    source: DVD\n    video: Xvid\n    group: GRP\n'
LINE = '    episodes: s01e01-s01e02\n'
# The rules of a plan that gives the video 1 of its 2 episodes. tidy keeps a
# name that differs from its target only in case.
CATALOG = """\
[[rule]]
match = 'INFO\\.yaml$'
action = 'remove'

[[rule]]
match = '^shows/show\\.x/'
show = 'show.x'
regular_seasons = 1
episode_count = 1
"""


class SecondTidyTests(TestCase):
    """Integration tests for the line `episodes` with
    video_library.cli.main: tidy, plan, check, and apply on a drive, then
    tidy on the result."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)
        t.drive = t.base / 'drive'
        t.folder = t.drive / FOLDER
        t.folder.mkdir(parents=True)

    def store_titles(t, *titles: str) -> None:
        """Write the cache entry of the show with the episodes of
        `titles`."""
        document = proof_document()
        document['facts']['seasons'][1]['episodes'] = [
            {'number': number, 'title': title}
            for number, title in enumerate(titles, start=1)
        ]
        store(t.base / 'cache', document)

    def run_main(t, *words: str) -> tuple[int, str]:
        """Return the exit code and the printed text of a command."""
        with redirect_stdout(StringIO()) as printed:
            code = main([*words])
        return code, printed.getvalue()

    def tidied(t, name: str, *flags: str) -> str:
        """Scan the drive, run tidy with `flags` on the show into the new
        folder `name`, and return the printed text."""
        batch = f'{t.base}/{name}.json'
        t.run_main('inspect', 'scan', '--root', str(t.drive), '--batch', batch)
        _, printed = t.run_main(
            'tidy', FOLDER, '--batch', batch, '--cache', f'{t.base}/cache',
            '--out', f'{t.base}/{name}', *flags,
        )  # fmt: skip
        return printed

    def apply(t, name: str, printed: str) -> str:
        """Run the plan command that tidy printed for the folder `name`,
        check the plan, move the files, and return the new INFO.yaml."""
        out = f'{t.base}/{name}'
        [plan] = [
            line.replace('<texts>', str(t.drive))
            for line in printed.splitlines()
                if line.startswith('video-library plan ')
        ]  # fmt: skip
        inputs = [
            '--listing', f'{out}/listing.tsv',
            '--plan', f'{out}/plan/plan.tsv',
            '--catalog', f'{out}/catalog.toml',
        ]  # fmt: skip
        for words in (
            shlex.split(plan)[1:],
            ['check', *inputs],
            ['apply', *inputs, '--root', str(t.drive),
             '--journal', f'{t.base}/{name}.journal', '--real'],
        ):  # fmt: skip
            code, said = t.run_main(*words)
            t.assertEqual(code, 0, said)
        return (t.folder / 'INFO.yaml').read_text()

    def test_renamed(t) -> None:
        """The drive goes through 2 rounds, because the first plan writes
        the line that the second tidy reads."""
        t.store_titles('Tale (1)', 'Tale (2)')
        for name in ('.avi', '.en.srt', '-thumb.jpg'):
            (t.folder / f'{OLD}{name}').write_text('x')
        (t.folder / f'{OLD}.nfo').write_text(
            '<episodedetails></episodedetails>\n'
        )
        (t.folder / 'INFO.yaml').write_text(
            f'files:\n  s01e01-s01e02:\n{VALUES}'
        )

        first = t.tidied('first', '--texts', str(t.drive))
        (t.base / 'first/catalog.toml').write_text(CATALOG)
        info = t.apply('first', first)

        t.assertEqual(info, f'files:\n  {NEW}.avi:\n{VALUES}{LINE}')
        t.assertEqual(
            sorted(path.name for path in t.folder.iterdir()),
            ['INFO.yaml', f'{NEW}-thumb.jpg', f'{NEW}.avi', f'{NEW}.en.srt',
             f'{NEW}.nfo'],
        )  # fmt: skip

        with t.subTest('with --texts'):
            ret = t.tidied('second', '--texts', str(t.drive))

            t.assertIn('renamed: 0\n', ret)

        with t.subTest('with --texts and a choice of the titles'):
            ret = t.tidied(
                'choice', '--texts', str(t.drive), '--titles', 'database'
            )

            t.assertIn('renamed: 0\n', ret)

        with t.subTest('the held title is the shared title'):
            ret = t.tidied('held', '--texts', str(t.drive), '--titles', 'held')

            t.assertIn('renamed: 0\n', ret)
            t.assertNotIn('differs from the database', ret)

        with t.subTest('without --texts'):
            ret = t.tidied('third', '--titles', 'database')

            t.assertIn('renamed: 1\n', ret)

    def test_kept_entry(t) -> None:
        """The old entry has the file name of the video as its key, and a
        rule keeps it."""
        t.store_titles('Tale (1)', 'Tale (2)')
        (t.folder / f'{OLD}.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(f'files:\n  {OLD}.avi:\n{VALUES}')
        action = "action = 'remove'\n"
        kept = f"{action}kept_entries = ['{OLD}.avi']\n"
        first = t.tidied('first', '--texts', str(t.drive))
        catalog = CATALOG.replace(action, kept)
        (t.base / 'first/catalog.toml').write_text(catalog)

        ret = t.apply('first', first)

        t.assertEqual(ret, f'files:\n  {NEW}.avi:\n{VALUES}{LINE}')

        with t.subTest('a second tidy'):
            second = t.tidied('second', '--texts', str(t.drive))

            t.assertIn('renamed: 0\n', second)

    def test_lacking_episode(t) -> None:
        t.store_titles('Tale')
        (t.folder / f'{NEW}.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(f'files:\n  {NEW}.avi:\n{LINE}')

        ret = t.tidied('held', '--texts', str(t.drive), '--titles', 'held')

        t.assertIn('rulings: 1\n', ret)

    def test_note(t) -> None:
        t.store_titles('Tale (1)', 'Tale (2)')
        (t.folder / 'show.x.s01e01.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(
            f'files:\n  show.x.s01e01.avi:\n{LINE}'
        )

        ret = t.tidied('note', '--texts', str(t.drive), '--titles', 'database')

        t.assertIn(
            "note: the video 'shows/show.x/show.x.s01e01.avi' of 2 episodes "
            "by its line episodes takes the title 'Tale', without its part "
            'markers\n',
            ret,
        )

    def test_note_of_a_code_key(t) -> None:
        t.store_titles('Tale (1)', 'Tale (2)')
        (t.folder / f'{NEW}.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(f'files:\n  s01e01:\n{LINE}')

        ret = t.tidied('note', '--texts', str(t.drive), '--codes', 'all')

        t.assertIn(
            'note: a line episodes stands under a key with 1 code, so tidy '
            'does not read it: s01e01 in shows/show.x/INFO.yaml; to count the '
            'episodes of the line, put the file name of the video in place of '
            'the key, or move the line into the entry of that file name when '
            'the INFO.yaml holds one, in the old file and its copy, then scan '
            'the drive again\n',
            ret,
        )

    def test_code_key_without_a_video(t) -> None:
        """No video of the folder states the code of the key."""
        t.store_titles('Tale (1)', 'Tale (2)', 'Other')
        (t.folder / 'show.x.s01e03.other.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(f'files:\n  s01e01:\n{LINE}')

        ret = t.tidied('note', '--texts', str(t.drive))

        t.assertIn('renamed: 0\n', ret)
        t.assertNotIn('a line episodes', ret)

    def test_videos_without_a_code(t) -> None:
        """With `--titles held`, a lacking or unreadable text copy does not
        stop the run."""
        t.store_titles('Tale (1)', 'Tale (2)')
        (t.folder / 'show.x.special.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(
            'files:\n  show.x.special.avi: {source: DVD}\n'
        )
        empty = t.base / 'texts'
        empty.mkdir()

        for name, texts in (('lacking', empty), ('unreadable', t.drive)):
            with t.subTest(name):
                ret = t.tidied(name, '--texts', str(texts), '--titles', 'held')

                t.assertTrue((t.base / name / 'catalog.toml').exists())
                t.assertNotIn('tidy stopped', ret)

    def test_lacking_copy(t) -> None:
        t.store_titles('Tale (1)', 'Tale (2)')
        (t.folder / f'{NEW}.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(f'files:\n  {NEW}.avi:\n')
        texts = t.base / 'texts'
        texts.mkdir()

        ret = t.tidied('stop', '--texts', str(texts), '--titles', 'database')

        t.assertEqual(
            ret,
            'tidy stopped: no file shows/show.x/INFO.yaml, or no text copy of '
            'it: copy the file from the drive to that path below the folder '
            'of --texts, or scan the drive again when it does not hold the '
            'file\n',
        )
        t.assertFalse((t.base / 'stop').exists())

    def test_stop(t) -> None:
        t.store_titles('Tale (1)', 'Tale (2)')
        (t.folder / f'{NEW}.avi').write_text('x')
        (t.folder / 'INFO.yaml').write_text(
            f'files:\n  {NEW}.avi:\n    episodes: s01e03-s01e04\n'
        )

        ret = t.tidied('stop', '--texts', str(t.drive))

        t.assertEqual(
            ret,
            'tidy stopped: the line episodes s01e03-s01e04 of '
            'show.x.s01e01.tale.avi in shows/show.x/INFO.yaml does not start '
            'at the first code of the new name: correct the line in the old '
            'file and its copy, then scan the drive again\n',
        )
        t.assertFalse((t.base / 'stop').exists())
