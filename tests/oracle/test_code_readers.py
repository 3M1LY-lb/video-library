"""Oracle tests: the 2 readers of an episode code agree on the oracle
inputs."""

from collections.abc import Iterator
from pathlib import Path
from unittest import TestCase

from tests.oracle.runner import case_folders
from video_library.catalog import Catalog
from video_library.files import TextCopies, table_lines
from video_library.health import Crc32Table, DamageRecord
from video_library.info import Code
from video_library.library import Library
from video_library.listing import Listing
from video_library.placement import episode_codes
from video_library.streams import StreamTable

type Reading = tuple[str, str, list[tuple[int | None, int]], list[Code]]


class CodeReaderTests(TestCase):
    """Oracle tests for video_library.placement.episode_codes and
    video_library.tree.Copy.codes."""

    def test_oracle_inputs_agree(t) -> None:
        # A kept name outside the library form holds no code that
        # `Copy.codes` reads.
        known_gaps = {
            (
                'show-late-subtitle-upper-case-kept',
                'shows/x/s01/X.S01E150.mkv',
            ),
            ('show-reflow-note-upper-case-kept', 'shows/x/s01/X.S01E150.mkv'),
            ('show-copy-of-kept-upper-case', 'shows/x/s01/X.S01E01.mkv'),
            # The placement reads a code that `Copy.codes` does not read:
            # no show part, a hyphen after the code.
            ('show-kept-code-first', 'shows/x/s01/s01e02.mkv'),
            ('show-copy-of-kept-code-first', 'shows/x/s01/s01e02.mkv'),
            ('show-kept-code-hyphen-reflow', 'shows/x/s01/x.s01e2-cut.mkv'),
            # `ReleaseName` reads 1 episode where `Copy.codes` reads 2.
            (
                'show-kept-short-second-episode',
                'shows/x/s01/x.s01e02e3.mkv',
            ),
            (
                'show-new-episode-beside-kept-short-second',
                'shows/x/s01/x.s01e02e3.mkv',
            ),
            # `ReleaseName` reads a digit of another script that
            # `Copy.codes` does not read.
            (
                'show-kept-other-script-digit',
                'shows/x/s01/x.s01e0\u0662.mkv',
            ),
            (
                'show-reflow-kept-other-digits',
                'shows/x/s01/x.s01e\u0660\u0661.mkv',
            ),
        }

        ret = list(_readings())

        for case, source, by_placement, by_name in ret:
            if (case, source) not in known_gaps:
                with t.subTest(case=case, path=source):
                    t.assertEqual(by_placement, by_name)
        gaps = {
            (case, source)
            for case, source, by_placement, by_name in ret
                if by_placement != by_name
        }  # fmt: skip
        t.assertEqual(gaps, known_gaps)


def _readings() -> Iterator[Reading]:
    """Yield the readings of each oracle case that runs `plan`."""
    for case in case_folders():
        if not (case / 'plan.tsv').exists():
            yield from _case_readings(case)


def _case_readings(case: Path) -> Iterator[Reading]:
    """Yield the name of `case`, the source path, and the codes that each
    reader gives, for each show copy of the planned tree whose placement
    has a season and an episode. A planned tree that stops yields none."""
    library = case_library(case)
    try:
        planned = library._tree.with_targets(library._video_targets)
    except ValueError:
        return
    copies = [
        copy
        for path, folder in planned.folders.items()
            if path.startswith('shows/')
        for copy in folder.copies
    ]  # fmt: skip
    for copy in copies:
        source = copy.video.source
        placement = library._placements[source]
        if placement.season is not None and placement.episode is not None:
            yield case.name, source, episode_codes(placement), copy.codes


def case_library(case: Path) -> Library:
    """Return the library of the inputs of `case`, as `write_plan`
    builds it."""
    return Library(
        Listing(table_lines(case / 'listing.tsv')),
        Catalog((case / 'catalog.toml').read_text(encoding='utf-8')),
        StreamTable(table_lines(case / 'streams.tsv')),
        DamageRecord(table_lines(case / 'damage.tsv')),
        Crc32Table(table_lines(case / 'crc32.tsv'), case / 'crc32.tsv'),
        TextCopies(case / 'texts').read,
        '2001-02-03',
    )
