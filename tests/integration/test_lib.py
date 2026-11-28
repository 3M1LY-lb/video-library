from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from video_library.lib import check_plan, drive_run, write_plan

STREAM_HEADER = (
    'path\tsize\tcontainer\tduration_s\ttruncated\tvideo_format\t'
    'video_profile\twidth\theight\tbit_depth\thdr_format\ttransfer\t'
    'audio\tsubtitles\terror'
)
NEW = 'New/Show.X.S01E01.1080p.WEB-DL.x264-GRP.mkv'
DRIVE = {
    'shows/x/x.s01e01.mkv': b'old!',
    'shows/x/INFO.yaml': b'old\n',
    NEW: b'newer',
}
CATALOG = """
[[rule]]
match = '^shows/x/'
action = 'remove'

[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
"""
DELETE_CATALOG = f"""
[[rule]]
match = '^shows/x/x\\.s01e01\\.mkv$'
action = 'delete'
{CATALOG}"""
KEPT_CATALOG = f"""
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['x.s01e02.mkv']
{CATALOG}"""
CHAIN = {
    'shows/x/x.s01e01.mkv': b'1',
    'shows/x/x.s01e02.mkv': b'22',
    'shows/x/x.s01e03.mkv': b'333',
}
CHAIN_CATALOG = """
[[rule]]
match = '^shows/x/'
show = 'x'
regular_seasons = 1
episode_offset = 1
"""


def replacement_inputs(base: Path) -> dict[str, Path]:
    """Write the plan inputs of a drive that replaces one library file
    with a new copy, and return their paths."""
    paths = {
        name: base / f'{name}.tsv'
        for name in ('listing', 'streams', 'damage', 'crc32')
    }
    paths['catalog'] = base / 'catalog.toml'
    paths['texts'] = base / 'texts'
    folders = ['', 'New', 'shows', 'shows/x']
    paths['listing'].write_text(
        ''.join(f'd\t0\t{folder}\n' for folder in folders)
        + ''.join(f'f\t{len(data)}\t{path}\n' for path, data in DRIVE.items())
    )
    paths['streams'].write_text(
        f'{STREAM_HEADER}\n'
        f'{NEW}\t5\tMatroska\t60\t\tAVC\t\t1920\t1080\t8\t\t\ten:AAC:2:\t\t\n'
    )
    paths['damage'].write_text('')
    paths['crc32'].write_text('path\tsize\texpected\tactual\tresult\n')
    paths['catalog'].write_text(CATALOG)
    paths['texts'].mkdir()
    return paths


class WritePlanTests(TestCase):
    """Integration tests for video_library.lib.write_plan."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        base = Path(folder.name)
        t.inputs = replacement_inputs(base)
        t.out = base / 'plan'
        t.root = base / 'drive'
        for path, data in DRIVE.items():
            (t.root / path).parent.mkdir(parents=True, exist_ok=True)
            (t.root / path).write_bytes(data)
        t.journal = base / 'journal.tsv'

    def test_write_plan(t) -> None:
        # The second sub-test extends the listing and the drive of the
        # first one.
        # The third sub-test writes its own drive, listing and catalog.
        # The fourth sub-test writes its own inputs.
        # The fifth sub-test writes its own inputs.
        plan = t.out / 'plan.tsv'

        with t.subTest('a replacement passes the check and the preflight'):
            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(t.inputs['listing'], plan)
            run = drive_run(t.inputs['listing'], plan, t.root, t.journal)
            failures = run.failures

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tshows/x/x.s01e01.mkv\t'
                        '_removed/shows/x/x.s01e01.mkv\t'
                    ),
                    f'move\t{NEW}\tshows/x/x.s01e01.mkv\t',
                    'remove\tshows/x/INFO.yaml\t_removed/shows/x/INFO.yaml\t',
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tNew\t\t',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(failures, [])

        with t.subTest('a second replacement numbers the moved-out file'):
            earlier = t.root / '_removed/shows/x/INFO.yaml'
            other = t.root / '_removed/shows/y/old.nfo'
            for path in (earlier, other):
                path.parent.mkdir(parents=True)
                path.write_bytes(b'first\n')
            with t.inputs['listing'].open('a') as listing:
                listing.write(
                    'd\t0\t_removed\n'
                    'd\t0\t_removed/shows\n'
                    'd\t0\t_removed/shows/x\n'
                    'd\t0\t_removed/shows/y\n'
                    'f\t6\t_removed/shows/x/INFO.yaml\n'
                    'f\t6\t_removed/shows/y/old.nfo\n'
                )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(t.inputs['listing'], plan)
            run = drive_run(t.inputs['listing'], plan, t.root, t.journal)
            failures = run.failures

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tshows/x/x.s01e01.mkv\t'
                        '_removed/shows/x/x.s01e01.mkv\t'
                    ),
                    f'move\t{NEW}\tshows/x/x.s01e01.mkv\t',
                    (
                        'remove\tshows/x/INFO.yaml\t'
                        '_removed/shows/x/INFO.2.yaml\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tNew\t\t',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(failures, [])

        with t.subTest('a rename chain passes the check and the preflight'):
            root = t.root.parent / 'chain'
            listing = ['d\t0\t\n', 'd\t0\tshows\n', 'd\t0\tshows/x\n']
            for path, data in CHAIN.items():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(data)
                listing.append(f'f\t{len(data)}\t{path}\n')
            t.inputs['listing'].write_text(''.join(listing))
            t.inputs['catalog'].write_text(CHAIN_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(t.inputs['listing'], plan)
            run = drive_run(t.inputs['listing'], plan, root, t.journal)
            failures = run.failures

            t.assertEqual(
                rows,
                [
                    'move\tshows/x/x.s01e03.mkv\tshows/x/x.s01e04.mkv\t',
                    'move\tshows/x/x.s01e02.mkv\tshows/x/x.s01e03.mkv\t',
                    'move\tshows/x/x.s01e01.mkv\tshows/x/x.s01e02.mkv\t',
                    'create\t\tshows/x/INFO.yaml\t',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(failures, [])

        with t.subTest('a delete of a replaced file fails the check'):
            folder = t.root.parent / 'delete'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            inputs['catalog'].write_text(DELETE_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(inputs['listing'], plan)

            t.assertEqual(
                rows[:2],
                [
                    'delete\tshows/x/x.s01e01.mkv\t\t',
                    f'move\t{NEW}\tshows/x/x.s01e01.mkv\t',
                ],
            )
            t.assertEqual(
                problems,
                [
                    (
                        'new path shows/x/x.s01e01.mkv meets the old path of '
                        'a delete row: shows/x/x.s01e01.mkv'
                    ),
                ],
            )

        with t.subTest('a control character in an old INFO.yaml stops it'):
            folder = t.root.parent / 'kept'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            inputs['catalog'].write_text(KEPT_CATALOG)
            old_info = inputs['texts'] / 'shows/x/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text(
                "files:\n  x.s01e02.mkv:\n    group: 'G\x1b'\n"
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                'cannot read line 3 of shows/x/INFO.yaml: '
                '"    group: \'G\\x1b\'"',
            )
