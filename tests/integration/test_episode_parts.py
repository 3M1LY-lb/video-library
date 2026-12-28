"""Integration tests for an episode in 2 or more files: `plan` names the
parts by the rule key `part`, and `check` accepts them."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_film_parts import (
    checked,
    command,
    planned,
    write_listing,
)
from tests.integration.test_tidy import (
    proof_document,
    store,
    write_save_file,
)

FOLDER = 'shows/show.x'
STEM = f'{FOLDER}/show.x.s01e01'
TALE = f'{STEM}.tale'
# The end of each line on the parts of an episode.
NO_PART = (
    '; a file that is no part needs a rule with show, without the key part, '
    'and with a title and a label that do not end in cd1 to cd9'
)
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

    def tidied(
        t, work: Path, names: list[str], *options: str, title: str = 'Yarn'
    ) -> tuple[str, list[list[str]]]:
        """Return the printed text of `tidy` for the videos `names` of a
        show, and the rows of the plan of its catalog, or no row when `tidy`
        prints no plan command. The database title of the first episode is
        `title`."""
        document = proof_document()
        document['facts']['seasons'][1]['episodes'][0]['title'] = title
        store(work / 'cache', document)
        folder = names[0].rpartition('/')[0]
        entries = [('d', folder), *(('f', name) for name in names)]
        write_save_file(work / 'lib.json', work / 'drive', entries)
        code, text = command(
            'tidy', folder, '--batch', str(work / 'lib.json'),
            '--cache', str(work / 'cache'), '--out', str(work / 'tidy'),
            *options,
        )  # fmt: skip
        t.assertEqual(code, 0, text)
        if '\nvideo-library plan ' not in text:
            return text, []
        catalog = (work / 'tidy' / 'catalog.toml').read_text()
        code, stop = planned(work, names, catalog)
        t.assertEqual(code, 0, stop)
        table = work / 'out' / 'plan.tsv'
        code, stop = checked(work, table)
        t.assertEqual(code, 0, stop)
        rows = [row.split('\t') for row in table.read_text().splitlines()]
        return text, [row for row in rows if row[2].endswith('.mkv')]

    def test_tidy_writes_the_parts(t) -> None:
        held = ('--titles', 'held')
        note = (
            'note: 1 episode is in parts, and each of its rules holds the '
            'keys title and part:\tshow.x.s01e01\n'
        )
        lower = 'show.x.s01e01'
        for name, stems, options, title, new in (
            ('part words', ['tale.part1', 'tale.part2'], (), 'Yarn', 'yarn'),
            ('held titles', ['tale.part1', 'tale.part2'], held, 'Yarn',
             'tale'),
            ('no words', ['cd1', 'cd2'], held, 'Yarn', 'yarn'),
            ('old copies', ['tale.cd1.copy1', 'tale.cd2.copy2'], (), 'Yarn',
             'yarn'),
            ('a part in the title', ['tale.part.1.pt1', 'tale.part.1.pt2'],
             (), 'Tale Part 1', 'tale.part.1'),
            ('a letter before the part word',
             ['tal\u00e9.cd1', 'tal\u00e9.cd2'], held, 'Yarn', 'tale'),
        ):  # fmt: skip
            with t.subTest(name):
                names = [f'{FOLDER}/{lower}.{stem}.mkv' for stem in stems]

                text, rows = t.tidied(
                    t.work(name), names, *options, title=title
                )

                t.assertIn(note, text)
                t.assertNotIn('part number', text)
                t.assertNotIn('words that tidy cannot keep', text)
                parts = [f'{STEM}.{new}.cd{part}.mkv' for part in (1, 2)]
                t.assertEqual(
                    sorted(rows),
                    [['move', old, part, '']
                     for old, part in zip(names, parts, strict=True)],
                )  # fmt: skip

                # The second cycle tidies the names of the first cycle.
                text, rows = t.tidied(
                    t.work(f'{name} again'), parts, *options, title=title
                )

                t.assertIn('\nrenamed: 0\n', text)
                t.assertEqual([row[0] for row in rows], ['keep', 'keep'])

        with t.subTest('a release name beside a held title'):
            names = [
                f'{FOLDER}/{lower}.tale.cd1.mkv',
                f'{FOLDER}/Show.X.S01E01.Tale.CD2.mkv',
            ]

            text, rows = t.tidied(t.work('mixed'), names, *held)

            t.assertIn(note, text)
            t.assertCountEqual(
                [row[2] for row in rows],
                [f'{STEM}.yarn.cd1.mkv', f'{STEM}.yarn.cd2.mkv'],
            )

        with t.subTest('release names'):
            names = [
                f'{FOLDER}/Show.X.S01E01.Tale.CD{part}.1080p.WEB-GRP.mkv'
                for part in (1, 2)
            ]

            text, rows = t.tidied(t.work('release'), names)

            t.assertIn(note, text)
            t.assertEqual(
                [row[2] for row in sorted(rows)],
                [f'{STEM}.yarn.cd1.mkv', f'{STEM}.yarn.cd2.mkv'],
            )

    def test_tidy_keeps_the_copies_case(t) -> None:
        old = 'Show.X.S01E01'
        held = ('--titles', 'held')
        for name, stems, options, title, note in (
            ('a word that tidy cannot keep',
             [f'{old}.\u0416.CD1', f'{old}.\u0416.CD2'], held, 'Yarn',
             'note: 2 videos hold words that tidy cannot keep'),
            ('a sample beside a part',
             ['show.x.s01e01.cd1', 'sample-show.x.s01e01.cd2'], (), 'Yarn',
             'no full set of parts:\t'),
            ('another show', ['Other.Y.S01E01.Part1', f'{old}.Part2'], (),
             'Yarn', 'no full set of parts:\t'),
            ('a label after the part word',
             ['show.x.s01e01.tale.cd1.extended',
              'show.x.s01e01.tale.cd2.extended'],
             held, 'Yarn', 'no full set of parts:\t'),
            ('2 heights after the part word',
             ['show.x.s01e01.tale.cd1.720p', 'show.x.s01e01.tale.cd2.1080p'],
             (), 'Yarn', 'no full set of parts:\t'),
            ('a title with a number word',
             [f'{old}.Tale.Part1', f'{old}.Tale.Part2'], (), 'Tale, Part One',
             'no full set of parts:\t'),
            ('a sign in 1 of the names',
             [f'{old}.Tale+.CD1', f'{old}.Tale.CD2'], (), 'Yarn',
             'no full set of parts:\t'),
            ('a title that is only a number word',
             [f'{old}.Part1', f'{old}.Part2'], (), 'Part One',
             'no full set of parts:\t'),
            ('a sample with the word at the end',
             [f'{old}.CD1.1080p.WEB-GRP', f'{old}.CD2.1080p.WEB-Sample'], (),
             'Yarn', 'no full set of parts:\t'),
            ('2 letters before the part word',
             [f'{old}.Tal\u00e9.CD1', f'{old}.Tal\u00fc.CD2'], (), 'Yarn',
             'no full set of parts:\t'),
        ):  # fmt: skip
            with t.subTest('no full set', name=name):
                names = [f'{FOLDER}/{stem}.mkv' for stem in stems]

                text, rows = t.tidied(
                    t.work(name), names, *options, title=title
                )

                t.assertNotIn('in parts', text)
                t.assertIn(note, text)
                t.assertEqual(
                    [row[3] for row in rows], ['copies-show.x.s01e01'] * 2
                )

    def test_tidy_notes_a_part_number_without_a_full_set(t) -> None:
        for name, stems, new, count in (
            ('a lone part', ['cd2'], [''], '1 video holds'),
            ('a gap', ['cd1', 'cd3'], ['.copy1', '.copy2'], '2 videos hold'),
            ('2 files of 1 part', ['cd1', 'pt1'], ['.copy1', '.copy2'],
             '2 videos hold'),
        ):  # fmt: skip
            with t.subTest(name):
                names = [f'{STEM}.tale.{stem}.mkv' for stem in stems]

                text, rows = t.tidied(t.work(name), names)

                first = next(old for old in names if '.cd' in old)
                t.assertIn(f'note: {count} a part number, but ', text)
                t.assertIn(f' no full set of parts:\t{first}\n', text)
                t.assertEqual(
                    [row[2] for row in rows],
                    [f'{STEM}.yarn{word}.mkv' for word in new],
                )

        with t.subTest('a held title whose plan stops'):
            old = 'shows/Show X/show.x.s01e01.tale.cd2.mkv'

            text, rows = t.tidied(t.work('stop'), [old], '--titles', 'held')

            t.assertEqual(rows, [])
            t.assertIn('\nnote: 1 video holds a part number, but ', text)
            t.assertIn(
                'the plan of the catalog stops: only 1 part of an episode in '
                f'{FOLDER}: show.x.s01e01.tale.cd2.mkv; add its other parts'
                f'{NO_PART}\n',
                text,
            )

    def test_plan_joins_a_follower_by_its_rule(t) -> None:
        one, two = 'in/S01E01.CD1.mkv', 'in/S01E01.CD2.mkv'
        in_key = 'in/Subs/Show.X.S01E01/2_English.srt'
        late = 'late/S01E01.en.srt'
        held = [f'{TALE}.cd1.mkv', f'{TALE}.cd2.mkv']
        for name, paths, follower, catalog, new in (
            ('a key folder', [one, two], in_key,
             rule('Subs/', 'part = 2') + PARTS, f'{TALE}.cd2.en.srt'),
            ('a late subtitle', held, late,
             KEEP + rule('late/', 'part = 2'), f'{TALE}.cd2.en.srt'),
            ('a held part beside a new part', [held[0], two], in_key,
             rule('Subs/', 'part = 1') + KEEP + PARTS, f'{TALE}.cd1.en.srt'),
            ('a key with a part word beside a held part',
             [held[0], 'in/S01E01.CD2.Rel.mkv'],
             'in/Subs/S01E01.CD2/2_English.srt',
             rule('Subs/', '') + KEEP + PARTS, f'{TALE}.cd2.en.srt'),
        ):  # fmt: skip
            with t.subTest(name):
                work = t.work(name)

                code, text = planned(work, [*paths, follower], catalog)

                t.assertEqual(code, 0, text)
                table = (work / 'out' / 'plan.tsv').read_text()
                t.assertIn(f'move\t{follower}\t{new}\t\n', table)

        with t.subTest('stops without the key part'):
            catalog = rule('Subs/', '') + PARTS
            stop = (
                'plan stopped: cannot choose a copy for the subtitle: '
                f'{in_key}; {{}}; give the subtitle alone a rule with the '
                "label or the part of its copy, or with action = 'keep' or "
                "'remove', above each rule that fits it\n"
            )

            code, text = planned(t.work('stop'), [one, two, in_key], catalog)

            t.assertEqual(code, 1, text)
            t.assertEqual(text, stop.format(f'{one}, {two}'))

        for name, new in (
            ('a staging folder', two),
            ('the library folder', f'{FOLDER}/S01E01.CD2.mkv'),
        ):
            with t.subTest('counts a held part as a candidate', name=name):
                folder = new.rpartition('/')[0]
                follower = in_key.replace('in/', f'{folder}/', 1)
                catalog = rule('Subs/', '') + rule('CD2', 'part = 2') + KEEP

                code, text = planned(
                    t.work(name), [held[0], new, follower], catalog
                )

                t.assertEqual(code, 1, text)
                expected = stop.format(f'{new}, {held[0]}')
                t.assertEqual(text, expected.replace(in_key, follower))

    def test_plan_stops_at_a_follower_of_another_part(t) -> None:
        whole = 'in/S01E01.mkv'
        parts = ['in/S01E01.CD1.mkv', 'in/S01E01.CD2.mkv']
        for name, paths, follower, catalog, video, found in (
            ('the name of another part', parts, 'in/S01E01.CD2.en.srt', PARTS,
             parts[1], 'part 2'),
            ('a thumb of another part', parts, 'in/S01E01.CD2-thumb.jpg',
             PARTS, parts[1], 'part 2'),
            ('a video that is no part', [whole], 'in/Subs/S01E01/en.srt',
             rule('^in/S', ''), whole, 'no part'),
        ):  # fmt: skip
            with t.subTest(name):
                own = rule(follower.replace('.', '[.]'), 'part = 1')

                code, text = planned(
                    t.work(name), [*paths, follower], own + catalog
                )

                t.assertEqual(code, 1, text)
                t.assertEqual(
                    text,
                    'plan stopped: file whose rule names another part than '
                    f'its video: {follower} with part = 1 beside {video}, '
                    f'which is {found}; give each file a rule with the part '
                    'of its video, or without the key part when the video is '
                    "no part, or with action = 'remove', above each rule that "
                    'fits it, or move the file beside the video of its part, '
                    'then scan again\n',
                )

    def test_plan_stops_at_an_old_title_with_the_part(t) -> None:
        names = ['in/Show.X.S01E01.Tale.CD1.mkv', 'in/Show.X.S01E01.CD2.mkv']
        catalog = PARTS.replace("title = 'tale'\n", '')

        code, text = planned(t.work('no title'), names, catalog)

        t.assertEqual(code, 1, text)
        t.assertEqual(
            text,
            'plan stopped: episode name that holds a part word beside the key '
            f'part: {names[0]}: set the key title in the rule\n',
        )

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

    def test_plan_stops_at_another_set_of_parts(t) -> None:
        one, two = 'in/S01E01.CD1.mkv', 'in/S01E01.CD2.mkv'
        name = 'show.x.s01e01.tale'
        beside = f'part of an episode beside a file without a part in {FOLDER}'
        way_out = (
            'give the other file or each of the parts a rule with action = '
            "'remove', or, only when the other file is a part, give it the "
            'key part and the same title'
        )
        for case, paths, catalog, fault in (
            ('a lone part', [one], PARTS,
             (f'only 1 part of an episode in {FOLDER}: {name}.cd1.mkv; add '
             'its other parts')),
            ('a lone part of 2 episodes', [one],
             rule('CD1', 'part = 1\nepisode_count = 2'),
             (f'only 1 part of an episode in {FOLDER}: '
             'show.x.s01e01e02.tale.cd1.mkv; add its other parts')),
            ('a gap', [one, two],
             rule('CD1', 'part = 1') + rule('CD2', 'part = 3'),
             (f'parts of an episode without part 2 in {FOLDER}: '
             f'{name}.cd1.mkv, {name}.cd3.mkv; add the missing part, or, '
             'only when a file is that part, give it the number of that part '
             'by the key part of its rule')),
            ('2 files of 1 part', [one, 'in/S01E01.CD1.avi'], PARTS,
             (f'2 files of part 1 of an episode in {FOLDER}: '
             f'{name}.cd1.avi, {name}.cd1.mkv; give each file but 1 a rule '
             "with action = 'remove', or, only when the file is another part, "
             'the number of that part by the key part of its rule')),
            ('a whole file', [one, two],
             rule('CD1', 'part = 1') + rule('CD2', ''),
             f'{beside}: {name}.cd1.mkv beside {name}.mkv; {way_out}'),
            ('a held whole file', [one, two, f'{TALE}.mkv'], KEEP + PARTS,
             f'{beside}: {name}.cd1.mkv beside {name}.mkv; {way_out}'),
            ('a new whole file beside held parts',
             [f'{TALE}.cd1.mkv', f'{TALE}.cd2.mkv', 'in/S01E01.mkv'],
             KEEP + rule('in/', ''),
             f'{beside}: {name}.cd1.mkv beside {name}.mkv; {way_out}'),
            ('a held whole file in another folder',
             [one, two, f'{FOLDER}/s01/{name}.mkv'], KEEP + PARTS,
             f'{beside}: {name}.cd1.mkv beside {name}.mkv; {way_out}'),
            ('a held part in another folder',
             [two, f'{FOLDER}/s01/{name}.cd1.mkv'], KEEP + PARTS,
             (f'only 1 part of an episode in {FOLDER}: {name}.cd2.mkv; add '
             'its other parts')),
            ('parts of 2 titles', [one, two],
             rule('CD1', 'part = 1') + rule('CD2', 'part = 2', 'yarn'),
             (f'{beside}: {name}.cd1.mkv beside show.x.s01e01.yarn.cd2.mkv; '
             f'{way_out}')),
        ):  # fmt: skip
            with t.subTest(case):
                code, text = planned(t.work(case), paths, catalog)

                t.assertEqual(code, 1, text)
                t.assertEqual(text, f'plan stopped: {fault}{NO_PART}\n')

    def test_check_tests_the_parts_itself(t) -> None:
        for name, held, stems, fault in (
            ('parts of 2 extensions', [], ['cd1.avi', 'cd2.mkv'], ''),
            ('a held lone part', ['cd1.mkv'], [], ''),
            ('a lone part', [], ['cd2.avi'],
             f'only 1 part of an episode in {FOLDER}'),
            ('a gap', ['cd1.avi'], ['cd3.avi'],
             f'parts of an episode without part 2 in {FOLDER}'),
            ('2 files of 1 part', [], ['cd1.avi', 'cd1.mkv'],
             f'2 files of part 1 of an episode in {FOLDER}'),
            ('a file without a part', ['cd1.avi', 'cd2.avi'], ['tale.avi'],
             f'part of an episode beside a file without a part in {FOLDER}'),
        ):  # fmt: skip
            with t.subTest(name):
                work = t.work(name)
                kept = [f'{STEM}.{stem}' for stem in held]
                new = {f'in/{stem}': f'{STEM}.{stem}' for stem in stems}
                new['in/2.mkv'] = f'{FOLDER}/show.x.s01e02.mkv'
                write_listing(work, [*kept, *new])
                rows = [f'keep\t{path}\t{path}\t\n' for path in kept]
                rows += [f'move\t{old}\t{new[old]}\t\n' for old in new]
                table = work / 'plan.tsv'
                table.write_text(''.join(rows))

                code, text = checked(work, table)

                t.assertEqual(code, 1 if fault else 0, text)
                t.assertIn(fault, text)
