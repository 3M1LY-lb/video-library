from collections import Counter
from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch

from video_library import info
from video_library.info import (
    InfoFile,
    InfoItem,
    InfoText,
    covers,
    entry_key,
    episodes_stop,
    held_codes,
    key_owner,
    names_episodes,
    range_key,
    rekeyed,
    scalar,
)

SRC = 'video_library.info'
# The double of controls_escaped returns this text for the one value of
# test_scalar that holds control characters, and each other value as
# it is.
ESCAPED = {'HEVC\x00\x7f\x9b': 'HEVC\\x00\\x7f\\x9b'}
PLAIN = {'resolution': '1080p', 'group': 'GRP'}
OTHER = {'resolution': '720p', 'group': 'GRP'}
# The kept entry KEPT_EXTRAS holds the lines of these attributes in
# another order and leaves out the empty value.
KEPT = {'group': 'G: H', 'resolution': '1080p', 'audio': ''}
KEPT_EXTRAS = "  extras:\n    resolution: 1080p\n    group: 'G: H'"
OLD_FILE = (
    'show: show.one\n'
    'files:\n'
    '  s01e01-s01e02:\n'
    '    resolution: 1080p\n'
    '    group: GRP\n'
    "  'kept''s.mkv':\n"
    '    group: OLD\n'
    'crc32:\n'
    "  x.s01e01.mkv: '0000ABCD'\n"
    "  'it''s: odd.mkv': '1E441000'\n"
    'crc32_verified: 2001-02-03\n'
)


def item(
    name: str,
    code: object,
    attributes: dict[str, str],
    count: int = 1,
    width: int = 2,
) -> InfoItem:
    """Return an info item without a CRC32 value."""
    return InfoItem(
        name, code, attributes, '', False, count=count, width=width
    )


def extra(name: str, attributes: dict[str, str]) -> InfoItem:
    """Return an info item in the extras folder."""
    return InfoItem(name, None, attributes, '', False, 'extras')


def episode_copy(
    name: str, code: tuple[int, int], attributes: dict[str, str]
) -> InfoItem:
    """Return an info item of a copy of an episode."""
    return InfoItem(name, code, attributes, '', False, copy=True)


def film_item(
    name: str, code: tuple[int, int], folder: str, count: int = 1
) -> InfoItem:
    """Return an info item of a file in a film folder."""
    return InfoItem(
        name, code, PLAIN, '', False, folder, count, in_film_folder=True
    )


def unkeyed_copy(
    name: str, code: tuple[int, int], attributes: dict[str, str]
) -> InfoItem:
    """Return an info item of a copy of an episode that its folder holds
    under no key of its own."""
    return InfoItem(name, code, attributes, '', False, copy=True, unkeyed=True)


def moved_video(
    name: str, code: tuple[int, int], attributes: dict[str, str]
) -> InfoItem:
    """Return an info item of a library video that the plan moves to
    another path in its folder."""
    return InfoItem(name, code, attributes, '', False, moved=True)


class InfoItemTests(TestCase):
    """Unit tests for video_library.info.InfoItem."""

    def test_last_code(t) -> None:
        for new, expected in (
            (item('x.s01e09.mkv', (1, 9), PLAIN), (1, 9)),
            (item('x.s01e09e10.mkv', (1, 9), PLAIN, 2), (1, 10)),
        ):
            with t.subTest(new.name):
                ret = new.last_code
                t.assertEqual(ret, expected)

    def test_codes(t) -> None:
        for new, expected in (
            (item('x.s01e09.mkv', (1, 9), PLAIN), [(1, 9)]),
            (item('x.s01e09e10.mkv', (1, 9), PLAIN, 2), [(1, 9), (1, 10)]),
            (item('x.clip.mkv', None, PLAIN), []),
        ):
            with t.subTest(new.name):
                ret = new.codes
                t.assertEqual(ret, expected)


