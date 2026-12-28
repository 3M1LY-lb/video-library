"""Property tests for the folder that `inspect texts` makes."""

from pathlib import Path
from shutil import copytree, ignore_patterns
from typing import NamedTuple
from unittest import TestCase

from hypothesis import example, given
from hypothesis import strategies as st

from tests.cli.test_cli import (
    STREAM_HEADER,
    TEXT_CATALOG,
    listing_of,
)
from tests.property.strategies import CRC32_HEADER
from tests.property.test_plan import outputs
from tests.property.tool import call, work_folder

ASS = b'[Script Info]\n'
# The read of `plan` ends after 4096 bytes, so a mark of an ASS script can
# stand before that byte, over it, or after it.
SUBTITLES = st.one_of(
    st.binary(max_size=40),
    st.builds(
        lambda blanks, tail: b'\n' * blanks + ASS + tail,
        st.sampled_from([0, 1, 4090, 4096]),
        st.binary(max_size=8),
    ),
)
NFOS = st.sampled_from(
    [
        b'',
        b'x',
        b'\xff\xfe',
        b'<tvshow><title>Show X</title></tvshow>',
        b'<movie><title>Film One</title><year>2001</year></movie>',
        b'<movie><set><name>x</name></set></movie>',
    ]
)
INFOS = st.sampled_from(
    [
        b'files:\n  show.x.s01e01:\n    group: GRP\n',
        b'tmdb: 1\nfiles:\n  show.x.s01e02:\n    resolution: 720p\n',
    ]
)


class Drawn(NamedTuple):
    """The files of a library with a show and a film: the bytes of each
    subtitle by its episode and its extension, of each other text file by
    its path."""

    subtitles: dict[tuple[int, str], bytes]
    texts: dict[str, bytes]

    @property
    def files(self) -> dict[str, bytes]:
        """The bytes of each file, by its path."""
        videos = [f'shows/show.x/s01/show.x.s01e0{n}.mkv' for n in (1, 2)]
        return {
            **dict.fromkeys(videos, b'video'),
            'movies/film.one.2001/film.one.2001.mkv': b'video',
            **{
                f'shows/show.x/s01/show.x.s01e0{number}.en.{extension}': data
                for (number, extension), data in self.subtitles.items()
            },
            **self.texts,
        }


LIBRARIES = st.builds(
    Drawn,
    st.dictionaries(
        st.tuples(st.integers(1, 2), st.sampled_from(['srt', 'smi', 'SUB'])),
        SUBTITLES,
        max_size=4,
    ),
    st.fixed_dictionaries(
        {},
        optional={
            'shows/show.x/INFO.yaml': INFOS,
            'shows/show.x/tvshow.nfo': NFOS,
            'movies/film.one.2001/movie.nfo': NFOS,
        },
    ),
)


class TextCopyTests(TestCase):
    """Property tests for video_library.cli.main, command `inspect
    texts`."""

    @given(LIBRARIES)
    @example(Drawn({(1, 'srt'): ASS}, {}))
    def test_plan(t, library: Drawn) -> None:
        """`plan` gives the same lines and files with the folder of
        `inspect texts` and with a plain copy of the drive without its
        videos."""
        with work_folder() as work:
            write(work, library.files)
            copytree(
                work / 'drive',
                work / 'plain',
                ignore=ignore_patterns('*.mkv'),
            )

            ret = call(
                'inspect', 'texts', '--listing', str(work / 'listing.tsv'),
                '--out', str(work / 'texts'), '--root', str(work / 'drive'),
            )  # fmt: skip

            t.assertEqual(ret.code, 0, ret.stdout)
            found = plan(work, 'texts')
            expected = plan(work, 'plain')
        t.assertEqual(found['code'], b'0', found['stdout'])
        t.assertEqual(found, expected)


def write(work: Path, files: dict[str, bytes]) -> None:
    """Write the drive with `files` and the inputs of `plan` into `work`."""
    for path, data in files.items():
        file = work / 'drive' / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    (work / 'listing.tsv').write_text(listing_of(work / 'drive'))
    (work / 'streams.tsv').write_text(STREAM_HEADER)
    (work / 'streams.tsv').chmod(0o600)
    (work / 'damage.tsv').write_text('')
    (work / 'crc32.tsv').write_text(CRC32_HEADER)
    (work / 'crc32.tsv').chmod(0o600)
    (work / 'catalog.toml').write_text(TEXT_CATALOG)


def plan(work: Path, texts: str) -> dict[str, bytes]:
    """Return the outputs of `plan` with the folder `texts` of `work`."""
    out = work / f'plan-{texts}'
    ret = call(
        'plan', '--listing', str(work / 'listing.tsv'),
        '--streams', str(work / 'streams.tsv'),
        '--damage', str(work / 'damage.tsv'),
        '--crc32', str(work / 'crc32.tsv'), '--texts', str(work / texts),
        '--catalog', str(work / 'catalog.toml'),
        '--verified-on', '2001-02-03', '--out', str(out),
    )  # fmt: skip
    return outputs(out, ret)
