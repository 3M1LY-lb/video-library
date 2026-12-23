"""Integration tests for the plan of the extras that a library folder
holds, under a rule with `extra = true`."""

from contextlib import redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple
from unittest import TestCase

from tests.integration.test_carry import entry, inputs_of
from video_library.cli import main
from video_library.lib import write_plan


class Held(NamedTuple):
    """The names of a library folder below its path, and the rules of a plan
    that places each of its files."""

    folder: str
    video: str
    keys: str


SHOW = Held(
    'shows/x', 'x.s01e01.pilot.mkv', "show = 'x'\nregular_seasons = 1\n"
)
# The files of `extras/` of each case, by its name.
VIDEO_CASES = {
    'a name out of the library form': ['Trailer 2.mkv'],
    'a sub folder': ['more/Clip.mkv'],
    '2 names of 1 form': ['Clip One.mkv', 'Clip.One.mkv'],
    'the shared key of the folder': ['A b.mkv', 'C d.mkv'],
    'an episode code in the name': ['x.s01e01.clip.mkv'],
    'a subtitle': ['Clip.en.srt', 'Clip.mkv'],
}


def catalog_of(held: Held, folder: str) -> str:
    """Return the rules of a plan that places the files of `folder` into
    the folder of `held`: a rule for the old INFO.yaml, for the extras apart
    from `.nomedia`, and for each file outside `extras/`."""
    return (
        f"[[rule]]\nmatch = '^{folder}/INFO[.]yaml$'\naction = 'remove'\n\n"
        f"[[rule]]\nmatch = '^{folder}/extras/[^.]'\n{held.keys}"
        f"extra = true\n\n[[rule]]\nmatch = '^{folder}/[^/]+$'\n{held.keys}"
    )


def info_of(keys: list[str], videos: list[str]) -> str:
    """Return the text of an INFO.yaml with an entry for each key, with
    values that no other entry holds, and a CRC32 value for each of
    `videos`, each in the given order."""
    entries = [
        entry(key, f'{number}p', source=f'web{number}', group=f'GRP{number}')
        for number, key in enumerate(keys)
    ]
    values = [
        f"  {name}: 'AAAAAAA{number}'" for number, name in enumerate(videos)
    ]
    return '\n'.join(
        ['files:', *entries, 'crc32:', *values, 'crc32_verified: 2001-01-01\n']
    )


def planned(
    base: Path, held: Held, folder: str, files: list[str], info: str
) -> tuple[list[list[str]], str, int]:
    """Plan the listed `files` of `folder` into the folder of `held`, and
    return the rows, the new INFO.yaml, and the exit code of `check`."""
    paths = (f'{folder}/INFO.yaml', *(f'{folder}/{name}' for name in files))
    inputs = inputs_of(base, info, catalog_of(held, folder), paths)
    return plan_and_check(inputs, base, held)


def plan_and_check(
    inputs: dict[str, Path], base: Path, held: Held
) -> tuple[list[list[str]], str, int]:
    """Write the plan of `inputs`, and return the rows, the new INFO.yaml of
    the folder of `held`, and the exit code of `check`."""
    out = base / 'plan'
    write_plan(**inputs, verified_on='2001-02-03', out=out)
    options = ('--listing', inputs['listing'], '--plan', out / 'plan.tsv')
    catalog = ('--catalog', inputs['catalog'])
    with redirect_stdout(StringIO()):
        code = main(['check', *map(str, (*options, *catalog))])
    rows = [
        line.split('\t')[:3]
        for line in (out / 'plan.tsv').read_text().splitlines()
    ]
    text = (out / f'preview/{held.folder}/INFO.yaml').read_text()
    return rows, text, code


def info_rows(old: str, new: str) -> list[list[str]]:
    """Return the rows of the INFO.yaml that the plan replaces."""
    return [
        ['remove', f'{old}/INFO.yaml', f'_removed/{old}/INFO.yaml'],
        ['create', '', f'{new}/INFO.yaml'],
    ]


class HeldExtrasTests(TestCase):
    """Integration tests for video_library.lib.write_plan and
    video_library.cli.main: the extras that a library folder holds."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.base = Path(folder.name)

    def test_folder_that_keeps_its_name(t) -> None:
        for number, (held, (name, extras)) in enumerate(
            product((SHOW,), VIDEO_CASES.items())
        ):
            with t.subTest(name, folder=held.folder):
                files = [
                    held.video,
                    'extras/.nomedia',
                    *(f'extras/{path}' for path in extras),
                ]
                paths = [f'{held.folder}/{path}' for path in files]
                clips = [
                    path.rpartition('/')[2]
                    for path in extras
                        if path.endswith('.mkv')
                ]  # fmt: skip
                keys = ['extras'] if 'shared key' in name else clips
                old = info_of([*keys, held.video], [*clips, held.video])

                rows, new, code = planned(
                    t.base / f'{number}',
                    held,
                    held.folder,
                    files,
                    old,
                )

                t.assertCountEqual(
                    rows,
                    [
                        *(['keep', path, path] for path in paths),
                        *info_rows(held.folder, held.folder),
                    ],
                )
                t.assertEqual(new, old)
                t.assertEqual(code, 0)