class InfoFileTests(TestCase):
    """Unit tests for video_library.info.InfoFile."""

    def setUp(t) -> None:
        t.info_file = InfoFile(
            [],
            show='',
            verified_on='2001-02-03',
            kept_entries={},
            kept_crc32={},
            kept_verified_on={},
            kept_files=[],
            library_folder='',
            # Default: collection='',
            # Default: order='',
            # Default: tmdb=None,
            # Default: held_titles=False,
        )

    def test___init__(t) -> None:
        for name, options, expected in (
            ('keeps the choice of the held titles',
             {'held_titles': True}, True),
            ('takes no choice by default', {}, False),
        ):  # fmt: skip
            with t.subTest(name):
                info_file = InfoFile(
                    [],
                    show='',
                    verified_on='2001-02-03',
                    kept_entries={},
                    kept_crc32={},
                    kept_verified_on={},
                    kept_files=[],
                    library_folder='',
                    **options,
                )

                t.assertIs(info_file._held_titles, expected)

    def test_text(t) -> None:
        with t.subTest('writes the files, the CRC32 map and the test date'):
            t.info_file._entries = [('s01-s02', PLAIN)]
            t.info_file._crc32 = {'x.s01e01.mkv': '0000ABCD'}
            t.info_file._crc32_verified = '1999-01-01'
            ret = t.info_file.text
            t.assertEqual(
                ret,
                'files:\n'
                '  s01-s02:\n'
                '    resolution: 1080p\n'
                '    group: GRP\n'
                'crc32:\n'
                "  x.s01e01.mkv: '0000ABCD'\n"
                'crc32_verified: 1999-01-01\n',
            )

        with t.subTest('names the show and leaves out an empty CRC32 map'):
            t.info_file._show = 'show.one'
            t.info_file._entries = [('film.2001.mkv', {'audio': 'AAC 2.0'})]
            t.info_file._crc32 = {}
            t.info_file._crc32_verified = ''
            ret = t.info_file.text
            t.assertEqual(
                ret,
                'show: show.one\n'
                'files:\n'
                '  film.2001.mkv:\n'
                '    audio: AAC 2.0\n',
            )

        with t.subTest('writes a CRC32 map without a test date'):
            t.info_file._show = ''
            t.info_file._entries = []
            t.info_file._crc32 = {'x.mkv': '12345678'}
            t.info_file._crc32_verified = ''
            ret = t.info_file.text
            t.assertEqual(ret, "files:\ncrc32:\n  x.mkv: '12345678'\n")

        with t.subTest('adds the kept entries after the new ones'):
            t.info_file._entries = [('s01e01-s01e02', PLAIN)]
            t.info_file._crc32 = {}
            t.info_file._kept_entries = {
                's02e01-s02e08': '  s02e01-s02e08:\n    group: OLD',
            }

            ret = t.info_file.text

            t.assertEqual(
                ret,
                'files:\n'
                '  s01e01-s01e02:\n'
                '    resolution: 1080p\n'
                '    group: GRP\n'
                '  s02e01-s02e08:\n'
                '    group: OLD\n',
            )

        with t.subTest('names the collection of a film without an order'):
            t.info_file._show = ''
            t.info_file._collection = 'saga'
            t.info_file._order = ''
            t.info_file._entries = [('film.2001.mkv', {'audio': 'AAC 2.0'})]
            t.info_file._kept_entries = {}

            ret = t.info_file.text

            t.assertEqual(
                ret.splitlines()[:3],
                ['collection: saga', 'files:', '  film.2001.mkv:'],
            )

        with t.subTest('names the collection and the order tag of a film'):
            t.info_file._show = 'show.one'
            t.info_file._collection = 'saga'
            t.info_file._order = '020.0'
            t.info_file._entries = [('film.2001.mkv', {'audio': 'AAC 2.0'})]
            t.info_file._kept_entries = {}

            ret = t.info_file.text

            t.assertEqual(
                ret,
                'show: show.one\n'
                'collection: saga\n'
                "order: '020.0'\n"
                'files:\n'
                '  film.2001.mkv:\n'
                '    audio: AAC 2.0\n',
            )

        with t.subTest('writes the TMDb id after the order tag'):
            t.info_file._show = ''
            t.info_file._collection = 'saga'
            t.info_file._order = '010.0'
            t.info_file._tmdb = 999999999
            t.info_file._entries = []
            t.info_file._kept_entries = {}
            t.info_file._crc32 = {}
            t.info_file._crc32_verified = ''

            ret = t.info_file.text

            t.assertEqual(
                ret,
                "collection: saga\norder: '010.0'\ntmdb: 999999999\nfiles:\n",
            )

        with t.subTest('writes the held titles of a show after the TMDb id'):
            t.info_file._show = ''
            t.info_file._collection = ''
            t.info_file._order = ''
            t.info_file._tmdb = 7
            t.info_file._held_titles = True
            t.info_file._entries = []
            t.info_file._kept_entries = {}
            t.info_file._crc32 = {}
            t.info_file._crc32_verified = ''

            ret = t.info_file.text

            t.assertEqual(ret, 'tmdb: 7\nheld_titles: true\nfiles:\n')

    def test__entries(t) -> None:
        for items, expected in (
            (
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                    item('x.s02e01.mkv', (2, 1), PLAIN),
                    item('x.s02e02.mkv', (2, 2), PLAIN),
                ],
                [('s01-s02', PLAIN)],
            ),
            (
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                    item('x.s01e03.mkv', (1, 3), OTHER),
                ],
                [('s01e01-s01e02', PLAIN), ('x.s01e03.mkv', OTHER)],
            ),
            (
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                    item('x.clip.mkv', None, PLAIN),
                    item('x.trailer.mkv', None, PLAIN),
                ],
                [
                    ('s01e01-s01e02', PLAIN),
                    ('x.clip.mkv', PLAIN),
                    ('x.trailer.mkv', PLAIN),
                ],
            ),
            (
                [
                    extra('x.clip.mkv', PLAIN),
                    extra('x.odd.mkv', OTHER),
                    extra('x.trailer.mkv', PLAIN),
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                ],
                [
                    ('extras', PLAIN),
                    ('x.odd.mkv', OTHER),
                    ('s01e01-s01e02', PLAIN),
                ],
            ),
            (
                [extra('x.clip.mkv', PLAIN), extra('x.odd.mkv', OTHER)],
                [('x.clip.mkv', PLAIN), ('x.odd.mkv', OTHER)],
            ),
            (
                [
                    item('x.s01e099.mkv', (1, 99), PLAIN, width=3),
                    item('x.s01e100.mkv', (1, 100), PLAIN, width=3),
                    item('x.s02e001.mkv', (2, 1), OTHER, width=3),
                ],
                [('s01e099-s01e100', PLAIN), ('x.s02e001.mkv', OTHER)],
            ),
            (
                [
                    item('x.s01e01e02.mkv', (1, 1), PLAIN, 2),
                    item('x.s01e03e04.mkv', (1, 3), PLAIN, 2),
                    item('x.s01e05e06.mkv', (1, 5), PLAIN, 2),
                    item('x.s01e07e08.mkv', (1, 7), PLAIN, 2),
                    item('x.s01e09e10.mkv', (1, 9), PLAIN, 2),
                    item('x.s01e11e12.mkv', (1, 11), OTHER, 2),
                ],
                [('s01e01-s01e10', PLAIN), ('x.s01e11e12.mkv', OTHER)],
            ),
            (
                [
                    item('x.s01e098.mkv', (1, 98), PLAIN, width=3),
                    item('x.s01e099e100.mkv', (1, 99), PLAIN, 2, width=3),
                ],
                [('s01e098-s01e100', PLAIN)],
            ),
            (
                [
                    item('v.s00e100.mkv', (0, 100), PLAIN, width=3),
                    item('v.s01e01.mkv', (1, 1), PLAIN),
                    item('v.s01e02.mkv', (1, 2), PLAIN),
                    item('v.s01e03.mkv', (1, 3), OTHER),
                ],
                [('s00e100-s01e02', PLAIN), ('v.s01e03.mkv', OTHER)],
            ),
            (
                [
                    item('x.s03e01.mkv', (3, 1), PLAIN),
                    item('x.s04e01e02.mkv', (4, 1), PLAIN, 2),
                ],
                [('s03-s04', PLAIN)],
            ),
            (
                [
                    episode_copy('x.s01e01.en.mkv', (1, 1), PLAIN),
                    episode_copy('x.s01e01.ja.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                ],
                [
                    ('x.s01e01.en.mkv', PLAIN),
                    ('x.s01e01.ja.mkv', PLAIN),
                    ('x.s01e02.mkv', PLAIN),
                ],
            ),
        ):
            with t.subTest(expected[0][0]):
                t.info_file._items = items
                t.info_file.__dict__.pop('_entries', None)
                ret = t.info_file._entries
                t.assertEqual(ret, expected)

        for name, items, kept, ranges, spans, expected in (
            (
                'claims no whole season that holds a kept entry',
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                    item('x.s02e01.mkv', (2, 1), PLAIN),
                ],
                's02e02-s02e08',
                [((2, 2), (2, 9))],
                [],
                [('s01e01-s02e01', PLAIN)],
            ),
            (
                'ends a run before a kept episode',
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                    item('x.s01e04.mkv', (1, 4), PLAIN),
                ],
                'x.s01e03.mkv',
                [],
                [((1, 3), (1, 4))],
                [('s01e01-s01e02', PLAIN), ('x.s01e04.mkv', PLAIN)],
            ),
            (
                'ends a run before kept seasons',
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s04e01.mkv', (4, 1), PLAIN),
                ],
                's02-s03',
                [((2, 0), (4, 0))],
                [],
                [('x.s01e01.mkv', PLAIN), ('x.s04e01.mkv', PLAIN)],
            ),
        ):
            with t.subTest(name):
                t.info_file._items = items
                t.info_file._kept_entries = {kept: f'  {kept}:'}
                t.info_file._kept_ranges = ranges
                t.info_file._kept_spans = spans
                t.info_file.__dict__.pop('_entries', None)

                ret = t.info_file._entries

                t.assertEqual(ret, expected)

        for name, items, expected in (
            (
                'leaves out a new file with the attributes of a kept folder',
                [extra('x.clip.mkv', KEPT), extra('x.trailer.mkv', KEPT)],
                [],
            ),
            (
                'gives each other new file its own key beside a kept folder',
                [
                    extra('x.clip.mkv', KEPT),
                    extra('x.odd.mkv', OTHER),
                    extra('x.other.mkv', OTHER),
                ],
                [('x.odd.mkv', OTHER), ('x.other.mkv', OTHER)],
            ),
        ):
            with t.subTest(name):
                t.info_file._items = items
                t.info_file._kept_entries = {'extras': KEPT_EXTRAS}
                t.info_file._kept_spans = []
                t.info_file.__dict__.pop('_entries', None)

                ret = t.info_file._entries

                t.assertEqual(ret, expected)

        with t.subTest('raises ValueError for a kept entry of a new file'):
            t.info_file._items = [
                item('x.s01e01.mkv', (1, 1), PLAIN),
                item('x.s01e02\t.mkv', (1, 2), PLAIN),
            ]
            t.info_file._kept_entries = {'x.s01e02\t.mkv': '  x.s01e02\t.mkv:'}
            t.info_file._kept_spans = [((1, 2), (1, 3))]
            t.info_file._library_folder = 'shows/x\ty'
            t.info_file._cover_keys = ['x.s01e02\t.mkv']
            t.info_file.__dict__.pop('_entries', None)

            with t.assertRaises(ValueError) as caught:
                t.info_file._entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e02\\t.mkv; '
                'folder shows/x\\ty: key x.s01e02\\t.mkv',
            )

        with t.subTest('gives no entry to a copy under a kept range key'):
            t.info_file._items = [
                unkeyed_copy('x.s01e01.en.mkv', (1, 1), PLAIN),
                episode_copy('x.s01e01.ja.mkv', (1, 1), PLAIN),
            ]
            t.info_file._kept_entries = {'s01e01-s01e02': '  s01e01-s01e02:'}
            t.info_file._kept_ranges = [((1, 1), (1, 3))]
            t.info_file.__dict__.pop('_entries', None)

            ret = t.info_file._entries

            t.assertEqual(ret, [('x.s01e01.ja.mkv', PLAIN)])

        for name, items, span, expected in (
            (
                'ends a run before a kept file',
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                    item('x.s01e04.mkv', (1, 4), PLAIN),
                ],
                ((1, 3), (1, 4)),
                [('s01e01-s01e02', PLAIN), ('x.s01e04.mkv', PLAIN)],
            ),
            (
                'claims no whole season that holds a kept file',
                [
                    item('x.s01e01.mkv', (1, 1), PLAIN),
                    item('x.s01e02.mkv', (1, 2), PLAIN),
                    item('x.s02e01.mkv', (2, 1), PLAIN),
                    item('x.s02e02.mkv', (2, 2), PLAIN),
                ],
                ((2, 3), (2, 4)),
                [('s01e01-s02e02', PLAIN)],
            ),
        ):
            with t.subTest(name):
                t.info_file._items = items
                t.info_file._kept_entries = {}
                t.info_file._kept_ranges = []
                t.info_file._kept_spans = []
                t.info_file._file_spans = [span]
                t.info_file.__dict__.pop('_entries', None)

                ret = t.info_file._entries

                t.assertEqual(ret, expected)

    def test__covered(t) -> None:
        t.info_file._items = [
            item('x.s01e01.mkv', (1, 1), PLAIN),
            item('x.s01e02.mkv', (1, 2), PLAIN),
        ]
        t.info_file._kept_entries = {'x.s01e02.mkv': ''}
        t.info_file._kept_spans = []

        ret = t.info_file._covered

        t.assertEqual(ret, ['x.s01e02.mkv'])

    def test__kept_covers(t) -> None:
        t.info_file._kept_entries = {
            'x.clip.mkv': '', 'extras': '', 's02e01-s02e03': '',
            'x.s03e01.ja.mkv': '',
        }  # fmt: skip
        t.info_file._kept_spans = [((3, 1), (3, 2))]
        t.info_file._kept_ranges = [((2, 1), (2, 4))]
        for new, expected in (
            (item('x.clip.mkv', None, PLAIN), True),
            (extra('x.trailer.mkv', PLAIN), False),
            (extra('x.clip.mkv', PLAIN), True),
            (item('x.s02e03.mkv', (2, 3), PLAIN), False),
            (item('x.s02e04.mkv', (2, 4), PLAIN), False),
            (item('x.s02e00e01.mkv', (2, 0), PLAIN, 2), False),
            (item('x.s03e01.mkv', (3, 1), PLAIN), True),
            (item('x.trailer.mkv', None, PLAIN), False),
            (InfoItem('x.s01e01.mkv', (1, 1), PLAIN, '', False, 'extras'),
             False),
            (episode_copy('x.s03e01.ja.mkv', (3, 1), PLAIN), True),
            (episode_copy('x.s03e01.en.mkv', (3, 1), PLAIN), False),
            (episode_copy('x.s02e02.en.mkv', (2, 2), PLAIN), False),
            (moved_video('x.s02e02.mkv', (2, 2), PLAIN), True),
            (moved_video('x.s02e05.mkv', (2, 5), PLAIN), False),
            (episode_copy('x.s02e01.ja.mkv', (2, 1), PLAIN)._replace(
                moved=True), False),
        ):  # fmt: skip
            with t.subTest(new.name, folder=new.folder):
                ret = t.info_file._kept_covers(new)
                t.assertEqual(ret, expected)

    def test__meets_kept(t) -> None:
        t.info_file._kept_spans = [((2, 2), (2, 9))]
        for low, high, expected in (
            ((2, 1), (2, 2), False),
            ((2, 1), (2, 3), True),
            ((2, 8), (2, 9), True),
            ((2, 9), (3, 0), False),
            ((1, 0), (3, 0), True),
        ):
            with t.subTest(low=low, high=high):
                ret = t.info_file._meets_kept(low, high)
                t.assertEqual(ret, expected)

    @patch(f'{SRC}._episode_spans', autospec=True)
    def test__kept_spans(t, episode_spans: Mock) -> None:
        t.info_file._kept_entries = {'x.s01e01.mkv': 'entry'}

        ret = t.info_file._kept_spans

        t.assertIs(ret, episode_spans.return_value)
        episode_spans.assert_called_once_with({'x.s01e01.mkv': 'entry'})

    @patch(f'{SRC}.key_covers', autospec=True)
    def test__cover_keys(t, key_covers: Mock) -> None:
        covers = {
            ('b-key', 'x.s01e01.mkv'),
            ('b-key', 'x.s01e02.mkv'),
            ('x.s01e02.mkv', 'x.s01e02.mkv'),
        }
        key_covers.side_effect = lambda key, item: (key, item.name) in covers
        t.info_file._items = [
            item('x.s01e01.mkv', (1, 1), PLAIN),
            item('x.s01e02.mkv', (1, 2), PLAIN),
        ]
        t.info_file._kept_entries = dict.fromkeys(
            ['x.s01e02.mkv', 'b-key', 'a-key'], 'entry'
        )

        ret = t.info_file._cover_keys

        t.assertEqual(ret, ['b-key', 'x.s01e02.mkv'])

    def test__keyed(t) -> None:
        t.info_file._kept_ranges = [((1, 1), (1, 3))]
        unkeyed = unkeyed_copy('x.s01e01.en.mkv', (1, 1), PLAIN)
        en = episode_copy('x.s01e01.en.mkv', (1, 1), PLAIN)
        ja = episode_copy('x.s01e01.ja.mkv', (1, 1), PLAIN)
        for name, items, expected in (
            ('leaves out a copy under a kept range', [unkeyed, ja], [ja]),
            ('keeps two new copies under a kept range', [en, ja], [en, ja]),
        ):
            with t.subTest(name):
                t.info_file._items = items
                ret = t.info_file._keyed
                t.assertEqual(ret, expected)

    @patch.object(InfoFile, '_in_kept_range', autospec=True)
    def test__ranged(t, in_kept_range: Mock) -> None:
        t.info_file._unkeyed_counts = Counter({((1, 1), 1): 2})
        with t.subTest('asks for a kept range key over a copy'):
            new = unkeyed_copy('x.s01e02.en.mkv', (1, 2), PLAIN)

            ret = t.info_file._ranged(new)

            t.assertIs(ret, in_kept_range.return_value)
            in_kept_range.assert_called_once_with(t.info_file, new)

        for name, new in (
            ('leaves a new copy',
             episode_copy('x.s01e02.ja.mkv', (1, 2), PLAIN)),
            ('leaves a file that is no copy',
             InfoItem('x.s01e02.mkv', (1, 2), PLAIN, '', False,
                      unkeyed=True)),
            ('leaves a copy with a line of its episodes',
             unkeyed_copy('x.s01e02.en.mkv', (1, 2),
                          PLAIN | {'episodes': 's01e02-s01e03'})),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.info_file._ranged(new)
                t.assertFalse(ret)

        with t.subTest('leaves 1 of 2 files without a key'):
            in_kept_range.reset_mock()
            new = unkeyed_copy('x.s01e01.en.mkv', (1, 1), PLAIN)

            ret = t.info_file._ranged(new)

            t.assertFalse(ret)

    def test__unkeyed_counts(t) -> None:
        item = InfoItem('x.s01e01.fr.mkv', (1, 1), {}, '', False)
        t.info_file._unkeyed_items = [
            item,
            item._replace(name='x.s01e01.en.mkv'),
            item._replace(name='x.s01e02.en.mkv', code=(1, 2)),
            item._replace(name='x.s01e02e03.fr.mkv', code=(1, 2), count=2),
        ]

        ret = t.info_file._unkeyed_counts

        t.assertEqual(ret, {((1, 1), 1): 2, ((1, 2), 1): 1, ((1, 2), 2): 1})

    def test__unkeyed_items(t) -> None:
        new = unkeyed_copy('x.s01e01.en.mkv', (1, 1), PLAIN)
        kept = InfoItem('x.s01e01.fr.mkv', (1, 1), {}, '', False)
        t.info_file._items = [
            new,
            episode_copy('x.s01e01.ja.mkv', (1, 1), PLAIN),
        ]
        t.info_file._kept_files = [
            kept,
            kept._replace(name='x.s01e01.de.mkv'),
        ]
        t.info_file._kept_entries = {'x.s01e01.de.mkv': ''}

        ret = t.info_file._unkeyed_items

        t.assertEqual(ret, [new, kept])

    def test__in_kept_range(t) -> None:
        # Only _kept_spans holds the span of the file key x.s02e01.ja.mkv.
        t.info_file._kept_spans = [((2, 1), (2, 2))]
        t.info_file._kept_ranges = [((1, 1), (1, 3)), ((3, 0), (5, 0))]
        for name, new, expected in (
            ('covers a file under a kept episode range',
             item('x.s01e02.mkv', (1, 2), PLAIN), True),
            ('covers a file under a kept season range',
             item('x.s04e09.mkv', (4, 9), PLAIN), True),
            ('covers a two-episode file that ends under a kept range',
             item('x.s01e00e01.mkv', (1, 0), PLAIN, 2), True),
            ('leaves a file after a kept range',
             item('x.s01e03.mkv', (1, 3), PLAIN), False),
            ('leaves a file under the file key of another file',
             item('x.s02e01.mkv', (2, 1), PLAIN), False),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.info_file._in_kept_range(new)
                t.assertEqual(ret, expected)

    @patch(f'{SRC}._range_spans', autospec=True)
    def test__kept_ranges(t, range_spans: Mock) -> None:
        t.info_file._kept_entries = {'s02e02-s02e08': '', 'extras': ''}

        ret = t.info_file._kept_ranges

        t.assertIs(ret, range_spans.return_value)
        range_spans.assert_called_once_with(
            {'s02e02-s02e08': '', 'extras': ''}
        )

    def test__crc32(t) -> None:
        t.info_file._items = [
            InfoItem('x.s01e01.mkv', (1, 1), PLAIN, '0000ABCD', True),
            item('x.s01e02.mkv', (1, 2), PLAIN),
        ]

        with t.subTest('maps each new file that has a value'):
            ret = t.info_file._crc32
            t.assertEqual(ret, {'x.s01e01.mkv': '0000ABCD'})

        with t.subTest('adds the kept values after the new ones'):
            t.info_file.__dict__.pop('_crc32', None)
            t.info_file._kept_crc32 = {
                'x.s01e01.mkv': 'FFFF0000', 'x.s02e01.mkv': '0000BBBB',
            }  # fmt: skip

            ret = t.info_file._crc32

            t.assertEqual(
                ret, {'x.s01e01.mkv': '0000ABCD', 'x.s02e01.mkv': '0000BBBB'}
            )

    def test__crc32_verified(t) -> None:
        t.info_file._failed_names = []
        for name, dates, merges, expected in (
            ('takes one date',
             {'a.mkv': '2001-02-03', 'b.mkv': '2001-02-03'}, False,
             '2001-02-03'),
            ('takes no date of two dates',
             {'a.mkv': '2001-02-03', 'b.mkv': '1999-01-01'}, False, ''),
            ('takes no date beside a value without one',
             {'a.mkv': '2001-02-03', 'b.mkv': ''}, False, ''),
            ('takes no date of a value without one', {'a.mkv': ''}, False, ''),
            ('takes no date without a value', {}, False, ''),
            ('takes the oldest date of merged dates',
             {'a.mkv': '2001-02-03', 'b.mkv': '1999-01-01'}, True,
             '1999-01-01'),
            ('takes no date of merged dates beside a value without one',
             {'a.mkv': '1999-01-01', 'b.mkv': ''}, True, ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_file._test_dates = dates
                t.info_file._merges_dates = merges
                t.info_file.__dict__.pop('_crc32_verified', None)

                ret = t.info_file._crc32_verified

                t.assertEqual(ret, expected)

        with t.subTest('stops at a failed test beside a carried value'):
            t.info_file._test_dates = {'a.mkv': '1999-01-01', 'b.mkv': ''}
            t.info_file._carries_crc32 = True
            t.info_file._failed_names = ['b.mkv', 'c.mkv']
            t.info_file._library_folder = 'shows/x'
            t.info_file.__dict__.pop('_crc32_verified', None)

            with t.assertRaises(ValueError) as caught:
                t.info_file._crc32_verified

            t.assertEqual(
                str(caught.exception),
                'CRC32 test of this run of b.mkv in shows/x/INFO.yaml fails '
                'the value of its name or reads another value than its old '
                'value, and the file holds a carried CRC32 value',
            )

        with t.subTest('takes a failed test without a carried value'):
            t.info_file._test_dates = {'a.mkv': '2001-02-03', 'b.mkv': ''}
            t.info_file._carries_crc32 = False
            t.info_file._merges_dates = False
            t.info_file._failed_names = ['b.mkv']
            t.info_file.__dict__.pop('_crc32_verified', None)

            ret = t.info_file._crc32_verified

            t.assertEqual(ret, '')

    def test__test_dates(t) -> None:
        t.info_file._items = [
            InfoItem('a.mkv', None, {}, '0000000A', True),
            InfoItem('b.mkv', None, {}, '0000000B', False),
            item('c.mkv', None, {}),
            InfoItem(
                'd.mkv',
                None,
                {},
                '0000000D',
                False,
                crc32_verified='2000-01-01',
            ),
        ]
        t.info_file._kept_crc32 = {'k.mkv': '0000000C', 'l.mkv': '0000000E'}
        t.info_file._kept_verified_on = {
            'k.mkv': '1999-01-01',
            'l.mkv': '1999-01-02',
        }

        ret = t.info_file._test_dates

        t.assertEqual(
            ret,
            {
                'a.mkv': '2001-02-03',
                'b.mkv': '',
                'd.mkv': '2000-01-01',
                'k.mkv': '1999-01-01',
                'l.mkv': '1999-01-02',
            },
        )

    def test__carries_crc32(t) -> None:
        for name, carried in (
            ('holds a carried value', True),
            ('holds no carried value', False),
        ):
            with t.subTest(name):
                t.info_file._items = [
                    InfoItem('a.mkv', None, {}, '0000000A', True),
                    InfoItem(
                        'b.mkv',
                        None,
                        {},
                        '0000000B',
                        False,
                        crc32_carried=carried,
                    ),
                ]
                t.info_file.__dict__.pop('_carries_crc32', None)

                ret = t.info_file._carries_crc32

                t.assertEqual(ret, carried)

    def test__failed_names(t) -> None:
        t.info_file._items = [
            InfoItem('b.mkv', None, {}, '0000000B', False, crc32_failed=True),
            InfoItem('a.mkv', None, {}, '0000000A', True),
            InfoItem('c.mkv', None, {}, '0000000C', False, crc32_failed=True),
        ]

        ret = t.info_file._failed_names

        t.assertEqual(ret, ['b.mkv', 'c.mkv'])

    def test__merges_dates(t) -> None:
        for name, carried, kept, expected in (
            ('merges beside a carried value', True, {}, True),
            ('merges kept values of two dates',
             False, {'a.mkv': '1999-01-01', 'b.mkv': '2001-01-01'}, True),
            ('merges no kept values of one date',
             False, {'a.mkv': '1999-01-01', 'b.mkv': '1999-01-01'}, False),
            ('merges no kept value of one date beside one without a date',
             False, {'a.mkv': '1999-01-01', 'b.mkv': ''}, False),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_file._carries_crc32 = carried
                t.info_file._kept_verified_on = kept
                t.info_file.__dict__.pop('_merges_dates', None)

                ret = t.info_file._merges_dates

                t.assertEqual(ret, expected)

    def test_keys(t) -> None:
        t.info_file._entries = [('a.mkv', {}), ('extras', {})]
        t.info_file._kept_entries = {'b.mkv': '  b.mkv:'}

        ret = t.info_file.keys

        t.assertEqual(ret, {'a.mkv', 'extras', 'b.mkv'})

    def test_crc32_dates(t) -> None:
        t.info_file._crc32_verified = '1999-01-01'
        for name, merges, others, expected in (
            ('gives the dates of merged dates',
             True, {'2001-02-03': 1}, ('1999-01-01', {'2001-02-03': 1})),
            ('gives none for one date', True, {}, None),
            ('gives none without merged dates',
             False, {'2001-02-03': 1}, None),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_file._merges_dates = merges
                t.info_file._other_dates = others
                t.info_file.__dict__.pop('crc32_dates', None)

                ret = t.info_file.crc32_dates

                t.assertEqual(ret, expected)

    def test__other_dates(t) -> None:
        for date, dates, expected in (
            ('1999-01-01',
             {'a.mkv': '2001-02-03', 'b.mkv': '1999-01-01',
              'c.mkv': '2001-02-03'},
             {'2001-02-03': 2}),
            ('',
             {'a.mkv': '2001-02-03', 'b.mkv': '', 'c.mkv': '1999-01-01'},
             {'1999-01-01': 1, '2001-02-03': 1}),
        ):  # fmt: skip
            with t.subTest(date or 'no date'):
                t.info_file._test_dates = dates
                t.info_file._crc32_verified = date
                t.info_file.__dict__.pop('_other_dates', None)

                ret = t.info_file._other_dates

                t.assertEqual(ret, expected)

    def test_valueless_count(t) -> None:
        for name, items, expected in (
            ('counts no video without a new file', [], 0),
            ('counts each video without a value',
             [item('x.s01e01.mkv', (1, 1), {}),
              item('x.s01e02.mkv', (1, 2), {'audio': '', 'group': ''}),
              extra('a.mkv', {'audio': ''})], 3),
            ('counts a video with only the line `episodes`',
             [item('x.s01e01.mkv', (1, 1), {'episodes': 's01e01-s01e02'})], 1),
            ('leaves out a video with a value',
             [item('x.s01e01.mkv', (1, 1), {'audio': '', 'group': 'GRP'}),
              item('x.s01e02.mkv', (1, 2), {'audio': ''})], 1),
            ('leaves out a copy under a kept range key',
             [unkeyed_copy('x.s09e02.a.mkv', (9, 2), {}),
              unkeyed_copy('x.s01e01.a.mkv', (1, 1), {})], 1),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_file._items = items
                t.info_file._kept_ranges = [((9, 2), (9, 3))]
                t.info_file.__dict__.pop('valueless_count', None)

                ret = t.info_file.valueless_count

                t.assertEqual(ret, expected)

    def test__continues(t) -> None:
        t.info_file._kept_spans = [((1, 4), (1, 5))]
        t.info_file._kept_ranges = [((9, 2), (9, 3))]
        for name, previous, new, expected in (
            ('joins a file with the same attributes',
             item('x.s01e01.mkv', (1, 1), PLAIN),
             item('x.s01e02.mkv', (1, 2), PLAIN), True),
            ('ends at a file without a code',
             item('x.s01e01.mkv', (1, 1), PLAIN),
             item('x.clip.mkv', None, PLAIN), False),
            ('ends at other attributes',
             item('x.s01e01.mkv', (1, 1), PLAIN),
             item('x.s01e02.mkv', (1, 2), OTHER), False),
            ('ends at a kept episode between the two',
             item('x.s01e03.mkv', (1, 3), PLAIN),
             item('x.s01e05.mkv', (1, 5), PLAIN), False),
            ('looks for a kept episode after the last code',
             item('x.s01e03e04.mkv', (1, 3), PLAIN, 2),
             item('x.s01e05.mkv', (1, 5), PLAIN), True),
            ('ends at a copy',
             item('x.s01e01.mkv', (1, 1), PLAIN),
             episode_copy('x.s01e02.en.mkv', (1, 2), PLAIN), False),
            ('ends after a copy',
             episode_copy('x.s01e01.en.mkv', (1, 1), PLAIN),
             item('x.s01e02.mkv', (1, 2), PLAIN), False),
            ('ends at a file under a kept range key',
             item('x.s09e01.mkv', (9, 1), PLAIN),
             item('x.s09e02.mkv', (9, 2), PLAIN), False),
            ('ends after a file under a kept range key',
             item('x.s09e02.mkv', (9, 2), PLAIN),
             item('x.s09e03.mkv', (9, 3), PLAIN), False),
            ('ends at a file of a film folder',
             item('x.s00e03.mkv', (0, 3), PLAIN),
             film_item('x.s00e900.a.mkv', (0, 900), 's01.a'), False),
            ('ends after a file of a film folder',
             film_item('x.s00e900.a.mkv', (0, 900), 's01.1.a'),
             film_item('x.s00e901.b.mkv', (0, 901), 's01.2.b'), False),
            ('joins a file of its own film folder',
             film_item('x.s00e900.a.mkv', (0, 900), 's01.a'),
             film_item('x.s00e901.a.mkv', (0, 901), 's01.a'), True),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.info_file._continues(previous, new)
                t.assertEqual(ret, expected)

        with t.subTest('ends at a kept file between the two'):
            t.info_file._file_spans = [((1, 2), (1, 3))]

            ret = t.info_file._continues(
                item('x.s01e01.mkv', (1, 1), PLAIN),
                item('x.s01e03.mkv', (1, 3), PLAIN),
            )

            t.assertFalse(ret)

    def test__meets_held(t) -> None:
        t.info_file._kept_spans = [((1, 2), (1, 3))]
        t.info_file._file_spans = [((2, 2), (2, 3))]
        for low, high, expected in (
            ((1, 1), (1, 3), True),
            ((2, 1), (2, 3), True),
            ((1, 3), (2, 2), False),
        ):
            with t.subTest(low=low, high=high):
                ret = t.info_file._meets_held(low, high)
                t.assertEqual(ret, expected)

    def test__held_spans(t) -> None:
        t.info_file._kept_ranges = [((3, 0), (4, 0))]
        t.info_file._kept_spans = [((1, 2), (1, 3))]
        t.info_file._file_spans = [((2, 2), (2, 3))]

        ret = t.info_file._held_spans

        t.assertEqual(
            ret, [((3, 0), (4, 0)), ((1, 2), (1, 3)), ((2, 2), (2, 3))]
        )

    def test__file_spans(t) -> None:
        with t.subTest('holds each kept file with a code'):
            t.info_file._kept_files = [
                item('x.s01e02.mkv', (1, 2), {}),
                item('x.s01e03e04.mkv', (1, 3), {}, 2),
                extra('x.clip.mkv', {}),
            ]

            ret = t.info_file._file_spans

            t.assertEqual(ret, [((1, 2), (1, 3)), ((1, 3), (1, 5))])

        with t.subTest('holds each new file of a film folder'):
            t.info_file.__dict__.pop('_file_spans', None)
            t.info_file._kept_files = []
            t.info_file._film_folder_items = [
                film_item('x.s00e900.a.mkv', (0, 900), 's01.1.a'),
                film_item('x.s00e901e902.b.mkv', (0, 901), 's01.2.b', 2),
            ]

            ret = t.info_file._file_spans

            t.assertEqual(ret, [((0, 900), (0, 901)), ((0, 901), (0, 903))])

    def test__film_folder_items(t) -> None:
        film = film_item('x.s00e900.a.mkv', (0, 900), 's01.a')
        t.info_file._items = [item('x.s00e01.mkv', (0, 1), PLAIN), film]

        ret = t.info_file._film_folder_items

        t.assertEqual(ret, [film])


class InfoTitleTests(TestCase):
    """Unit tests for video_library.info.InfoTitle."""

    def setUp(t) -> None:
        t.info_title = info.InfoTitle(
            'movies/g.2001', [], {}, [], old_held=False
        )

    def test___init__(t) -> None:
        for held in (True, False):
            with t.subTest('keeps the state of the old line', held=held):
                info_title = info.InfoTitle(
                    'shows/x', [], {}, [], old_held=held
                )

                t.assertIs(info_title._old_held, held)

    def test_show(t) -> None:
        t.info_title._facts = ('x', 'y', '010.0', 1001)
        ret = t.info_title.show
        t.assertEqual(ret, 'x')

    def test_collection(t) -> None:
        t.info_title._facts = ('x', 'y', '010.0', 1001)
        ret = t.info_title.collection
        t.assertEqual(ret, 'y')

    def test_order(t) -> None:
        t.info_title._facts = ('x', 'y', '010.0', 1001)
        ret = t.info_title.order
        t.assertEqual(ret, '010.0')

    def test_tmdb(t) -> None:
        t.info_title._facts = ('x', 'y', '010.0', 1001)
        ret = t.info_title.tmdb
        t.assertEqual(ret, 1001)

    def test_held_titles(t) -> None:
        t.info_title._facts = ('x', 'y', '010.0', 1001, True)
        ret = t.info_title.held_titles
        t.assertIs(ret, True)

    @patch.object(info.InfoTitle, '_held_titles', new_callable=PropertyMock)
    @patch.object(info.InfoTitle, '_old_id', new_callable=PropertyMock)
    @patch.object(info.InfoTitle, '_rule_id', new_callable=PropertyMock)
    @patch.object(info.InfoTitle, '_keys', new_callable=PropertyMock)
    def test__facts(
        t,
        keys: PropertyMock,
        rule_id: PropertyMock,
        old_id: PropertyMock,
        held_titles: PropertyMock,
    ) -> None:
        keys.return_value = ('x', 'y', '010.0')
        old_id.return_value = 1001
        held_titles.return_value = True
        for name, ident, expected in (
            ('takes the id of the rules', 1002,
             ('x', 'y', '010.0', 1002, True)),
            ('takes the old id', None, ('x', 'y', '010.0', 1001, True)),
        ):  # fmt: skip
            with t.subTest(name):
                rule_id.reset_mock()
                t.info_title.__dict__.pop('_facts', None)
                rule_id.return_value = ident

                ret = t.info_title._facts

                t.assertEqual(ret, expected)

        with t.subTest('raises the stop of the films before the ids'):
            keys.reset_mock()
            rule_id.reset_mock()
            t.info_title.__dict__.pop('_facts', None)
            keys.side_effect = ValueError('films')
            rule_id.side_effect = ValueError('ids')

            with t.assertRaises(ValueError) as caught:
                t.info_title._facts

            t.assertEqual(str(caught.exception), 'films')

        with t.subTest('raises the stop of the ids before the held titles'):
            keys.reset_mock(side_effect=True)
            rule_id.reset_mock()
            held_titles.reset_mock()
            t.info_title.__dict__.pop('_facts', None)
            rule_id.side_effect = ValueError('ids')
            held_titles.side_effect = ValueError('held titles')

            with t.assertRaises(ValueError) as caught:
                t.info_title._facts

            t.assertEqual(str(caught.exception), 'ids')

    def test__held_titles(t) -> None:
        for name, ruled, old, expected in (
            ('takes true of the rules', True, False, True),
            ('takes false of the rules before the old line', False, True,
             False),
            ('keeps the old line without a value of a rule', None, True,
             True),
            ('gives False without a value and without a line', None, False,
             False),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_title.__dict__.pop('_held_titles', None)
                t.info_title._rule_held = ruled
                t.info_title._old_held = old

                ret = t.info_title._held_titles

                t.assertIs(ret, expected)

    def test__rule_held(t) -> None:
        for name, choices, expected in (
            ('gives true of the rules', frozenset({True}), True),
            ('gives false of the rules', frozenset({False}), False),
            ('gives None without a value', frozenset(), None),
        ):
            with t.subTest(name):
                t.info_title.__dict__.pop('_rule_held', None)
                t.info_title._rule_choices = choices

                ret = t.info_title._rule_held

                t.assertIs(ret, expected)

        with t.subTest('raises ValueError on two values'):
            t.info_title.__dict__.pop('_rule_held', None)
            t.info_title._rule_choices = frozenset({True, False})
            t.info_title._folder = 'shows/x\ty'

            with t.assertRaises(ValueError) as caught:
                t.info_title._rule_held

            t.assertEqual(
                str(caught.exception),
                'two values of held_titles for shows/x\\ty/INFO.yaml: false, '
                'true; give each rule of the folder the same held_titles',
            )

    def test__rule_choices(t) -> None:
        for name, values, expected in (
            ('leaves out a rule without a value', (None, True), {True}),
            ('takes each value', (True, False, True), {True, False}),
        ):
            with t.subTest(name):
                t.info_title.__dict__.pop('_rule_choices', None)
                t.info_title._videos = [
                    info.InfoVideo(
                        f'{number}.mkv',
                        Mock(spec=['held_titles'], held_titles=value),
                        'in',
                    )
                    for number, value in enumerate(values)
                ]

                ret = t.info_title._rule_choices

                t.assertEqual(ret, expected)

    def test__keys(t) -> None:
        for name, film_keys, expected in (
            ('takes the first value of a film for each key',
             {'a.mkv': (None, 'y', None), 'b.mkv': ('x', 'y', '010.0')},
             ('x', 'y', '010.0')),
            ("gives '' to an empty key",
             {'a.mkv': ('', None, None)},
             ('', '', '')),
            ("gives '' without a film", {}, ('', '', '')),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_title.__dict__.pop('_keys', None)
                t.info_title._film_keys = film_keys

                ret = t.info_title._keys

                t.assertEqual(ret, expected)

    @patch.object(info.InfoTitle, '_old_id', new_callable=PropertyMock)
    @patch.object(info.InfoTitle, '_rule_ids', new_callable=PropertyMock)
    def test__rule_id(t, rule_ids: PropertyMock, old_id: PropertyMock) -> None:
        for name, ids, old, expected in (
            ('gives the id of the rules', [1002, 1002], 1002, 1002),
            ('gives the id of a rule without an old id', [1002], None, 1002),
            ('gives None without a rule id', [], 1001, None),
        ):
            with t.subTest(name):
                rule_ids.reset_mock()
                old_id.reset_mock()
                t.info_title.__dict__.pop('_rule_id', None)
                rule_ids.return_value = ids
                old_id.return_value = old

                ret = t.info_title._rule_id

                t.assertEqual(ret, expected)

        with t.subTest('raises ValueError on two ids'):
            rule_ids.reset_mock()
            old_id.reset_mock()
            t.info_title.__dict__.pop('_rule_id', None)
            rule_ids.return_value = [1002, 1001]
            old_id.return_value = None
            t.info_title._folder = 'movies/g\t.2001'

            with t.assertRaises(ValueError) as caught:
                t.info_title._rule_id

            t.assertEqual(
                str(caught.exception),
                'two TMDb ids for movies/g\\t.2001/INFO.yaml: 1001, 1002; '
                'give each rule of the folder the same tmdb',
            )

        with t.subTest('raises ValueError on another id than the old files'):
            rule_ids.reset_mock()
            old_id.reset_mock()
            t.info_title.__dict__.pop('_rule_id', None)
            rule_ids.return_value = [1002]
            old_id.return_value = 1001
            t.info_title._folder = 'movies/g\t.2001'

            with t.assertRaises(ValueError) as caught:
                t.info_title._rule_id

            t.assertEqual(
                str(caught.exception),
                'other TMDb id for movies/g\\t.2001/INFO.yaml: the old '
                'file holds 1001, the rule gives 1002; give the rule tmdb = '
                '1001, or correct the old file and its copy, '
                'then scan the drive again',
            )

        with t.subTest('raises the stop of the old ids before the rules'):
            rule_ids.reset_mock()
            old_id.reset_mock()
            t.info_title.__dict__.pop('_rule_id', None)
            rule_ids.return_value = [1002, 1001]
            old_id.side_effect = ValueError('old ids')

            with t.assertRaises(ValueError) as caught:
                t.info_title._rule_id

            t.assertEqual(str(caught.exception), 'old ids')

    def test__old_id(t) -> None:
        for name, ids, expected in (
            ('gives the id of the old files', [1001, 1001], 1001),
            ('gives None without an old id', [], None),
        ):
            with t.subTest(name):
                t.info_title.__dict__.pop('_old_id', None)
                t.info_title._old_ids = ids

                ret = t.info_title._old_id

                t.assertEqual(ret, expected)

        with t.subTest('raises ValueError on two ids'):
            t.info_title.__dict__.pop('_old_id', None)
            t.info_title._old_ids = [1001, 1001, 1003, 1002]
            t.info_title._folder = 'movies/g\t.2001'

            with t.assertRaises(ValueError) as caught:
                t.info_title._old_id

            t.assertEqual(
                str(caught.exception),
                'two old TMDb ids for movies/g\\t.2001/INFO.yaml: 1001, 1003; '
                'correct the rules, or each old file and its copy, then '
                'scan the drive again',
            )

    @patch.object(info.InfoTitle, '_two_sets', autospec=True)
    @patch.object(info.InfoTitle, '_keys_of', autospec=True)
    def test__film_keys(t, keys_of: Mock, two_sets: Mock) -> None:
        videos = [
            info.InfoVideo('a.mkv', Mock(spec=['movie'], movie='g'), 'in'),
            info.InfoVideo('b.mkv', Mock(spec=['movie'], movie=''), 'in'),
            info.InfoVideo('c.mkv', Mock(spec=['movie'], movie='g'), 'in'),
            info.InfoVideo('d.mkv', Mock(spec=['movie'], movie='g'), 'in'),
        ]
        t.info_title._videos = videos
        two_sets.return_value = ValueError('two sets')

        with t.subTest('gives the keys of each film by its old path'):
            keys_of.side_effect = [
                ('x', None, None),
                (None, 'y', None),
                ('x', 'y', ''),
            ]

            ret = t.info_title._film_keys

            t.assertEqual(
                ret,
                {
                    'a.mkv': ('x', None, None),
                    'c.mkv': (None, 'y', None),
                    'd.mkv': ('x', 'y', ''),
                },
            )
            t.assertEqual(
                keys_of.mock_calls,
                [
                    call(t.info_title, videos[0]),
                    call(t.info_title, videos[2]),
                    call(t.info_title, videos[3]),
                ],
            )

        with t.subTest('raises the stop of the keys of a film'):
            keys_of.reset_mock()
            two_sets.reset_mock()
            t.info_title.__dict__.pop('_film_keys', None)
            keys_of.side_effect = [ValueError('order')]

            with t.assertRaises(ValueError) as caught:
                t.info_title._film_keys

            t.assertEqual(str(caught.exception), 'order')

        with t.subTest('raises 2 values of a key before a later film'):
            keys_of.reset_mock()
            two_sets.reset_mock()
            t.info_title.__dict__.pop('_film_keys', None)
            keys_of.side_effect = [
                ('x', None, None),
                ('', None, None),
                ValueError('order'),
            ]

            with t.assertRaises(ValueError) as caught:
                t.info_title._film_keys

            t.assertEqual(str(caught.exception), 'two sets')
            two_sets.assert_called_once_with(
                t.info_title,
                {'a.mkv': ('x', None, None), 'c.mkv': ('', None, None)},
            )

    def test__rule_ids(t) -> None:
        t.info_title._videos = [
            info.InfoVideo('a.mkv', Mock(spec=['tmdb'], tmdb=1002), 'in'),
            info.InfoVideo('b.mkv', Mock(spec=['tmdb'], tmdb=None), 'in'),
            info.InfoVideo('c.mkv', Mock(spec=['tmdb'], tmdb=1001), 'in'),
        ]

        ret = t.info_title._rule_ids

        t.assertEqual(ret, [1002, 1001])

    def test__info(t) -> None:
        ret = t.info_title._info
        t.assertEqual(ret, 'movies/g.2001/INFO.yaml')

    def test__keys_of(t) -> None:
        t.info_title._old_infos = {
            'movies/m.2001': Mock(
                spec=['show', 'collection', 'order'],
                show='s',
                collection='c',
                order='010.0',
            ),
        }
        fields = ['show', 'collection', 'order']
        plain = Mock(spec=fields, show='', collection='', order='')
        ruled = Mock(spec=fields, show='x', collection='y', order='020.0')
        for name, rule, old_folder, folder, expected in (
            ('takes the old values below movies/',
             plain, 'movies/m.2001', 'movies/n.2001', ('s', 'c', '010.0')),
            ('takes the values of the rule',
             ruled, 'movies/m.2001', 'movies/n.2001', ('x', 'y', '020.0')),
            ('takes no old value of a film that leaves movies/',
             plain, 'movies/m.2001', 'shows/x', (None, None, None)),
            ('takes no old value of a film from outside movies/',
             plain, 'shows/x', 'movies/n.2001', (None, None, None)),
            ('takes no old value without an old file',
             plain, 'movies/o.2001', 'movies/n.2001', (None, None, None)),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_title._folder = folder
                video = info.InfoVideo('m.mkv', rule, old_folder)

                ret = t.info_title._keys_of(video)

                t.assertEqual(ret, expected)

        with t.subTest('raises ValueError for a long old value'):
            t.info_title._folder = 'movies/n.2001'
            t.info_title._old_infos['movies/m.2001'].collection = 'c' * 301
            video = info.InfoVideo('m.mkv', plain, 'movies/m.2001')

            with t.assertRaises(ValueError) as caught:
                t.info_title._keys_of(video)

            t.assertEqual(
                str(caught.exception),
                'collection of movies/m.2001/INFO.yaml over 300 characters: '
                'shorten the line in the old file and its copy, '
                'then scan the drive again',
            )

        with t.subTest('takes the rule value beside a long old value'):
            t.info_title._folder = 'movies/n.2001'
            t.info_title._old_infos['movies/m.2001'].collection = 'c' * 301
            rule = Mock(spec=fields, show='', collection='y', order='')
            video = info.InfoVideo('m.mkv', rule, 'movies/m.2001')

            ret = t.info_title._keys_of(video)

            t.assertEqual(ret, ('s', 'y', '010.0'))

        with t.subTest('raises ValueError for an order without a collection'):
            t.info_title._folder = 'movies/n.2001'
            t.info_title._old_infos['movies/m.2001'].collection = ''
            video = info.InfoVideo('m.mkv', plain, 'movies/m.2001')

            with t.assertRaises(ValueError) as caught:
                t.info_title._keys_of(video)

            t.assertEqual(
                str(caught.exception),
                'order 010.0 of movies/m.2001/INFO.yaml without a collection: '
                'a new INFO.yaml cannot hold it; take the line out of the old '
                'file and its copy, '
                'then scan the drive again',
            )

    @patch(f'{SRC}._keys_text', autospec=True, side_effect=['y, y', 'x, x'])
    def test__two_sets(t, keys_text: Mock) -> None:
        long = 'in/' + 'a' * 400
        sets = {'in/b.mkv': ('y', 'y', None), long: ('x', 'x', None)}

        ret = t.info_title._two_sets(sets)

        t.assertEqual(
            str(ret),
            'two sets of show, collection, order for '
            f'movies/g.2001/INFO.yaml: x, x of in/{"a" * 297}; '
            'y, y of in/b.mkv; correct the rules, or each old file and its '
            'copy, then scan the drive again',
        )
        t.assertEqual(
            keys_text.mock_calls,
            [call(('y', 'y', None)), call(('x', 'x', None))],
        )


class KeysTextTests(TestCase):
    """Unit tests for video_library.info._keys_text."""

    def test_cuts_long_keys_and_writes_none(t) -> None:
        ret = info._keys_text(('x' * 400, None, ''))
        t.assertEqual(ret, f'{"x" * 300}, none, none')


class ShownKeyTests(TestCase):
    """Unit tests for video_library.info.shown_key."""

    def test_cuts_a_long_key(t) -> None:
        for name, key, expected in (
            ('a key at the limit', 'x' * 300, f'<{"x" * 300}>'),
            ('a longer key', 'x' * 301, f'<{"x" * 300}>...'),
        ):
            with t.subTest(name):
                ret = info.shown_key(key, '<{}>'.format)

                t.assertEqual(ret, expected)


class FirstOfTests(TestCase):
    """Unit tests for video_library.info.first_of."""

    def test_counts_the_other_names(t) -> None:
        for names, expected in (
            (['a'], 'a'),
            (['a', 'b'], 'a, b'),
            (['a', 'b', 'c'], 'a, b and 1 more'),
        ):
            with t.subTest(count=len(names)):
                ret = info.first_of(names, 2)

                t.assertEqual(ret, expected)


class InfoTextTests(TestCase):
    """Unit tests for video_library.info.InfoText."""

    def setUp(t) -> None:
        t.info_text = InfoText(OLD_FILE, 'shows/x/INFO.yaml')

    def test_entries(t) -> None:
        with t.subTest('reads the lines of each entry by its key'):
            ret = t.info_text.entries
            t.assertEqual(
                ret,
                {
                    's01e01-s01e02': (
                        '  s01e01-s01e02:\n    resolution: 1080p\n'
                        '    group: GRP'
                    ),
                    "kept's.mkv": "  'kept''s.mkv':\n    group: OLD",
                },
            )

        with t.subTest('a repeated key keeps its first place and last lines'):
            t.info_text._text = (
                'files:\n  b.mkv:\n    group: B1\n  a.mkv:\n  b.mkv:\n'
                '    group: B2\n  c.mkv:\n'
            )
            t.info_text.__dict__.pop('_sections', None)
            t.info_text.__dict__.pop('_keyed_entries', None)

            ret = t.info_text.entries

            t.assertEqual(
                ret,
                {
                    'b.mkv': '  b.mkv:\n    group: B2',
                    'a.mkv': '  a.mkv:',
                    'c.mkv': '  c.mkv:',
                },
            )
            t.assertEqual(list(ret), ['b.mkv', 'a.mkv', 'c.mkv'])

    def test_repeated_keys(t) -> None:
        with t.subTest('returns no key of a file without a repeated key'):
            t.info_text._keyed_entries = [('a.mkv', ''), ('b.mkv', '')]

            ret = t.info_text.repeated_keys

            t.assertEqual(ret, {})

        with t.subTest('returns the count of each repeated key'):
            t.info_text._keyed_entries = [
                ('a.mkv', ''),
                ('a.mkv', ''),
                ('b.mkv', ''),
                ('a.mkv', ''),
            ]

            ret = t.info_text.repeated_keys

            t.assertEqual(ret, {'a.mkv': 3})

    def test_attributes(t) -> None:
        with t.subTest('reads the attributes of each entry by its key'):
            ret = t.info_text.attributes
            t.assertEqual(
                ret,
                {
                    's01e01-s01e02': {'resolution': '1080p', 'group': 'GRP'},
                    "kept's.mkv": {'group': 'OLD'},
                },
            )

        with t.subTest('reads a quoted value without its quotes'):
            t.info_text._keyed_entries = [
                ('a.mkv', "  a.mkv:\n    edition: 'it''s'")
            ]

            ret = t.info_text.attributes

            t.assertEqual(ret, {'a.mkv': {'edition': "it's"}})

        with t.subTest('raises ValueError for a repeated key'):
            t.info_text._keyed_entries = [('a.mkv', '  a.mkv:')] * 2
            t.info_text._path = 'shows/x/INFO.yaml'

            with t.assertRaises(ValueError) as caught:
                t.info_text.attributes

            t.assertEqual(
                str(caught.exception),
                'key a.mkv more than once in shows/x/INFO.yaml: keep one '
                'block of it in the old file and its copy, '
                'then scan the drive again',
            )

        with t.subTest('cuts a long repeated key'):
            t.info_text._keyed_entries = [('a' * 400, '  a:')] * 2
            t.info_text._path = 'shows/x/INFO.yaml'

            with t.assertRaises(ValueError) as caught:
                t.info_text.attributes

            t.assertEqual(
                str(caught.exception),
                f'key {"a" * 300} more than once in shows/x/INFO.yaml: keep '
                'one block of it in the old file and its copy, '
                'then scan the drive again',
            )

    def test_episode_lines(t) -> None:
        text = (
            'files:\n  a.mkv:\n    group: GRP\n    episodes: s01e01-s01e02\n'
            "  b.mkv:\n    group: GRP\n  c.mkv:\n    episodes: ''\n"
        )

        ret = InfoText(text, 'shows/x/INFO.yaml').episode_lines

        t.assertEqual(ret, {'a.mkv': 's01e01-s01e02', 'c.mkv': ''})

    def test_refuse_repeated(t) -> None:
        t.info_text._path = 'shows/x/INFO.yaml'
        t.info_text._keyed_entries = [
            ('c.mkv', ''),
            ('b.mkv', ''),
            ('a.mkv', ''),
            ('c.mkv', ''),
            ('b.mkv', ''),
        ]

        with t.subTest('passes a repeated key outside the given keys'):
            ret = t.info_text.refuse_repeated(['a.mkv', 'gone.mkv'])
            t.assertIsNone(ret)

        with t.subTest('raises ValueError for the first repeated key'):
            with t.assertRaises(ValueError) as caught:
                t.info_text.refuse_repeated(['a.mkv', 'c.mkv', 'b.mkv'])

            t.assertEqual(
                str(caught.exception),
                'key b.mkv more than once in shows/x/INFO.yaml: keep one '
                'block of it in the old file and its copy, '
                'then scan the drive again',
            )

    @patch.object(InfoText, 'crc32', new_callable=PropertyMock)
    @patch.object(InfoText, 'entries', new_callable=PropertyMock)
    def test_refuse_twin_keys(t, entries: Mock, crc32: Mock) -> None:
        entries.return_value = {
            's01e01': '', 's01e02': '', 'x.S01E01.mkv': '', 's01-s02': '',
            's01e01e03': '', 's01e01-s01e03': '',
        }  # fmt: skip
        crc32.return_value = {'S01E01': '', 'x.s01e01.mkv': ''}

        with t.subTest('passes 1 key of each episode in each section'):
            ret = t.info_text.refuse_twin_keys()
            t.assertIsNone(ret)

        for name, section, keys, words in (
            ('2 letter cases of a code', entries, ('s01e01', 'S01E01'),
             'keys s01e01 and S01E01'),
            ('2 widths of a code', entries, ('s01e1', 's01e01'),
             'keys s01e1 and s01e01'),
            ('2 letter cases of a range', entries, ('S01-S02', 's01-s02'),
             'keys S01-S02 and s01-s02'),
            ('2 letter cases under crc32', crc32, ('s01e01', 'S01E01'),
             'crc32 keys s01e01 and S01E01'),
            ('2 orders of the codes', entries, ('s01e02e03', 's01e03e02'),
             'keys s01e02e03 and s01e03e02'),
            ('a code of each episode of a range', entries,
             ('s01e01e02', 's01e01-s01e02'),
             'keys s01e01e02 and s01e01-s01e02'),
        ):  # fmt: skip
            with t.subTest(name):
                entries.return_value = crc32.return_value = {}
                section.return_value = dict.fromkeys(keys, '')

                with t.assertRaises(ValueError) as caught:
                    t.info_text.refuse_twin_keys()

                t.assertEqual(
                    str(caught.exception),
                    f'{words} of shows/x/INFO.yaml name the same episodes: '
                    'remove one of them in the old file and its copy, '
                    'then scan the drive again',
                )

    @patch(f'{SRC}._has_wide_number', autospec=True)
    @patch.object(InfoText, '_crc32_pairs', new_callable=PropertyMock)
    @patch.object(InfoText, 'entries', new_callable=PropertyMock)
    def test_refuse_wide_numbers(
        t, entries: Mock, crc32: Mock, has_wide_number: Mock
    ) -> None:
        long = 'w' * 301
        entries.return_value = {'a': '', 'b': ''}
        crc32.return_value = {'c': ''}
        has_wide_number.side_effect = lambda key: key[0] == 'w'

        with t.subTest('passes keys without a wide number'):
            ret = t.info_text.refuse_wide_numbers()

            t.assertIsNone(ret)
            t.assertEqual(
                has_wide_number.mock_calls, [call('a'), call('b'), call('c')]
            )

        for name, section, key, words in (
            ('an entry', entries, 'w', 'key w'),
            ('a CRC32 value', crc32, 'w', 'crc32 key w'),
            ('an escape form', entries, 'w\t', 'key w\\t'),
            ('a long key', entries, long, f'key {long[:300]}...'),
        ):
            with t.subTest(f'raises ValueError for {name}'):
                entries.return_value = crc32.return_value = {}
                section.return_value = {'a': '', key: ''}

                with t.assertRaises(ValueError) as caught:
                    t.info_text.refuse_wide_numbers()

                t.assertEqual(
                    str(caught.exception),
                    f'{words} of shows/x/INFO.yaml holds a number outside 0 '
                    'to 9999 or of over 255 digits: correct the key, or put '
                    'the file name of each of its videos in its place, in the '
                    'old file and its copy, then scan the drive again',
                )

        with t.subTest('names the files of the caller'):
            crc32.return_value = {}
            entries.return_value = {'w': ''}

            with t.assertRaises(ValueError) as caught:
                t.info_text.refuse_wide_numbers('the planned file')

            t.assertEqual(
                str(caught.exception),
                'key w of shows/x/INFO.yaml holds a number outside 0 to 9999 '
                'or of over 255 digits: correct the key, or put the file '
                'name of each of its videos in its place, in the planned '
                'file',
            )

    def test_crc32(t) -> None:
        with t.subTest('reads the value of each file name'):
            ret = t.info_text.crc32
            t.assertEqual(
                ret,
                {'x.s01e01.mkv': '0000ABCD', "it's: odd.mkv": '1E441000'},
            )

        for name, key, shown in (
            ('raises ValueError for a repeated key', 'a.mkv', 'a.mkv'),
            ('cuts a long repeated key', 'a' * 400, 'a' * 300),
        ):
            with t.subTest(name):
                t.info_text._sections = {
                    'crc32': ['crc32:', *[f"  {key}: '0000000A'"] * 2]
                }
                t.info_text._path = 'shows/x/INFO.yaml'

                with t.assertRaises(ValueError) as caught:
                    t.info_text.crc32

                t.assertEqual(
                    str(caught.exception),
                    f'crc32 key {shown} more than once in shows/x/INFO.yaml: '
                    'keep one line of it in the old file and its copy, '
                    'then scan the drive again',
                )

    def test_verified_on(t) -> None:
        with t.subTest('reads the date of the CRC32 test'):
            ret = t.info_text.verified_on
            t.assertEqual(ret, '2001-02-03')

        with t.subTest('returns an empty date for a file without one'):
            t.info_text._text = 'files:\n'
            t.info_text.__dict__.pop('_sections', None)

            ret = t.info_text.verified_on

            t.assertEqual(ret, '')

    def test_show(t) -> None:
        for label, text, expected in (
            ('reads a plain value', 'show: x\n', 'x'),
            ('reads a quoted value', "show: 'a: b'\n", 'a: b'),
            ('returns an empty value for a file without one', 'files:\n', ''),
        ):
            with t.subTest(label):
                t.info_text._text = text
                t.info_text.__dict__.pop('_sections', None)

                ret = t.info_text.show

                t.assertEqual(ret, expected)

    def test_collection(t) -> None:
        for label, text, expected in (
            ('reads a plain value', 'collection: c\n', 'c'),
            ('reads a quoted value', "collection: 'c'\n", 'c'),
            ('returns an empty value for a file without one', 'files:\n', ''),
        ):
            with t.subTest(label):
                t.info_text._text = text
                t.info_text.__dict__.pop('_sections', None)

                ret = t.info_text.collection

                t.assertEqual(ret, expected)

    def test_order(t) -> None:
        for label, text, expected in (
            ('reads a plain value', 'order: 010.0\n', '010.0'),
            ('reads a quoted value', "order: '010.0'\n", '010.0'),
            ('returns an empty value for a file without one', 'files:\n', ''),
        ):
            with t.subTest(label):
                t.info_text._text = text
                t.info_text.__dict__.pop('_sections', None)

                ret = t.info_text.order

                t.assertEqual(ret, expected)

    def test_tmdb(t) -> None:
        for label, text, expected in (
            ('reads the id', 'tmdb: 7\n', 7),
            ('reads the largest id', 'tmdb: 999999999\n', 999999999),
            ('returns None for a file without one', 'files:\n', None),
        ):
            with t.subTest(label):
                t.info_text._text = text
                t.info_text.__dict__.pop('_sections', None)

                ret = t.info_text.tmdb

                t.assertEqual(ret, expected)

    def test_held_titles(t) -> None:
        for label, text, expected in (
            ('reads the line', 'held_titles: true\n', True),
            ('returns False for a file without one', 'files:\n', False),
        ):
            with t.subTest(label):
                t.info_text._text = text
                t.info_text.__dict__.pop('_sections', None)

                ret = t.info_text.held_titles

                t.assertIs(ret, expected)

    def test__unreadable(t) -> None:
        with t.subTest('returns the error of the line with its number'):
            ret = t.info_text._unreadable(3, 'x: y')

            t.assertIsInstance(ret, info.BadLine)
            t.assertEqual(
                str(ret), "cannot read line 3 of shows/x/INFO.yaml: 'x: y'"
            )
            t.assertEqual(ret.number, 3)

        with t.subTest('keeps a line of 300 characters whole'):
            ret = t.info_text._unreadable(3, 'x' * 300)
            t.assertEqual(
                str(ret),
                "cannot read line 3 of shows/x/INFO.yaml: '" + 'x' * 300 + "'",
            )

        with t.subTest('cuts a longer line at 300 characters with a mark'):
            ret = t.info_text._unreadable(3, 'x' * 301)
            t.assertEqual(
                str(ret),
                "cannot read line 3 of shows/x/INFO.yaml: '"
                + 'x' * 300
                + "'...",
            )

        with t.subTest('escapes the path and the line'):
            t.info_text._path = 'shows/x\ty/INFO.yaml'

            ret = t.info_text._unreadable(3, 'x: \u3164')

            t.assertEqual(
                str(ret),
                "cannot read line 3 of shows/x\\ty/INFO.yaml: 'x: \\u3164'",
            )

    def test__keyed_entries(t) -> None:
        with t.subTest('keeps each repeat of a key in text order'):
            t.info_text._text = (
                "files:\n  a.mkv:\n    group: A\n  'a.mkv':\n  b.mkv:\n"
            )

            ret = t.info_text._keyed_entries

            t.assertEqual(
                ret,
                [
                    ('a.mkv', '  a.mkv:\n    group: A'),
                    ('a.mkv', "  'a.mkv':"),
                    ('b.mkv', '  b.mkv:'),
                ],
            )

        with t.subTest('drops the attribute lines of an empty key'):
            t.info_text._text = "files:\n  '':\n    group: A\n"
            t.info_text.__dict__.pop('_sections', None)
            t.info_text.__dict__.pop('_keyed_entries', None)

            ret = t.info_text._keyed_entries

            t.assertEqual(ret, [('', "  '':")])

    def test__sections(t) -> None:
        with t.subTest('reads the lines of each top-level key'):
            t.info_text._text = 'show: x\nfiles:\n  a.mkv:\n    group: G\n'
            ret = t.info_text._sections
            t.assertEqual(
                ret,
                {'show': ['show: x'], 'files': ['files:', '  a.mkv:',
                                                '    group: G']},
            )  # fmt: skip

        with t.subTest('reads the film key lines'):
            t.info_text.__dict__.pop('_sections', None)
            t.info_text._text = "collection: x\norder: '010.0'\nfiles:\n"

            ret = t.info_text._sections

            t.assertEqual(
                ret,
                {
                    'collection': ['collection: x'],
                    'order': ["order: '010.0'"],
                    'files': ['files:'],
                },
            )

        for name, text, expected in (
            ('a blank line', 'files:\n  a.mkv:\n\n    group: G\n',
             "cannot read line 3 of shows/x/INFO.yaml: ''"),
            ('an unknown key', 'show: x\nnotes: x\n',
             "cannot read line 2 of shows/x/INFO.yaml: 'notes: x'"),
            ('a repeated key', 'files:\nfiles:\n',
             "cannot read line 2 of shows/x/INFO.yaml: 'files:'"),
            ('an attribute before an entry', 'files:\n    group: G\n',
             "cannot read line 2 of shows/x/INFO.yaml: '    group: G'"),
            ('another indent', 'files:\n   a.mkv:\n',
             "cannot read line 2 of shows/x/INFO.yaml: '   a.mkv:'"),
            ('a line under a value', 'show: x\n  a.mkv:\n',
             "cannot read line 2 of shows/x/INFO.yaml: '  a.mkv:'"),
            ('a key without its value', 'show:\n',
             "cannot read line 1 of shows/x/INFO.yaml: 'show:'"),
            ('an unquoted CRC32 value', 'crc32:\n  a.mkv: 1234\n',
             "cannot read line 2 of shows/x/INFO.yaml: '  a.mkv: 1234'"),
            ('a CRC32 value of another form', "crc32:\n  a.mkv: 'ab: cd'\n",
             ('cannot read line 2 of shows/x/INFO.yaml: '
              '"  a.mkv: \'ab: cd\'"')),
            ('a date of another form', 'crc32_verified: 3 May\n',
             ("cannot read line 1 of shows/x/INFO.yaml: "
              "'crc32_verified: 3 May'")),
            ('a date in other digits',
             'crc32_verified: \N{ARABIC-INDIC DIGIT TWO}001-01-01\n',
             ('cannot read line 1 of shows/x/INFO.yaml: '
              "'crc32_verified: \N{ARABIC-INDIC DIGIT TWO}001-01-01'")),
            ('a collection of another form', 'collection: X\n',
             "cannot read line 1 of shows/x/INFO.yaml: 'collection: X'"),
            ('a library root as a collection', 'collection: movies\n',
             "cannot read line 1 of shows/x/INFO.yaml: 'collection: movies'"),
            ('an order of another form', "order: '10.0'\n",
             ('cannot read line 1 of shows/x/INFO.yaml: '
              '"order: \'10.0\'"')),
            ('another value of held_titles', 'held_titles: false\n',
             ("cannot read line 1 of shows/x/INFO.yaml: 'held_titles: "
              "false'; write the line held_titles: true 1 time, or remove "
              'it, in the file and each copy of it, '
              'then scan the drive again')),
            ('held_titles 2 times', 'held_titles: true\n' * 2,
             ("cannot read line 2 of shows/x/INFO.yaml: 'held_titles: "
              "true'; write the line held_titles: true 1 time, or remove "
              'it, in the file and each copy of it, '
              'then scan the drive again')),
            ('a line separator in a line',
             'files:\n  a.mkv:     group: hidden\n',
             ("cannot read line 2 of shows/x/INFO.yaml: "
              "'  a.mkv:\\u2028    group: hidden'; remove the raw "
              'control character from the file and each copy of it, '
              'then scan the drive again')),
            ('a next line character in a line',
             'files:\n  a.mkv:\x85    group: hidden\n',
             ("cannot read line 2 of shows/x/INFO.yaml: "
              "'  a.mkv:\\x85    group: hidden'; remove the raw "
              'control character from the file and each copy of it, '
              'then scan the drive again')),
            ('a vertical tab in a line',
             'files:\n  a.mkv:\x0b    group: hidden\n',
             ("cannot read line 2 of shows/x/INFO.yaml: "
              "'  a.mkv:\\x0b    group: hidden'; remove the raw "
              'control character from the file and each copy of it, '
              'then scan the drive again')),
        ):  # fmt: skip
            with t.subTest(f'raises ValueError for {name}'):
                t.info_text._text = text
                t.info_text.__dict__.pop('_sections', None)

                with t.assertRaises(ValueError) as caught:
                    t.info_text._sections

                t.assertEqual(str(caught.exception), expected)

        with t.subTest('ends the error with the way out of the caller'):
            t.info_text._text = 'tmdb: 07\n'
            t.info_text._way_out = '; correct it'
            t.info_text.__dict__.pop('_sections', None)

            with t.assertRaises(ValueError) as caught:
                t.info_text._sections

            t.assertEqual(
                str(caught.exception),
                "cannot read line 1 of shows/x/INFO.yaml: 'tmdb: 07'; "
                'correct it',
            )

        with t.subTest('keeps the way out of a line held_titles'):
            t.info_text._text = 'held_titles: false\n'
            t.info_text.__dict__.pop('_sections', None)

            with t.assertRaises(ValueError) as caught:
                t.info_text._sections

            t.assertNotIn('correct it', str(caught.exception))

    def test__lines(t) -> None:
        for name, text, expected in (
            ('ends a line at a line feed', 'show: x\nfiles:\n',
             ['show: x', 'files:']),
            ('ends a line at a CR LF', 'show: x\r\nfiles:\r\n',
             ['show: x', 'files:']),
            ('ends a line at a CR', 'files:\n  a.mkv:\r    group: G\n',
             ['files:', '  a.mkv:', '    group: G']),
            ('keeps a last line without a line end', 'show: x',
             ['show: x']),
            ('keeps each other line break in its line',
             'files:\n  a.mkv: \x85\x0b    group: G\n',
             ['files:', '  a.mkv: \x85\x0b    group: G']),
        ):  # fmt: skip
            with t.subTest(name):
                t.info_text._text = text

                ret = t.info_text._lines

                t.assertEqual(ret, expected)


class BadLineTests(TestCase):
    """Unit tests for video_library.info.BadLine."""

    def test_number(t) -> None:
        ret = info.BadLine('cannot read line 3', 3)

        t.assertEqual(str(ret), 'cannot read line 3')
        t.assertEqual(ret.number, 3)


class ReadableTests(TestCase):
    """Unit tests for video_library.info._readable."""

    def test__readable(t) -> None:
        for lines, expected in (
            (['files:'], True),
            (['files: x'], False),
            (['files:', '  a.mkv:'], True),
            (['files:', '    group: G'], False),
            (['files:', '  a.mkv:', '    group: G'], True),
            (['files:', '  a.mkv:', "    group: 'G\x1b'"], False),
            (['files:', '  a.mkv:', '    movie: film.one.2001'], False),
            (['files:', "  'a\x9b.mkv':"], False),
            (['crc32:', "  a.mkv: '0000000A'"], True),
            (['crc32:', '  a.mkv:'], False),
            (['show: x', '  a.mkv:'], False),
            (['collection: x'], True),
            (["collection: '123'"], True),
            (['series: saga.two'], False),
            (["order: '010.0'"], True),
            (['collection: X'], False),
            (['collection: movies'], False),
            (["collection: 'shows'"], False),
            (["order: '10.0'"], False),
            (['tmdb: 7'], True),
            (['tmdb: 999999999'], True),
            (['tmdb: 0'], False),
            (['tmdb: 07'], False),
            (["tmdb: '7'"], False),
            (['tmdb: -7'], False),
            (['tmdb: +7'], False),
            (['tmdb: 7.0'], False),
            (['tmdb: 1234567890'], False),
            (['tmdb: 7 # x'], False),
            (['tmdb: tv/7'], False),
            (['tmdb: \u0667'], False),
            (['tmdb:'], False),
            (['held_titles: true'], True),
            (['held_titles: false'], False),
            (['held_titles: True'], False),
            (['held_titles: yes'], False),
            (["held_titles: 'true'"], False),
            (['held_titles: true '], False),
            (['held_titles: true # x'], False),
            (['held_titles:'], False),
            (['held_titles: true', '  a.mkv:'], False),
            ([''], False),
        ):
            with t.subTest(lines=lines):
                ret = info._readable(lines)
                t.assertEqual(ret, expected)


class ScalarTests(TestCase):
    """Unit tests for video_library.info.scalar."""

    @patch(
        f'{SRC}.controls_escaped',
        autospec=True,
        side_effect=lambda value: ESCAPED.get(value, value),
    )
    def test_scalar(t, controls_escaped: Mock) -> None:
        for value, expected in (
            ('1080p', '1080p'),
            ('Dolby Vision, HDR10', 'Dolby Vision, HDR10'),
            ('show.s01e01.mkv', 'show.s01e01.mkv'),
            ('12345678', "'12345678'"),
            ('1E441000', "'1E441000'"),
            ('yes', "'yes'"),
            ("it's: odd", "'it''s: odd'"),
            ('#hash', "'#hash'"),
            ('HEVC\x00\x7f\x9b', "'HEVC\\x00\\x7f\\x9b'"),
            ('0b101', "'0b101'"),
            ('0x1_F', "'0x1_F'"),
            ('1.2.3', "'1.2.3'"),
            ('1..2', "'1..2'"),
        ):
            with t.subTest(value):
                controls_escaped.reset_mock()
                ret = scalar(value)
                t.assertEqual(ret, expected)
                controls_escaped.assert_called_once_with(value)


class AttributeLinesTests(TestCase):
    """Unit tests for video_library.info._attribute_lines."""

    @patch(
        f'{SRC}.scalar',
        autospec=True,
        side_effect=lambda value: f'<{value}>',
    )
    def test__attribute_lines(t, scalar_mock: Mock) -> None:
        attributes = {'first': 'one', 'empty': '', 'last': 'two'}

        ret = info._attribute_lines(attributes)

        t.assertEqual(ret, ['    first: <one>', '    last: <two>'])


class EpisodeSpansTests(TestCase):
    """Unit tests for video_library.info._episode_spans."""

    def test__episode_spans(t) -> None:
        keys = [
            's02e02-s02e08',
            's03-s04',
            'x.s05e010.title.mkv',
            'extras',
            'x.clip.mkv',
            's01e099-s01e100',
            'x.s06e01e02.title.mkv',
            'x.s07e0\u0662.title.mkv',
        ]

        ret = info._episode_spans(keys)

        t.assertEqual(ret, [((5, 10), (5, 11)), ((6, 1), (6, 3))])


class KeyCoversTests(TestCase):
    """Unit tests for video_library.info.key_covers."""

    @patch(f'{SRC}._range_spans', autospec=True)
    @patch(f'{SRC}._episode_spans', autospec=True)
    def test_key_covers(t, episode_spans: Mock, range_spans: Mock) -> None:
        plain = item('x.s01e02.mkv', (1, 2), PLAIN)
        moved = moved_video('x.s01e02.mkv', (1, 2), PLAIN)
        en_copy = episode_copy('x.s01e02.en.mkv', (1, 2), PLAIN)
        moved_copy = en_copy._replace(moved=True)
        clip = item('x.clip.mkv', None, PLAIN)
        meets, misses = [((1, 2), (1, 3))], [((1, 3), (1, 4))]
        for name, key, new, spans, ranges, expected in (
            ('the key of its name', 'x.s01e02.mkv', plain, [], [], True),
            ('the key of the name of a copy', 'x.s01e02.en.mkv', en_copy,
             [], [], True),
            ('an episode key of its episode', 'e-key', plain, meets, [], True),
            ('an episode key of another episode', 'e-key', plain, misses, [],
             False),
            ('a range key of a moved video', 'r-key', moved, [], meets, True),
            ('a range key of a video that stays', 'r-key', plain, [], meets,
             False),
            ('a range key of a moved copy', 'r-key', moved_copy, [], meets,
             False),
            ('a key of a file without a code', 'e-key', clip, meets, [],
             False),
        ):  # fmt: skip
            with t.subTest(name):
                episode_spans.return_value = list(spans)
                range_spans.return_value = ranges

                ret = info.key_covers(key, new)

                t.assertEqual(ret, expected)

        with t.subTest('reads the spans of the key alone'):
            episode_spans.reset_mock()
            range_spans.reset_mock()
            episode_spans.return_value = []
            range_spans.return_value = meets

            ret = info.key_covers('r-key', moved)

            t.assertTrue(ret)
            episode_spans.assert_called_once_with(['r-key'])
            range_spans.assert_called_once_with(['r-key'])


class RangeSpansTests(TestCase):
    """Unit tests for video_library.info._range_spans."""

    def test__range_spans(t) -> None:
        with t.subTest('takes no range key in other digits'):
            digit = chr(0x661)
            keys = [
                f's{digit}e{digit}-s{digit}e{digit}',
                f's{digit}-s{digit}',
            ]

            ret = info._range_spans(keys)

            t.assertEqual(ret, [])

        keys = [
            's02e02-s02e08', 's03-s04', 'x.s05e010.title.mkv', 'extras',
            'x.clip.mkv', 's01e099-s01e100',
        ]  # fmt: skip

        ret = info._range_spans(keys)

        t.assertEqual(
            ret, [((2, 2), (2, 9)), ((3, 0), (5, 0)), ((1, 99), (1, 101))]
        )


class RekeyedTests(TestCase):
    """Unit tests for video_library.info.rekeyed."""

    @patch(
        f'{SRC}.scalar',
        autospec=True,
        side_effect=lambda value: f'<{value}>',
    )
    def test_rekeyed(t, scalar_mock: Mock) -> None:
        with t.subTest('puts the attribute lines under the key'):
            entry = '  old.mkv:\n    group: OLD\n    source: WEB'
            ret = rekeyed(entry, 'new.mkv')
            t.assertEqual(ret, '  <new.mkv>:\n    group: OLD\n    source: WEB')

        with t.subTest('puts a key line alone under the key'):
            ret = rekeyed('  old.mkv:', 'new.mkv')
            t.assertEqual(ret, '  <new.mkv>:')


class CoversTests(TestCase):
    """Unit tests for video_library.info.covers."""

    @patch(
        f'{SRC}._range_spans',
        autospec=True,
        return_value=[((2, 2), (2, 4)), ((4, 0), (6, 0))],
    )
    def test_covers(t, range_spans: Mock) -> None:
        keys = ['x.s01e01.mkv', 'extras', 's02e02-s02e03', 's04-s05']
        for name, new, expected in (
            ('covers a file under its own key',
             item('x.s01e01.mkv', (1, 1), PLAIN), True),
            ('covers a file under the key of its folder',
             extra('x.clip.mkv', PLAIN), True),
            ('covers an episode under a range key',
             item('x.s02e03.mkv', (2, 3), PLAIN), True),
            ('covers a file whose last episode is under a range key',
             item('x.s02e01e02.mkv', (2, 1), PLAIN, 2), True),
            ('covers an episode under a season range key',
             item('x.s05e09.mkv', (5, 9), PLAIN), True),
            ('leaves an episode after a range key',
             item('x.s02e04.mkv', (2, 4), PLAIN), False),
            ('leaves an episode under the key of another file',
             item('x.s01e01.other.mkv', (1, 1), PLAIN), False),
            ('leaves a file without a code or a key',
             item('x.trailer.mkv', None, PLAIN), False),
        ):  # fmt: skip
            with t.subTest(name):
                ret = covers(keys, new)
                t.assertEqual(ret, expected)

        range_spans.assert_called_with(keys)


class NamesEpisodesTests(TestCase):
    """Unit tests for video_library.info.names_episodes."""

    def test_names_episodes(t) -> None:
        for name, key, expected in (
            ('an episode code', 's01e02', True),
            ('a range of episodes', 's01e01-s01e03', True),
            ('a range of seasons', 's01-s02', True),
            ('an episode code in upper case', 'S01E02', True),
            ('a range of episodes in upper case', 'S01E01-S01E03', True),
            ('a range of seasons in upper case', 'S01-S02', True),
            ('a season folder', 's01', False),
            ('another folder', 'extras', False),
        ):
            with t.subTest(name):
                ret = names_episodes(key)

                t.assertIs(ret, expected)


class EntryKeyTests(TestCase):
    """Unit tests for video_library.info.entry_key."""

    def test_entry_key(t) -> None:
        with t.subTest('takes the key of an episode code in upper case'):
            new = InfoItem('x.s01e02.mkv', (1, 2), {}, '', False)

            ret = entry_key(['s01-s02', 'S01E02'], new)

            t.assertEqual(ret, 'S01E02')

        with t.subTest('takes the first of two keys of one form'):
            new = InfoItem('x.s01e03.mkv', (1, 3), {}, '', False)

            ret = entry_key(['s01-s02', 's01e01-s01e04'], new)

            t.assertEqual(ret, 's01-s02')

        keys = [
            's01e02', 's01e02-s01e05', 's03-s04', 'extras', 'x.s09e09.mkv',
            's05e01', 's05e01e02', 's06e01e02',
        ]  # fmt: skip
        for name, new, expected in (
            ('takes the key of an episode code over a range key',
             InfoItem('x.s01e02.mkv', (1, 2), {}, '', False),
             's01e02'),
            ('takes the key of the last episode code of a file',
             InfoItem('x.s01e01e02.mkv', (1, 1), {}, '', False, count=2),
             's01e02'),
            ('takes the key of exactly its episodes over the key of one',
             InfoItem('x.s05e01e02.mkv', (5, 1), {}, '', False, count=2),
             's05e01e02'),
            ('takes no key of more episodes than its own',
             InfoItem('x.s06e01.mkv', (6, 1), {}, '', False),
             None),
            ('takes a range key of an episode',
             InfoItem('x.s01e04.mkv', (1, 4), {}, '', False),
             's01e02-s01e05'),
            ('takes a range key over the key of its folder',
             InfoItem('x.s01e04.mkv', (1, 4), {}, '', False, 'extras'),
             's01e02-s01e05'),
            ('takes a season range key of an episode',
             InfoItem('x.s04e09.mkv', (4, 9), {}, '', False),
             's03-s04'),
            ('takes the key of the folder of a file without a code',
             InfoItem('x.clip.mkv', None, {}, '', False, 'extras'),
             'extras'),
            ('takes no key of another file',
             InfoItem('x.s09e10.mkv', (9, 10), {}, '', False),
             None),
            ('takes no key without a code or a key of its folder',
             InfoItem('x.trailer.mkv', None, {}, '', False, 'other'),
             None),
        ):  # fmt: skip
            with t.subTest(name):
                ret = entry_key(keys, new)

                t.assertEqual(ret, expected)


class WideKeyTests(TestCase):
    """Unit tests for video_library.info.wide_key."""

    def test_wide_key(t) -> None:
        keys = ['s01e02', 's01e01-s01e03', 'extras']
        new = InfoItem('x.s01e02.mkv', (1, 2), {}, '', False, 'extras')
        for name, item, expected in (
            ('takes a range key and no code key', new, 's01e01-s01e03'),
            ('takes the key of the folder', new._replace(code=(1, 4)),
             'extras'),
            ('takes no key for a copy', new._replace(copy=True), None),
            ('takes no key of another folder',
             new._replace(code=None, folder='s01'), None),
        ):  # fmt: skip
            with t.subTest(name):
                ret = info.wide_key(keys, item)

                t.assertEqual(ret, expected)


class NamingKeysTests(TestCase):
    """Unit tests for video_library.info.naming_keys."""

    def test_naming_keys(t) -> None:
        keys = [
            's01', 's01-s02', 's01e03', 's01e02', 's01e02e03',
            's01e03-s01e04', 's01e04-s01e05', 's02', 'x.mkv',
        ]  # fmt: skip
        pair = InfoItem('x.mkv', (1, 2), {}, '', False, 's01', 2)
        for name, item, expected in (
            ('orders the keys from the name to the folder', pair,
             ['x.mkv', 's01e02e03', 's01e02', 's01e03', 's01-s02',
              's01e03-s01e04', 's01']),
            ('takes each key of 1 episode',
             pair._replace(name='y.mkv', count=1),
             ['s01e02', 's01-s02', 's01']),
            ('takes the folder key without a code',
             InfoItem('y.mkv', None, {}, '', False, 's01'), ['s01']),
            ('takes no key of another file',
             InfoItem('y.mkv', (3, 1), {}, '', False), []),
        ):  # fmt: skip
            with t.subTest(name):
                ret = info.naming_keys(keys, item)

                t.assertEqual(ret, expected)


class EntryKeysTests(TestCase):
    """Unit tests for video_library.info.entry_keys."""

    def test_entry_keys(t) -> None:
        pair = InfoItem('x.s01e02e03.mkv', (1, 2), {}, '', False, 's01', 2)
        one = InfoItem('x.s01e02.mkv', (1, 2), {}, '', False, 's01')
        for name, item, keys, expected in (
            ('takes the key of the name alone', pair,
             ['s01e02', 's01', 'x.s01e02e03.mkv'], ['x.s01e02e03.mkv']),
            ('takes the key of each episode', pair, ['s01e03', 's01e02'],
             ['s01e02', 's01e03']),
            ('takes the key of the folder beside them', pair,
             ['s01', 's01e03'], ['s01e03', 's01']),
            ('takes each range key beside them', pair,
             ['s01e01-s01e09', 's01e03', 's01-s02'],
             ['s01e03', 's01e01-s01e09', 's01-s02']),
            ('takes the key of both episodes and the key of one', pair,
             ['s01e02', 's01e02e03'], ['s01e02e03', 's01e02']),
            ('takes no key of more episodes', pair, ['s01e01e02e03'], []),
            ('takes no key of another file', pair, ['s02', 's01e04'], []),
            ('takes only the key of its 1 episode', one,
             ['s01', 's01-s02', 'S01E02'], ['S01E02']),
            ('takes 1 range key for 1 episode', one,
             ['s01', 's01e01-s01e09', 's01-s02'], ['s01e01-s01e09']),
            ('takes the key of the folder without a code',
             one._replace(code=None), ['s01e02', 's01-s02', 's01'], ['s01']),
        ):  # fmt: skip
            with t.subTest(name):
                ret = info.entry_keys(keys, item)

                t.assertEqual(ret, expected)


class HasWideNumberTests(TestCase):
    """Unit tests for video_library.info._has_wide_number."""

    def test__has_wide_number(t) -> None:
        zeros, nines = '0' * 253, '9' * 256
        for key, expected in (
            ('s9999e9999', False),
            ('s0e0', False),
            (f's01e{zeros}02', False),
            (f's01e{zeros}002', True),
            ('S01E10000', True),
            ('s10000e01', True),
            ('s01e01e10000', True),
            ('s01e01-s01e9999', False),
            ('S01E01-S01E10000', True),
            ('s01-s9999', False),
            ('s01-s10000', True),
            (f's01-s{nines}', True),
            ('x.s01e10000.mkv', False),
            (f'x.s01e{nines}.mkv', True),
            (f'x.s01e02.b/x.s01e{nines}.mkv', True),
            (f'x.{nines}.mkv', False),
            ('s10000', False),
            ('movie.10000.mkv', False),
        ):
            with t.subTest(key):
                ret = info._has_wide_number(key)
                t.assertIs(ret, expected)


class CodeKeyTests(TestCase):
    """Unit tests for video_library.info.code_key."""

    def test_code_key(t) -> None:
        keys = [
            's01-s02', 'S01E02', 's01e03', 'x.s01e04.mkv', 's02e02e03',
            's02e02', 's03e01e03',
        ]  # fmt: skip
        for name, codes, expected in (
            ('takes the key of 1 episode', [(1, 2)], 'S01E02'),
            ('takes the key of 2 episodes', [(2, 2), (2, 3)], 's02e02e03'),
            ('takes no key of more episodes', [(2, 3)], None),
            ('takes no key of a part of the episodes', [(1, 2), (1, 3)], None),
            ('takes no range key and no file name', [(1, 4)], None),
            ('takes no key of the episodes around it', [(3, 2)], None),
            ('takes no key without an episode', [], None),
        ):
            with t.subTest(name):
                ret = info.code_key(keys, codes)

                t.assertEqual(ret, expected)


class KeyOwnerTests(TestCase):
    """Unit tests for video_library.info.key_owner."""

    def test_key_owner(t) -> None:
        for name, paths, expected in (
            ('returns the path of the key',
             ['x/k.mkv', 'x/extras/k.mkv'], 'x/k.mkv'),
            ('returns the one path of the file name below the folder',
             ['x/extras/k.mkv', 'x/other.mkv', 'xy/k.mkv'], 'x/extras/k.mkv'),
            ('returns no path for two paths below the folder',
             ['x/extras/k.mkv', 'x/s01/k.mkv'], ''),
            ('returns no path without a file of the name',
             ['x/other.mkv', 'xy/k.mkv'], ''),
        ):  # fmt: skip
            with t.subTest(name):
                ret = key_owner(paths, 'x', 'k.mkv')
                t.assertEqual(ret, expected)


class RangeKeyTests(TestCase):
    """Unit tests for video_library.info.range_key."""

    def test_range(t) -> None:
        ret = range_key((1, 2), (10, 4), (3, 2))

        t.assertEqual(ret, 's01e002-s10e04')


class HeldCodesTests(TestCase):
    """Unit tests for video_library.info.held_codes."""

    def test_codes(t) -> None:
        for value, expected in (
            ('s01e01-s01e02', [(1, 1), (1, 2)]),
            ('S01E099-S01E101', [(1, 99), (1, 100), (1, 101)]),
            ('s01e99999-s1e99998', []),
            ('s01e01-s01e01', []),
            ('s01e01-s02e02', []),
            ('s01e01-s01e100000', []),
            ('s01e01', []),
            ('s01-s02', []),
            ('s01e01-s01e02 ', []),
            ('s01e01-s01e0\u0662', []),
            ('', []),
        ):
            with t.subTest(value=value):
                ret = held_codes(value)

                t.assertEqual(ret, expected)


class EpisodesStopTests(TestCase):
    """Unit tests for video_library.info.episodes_stop."""

    def test_stop(t) -> None:
        both = 'correct the line, or take it out, in'
        form = f'is not a range of 1 season, such as s01e01-s01e02: {both}'
        start = 'does not start at the first code of the new name: '
        end = f'ends before the last code of the new name: {both}'
        keep = f'{start}correct the line in'
        one, two = [(1, 1)], [(1, 1), (1, 2)]
        for value, codes, shown, fault in (
            ('x' * 301, one, f'{"x" * 300}...', form),
            ('a\u200bb', one, "'a\\u200bb'", form),
            ('s01e02-s01e03', one, 's01e02-s01e03', keep),
            ('s02e01-s02e02', one, 's02e01-s02e02', keep),
            ('s01e01-s01e02', [], 's01e01-s01e02', f'{start}{both}'),
            ('s01e02-s01e03', two, 's01e02-s01e03', keep),
            ('s01e01-s01e02', [*two, (1, 3)], 's01e01-s01e02', end),
        ):
            with t.subTest(value=value, codes=codes):
                ret = episodes_stop(value, codes, 'a\tb.mkv', 'shows/x\ty')

                t.assertEqual(
                    ret,
                    f'the line episodes {shown} of a\\tb.mkv in shows/x\\ty '
                    f'{fault} the old file and its copy, then scan the drive '
                    'again',
                )

        for codes in (one, two):
            with t.subTest('no stop', codes=codes):
                ret = episodes_stop('s01e01-s01e02', codes, 'a.mkv', 'x')

                t.assertEqual(ret, '')
