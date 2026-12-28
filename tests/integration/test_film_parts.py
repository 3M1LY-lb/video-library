"""Integration tests for a film in 2 or more files: `plan` names the parts
by the rule key `part`, and `check` accepts them."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.cli import main

FOLDER = 'movies/film.one.2001'
STEM = f'{FOLDER}/film.one.2001'


def rule(match: str, keys: str) -> str:
    """Return a rule of the film `film.one.2001` with more keys."""
    return f"[[rule]]\nmatch = '{match}'\nmovie = 'film.one.2001'\n{keys}\n"


PARTS = rule('CD1', 'part = 1') + rule('CD2', 'part = 2')


def command(*arguments: str) -> tuple[int, str]:
    """Return the exit code and the output of one command."""
    with redirect_stdout(StringIO()) as printed:
        code = main([*arguments])
    return code, printed.getvalue()


def planned(work: Path, paths: list[str], catalog: str) -> tuple[int, str]:
    """Return the exit code and the output of `plan` for a listing of
    `paths`. The plan folder is `work/out`."""
    write_listing(work, paths)
    (work / 'streams.tsv').write_text('path\n')
    (work / 'damage.tsv').write_text('')
    (work / 'crc32.tsv').write_text('path\tsize\texpected\tactual\tresult\n')
    (work / 'crc32.tsv').chmod(0o600)
    (work / 'texts').mkdir()
    (work / 'catalog.toml').write_text(catalog)
    return command(
        'plan',
        '--listing', str(work / 'listing.tsv'),
        '--streams', str(work / 'streams.tsv'),
        '--damage', str(work / 'damage.tsv'),
        '--crc32', str(work / 'crc32.tsv'),
        '--texts', str(work / 'texts'),
        '--catalog', str(work / 'catalog.toml'),
        '--verified-on', '2001-02-03',
        '--out', str(work / 'out'),
    )  # fmt: skip


def write_listing(work: Path, paths: list[str]) -> None:
    """Write a listing of the files at `paths`."""
    lines = [f'f\t9\t{path}\n' for path in paths]
    (work / 'listing.tsv').write_text(''.join(lines))


def checked(work: Path, table: Path) -> tuple[int, str]:
    """Return the exit code and the output of `check` for a plan table."""
    listing = str(work / 'listing.tsv')
    return command('check', '--listing', listing, '--plan', str(table))


class FilmPartsTests(TestCase):
    """Integration tests for video_library.parts.PartSet in `plan` and in
    `check`."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def work(t, name: str) -> Path:
        """Return a new folder for one run."""
        work = t.base / name.replace(' ', '-')
        work.mkdir()
        return work

    def test_plan_names_the_parts_and_their_followers(t) -> None:
        work = t.work('parts')
        old = 'staging/Film.One.2001'
        names = {
            f'{old}.CD1.avi': f'{STEM}.cd1.avi',
            f'{old}.CD1.en.srt': f'{STEM}.cd1.en.srt',
            f'{old}.CD1-poster.jpg': f'{STEM}.cd1-poster.jpg',
            f'{old}.CD2.avi': f'{STEM}.cd2.avi',
            f'{old}.CD2.fr.srt': f'{STEM}.cd2.fr.srt',
            'staging/Subs/Film.One.2001/2_English.srt': f'{STEM}.cd2.en.srt',
        }

        code, text = planned(work, [*names], rule('Subs/', 'part = 2') + PARTS)

        t.assertEqual(code, 0, text)
        rows = (work / 'out' / 'plan.tsv').read_text().splitlines()
        moves = [row.split('\t') for row in rows if row.startswith('move')]
        t.assertEqual({row[1]: row[2] for row in moves}, names)
        info = next((work / 'out').rglob('INFO.yaml')).read_text()
        t.assertEqual(info.count('film.one.2001.cd1.avi:'), 1, info)
        t.assertEqual(info.count('film.one.2001.cd2.avi:'), 1, info)

        # The second cycle checks the plan that the first cycle writes.
        code, text = checked(work, work / 'out' / 'plan.tsv')

        t.assertEqual(code, 0, text)

    def test_plan_stops_at_other_parts(t) -> None:
        one, two = 'in/1.avi', 'in/2.avi'
        lone, gap = rule('1', 'part = 1'), rule('2', 'part = 3')
        for name, paths, catalog, fault in (
            ('a lone part', [one], lone, 'only 1 part of a film in '),
            ('a gap', [one, two], lone + gap,
             'parts of a film without part 2 in '),
            ('2 files of 1 part', [one, 'in/1.mkv'], lone,
             '2 files of part 1 of a film in '),
            ('a file without a part', [one, two], lone + rule('2', ''),
             'part of a film beside a file without a part in '),
            ('parts of 2 extensions', [one, 'in/2.mkv'],
             lone + rule('2', 'part = 2'),
             'parts of a film with more than 1 extension in '),
            ('a label', [one, two],
             rule('1', "label = 'cd1'") + rule('2', "label = 'cd2'"),
             "film label that Kodi reads as a part: 'cd1' in the rule '1'"),
        ):  # fmt: skip
            with t.subTest(name):
                code, text = planned(t.work(name), paths, catalog)

                t.assertEqual(code, 1, text)
                t.assertIn(f'plan stopped: {fault}', text)

    def test_check_tests_the_parts_itself(t) -> None:
        folder = FOLDER
        for name, stems, fault in (
            ('2 parts', ['cd1.avi', 'cd2.avi'], ''),
            ('a lone part', ['cd2.avi'], f'only 1 part of a film in {folder}'),
            ('a gap', ['cd1.avi', 'cd3.avi'],
             f'parts of a film without part 2 in {folder}'),
            ('2 files of 1 part', ['cd1.avi', 'cd1.mkv'],
             f'2 files of part 1 of a film in {folder}'),
            ('a file without a part', ['cd1.avi', 'extended.avi', 'cd2.avi'],
             f'part of a film beside a file without a part in {folder}'),
            ('parts of 2 extensions', ['cd1.avi', 'cd2.mkv'],
             f'parts of a film with more than 1 extension in {folder}'),
            ('another stack', ['dvd1.avi', 'dvd2.avi'],
             ('Kodi stacks film.one.2001.dvd1.avi and film.one.2001.dvd2.avi '
             f'in {folder}')),
        ):  # fmt: skip
            with t.subTest(name):
                work = t.work(name)
                write_listing(work, [f'in/{stem}' for stem in stems])
                rows = [
                    f'move\tin/{stem}\t{STEM}.{stem}\t\n' for stem in stems
                ]
                table = work / 'plan.tsv'
                table.write_text(''.join(rows))

                code, text = checked(work, table)

                t.assertEqual(code, 1 if fault else 0, text)
                t.assertIn(fault, text)
