"""Integration tests for an episode in 2 or more files: `plan` names the
parts by the rule key `part`, and `check` accepts them."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_film_parts import checked, planned

FOLDER = 'shows/show.x'
STEM = f'{FOLDER}/show.x.s01e01'
TALE = f'{STEM}.tale'
KEEP = "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n"


def rule(match: str, keys: str, title: str = 'tale') -> str:
    """Return a rule of the show `show.x` with a title and more keys."""
    return (
        f"[[rule]]\nmatch = '{match}'\nshow = 'show.x'\n"
        f"regular_seasons = 1\ntitle = '{title}'\n{keys}\n"
    )


PARTS = rule('CD1', 'part = 1') + rule('CD2', 'part = 2')


class EpisodePartsTests(TestCase):
    """Integration tests for the key `part` of an episode in `plan` and in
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

    def test_plan_names_the_parts(t) -> None:
        old = 'in/Show.X.S01E01'
        two = 'episode_count = 2\npart = '
        for name, names, held, catalog in (
            ('2 parts and their followers',
             {f'{old}.CD1.mkv': f'{TALE}.cd1.mkv',
              f'{old}.CD1.en.srt': f'{TALE}.cd1.en.srt',
              f'{old}.CD1-thumb.jpg': f'{TALE}.cd1-thumb.jpg',
              f'{old}.CD2.mkv': f'{TALE}.cd2.mkv',
              f'{old}.CD2.fr.srt': f'{TALE}.cd2.fr.srt'}, [], PARTS),
            ('3 parts without a title',
             {f'{old}.a.mkv': f'{STEM}.cd2.mkv',
              f'{old}.b.mkv': f'{STEM}.cd1.mkv',
              f'{old}.c.mkv': f'{STEM}.cd3.mkv'}, [],
             rule('1.a', 'part = 2', '') + rule('1.b', 'part = 1', '')
             + rule('1.c', 'part = 3', '')),
            ('parts of 2 extensions',
             {f'{old}.CD1.avi': f'{TALE}.cd1.avi',
              f'{old}.CD2.mkv': f'{TALE}.cd2.mkv'}, [], PARTS),
            ('parts of 2 episodes',
             {f'{old}E02.CD1.mkv': f'{STEM}e02.tale.cd1.mkv',
              f'{old}E02.CD2.mkv': f'{STEM}e02.tale.cd2.mkv'}, [],
             rule('CD1', f'{two}1') + rule('CD2', f'{two}2')),
            ('a new part 2 beside a held part 1',
             {f'{old}.CD2.mkv': f'{TALE}.cd2.mkv'}, [f'{TALE}.cd1.mkv'],
             KEEP + PARTS),
        ):  # fmt: skip
            with t.subTest(name):
                work = t.work(name)

                code, text = planned(work, [*names, *held], catalog)

                t.assertEqual(code, 0, text)
                rows = (work / 'out' / 'plan.tsv').read_text().splitlines()
                moves = [row for row in rows if row.startswith('move')]
                t.assertEqual(
                    sorted(moves),
                    sorted(f'move\t{old}\t{names[old]}\t' for old in names),
                )
                info = next((work / 'out').rglob('INFO.yaml')).read_text()
                for new in names.values():
                    if new.endswith(('.mkv', '.avi')):
                        entry = f'{Path(new).name}:'
                        t.assertEqual(info.count(entry), 1, info)

                # The second cycle checks the plan of the first cycle.
                code, text = checked(work, work / 'out' / 'plan.tsv')

                t.assertEqual(code, 0, text)

    def test_parts_whose_names_differ_in_letter_case(t) -> None:
        old = [f'{TALE}.CD1.mkv', f'{TALE}.cd1.mkv']
        for title, code, end in (
            ('tale', 1,
             ('give each of them a rule with another title, the same for '
             'each part\n')),
            ('yarn', 0, ''),
        ):  # fmt: skip
            with t.subTest(title):
                work = t.work(title)
                rules = rule('CD1', 'part = 1', title)
                rules += rule('cd1', 'part = 2', title)

                ret, text = planned(work, old, rules)

                t.assertEqual(ret, code, text)
                t.assertTrue(text.endswith(end), text)
                if not code:
                    ret, text = checked(work, work / 'out' / 'plan.tsv')
                    t.assertEqual(ret, 0, text)
