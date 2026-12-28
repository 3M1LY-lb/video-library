"""Property tests: identify gives the videos of an arrival the title, the
label and the count of episodes that tidy gives them in a show folder."""

import re
import tomllib
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple
from unittest import TestCase

from hypothesis import given
from hypothesis import strategies as st

from tests.integration.test_show_title import show
from tests.integration.test_tidy import store, write_save_file
from video_library.cli import main

ARRIVAL = 'in/Show.X.S01-GRP'
HELD = 'shows/Show X (2001)'
TITLES = st.one_of(
    st.sampled_from(
        ['Alpha', 'Tale (1)', 'Tale (2)', '5 Tales', '3D Tab', 'Episode 1']
    ),
    st.text('ab 3dDhtT5-(1)\u00e9\u7b2c', max_size=12).map(str.strip),
)
# Each name holds a release word: tidy reads the title of another name.
TAILS = st.sampled_from(
    ['', '.Old.Words', '.3D.HSBS', '.3D', '.Alpha.3D.HTAB', '.3D.Tab.HSBS']
)


class Facts(NamedTuple):
    """What the rule of a video says of its episodes."""

    title: str | None
    label: str | None
    counts: list[str]


@st.composite
def videos(draw: st.DrawFn) -> list[str]:
    """Return video names of 1 or 2 episodes, each episode in 1 name."""
    names, number = [], 1
    for tail, count in draw(
        st.lists(st.tuples(TAILS, st.integers(1, 2)), min_size=1, max_size=4)
    ):
        codes = ''.join(f'E{number + step:02d}' for step in range(count))
        names.append(f'Show.X.S01{codes}{tail}.1080p-GRP.mkv')
        number += count
    return names


def run(*arguments: str | Path) -> str:
    """Return the printed text of a command."""
    with redirect_stdout(StringIO()) as printed:
        main([str(argument) for argument in arguments])
    return printed.getvalue()


def rule_of(text: str, path: str) -> tuple[dict[str, Any], Facts]:
    """Return the first rule of the catalog `text` that matches `path`, and
    its facts."""
    for table in text.split('[[rule]]\n')[1:]:
        lines = table.partition('\n[[')[0]
        rule = tomllib.loads(lines)
        if re.search(rule['match'], path):
            counts = [
                line for line in lines.splitlines() if 'episode_count' in line
            ]
            return rule, Facts(rule.get('title'), rule.get('label'), counts)
    raise AssertionError(f'no rule for {path} in {text}')


class EpisodeTitlePropertyTests(TestCase):
    """Property tests for video_library.identity.Identity.table of a show."""

    @given(videos(), st.lists(TITLES, min_size=1, max_size=8))
    def test_table(t, names: list[str], titles: list[str]) -> None:
        document = show(1001, 'Show X', 2001)
        episodes = [
            {'number': number, 'title': title} if title else {'number': number}
            for number, title in enumerate(titles, 1)
        ]
        season = {'number': 1, 'name': 'Season 1', 'episodes': episodes}
        facts = {**document['facts'], 'seasons': [season]}
        with TemporaryDirectory() as folder:
            base = Path(folder)
            root = base / 'drive'
            (root / ARRIVAL).mkdir(parents=True)
            store(base / 'cache', {**document, 'facts': facts})
            for name in names:
                (root / ARRIVAL / name).write_bytes(b'x')
            for place, batch in ((ARRIVAL, 'in.json'), (HELD, 'held.json')):
                write_save_file(
                    base / batch,
                    root,
                    [
                        ('d', place.partition('/')[0]),
                        ('d', place),
                        *(('f', f'{place}/{name}') for name in names),
                    ],
                )

            printed = run(
                'identify', root / ARRIVAL, '--type', 'series',
                '--batch', base / 'in.json', '--cache', base / 'cache',
            )  # fmt: skip
            run(
                'tidy', HELD, '--batch', base / 'held.json',
                '--cache', base / 'cache', '--out', base / 'tidy',
            )  # fmt: skip
            catalog = (base / 'tidy/catalog.toml').read_text()

        for name in names:
            _, given_facts = rule_of(printed, f'{ARRIVAL}/{name}')
            rule, expected = rule_of(catalog, f'{HELD}/{name}')
            if 'action' in rule:
                # tidy keeps a video whose title plan refuses.
                t.assertIsNone(given_facts.title)
                t.assertIsNone(given_facts.label)
            else:
                t.assertEqual(given_facts, expected)
