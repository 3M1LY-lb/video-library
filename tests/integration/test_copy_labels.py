"""Integration tests for the labels of the copies of 1 episode, from tidy to
plan and check."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.integration.test_tidy import (
    SHOW,
    info_run,
    old_info,
    plan_check,
    proof_document,
    proof_run,
)

CODE = 'show.x.s01e01'
CASE = f'copies-{CODE}'
RULING = f"[[ruling]]\nid = '{CASE}'\nquestion = 'q'\n"
RULED = f"{RULING}outcome = 'both'\n"
PAIR = [f'{SHOW}/{CODE}.tale.copy1.mkv', f'{SHOW}/{CODE}.tale.copy2.mkv']


class CopyLabelTests(TestCase):
    """Integration tests for video_library.cli.main: tidy, plan and check on
    the copies of 1 episode."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def result(
        t, name: str, files: list[str], end: str = '', info: str = ''
    ) -> tuple[list[int], str, list[list[str]], str]:
        """Return the `info_run` of `files` in the new folder `name`, with
        the text `end` at the end of the catalog."""
        return info_run(
            t.base / name,
            files,
            info,
            proof_document(),
            edit=lambda catalog: f'{catalog}\n{end}',
            flags=('--titles', 'held'),
        )

    def ruled(
        t, name: str, old: list[str], lines: tuple[str, ...], end: str
    ) -> tuple[list[int], str, list[list[str]]]:
        """Return the exit codes and the text of plan and check, and the
        old path, the new path and the case of each copy of `old`. The
        catalog holds a rule for each copy, with its line of `lines`, and
        the text `end` at its end."""
        show = old[0].rpartition('/')[0]
        base = t.base / name
        base.mkdir()
        proof_run(base, show, show != SHOW, old, proof_document())
        catalog = base / 'tidy/catalog.toml'
        head, rule, rest = catalog.read_text().partition('[[rule]]')
        rules = ''.join(
            f"[[rule]]\nmatch = '^{path}$'\nshow = 'show.x'\ntitle = 'Tale'\n"
            f'regular_seasons = 1\n{line}'
            for path, line in zip(old, lines, strict=True)
        )
        catalog.write_text(f'{head}{rules}{rule}{rest}\n{end}')
        with redirect_stdout(StringIO()) as printed:
            codes = plan_check(base, base / 'ruled')
        table = base / 'ruled/plan.tsv'
        text = table.read_text() if table.exists() else ''
        rows = [line.split('\t')[1:4] for line in text.splitlines()]
        found = [row for row in rows if row[0] in old]
        return codes, printed.getvalue(), found

    def test_settled_pair(t) -> None:
        for name, pair in (
            ('copy labels', PAIR),
            ('a plain copy',
             [f'{SHOW}/{CODE}.tale.mkv', f'{SHOW}/{CODE}.tale.extended.mkv']),
        ):  # fmt: skip
            with t.subTest(name):
                codes, printed, rows, _ = t.result(name, pair)

                rulings = t.base / name / 'tidy/plan/RULINGS.txt'
                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    sorted(row for row in rows if row[1]),
                    sorted(['keep', path, path, ''] for path in pair),
                )
                t.assertNotIn(CASE, rulings.read_text())

    def test_letter_case(t) -> None:
        twins = [f'{SHOW}/{CODE}.Tale.mkv', f'{SHOW}/{CODE}.tale.mkv']
        arrivals = [
            f'shows/Show X/{name}.mkv' for name in ('Show.X.S01E01', CODE)
        ]
        one, two = "label = 'extended'\n", "label = 'two'\n"
        stop = (
            'plan stopped: copies whose names differ only in letter case: '
            f'{twins[0]} and {twins[1]}; give each of them a rule with a '
            'label that changes its name\n'
        )
        for name, lines, end in (
            ('label on the first', (one, ''), RULED),
            ('label on the second', ('', one), RULED),
            ('open case', (one, ''), ''),
        ):
            with t.subTest('stops at 2 names with 1 label', name=name):
                codes, printed, rows = t.ruled(name, twins, lines, end)

                t.assertEqual((codes[0], rows), (1, []))
                t.assertIn(stop, printed)

        for name, old, lines, end, words in (
            ('no label', twins, ('', ''), '', ('copy1', 'copy2')),
            ('2 labels', twins, (one, two), '', ('extended', 'two')),
            ('2 labels and a ruling', twins, (one, two), RULED,
             ('extended', 'two')),
            ('2 arrivals with 1 label', arrivals, (one, ''), RULED,
             ('extended', '')),
        ):  # fmt: skip
            with t.subTest('passes', name=name):
                codes, printed, rows = t.ruled(name, old, lines, end)

                case = '' if end else CASE
                t.assertEqual(codes, [0, 0], printed)
                t.assertCountEqual(
                    rows,
                    [
                        [path, f'{SHOW}/{CODE}.tale{word and "."}{word}.mkv',
                         case]
                        for path, word in zip(old, words, strict=True)
                    ],
                )  # fmt: skip

    def test_key_folder_beside_a_plain_copy(t) -> None:
        pair = [f'{SHOW}/{CODE}.tale.extended.mkv', f'{SHOW}/{CODE}.tale.mkv']
        subtitle = f'{SHOW}/Subs/{CODE}/2_English.srt'
        stop = (
            f'plan stopped: cannot choose a copy for the subtitle: {subtitle}; '
            f'{", ".join(pair)}; give the subtitle alone a rule'
        )
        base = t.base / 'plain'
        base.mkdir()
        document = proof_document()
        document['facts']['seasons'][1]['episodes'][0]['title'] = 'Tale'

        codes, printed, _, _ = proof_run(
            base, SHOW, False, [*pair, subtitle], document
        )

        with t.subTest('stops beside a settled pair'):
            t.assertEqual(codes[1], 1)
            t.assertIn(stop, printed)

        with t.subTest('joins the plain copy of a ruled pair'):
            catalog = base / 'tidy/catalog.toml'
            catalog.write_text(f'{catalog.read_text()}\n{RULED}')

            with redirect_stdout(StringIO()) as printed:
                codes = plan_check(base, base / 'ruled')

            table = (base / 'ruled/plan.tsv').read_text()
            new = f'{SHOW}/{CODE}.tale.en.srt'
            t.assertEqual(codes, [0, 0], printed.getvalue())
            t.assertIn(f'move\t{subtitle}\t{new}\t\n', table)

    def test_label_of_a_long_name(t) -> None:
        pair = [f'{SHOW}/{CODE}.tale.extended.mkv', f'{SHOW}/{CODE}.tale.mkv']
        base = t.base / 'long'
        base.mkdir()
        document = proof_document()
        episode = document['facts']['seasons'][1]['episodes'][0]
        episode['title'] = 'a' * 230

        codes, printed, rows, _ = proof_run(base, SHOW, False, pair, document)

        t.assertEqual(codes, [0, 0, 0], printed)
        t.assertEqual(
            sorted(row[1:] for row in rows if row[1] in pair),
            [
                [path, f'{SHOW}/{CODE}.{"a" * 230}.copy{number}.mkv', CASE]
                for number, path in enumerate(pair, 1)
            ],
        )

    def test_settled_note(t) -> None:
        with t.subTest('names the case and the ways back'):
            _, printed, _, _ = t.result('note', PAIR)

            t.assertIn(
                'note: plan opens no copies case for 1 episode, because each '
                f'of its copies keeps its name, such as {CASE}: to get such a '
                'case, give 1 of the copies a rule with another label, or '
                'write a [[ruling]] table with that id and without an outcome '
                'into the catalog\n',
                printed,
            )

        label = (
            f"[[rule]]\nmatch = '^{PAIR[0]}$'\nshow = 'show.x'\n"
            "title = 'tale'\nregular_seasons = 1\nlabel = 'one'\n"
        )
        for name, edit in (
            ('another label', lambda text: text.replace(
                '[[rule]]', f'{label}[[rule]]', 1)),
            ('a ruling table', lambda text: f'{text}\n{RULING}'),
        ):  # fmt: skip
            with t.subTest(f'{name} opens the case'):
                codes, printed, rows, _ = info_run(
                    t.base / name, PAIR, '', proof_document(), edit=edit,
                    flags=('--titles', 'held'),
                )  # fmt: skip

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    {row[3] for row in rows if row[1] in PAIR}, {CASE}
                )
                t.assertNotIn('note: plan opens no copies case', printed)

    def test_open_pairs(t) -> None:
        for name, words in (
            ('release names', ('tale.1080p.web-grp.mkv',
                               'tale.720p.web-grp.mkv')),
            ('1 name of 2 formats', ('tale.mkv', 'tale.avi')),
            ('1 label of 2 formats', ('tale.copy1.mkv', 'tale.copy1.avi')),
            ('a language label', ('tale.mkv', 'tale.ja.mkv')),
            ('a part word', ('tale.mkv', 'tale.part2.mkv')),
            ('a part numeral', ('tale.mkv', 'tale.part.ii.mkv')),
            ('an extra word', ('tale.mkv', 'tale.trailer.mkv')),
            ('an episode word', ('tale.mkv', 'tale.e02.mkv')),
        ):  # fmt: skip
            with t.subTest(name):
                files = [f'{SHOW}/{CODE}.{word}' for word in words]

                codes, printed, rows, _ = t.result(name, files)

                t.assertEqual(codes, [0, 0, 0], printed)
                t.assertEqual(
                    {row[3] for row in rows if row[1] in files}, {CASE}
                )
                new = [row[2] for row in rows if row[1] in files]

                with t.subTest('the new names settle the case'):
                    codes, printed, rows, _ = t.result(f'{name} again', new)

                    t.assertEqual(codes, [0, 0, 0], printed)
                    t.assertEqual(
                        {tuple(row[1:]) for row in rows if row[1]},
                        {(path, path, '') for path in new},
                    )

    def test_arrival_beside_a_pair(t) -> None:
        pair = [f'{CODE}.tale.extended.mkv', f'{CODE}.tale.mkv']
        for code in ('S01E01', 'S01E09'):
            with t.subTest(code):
                held = [name.replace('s01e01', code.lower()) for name in pair]
                names = [*held, f'Show.X.{code}.Tale.720p-GRP.mkv']

                _, printed, rows, _ = t.result(
                    code, [f'{SHOW}/{name}' for name in names]
                )

                found = {row[1]: row[2] for row in rows}
                t.assertEqual(
                    found[f'{SHOW}/{held[0]}'], f'{SHOW}/{held[0]}', printed
                )

    def test_copy_beside_a_moved_range(t) -> None:
        files = [
            f'{SHOW}/{CODE}.tale.one.mkv',
            f'{SHOW}/show.x.s01e01e02.big.tale.two.mkv',
            f'{SHOW}/show.x.s01e02.next.three.mkv',
        ]

        _, printed, rows, _ = info_run(
            t.base / 'range', files, '', proof_document(),
            flags=('--titles', 'database'),
        )  # fmt: skip

        t.assertTrue(any(row[1] != row[2] for row in rows if row[1] in files))
        t.assertNotIn('note: plan opens no copies case', printed)

    def test_result_of_a_ruling(t) -> None:
        info = f'{SHOW}/INFO.yaml'
        stem = PAIR[1].removesuffix('.mkv')
        for name, files, text in (
            ('the old values', [info, *PAIR], old_info(*PAIR)),
            (
                'a new video',
                [info, *PAIR, f'{SHOW}/{CODE}.tale.extended.mkv'],
                old_info(*PAIR),
            ),
            (
                'late files',
                [info, *PAIR, f'{stem}.en.srt', f'{stem}.nfo'],
                old_info(*PAIR),
            ),
        ):
            with t.subTest(name):
                ruled = t.result(f'{name} ruled', files, RULED, text)

                ret = t.result(name, files, info=text)

                t.assertEqual((ret[0], ret[2:]), (ruled[0], ruled[2:]), ret[1])
                t.assertEqual(ret[0], [0, 0, 0], ret[1])
                t.assertIn("copy2.mkv: '00000002'\n", ret[3])

    def test_key_folder(t) -> None:
        subtitle = f'{SHOW}/Subs/{CODE}/2_English.srt'
        stop = (
            f'cannot choose a copy for the subtitle: {subtitle}; '
            f'{", ".join(PAIR)}; give the subtitle alone a rule with the '
            "label or the part of its copy, or with action = 'keep' or "
            "'remove', above each rule that fits it, or give the case of the "
            'copies an outcome\n'
        )
        base = t.base / 'key'
        base.mkdir()
        document = proof_document()
        document['facts']['seasons'][1]['episodes'][0]['title'] = 'Tale'
        proof_run(base, SHOW, False, [*PAIR, subtitle], document)
        catalog = base / 'tidy/catalog.toml'
        text = catalog.read_text()
        for name, end in (('settled', ''), ('ruled', RULED)):
            catalog.write_text(f'{text}\n{end}')
            with t.subTest(f'stops beside a {name} pair'):
                with redirect_stdout(StringIO()) as printed:
                    codes = plan_check(base, base / name)

                t.assertEqual(codes[0], 1)
                t.assertIn(f'plan stopped: {stop}', printed.getvalue())

            with t.subTest(f'takes a rule with a label beside a {name} pair'):
                head, rule, rest = catalog.read_text().partition('[[rule]]')
                catalog.write_text(
                    f"{head}[[rule]]\nmatch = '^{subtitle}$'\n"
                    "show = 'show.x'\nregular_seasons = 1\n"
                    f"label = 'copy2'\n{rule}{rest}"
                )

                with redirect_stdout(StringIO()) as printed:
                    codes = plan_check(base, base / f'{name} label')

                table = (base / f'{name} label/plan.tsv').read_text()
                new = PAIR[1].replace('.mkv', '.en.srt')
                t.assertEqual(codes, [0, 0], printed.getvalue())
                t.assertIn(f'move\t{subtitle}\t{new}\t\n', table)
