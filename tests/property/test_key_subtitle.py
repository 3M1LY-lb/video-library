"""The property of `plan` on the drawn inputs of `key_folders`."""

import re
from pathlib import Path
from unittest import TestCase

from hypothesis import given

from tests.property.strategies import (
    KeyFolder,
    KeyVideo,
    key_folders,
    plan_options,
)
from tests.property.tool import call, work_folder


class KeySubtitleTests(TestCase):
    """Property tests for video_library.cli.main, command `plan`, on a
    subtitle in a folder `Subs/<key>/`."""

    @given(key_folders())
    def test_video(t, folder: KeyFolder) -> None:
        """`plan` gives the subtitle only to a video that the key names. A
        key that names no video gives any video of a folder without a video
        of the kind `other`. Each other plan stops at the subtitle."""
        named = [
            video for video in folder.videos if names(folder.key, video.stem)
        ]
        beside_other = any(video.kind == 'other' for video in folder.videos)
        allowed = named if named or beside_other else folder.videos
        with work_folder() as work:
            folder.write(work)

            ret = call('plan', *plan_options(work))

            if ret.code:
                t.assertRegex(
                    ret.stdout + ret.stderr,
                    'cannot choose a (show|copy|video) for the subtitle: |'
                    'subtitle without a video: ',
                )
            else:
                t.assertIn(taker(folder, work / 'out' / 'plan.tsv'), allowed)


def names(key: str, stem: str) -> bool:
    """Return whether `stem` starts with `key`, letter case ignored, and no
    letter and no digit follows."""
    return bool(re.match(rf'{re.escape(key)}(?![^\W_])', stem, re.IGNORECASE))


def taker(folder: KeyFolder, table: Path) -> KeyVideo:
    """Return the video whose new name the subtitle takes in the plan
    `table`."""
    rows = [line.split('\t') for line in table.read_text().splitlines()]
    new = {row[1]: row[2] for row in rows}
    name = new[folder.subtitle].removesuffix(f'.{folder.tags}.srt')
    return next(
        video
        for video in folder.videos
            if new[f'in/{video.stem}.mkv'] == f'{name}.mkv'
    )  # fmt: skip
