import re
from collections.abc import Collection
from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch, sentinel

from video_library import carryover
from video_library.carryover import Carryover

SRC = 'video_library.carryover'
# The way out of an unreadable line of an old INFO.yaml.
LINE_WAY = (
    '; correct the line in the old file and its copy, then scan the drive '
    'again'
)
# The way out of a stop at a kept CRC32 value.
CRC32_WAY = (
    '; take each of these crc32 lines out of the old file and its copy, then '
    'scan the drive again'
)

PLACEMENT_FACTS = [
    'kind', 'season', 'episode', 'episode_count', 'title', 'extra_name',
    'extension', 'language', 'role', 'region', 'track', 'facts', 'crc32',
    'number', 'show_artwork_path', 'replaced_language',
    'follows_video', 'image_owner', 'image_tail',
    'title_holds_label',
    'title_holds_code',
    'film_folder',
    'other_path',
    'in_actors',
]  # fmt: skip


def placement(kind: str, **facts: object) -> Mock:
    """Return a placement double of one kind."""
    values = {
        'season': None, 'episode': None, 'extension': 'mkv',
        'role': '', 'region': '', 'track': 0, 'number': 0,
        'title_holds_label': False, 'title_holds_code': False,
        'film_folder': '', 'in_actors': False,
    } | facts  # fmt: skip
    return Mock(spec=PLACEMENT_FACTS, kind=kind, **values)


def rule(**fields: object) -> carryover.Rule:
    """Return a catalog rule with the given fields."""
    return carryover.Rule(**({'match': re.compile('^')} | fields))


class EntriesStopTests(TestCase):
    """Unit tests for video_library.carryover._entries_stop."""

    def test__entries_stop(t) -> None:
        ways = [
            carryover._WayOut('<way 1>', ('<line 1>', '<line 2>')),
            carryover._WayOut('<way 2>'),
            carryover._WayOut('<way 3>', ('<line 3>',)),
        ]

        ret = carryover._entries_stop('<stop>', ways)

        t.assertIsInstance(ret, ValueError)
        t.assertEqual(str(ret), '<stop>; <way 1>; <way 2>; <way 3>')
        t.assertEqual(ret.__notes__, ['<line 1>', '<line 2>', '<line 3>'])


class CarryoverTests(TestCase):
    """Unit tests for video_library.carryover.Carryover."""

    def setUp(t) -> None:
        t.listing = Mock(spec=['files', 'folders'], files=[], folders=[])
        t.streams = Mock(spec=['row'])
        t.damage = Mock(spec=['reasons'], reasons={})
        t.crc32 = Mock(spec=['results'], results={})
        t.read_text = Mock(spec=[])
        t.carryover = Carryover(
            placements={},
            tree=carryover.LibraryTree(t.listing, collections=frozenset()),
            rules={},
            targets={},
            videos=[],
            kept_videos={},
            kept_paths=frozenset(),
            reflowed={},
            sharers=frozenset(),
            read_text=t.read_text,
            sizes={'shows/w/INFO.yaml': 6, 'shows/x/INFO.yaml': 5},
            verified_on='2001-02-03',
            crc32=t.crc32,
            damage=t.damage,
            streams=t.streams,
        )

    def test__suspects(t) -> None:
        t.carryover.old_entries = {
            'a.mkv': {'damaged': 'suspect'},
            'b.mkv': {'damaged': 'suspect'},
            'c.mkv': {'damaged': 'suspect'},
            'd.mkv': {'damaged': 'truncated'},
        }
        t.damage.reasons = {'c.mkv': 'truncated'}
        t.crc32.results = {
            'a.mkv': 'ok',
            'b.mkv': 'mismatch',
            'c.mkv': 'ok',
            'd.mkv': 'ok',
        }

        ret = t.carryover.suspects

        t.assertEqual(ret, frozenset({'a.mkv'}))

    def test__old_ids(t) -> None:
        t.carryover._id_folders = {
            'shows/y': {'shows/y', 'shows/z'},
            'shows/x': {'shows/x', 'shows/z'},
        }
        t.carryover.old_infos = {
            'shows/x': Mock(spec=['tmdb'], tmdb=1001),
            'shows/y': Mock(spec=['tmdb'], tmdb=1002),
        }

        ret = t.carryover.old_ids

        t.assertEqual(
            ret,
            {'shows/x': [1001], 'shows/y': [1002], 'shows/z': [1001, 1002]},
        )

    def test__unkeyed(t) -> None:
        t.carryover._videos = [
            'shows/x/keyed.mkv',
            'shows/x/moved.mkv',
            'shows/x/unkeyed.mkv',
            'shows/x/coded.mkv',
            'shows/y/no-info.mkv',
            'staging/staged.mkv',
        ]
        t.carryover._targets = {
            'shows/x/unkeyed.mkv': 'shows/x/x.s01e01.en.mkv',
            'shows/x/keyed.mkv': 'shows/x/x.s01e02.en.mkv',
            'shows/x/coded.mkv': 'shows/x/x.s01e04.en.mkv',
            'shows/x/moved.mkv': 'shows/z/z.s01e01.mkv',
            'shows/y/no-info.mkv': 'shows/y/y.s01e01.mkv',
            'staging/staged.mkv': 'shows/x/x.s01e03.mkv',
        }
        t.carryover._kept_infos = {
            'shows/x': Mock(spec=['entries'], entries={'keyed.mkv': ''}),
        }
        t.carryover.old_entries = {'shows/x/coded.mkv': {}}

        ret = t.carryover.unkeyed

        t.assertEqual(ret, frozenset({'shows/x/unkeyed.mkv'}))

    @patch.object(Carryover, '_owns', autospec=True, return_value=True)
    def test__carried(t, owns: Mock) -> None:
        t.carryover._kept_entries = {
            'movies/m': {'m.mkv': sentinel.m},
            'shows/x': {'x.s01e01.mkv': sentinel.x},
        }
        t.carryover._reflowed = {}

        with t.subTest('returns the new path of the owner of a kept key'):
            t.carryover._renamed = {
                'movies/m/m.mkv': 'movies/saga/m.mkv',
                'shows/x/s01/x.s01e01.mkv': 'shows/x/x.s01e01.title.mkv',
            }

            ret = t.carryover.carried

            t.assertEqual(ret, t.carryover._renamed)

        with t.subTest('leaves out a video without a kept key'):
            t.carryover.__dict__.pop('carried', None)
            t.carryover._renamed = {
                'movies/m/other.mkv': 'movies/m/other.en.mkv'
            }

            ret = t.carryover.carried

            t.assertEqual(ret, {})

        with t.subTest('leaves out a video of a folder without kept entries'):
            t.carryover.__dict__.pop('carried', None)
            t.carryover._renamed = {
                'shows/y/y.s01e01.mkv': 'shows/y/y.s01e01.a.mkv'
            }

            ret = t.carryover.carried

            t.assertEqual(ret, {})

        with t.subTest('leaves out a video that does not own its kept key'):
            t.carryover.__dict__.pop('carried', None)
            owns.reset_mock()
            owns.return_value = False
            t.carryover._renamed = {
                'shows/x/extras/x.s01e01.mkv': 'shows/y/y.s01e01.mkv'
            }

            ret = t.carryover.carried

            t.assertEqual(ret, {})
            owns.assert_called_once_with(
                t.carryover, 'shows/x/extras/x.s01e01.mkv'
            )

        with t.subTest('returns the new path of a kept video of a kept key'):
            t.carryover.__dict__.pop('carried', None)
            owns.reset_mock()
            owns.return_value = True
            t.carryover._renamed = {}
            t.carryover._reflowed = {
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv',
                'shows/x/s01/x.s01e01.en.srt': 'shows/x/s01/x.s01e001.en.srt',
            }

            ret = t.carryover.carried

            t.assertEqual(
                ret, {'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv'}
            )

    @patch(f'{SRC}.key_owner', autospec=True)
    def test__owns(t, key_owner: Mock) -> None:
        t.carryover._placements = sentinel.placements
        for name, owner, expected in (
            ('returns True for the owner of its file name',
             'shows/x/s01/x.s01e01.mkv', True),
            ('returns False for a namesake of the owner',
             'shows/x/x.s01e01.mkv', False),
        ):  # fmt: skip
            with t.subTest(name):
                key_owner.reset_mock()
                key_owner.return_value = owner

                ret = t.carryover._owns('shows/x/s01/x.s01e01.mkv')

                t.assertIs(ret, expected)
                key_owner.assert_called_with(
                    sentinel.placements, 'shows/x', 'x.s01e01.mkv'
                )

    @patch(f'{SRC}.key_owner', autospec=True)
    def test__left_without_entry(t, key_owner: Mock) -> None:
        t.carryover._kept_entries = {'shows/x': {'x.s01e02.mkv': sentinel.x}}
        t.carryover.carried = {'shows/x/x.s01e02.mkv': 'shows/y/y.s01e02.mkv'}
        t.carryover._placements = sentinel.placements
        t.carryover._kept_paths = frozenset()
        key_owner.return_value = 'shows/x/x.s01e02.mkv'
        for name, path, expected in (
            ('returns the folder of a video that leaves its kept entry',
             'shows/x/extras/x.s01e02.mkv', frozenset({'shows/x'})),
            ('leaves out a video that carries its kept entry',
             'shows/x/x.s01e02.mkv', frozenset()),
            ('leaves out a video without a kept key',
             'shows/x/x.s01e03.mkv', frozenset()),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover.__dict__.pop('_left_without_entry', None)
                key_owner.reset_mock()
                t.carryover._renamed = {path: 'shows/y/y.s01e09.mkv'}

                ret = t.carryover._left_without_entry

                t.assertEqual(ret, expected)

        for name, kept, expected in (
            ('returns the folder of an ownerless key with a kept namesake',
             ['shows/x/featurettes/x.s01e02.mkv'], frozenset({'shows/x'})),
            ('leaves out an ownerless key without a kept namesake',
             ['shows/x/x.s01e01.mkv', 'shows/y/x.s01e02.mkv'], frozenset()),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover.__dict__.pop('_left_without_entry', None)
                key_owner.reset_mock()
                key_owner.return_value = ''
                t.carryover._renamed = {
                    'shows/x/extras/x.s01e02.mkv': 'shows/y/y.s01e09.mkv',
                }
                t.carryover._kept_paths = frozenset(kept)

                ret = t.carryover._left_without_entry

                t.assertEqual(ret, expected)
                key_owner.assert_called_once_with(
                    sentinel.placements, 'shows/x', 'x.s01e02.mkv'
                )

    @patch.object(Carryover, '_owns', autospec=True, return_value=False)
    def test__leaving_files(t, owns: Mock) -> None:
        t.carryover._kept_entries = {'shows/x': {'x.s01e02.mkv': sentinel.x}}

        with t.subTest('returns a file with a kept key that leaves'):
            t.carryover._targets = {
                'shows/x/s01/x.s01e02.mkv': '',
                'shows/x/x.s01e02.mkv': '_removed/shows/x/x.s01e02.mkv',
                'shows/x/x.s01e03.mkv': '',
                'shows/y/x.s01e02.mkv': '',
            }

            ret = t.carryover.leaving_files

            t.assertEqual(
                ret, ['shows/x/s01/x.s01e02.mkv', 'shows/x/x.s01e02.mkv']
            )

        with t.subTest('leaves out a key that a staying owner holds'):
            t.carryover.__dict__.pop('leaving_files', None)
            t.carryover._targets = {
                'shows/x/extras/x.s01e02.mkv': '',
                'shows/x/x.s01e02.mkv': 'shows/x/x.s01e02.mkv',
            }

            ret = t.carryover.leaving_files

            t.assertEqual(ret, [])

        with t.subTest('returns an owner that leaves while a namesake stays'):
            t.carryover.__dict__.pop('leaving_files', None)
            owns.reset_mock()
            owns.return_value = True
            t.carryover._targets = {
                'shows/x/extras/x.s01e02.mkv': 'shows/x/extras/x.s01e02.mkv',
                'shows/x/x.s01e02.mkv': '',
            }

            ret = t.carryover.leaving_files

            t.assertEqual(ret, ['shows/x/x.s01e02.mkv'])
            owns.assert_called_once_with(t.carryover, 'shows/x/x.s01e02.mkv')

        with t.subTest('leaves out a file that moves to another folder'):
            t.carryover.__dict__.pop('leaving_files', None)
            t.carryover._targets = {
                'shows/x/x.s01e02.mkv': 'shows/z/z.s01e02.mkv'
            }

            ret = t.carryover.leaving_files

            t.assertEqual(ret, [])

    def test__retargeted(t) -> None:
        t.carryover._renamed = {'shows/x/x.s01e9.mkv': 'shows/x/x.s01e009.mkv'}
        t.carryover._reflowed = {
            'shows/x/x.s01e8.mkv': 'shows/x/x.s01e008.mkv'
        }

        ret = t.carryover._retargeted

        t.assertEqual(
            list(ret.items()),
            [
                ('shows/x/x.s01e9.mkv', 'shows/x/x.s01e009.mkv'),
                ('shows/x/x.s01e8.mkv', 'shows/x/x.s01e008.mkv'),
            ],
        )

    def test__outside_without_crc32(t) -> None:
        t.carryover._placements = {
            path: placement('movie', crc32=value)
            for path, value in (
                ('in/a/a.mkv', ''),
                ('in/b/b.[0000000B].mkv', '0000000B'),
                ('movies/c/c.mkv', ''),
            )
        }
        t.carryover._videos = [*t.carryover._placements]
        t.carryover._targets = {
            'in/a/a.mkv': 'movies/a/a.new.mkv',
            'in/b/b.[0000000B].mkv': 'movies/b/b.new.mkv',
            'movies/c/c.mkv': 'movies/c/c.new.mkv',
        }

        ret = t.carryover._outside_without_crc32

        t.assertEqual(ret, ['movies/a/a.new.mkv'])

    def test__renamed(t) -> None:
        with t.subTest('returns the new path of a video in its folder'):
            t.carryover._videos = [
                'movies/m/m.mkv',
                'shows/x/s01/x.s01e01.mkv',
            ]
            t.carryover._targets = {
                'movies/m/m.mkv': 'movies/m/m.en.mkv',
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e01.title.mkv',
            }

            ret = t.carryover._renamed

            t.assertEqual(ret, t.carryover._targets)

        with t.subTest('leaves out a video that keeps its file name'):
            t.carryover.__dict__.pop('_renamed', None)
            t.carryover._videos = ['movies/m/same.mkv', 'shows/x/x.s01e02.mkv']
            t.carryover._targets = {
                'movies/m/same.mkv': 'movies/m/same.mkv',
                'shows/x/x.s01e02.mkv': 'shows/x/s01/x.s01e02.mkv',
            }

            ret = t.carryover._renamed

            t.assertEqual(ret, {})

        with t.subTest('returns the new path of a video in another folder'):
            t.carryover.__dict__.pop('_renamed', None)
            t.carryover._videos = ['movies/m/away.mkv', 'shows/x/x.s01e03.mkv']
            t.carryover._targets = {
                'movies/m/away.mkv': 'movies/n/away.mkv',
                'shows/x/x.s01e03.mkv': 'shows/y/y.s01e03.mkv',
            }

            ret = t.carryover._renamed

            t.assertEqual(ret, t.carryover._targets)

        with t.subTest('leaves out a video that leaves the library folders'):
            t.carryover.__dict__.pop('_renamed', None)
            t.carryover._videos = ['movies/m/gone.mkv', 'other/s.mkv']
            t.carryover._targets = {
                'movies/m/gone.mkv': '_removed/movies/m/gone.mkv',
                'other/s.mkv': 'other/pack/s.mkv',
            }

            ret = t.carryover._renamed

            t.assertEqual(ret, {})

    @patch(f'{SRC}.rekeyed', autospec=True)
    def test__kept_entries(t, rekeyed: Mock) -> None:
        entries = {
            's02e01-s02e02': sentinel.kept, 's01e01-s01e02': sentinel.old,
        }  # fmt: skip
        info = Mock(
            spec=carryover.InfoText, entries=entries, crc32={'a.mkv': ''}
        )
        t.carryover._kept_infos = {'shows/x': info}

        with t.subTest('returns the kept entries of each folder'):
            t.carryover._rules = {
                'shows/x/INFO.yaml': rule(
                    action='remove', kept_entries=['s02e01-s02e02']
                ),
                'shows/x/x.s01e01.mkv': rule(action='remove'),
            }

            ret = t.carryover._kept_entries

            t.assertEqual(ret, {'shows/x': {'s02e01-s02e02': sentinel.kept}})

        with t.subTest('gives a key with only a CRC32 value a bare entry'):
            t.carryover.__dict__.pop('_kept_entries', None)
            t.carryover._rules = {
                'shows/x/INFO.yaml': rule(
                    action='remove', kept_entries=['a.mkv', 's02e01-s02e02']
                ),
            }

            ret = t.carryover._kept_entries

            t.assertEqual(
                ret,
                {
                    'shows/x': {
                        'a.mkv': rekeyed.return_value,
                        's02e01-s02e02': sentinel.kept,
                    }
                },
            )
            rekeyed.assert_called_once_with('', 'a.mkv')

        with t.subTest('raises the stop at a repeated kept key'):
            t.carryover.__dict__.pop('_kept_entries', None)
            t.carryover._rules = {
                'shows/x/INFO.yaml': rule(
                    action='remove',
                    kept_entries=['s02e01-s02e02', 's01e01-s01e02'],
                ),
            }
            info.reset_mock()
            info.refuse_repeated.side_effect = ValueError('<repeated key>')

            with t.assertRaises(ValueError) as caught:
                t.carryover._kept_entries

            t.assertEqual(str(caught.exception), '<repeated key>')
            info.refuse_repeated.assert_called_once_with(
                ['s02e01-s02e02', 's01e01-s01e02']
            )

        with t.subTest('raises ValueError for a key that the file lacks'):
            t.carryover.__dict__.pop('_kept_entries', None)
            t.carryover._rules = {
                'shows/x\ty/INFO.yaml': rule(
                    action='remove', kept_entries=['s03e01\t-s03e02']
                ),
            }
            info = Mock(
                spec=['entries', 'crc32'], entries={'k.mkv': ''}, crc32={}
            )
            t.carryover._kept_infos = {'shows/x\ty': info}
            t.carryover._way_out = Mock(
                spec=[], return_value=carryover._WayOut('<way out>')
            )

            with t.assertRaises(ValueError) as caught:
                t.carryover._kept_entries

            t.assertEqual(
                str(caught.exception),
                'no entry s03e01\\t-s03e02 in shows/x\\ty/INFO.yaml; '
                '<way out>',
            )
            t.carryover._way_out.assert_called_once_with('shows/x\ty', info)

    @patch(f'{SRC}.entries_line', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.match_line', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}.toml_value', autospec=True, side_effect='<{}>'.format)
    def test__way_out(
        t, toml_value: Mock, match_line: Mock, entries_line: Mock
    ) -> None:
        t.carryover._rules = {
            'shows/x/INFO.yaml': rule(
                action='delete',
                kept_entries=['extras', 'gone.mkv', 'a.mkv', 'value.mkv'],
            ),
        }
        info = Mock(
            spec=['entries', 'crc32'],
            entries=dict.fromkeys(['a.mkv', 'b.mkv', 'c.mkv', 'extras'], ''),
            crc32={'value.mkv': ''},
        )
        keys = ['extras', 'a.mkv', 'value.mkv', 'b.mkv']
        t.carryover._video_keys = Mock(
            spec=[], return_value=['a.mkv', 'b.mkv']
        )
        t.carryover._covering_keys = Mock(spec=[], return_value=[])
        t.carryover._unheld_keys = Mock(spec=[], return_value=[])

        with t.subTest('gives the rule of the held keys and the video keys'):
            ret = t.carryover._way_out('shows/x', info)

            t.assertEqual(
                ret,
                (
                    (
                        'give <shows/x/INFO.yaml> the rule below, above each '
                        'rule that fits it'
                    ),
                    (
                        '[[rule]]',
                        '<shows/x/INFO.yaml>',
                        'action = <delete>',
                        f'<{keys}>',
                    ),
                ),
            )
            t.carryover._video_keys.assert_called_once_with('shows/x', info)
            t.carryover._covering_keys.assert_called_once_with('shows/x', keys)

        with t.subTest('names the keys that the rule cannot keep'):
            t.carryover._unheld_keys.return_value = [
                's01',
                'x' * 301,
                *['k'] * 19,
            ]

            ret = t.carryover._way_out('shows/x', info)

            t.assertEqual(
                ret.text,
                'give <shows/x/INFO.yaml> the rule below, above each rule '
                'that fits it; the rule cannot keep <s01>, '
                f'<{"x" * 300}>..., {", ".join(["<k>"] * 18)} and 1 more, '
                'which also covers a video that the plan places',
            )
            t.carryover._unheld_keys.assert_called_with('shows/x', info, keys)

        with t.subTest('leaves out a key that covers a placed video'):
            t.carryover._covering_keys.return_value = ['a.mkv', 'b.mkv']

            ret = t.carryover._way_out('shows/x', info)

            t.assertEqual(
                ret,
                (
                    (
                        'in the rule of <shows/x/INFO.yaml>, leave out '
                        '<a.mkv>, <b.mkv>, which also covers a video that '
                        'the plan places, and give each kept video of such '
                        'a key a rule that places it at its own path or '
                        'under another name'
                    ),
                    (),
                ),
            )

        with t.subTest('takes the key out without an entry of a kept video'):
            t.carryover._video_keys.return_value = []

            ret = t.carryover._way_out('shows/x', info)

            t.assertEqual(
                ret,
                (
                    (
                        'the file holds no entry of a kept video: take the '
                        'key out of kept_entries'
                    ),
                    (),
                ),
            )

    @patch(f'{SRC}.entry_keys', autospec=True)
    def test__held_values(t, entry_keys: Mock) -> None:
        entry_keys.side_effect = lambda keys, item: [
            key for key in keys if key == 's01e02'
        ]
        item = carryover.InfoItem('a.mkv', (1, 2), {}, '', False)
        values = {'a.mkv': '0000000A'}
        for name, entries, ruled, expected in (
            ('the entries that hold a key of it', {'s01e02': ''}, (),
             'entries'),
            ('the CRC32 values without an entry', {'b.mkv': ''}, (), 'crc32'),
            ('the entries of a file whose rule keeps the CRC32 values',
             {'b.mkv': ''}, ('shows/x',), 'entries'),
        ):  # fmt: skip
            with t.subTest(name):
                info = Mock(
                    spec=['entries', 'crc32'], entries=entries, crc32=values
                )
                t.carryover._kept_infos = dict.fromkeys(ruled, info)

                ret = t.carryover._held_values('shows/x', info, item)

                t.assertIs(ret, getattr(info, expected))

    @patch.object(
        Carryover,
        '_kept_keys',
        autospec=True,
        side_effect=lambda _, folder, info, item: {
            'a': ['s01e02', 's01'],
            'b': ['b'],
        }[item],
    )
    def test__video_keys(t, kept_keys: Mock) -> None:
        t.carryover.kept_files = {'shows/x': ['a', 'b']}

        with t.subTest('returns the keys of each kept video'):
            ret = t.carryover._video_keys('shows/x', sentinel.info)

            t.assertEqual(ret, ['s01e02', 's01', 'b'])
            t.assertEqual(
                kept_keys.mock_calls,
                [
                    call(t.carryover, 'shows/x', sentinel.info, item)
                    for item in ('a', 'b')
                ],
            )

        with t.subTest('returns no key of a folder without a kept video'):
            ret = t.carryover._video_keys('shows/y', sentinel.info)

            t.assertEqual(ret, [])

    @patch(f'{SRC}.entry_keys', autospec=True, return_value=['s01e02'])
    @patch.object(
        Carryover, '_held_values', autospec=True, return_value=sentinel.values
    )
    @patch.object(
        Carryover, '_covering_keys', autospec=True, return_value=['s01-s02']
    )
    @patch.object(
        Carryover,
        '_other_keys',
        autospec=True,
        return_value=['s01-s02', 's01'],
    )
    def test__kept_keys(
        t,
        other_keys: Mock,
        covering_keys: Mock,
        held_values: Mock,
        entry_keys: Mock,
    ) -> None:
        ret = t.carryover._kept_keys('shows/x', sentinel.info, sentinel.item)

        t.assertEqual(ret, ['s01e02', 's01'])
        entry_keys.assert_called_once_with(sentinel.values, sentinel.item)
        held_values.assert_called_once_with(
            t.carryover, 'shows/x', sentinel.info, sentinel.item
        )
        other_keys.assert_called_once_with(
            t.carryover, 'shows/x', sentinel.info, sentinel.item
        )
        covering_keys.assert_called_once_with(
            t.carryover, 'shows/x', ['s01-s02', 's01']
        )

        with t.subTest('asks for no covering key of an empty list'):
            covering_keys.reset_mock()
            other_keys.return_value = []

            ret = t.carryover._kept_keys(
                'shows/x', sentinel.info, sentinel.item
            )

            t.assertEqual(ret, ['s01e02'])
            covering_keys.assert_not_called()

    @patch(
        f'{SRC}.naming_keys',
        autospec=True,
        return_value=['s01e02', 's01e01-s01e09', 's01-s02', 's01'],
    )
    @patch(f'{SRC}.entry_keys', autospec=True, return_value=['s01e02'])
    @patch.object(
        Carryover, '_held_values', autospec=True, return_value=sentinel.values
    )
    def test__other_keys(
        t, held_values: Mock, entry_keys: Mock, naming_keys: Mock
    ) -> None:
        t.carryover._taken_entries = {'shows/x': {'s01-s02', None}}

        ret = t.carryover._other_keys('shows/x', sentinel.info, sentinel.item)

        t.assertEqual(ret, ['s01e01-s01e09', 's01'])
        held_values.assert_called_once_with(
            t.carryover, 'shows/x', sentinel.info, sentinel.item
        )
        entry_keys.assert_called_once_with(sentinel.values, sentinel.item)
        naming_keys.assert_called_once_with(sentinel.values, sentinel.item)

    @patch.object(
        Carryover,
        '_taken_key',
        autospec=True,
        side_effect=lambda _, path, keys: f'{keys} of {path}',
    )
    def test__taken_entries(t, taken_key: Mock) -> None:
        t.carryover._videos = [
            'x/a.mkv', 'x/kept.mkv', 'x/other.mkv', 'x/gone.mkv', 'y/b.mkv',
            'new/c.mkv',
        ]  # fmt: skip
        t.carryover.new_folders = ['x', 'x', 'x', '', 'x', 'x']
        t.carryover._renamed = dict.fromkeys(t.carryover._videos, '')
        t.carryover._owns = Mock(
            spec=[], side_effect=lambda path: path != 'x/other.mkv'
        )
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=path.partition('/')[0]
        )
        t.carryover._rules = {
            'x/INFO.yaml': rule(kept_entries=['kept.mkv', 'other.mkv']),
            'y/INFO.yaml': None,
        }
        t.carryover.old_infos = {
            folder: Mock(spec=['entries'], entries=f'<{folder}>')
            for folder in ('x', 'y')
        }

        ret = t.carryover._taken_entries

        t.assertEqual(
            ret,
            {
                'x': {'<x> of x/a.mkv', '<x> of x/other.mkv'},
                'y': {'<y> of y/b.mkv'},
            },
        )

    @patch.object(
        Carryover,
        '_other_keys',
        autospec=True,
        return_value=['s01-s02', 's01'],
    )
    def test__unheld_keys(t, other_keys: Mock) -> None:
        t.carryover.kept_files = {'shows/x': ['a', 'b']}

        ret = t.carryover._unheld_keys('shows/x', sentinel.info, ['s01'])

        t.assertEqual(ret, ['s01-s02'])

    @patch(f'{SRC}.key_covers', autospec=True)
    def test__covering_keys(t, key_covers: Mock) -> None:
        key_covers.side_effect = lambda key, item: (
            (key, item)
            in (
                ('s01e01-s01e02', '<New/a.mkv>'),
                ('b.mkv', '<shows/x/b.mkv>'),
                ('c.mkv', '<shows/x/c.mkv>'),
                ('d.mkv', '<New/d.mkv>'),
            )
        )
        t.carryover._videos = [
            'New/a.mkv', 'shows/x/b.mkv', 'shows/x/c.mkv', 'New/d.mkv',
        ]  # fmt: skip
        t.carryover.new_folders = ['shows/x', 'shows/x', 'shows/x', 'shows/y']
        t.carryover._renamed = {'shows/x/b.mkv': 'shows/x/s01/b.mkv'}
        t.carryover._owns = Mock(spec=[], return_value=True)
        t.carryover._new_item = Mock(spec=[], side_effect='<{}>'.format)

        ret = t.carryover._covering_keys(
            'shows/x', ['b.mkv', 'c.mkv', 'd.mkv', 's01e01-s01e02']
        )

        t.assertEqual(ret, ['c.mkv', 's01e01-s01e02'])

        with t.subTest('covers a renamed video that does not own the key'):
            t.carryover._owns.return_value = False
            ret = t.carryover._covering_keys('shows/x', ['b.mkv', 'd.mkv'])
            t.assertEqual(ret, ['b.mkv'])

    def test__new_item(t) -> None:
        t.carryover._placements = {
            path: placement(kind, season=1, episode=2, episode_count=count)
            for path, kind, count in (
                ('New/a.mkv', 'episode', 2),
                ('shows/x/b.mkv', 'episode', 1),
                ('shows/x/c.mkv', 'extra', 1),
            )
        }
        t.carryover._targets = {
            'New/a.mkv': 'shows/x/s01/x.a.mkv',
            'shows/x/b.mkv': 'shows/x/s01/b.mkv',
            'shows/x/c.mkv': 'shows/x/c.mkv',
        }
        t.carryover._sharers = frozenset({'New/a.mkv'})
        for path, item in (
            ('New/a.mkv',
             carryover.InfoItem('x.a.mkv', (1, 2), {}, '', False, 's01', 2,
                                copy=True)),
            ('shows/x/b.mkv',
             carryover.InfoItem('b.mkv', (1, 2), {}, '', False, 's01', 1,
                                moved=True)),
            ('shows/x/c.mkv',
             carryover.InfoItem('c.mkv', None, {}, '', False, '', 1)),
        ):  # fmt: skip
            with t.subTest(path):
                ret = t.carryover._new_item(path)
                t.assertEqual(ret, item)

    @patch(f'{SRC}.InfoText', autospec=True)
    def test__kept_infos(t, info_text_class: Mock) -> None:
        t.carryover._rules = {
            'shows/x/INFO.yaml': rule(action='remove', kept_entries=['a']),
            'shows/x/x.s01e01.mkv': rule(action='remove'),
            'shows/y/INFO.yaml': None,
        }
        t.read_text.return_value = sentinel.text

        ret = t.carryover._kept_infos

        t.assertEqual(ret, {'shows/x': info_text_class.return_value})
        t.read_text.assert_called_once_with('shows/x/INFO.yaml', 1_048_576, 5)
        info_text_class.assert_called_once_with(
            sentinel.text, 'shows/x/INFO.yaml', LINE_WAY
        )

    @patch.object(
        Carryover,
        '_kept_keys',
        autospec=True,
        # The double finds each key that starts with the name of the item.
        side_effect=lambda _, folder, info, item: [
            key
            for key in {**info.entries, **info.crc32}
                if key.startswith(item.name)
        ],
    )  # fmt: skip
    def test__dropped_videos(t, kept_keys: Mock) -> None:
        t.carryover._kept_videos = {
            'shows/x': [
                'shows/x/lost.mkv', 'shows/x/kept.mkv', 'shows/x/bare.mkv',
            ],
        }  # fmt: skip
        t.carryover.kept_files = {
            'shows/x': [
                carryover.InfoItem(f'item of {path}', None, {}, '', False)
                for path in t.carryover._kept_videos['shows/x']
            ],
        }
        old_info = Mock(spec=['entries', 'crc32'], crc32={})
        t.carryover._kept_infos = {}

        with t.subTest('returns the kept videos that no kept entry covers'):
            t.carryover._placements = {
                'shows/x/INFO.yaml': placement('remove')
            }
            old_info.entries = dict.fromkeys(
                ['item of shows/x/lost.mkv', 'item of shows/x/kept.mkv'], ''
            )
            t.carryover.old_infos = {'shows/x': old_info}
            t.carryover._kept_entries = {
                'shows/x': {'item of shows/x/kept.mkv': ''}
            }

            ret = t.carryover._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/lost.mkv'])

        with t.subTest('returns each covered video without kept entries'):
            t.carryover._placements = {
                'shows/x/INFO.yaml': placement('remove')
            }
            old_info.entries = dict.fromkeys(
                ['item of shows/x/lost.mkv', 'item of shows/x/kept.mkv'], ''
            )
            t.carryover.old_infos = {'shows/x': old_info}
            t.carryover._kept_entries = {}

            ret = t.carryover._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/lost.mkv', 'shows/x/kept.mkv'])

        with t.subTest('returns a video that keeps a part of its keys'):
            t.carryover._placements = {
                'shows/x/INFO.yaml': placement('remove')
            }
            old_info.entries = dict.fromkeys(
                ['item of shows/x/bare.mkv 1', 'item of shows/x/bare.mkv 2'],
                '',
            )
            t.carryover.old_infos = {'shows/x': old_info}
            t.carryover._kept_entries = {
                'shows/x': {'item of shows/x/bare.mkv 1': ''}
            }

            ret = t.carryover._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/bare.mkv'])

        with t.subTest('returns a kept video with only a CRC32 value'):
            old_info.entries = {}
            t.carryover._kept_entries = {}
            old_info.crc32 = {'item of shows/x/bare.mkv': ''}

            ret = t.carryover._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/bare.mkv'])

        with t.subTest('returns each kept video whose own key is left out'):
            old_info.crc32 = {}
            t.carryover._placements = {
                'shows/x/INFO.yaml': placement('remove')
            }
            t.carryover.old_infos = {'shows/x': old_info}
            old_info.entries = dict.fromkeys(
                [
                    'item of shows/x/lost.mkv',
                    'item of shows/x/kept.mkv',
                    'range',
                ],
                '',
            )
            t.carryover._kept_entries = {'shows/x': {'range': ''}}

            ret = t.carryover._dropped_videos('shows/x')

            t.assertEqual(ret, ['shows/x/lost.mkv', 'shows/x/kept.mkv'])

        for name, folder, placements in (
            ('reads no old file in a folder without kept videos', 'shows/y',
             {'shows/y/INFO.yaml': placement('remove')}),
            ('reads no old file that the plan keeps', 'shows/x',
             {'shows/x/INFO.yaml': placement('keep')}),
            ('reads no old file in a folder without one', 'shows/x', {}),
        ):  # fmt: skip
            with t.subTest(name):
                t.read_text.reset_mock()
                t.carryover._placements = placements

                ret = t.carryover._dropped_videos(folder)

                t.assertEqual(ret, [])
                t.read_text.assert_not_called()

    @patch.object(Carryover, '_reached_folders', autospec=True)
    def test__id_folders(t, reached_folders: Mock) -> None:
        with t.subTest('takes the folders that each id reaches'):
            t.carryover.old_infos = {
                'shows/x': Mock(spec=['tmdb'], tmdb=8),
                'shows/y': Mock(spec=['tmdb'], tmdb=None),
            }
            t.carryover._collection_folders = frozenset({'movies/c'})

            ret = t.carryover._id_folders

            t.assertIs(ret, reached_folders.return_value)
            reached_folders.assert_called_once_with(
                t.carryover,
                {'shows/x': 'TMDb id 8'},
                'tmdb',
                frozenset({'movies/c'}),
            )

        with t.subTest('raises ValueError on an id of a collection folder'):
            vars(t.carryover).pop('_id_folders', None)
            t.carryover.old_infos = {
                'movies/c\td': Mock(spec=['tmdb'], tmdb=7)
            }
            t.carryover._collection_folders = frozenset({'movies/c\td'})

            with t.assertRaises(ValueError) as caught:
                t.carryover._id_folders

            t.assertEqual(
                str(caught.exception),
                'TMDb id 7 of movies/c\\td/INFO.yaml: a collection folder '
                'holds no id; take the tmdb line out of the old file and its '
                'copy, then scan the drive again',
            )

    def test_held_titles(t) -> None:
        t.carryover._held_folders = {
            'shows/x': {'shows/x', 'shows/z'},
            'shows/y': {'shows/y'},
        }

        ret = t.carryover.held_titles

        t.assertEqual(ret, frozenset({'shows/x', 'shows/y', 'shows/z'}))

    @patch.object(Carryover, '_reached_folders', autospec=True)
    def test__held_folders(t, reached_folders: Mock) -> None:
        with t.subTest('takes the folders that each line reaches'):
            t.carryover.old_infos = {
                'shows/x': Mock(spec=['held_titles'], held_titles=True),
                'shows/y': Mock(spec=['held_titles'], held_titles=False),
            }
            t.carryover._film_folders = frozenset({'movies/f1.2001'})

            ret = t.carryover._held_folders

            t.assertIs(ret, reached_folders.return_value)
            reached_folders.assert_called_once_with(
                t.carryover,
                {'shows/x': 'held_titles'},
                'held_titles',
                frozenset({'movies/f1.2001'}),
            )

        with t.subTest('raises ValueError on the line of a film folder'):
            vars(t.carryover).pop('_held_folders', None)
            t.carryover.old_infos = {
                'movies/f\t1': Mock(spec=['held_titles'], held_titles=True)
            }
            t.carryover._film_folders = frozenset({'movies/f\t1'})

            with t.assertRaises(ValueError) as caught:
                t.carryover._held_folders

            t.assertEqual(
                str(caught.exception),
                'held_titles of movies/f\\t1/INFO.yaml: a film folder holds '
                'no held titles; take the held_titles line out of the old '
                'file and its copy, '
                'then scan the drive again',
            )

    def test__film_folders(t) -> None:
        t.carryover.old_infos = {
            'movies/f1.2001': sentinel.film,
            'shows/x': sentinel.show,
        }
        t.carryover.info_folders = frozenset(
            {'movies/c', 'movies/c/f2.2001', 'shows/y'}
        )

        ret = t.carryover._film_folders

        t.assertEqual(
            ret, frozenset({'movies/f1.2001', 'movies/c', 'movies/c/f2.2001'})
        )

    @patch.object(Carryover, '_owns', autospec=True)
    def test__reached_folders(t, owns: Mock) -> None:
        owns.side_effect = lambda library, path: path != 'shows/x/x.s01e02.mkv'
        facts = {'movies/f1.2001': 'fact 7', 'shows/x': 'fact 8'}
        moves = {
            'movies/f1.2001/f1.2001.mkv': ('movies/f1.2001', 'movies/f1'),
            'shows/x/x.s01e01.mkv': ('shows/x', 'shows/z'),
            'shows/x/x.s01e02.mkv': ('shows/x', 'shows/w'),
            'shows/y/y.s01e01.mkv': ('shows/y', 'shows/v'),
        }
        news = frozenset({'movies/f1', 'shows/z', 'shows/w', 'shows/v'})

        with t.subTest('carries each fact with a video of a folder that goes'):
            t.carryover._retargeted_folders = moves
            t.carryover.info_folders = news
            t.carryover._kept_videos = {}

            ret = t.carryover._reached_folders(facts, 'key', frozenset())

            t.assertEqual(
                ret,
                {
                    'movies/f1.2001': {'movies/f1.2001', 'movies/f1'},
                    'shows/x': {'shows/x', 'shows/z'},
                },
            )

        with t.subTest('keeps each fact in a folder that gets a new file'):
            t.carryover._retargeted_folders = moves
            t.carryover.info_folders = frozenset(
                {'movies/f1.2001', 'movies/f1', 'shows/z'}
            )
            t.carryover._kept_videos = {}

            ret = t.carryover._reached_folders(facts, 'key', frozenset())

            t.assertEqual(
                ret,
                {
                    'movies/f1.2001': {'movies/f1.2001'},
                    'shows/x': {'shows/x', 'shows/z'},
                },
            )

        with t.subTest('keeps each fact in a folder that keeps a video'):
            t.carryover._retargeted_folders = moves
            t.carryover.info_folders = news
            t.carryover._kept_videos = {'shows/x': ['shows/x/x.s01e03.mkv']}

            ret = t.carryover._reached_folders(facts, 'key', frozenset())

            t.assertEqual(
                ret,
                {
                    'movies/f1.2001': {'movies/f1.2001', 'movies/f1'},
                    'shows/x': {'shows/x'},
                },
            )

        with t.subTest('carries no fact to a barred folder'):
            t.carryover._retargeted_folders = {
                'movies/f1.2001/extras/b.mkv': ('movies/f1.2001', 'movies/c'),
            }
            t.carryover.info_folders = frozenset({'movies/c'})
            t.carryover._kept_videos = {}

            ret = t.carryover._reached_folders(
                facts, 'key', frozenset({'movies/c'})
            )

            t.assertEqual(
                ret,
                {'movies/f1.2001': {'movies/f1.2001'}, 'shows/x': {'shows/x'}},
            )

        with t.subTest('raises ValueError on one fact for two new files'):
            t.carryover._retargeted_folders = {
                'shows/x\ty/x.s01e01.mkv': ('shows/x\ty', 'shows/z'),
                'shows/x\ty/x.s01e03.mkv': ('shows/x\ty', 'shows/w\tv'),
            }
            t.carryover.info_folders = frozenset({'shows/z', 'shows/w\tv'})
            t.carryover._kept_videos = {}

            with t.assertRaises(ValueError) as caught:
                t.carryover._reached_folders(
                    {'shows/x\ty': 'fact 8'}, 'key', frozenset()
                )

            t.assertEqual(
                str(caught.exception),
                'fact 8 of shows/x\\ty/INFO.yaml reaches 2 new files: '
                'shows/w\\tv/INFO.yaml, shows/z/INFO.yaml; take the key '
                'line out of the old file and its copy, then scan the drive '
                'again, and give each rule '
                'its key',
            )

    @patch(f'{SRC}.InfoText', autospec=True)
    def test__old_infos(t, info_text_class: Mock) -> None:
        t.carryover._kept_infos = {'shows/k': sentinel.kept}
        t.carryover._placements = {
            'shows/x/INFO.yaml': placement('remove'),
            'shows/k/INFO.yaml': placement('remove'),
            'shows/y/INFO.yaml': placement('keep'),
            'shows/w/INFO.yaml': placement('remove'),
        }
        t.read_text.return_value = sentinel.text

        with t.subTest('reads the old file of each folder that it names'):
            t.carryover._read_folders = frozenset(
                {'shows/x', 'shows/k', 'shows/y', 'shows/z'}
            )

            ret = t.carryover.old_infos

            t.assertEqual(
                ret,
                {
                    'shows/k': sentinel.kept,
                    'shows/x': info_text_class.return_value,
                },
            )
            t.read_text.assert_called_once_with(
                'shows/x/INFO.yaml', 1_048_576, 5
            )
            info_text_class.assert_called_once_with(
                sentinel.text, 'shows/x/INFO.yaml', LINE_WAY
            )

        with t.subTest('reads no file with a keep row or kept entries'):
            vars(t.carryover).pop('old_infos', None)
            t.read_text.reset_mock()
            info_text_class.reset_mock()
            t.carryover._read_folders = frozenset(
                {'shows/w', 'shows/y', 'shows/k'}
            )

            ret = t.carryover.old_infos

            t.assertEqual(
                ret,
                {
                    'shows/k': sentinel.kept,
                    'shows/w': info_text_class.return_value,
                },
            )
            t.read_text.assert_called_once_with(
                'shows/w/INFO.yaml', 1_048_576, 6
            )
            info_text_class.assert_called_once_with(
                sentinel.text, 'shows/w/INFO.yaml', LINE_WAY
            )

    @patch(f'{SRC}.InfoText', autospec=True)
    def test__old_info(t, info_text_class: Mock) -> None:
        with t.subTest('reads the copy with the limit'):
            t.read_text.return_value = sentinel.text

            ret = t.carryover._old_info('shows/x/INFO.yaml')

            t.assertEqual(ret, info_text_class.return_value)
            t.read_text.assert_called_once_with(
                'shows/x/INFO.yaml', 1_048_576, 5
            )
            info_text_class.assert_called_once_with(
                sentinel.text, 'shows/x/INFO.yaml', LINE_WAY
            )
            ret.refuse_wide_numbers.assert_called_once_with()
            ret.refuse_twin_keys.assert_called_once_with()

        with t.subTest('stops at a copy over the limit'):
            t.read_text.side_effect = carryover.LimitError('text copy over')

            with t.assertRaises(ValueError) as caught:
                t.carryover._old_info('shows/x/INFO.yaml')

            t.assertEqual(
                str(caught.exception),
                'old INFO.yaml over 1048576 bytes: shows/x/INFO.yaml; shorten '
                'the old file and its copy under the limit, '
                'then scan the drive again',
            )

        with t.subTest('stops without a copy'):
            t.read_text.side_effect = FileNotFoundError(2, 'No such file')

            with t.assertRaises(ValueError) as caught:
                t.carryover._old_info('shows/x/INFO.yaml')

            t.assertEqual(
                str(caught.exception),
                'no file shows/x/INFO.yaml, or no text copy of it: copy the '
                'file from the '
                'drive to that path below the folder of --texts, or scan '
                'the drive again when it does not hold the file',
            )

        with t.subTest('stops at an empty copy'):
            t.read_text.side_effect = None
            t.read_text.return_value = ''

            with t.assertRaises(ValueError) as caught:
                t.carryover._old_info('shows/x/INFO.yaml')

            t.assertEqual(
                str(caught.exception),
                'empty file shows/x/INFO.yaml, or empty text copy of it: '
                'copy the file from '
                'the drive again, or remove an empty file from the drive and '
                'scan the drive again',
            )

        with t.subTest('keeps the text of another read error'):
            t.read_text.side_effect = ValueError('path leaves the copies: x')

            with t.assertRaises(ValueError) as caught:
                t.carryover._old_info('shows/x/INFO.yaml')

            t.assertEqual(str(caught.exception), 'path leaves the copies: x')

    def test__read_folders(t) -> None:
        t.carryover.info_folders = frozenset({'shows/x', 'shows/k'})
        t.carryover._left_folders = ['shows/w', 'shows/w']
        t.carryover._kept_videos = {'shows/v': ['shows/v/v.s01e01.mkv']}

        ret = t.carryover._read_folders

        t.assertEqual(
            ret, frozenset({'shows/x', 'shows/k', 'shows/w', 'shows/v'})
        )

    def test__new_folders(t) -> None:
        t.carryover._targets = {
            'a.mkv': 'shows/x/x.s01e01.mkv',
            'b.mkv': 'movies/f1/f1.mkv',
            'c.mkv': '_removed/staging/c.mkv',
        }
        t.carryover._videos = ['a.mkv', 'b.mkv', 'c.mkv']

        ret = t.carryover.new_folders

        t.assertEqual(ret, ['shows/x', 'movies/f1', ''])

    def test__left_folders(t) -> None:
        t.carryover._retargeted_folders = {
            'shows/x/x.s01e01.mkv': ('shows/x', 'shows/y'),
            'shows/z/z.s01e01.mkv': ('shows/z', 'shows/z'),
            'movies/f1.2001/f1.2001.en.srt': ('movies/f1.2001', 'movies/f1'),
        }

        ret = t.carryover._left_folders

        t.assertEqual(ret, ['shows/x', 'movies/f1.2001'])

    def test__retargeted_folders(t) -> None:
        t.carryover._renamed = {
            'shows/x/x.s01e01.mkv': 'shows/y/y.s01e01.mkv',
        }
        t.carryover._reflowed = {
            'movies/f1.2001/f1.2001.en.srt': 'movies/f1/f1.en.srt',
        }

        ret = t.carryover._retargeted_folders

        t.assertEqual(
            ret,
            {
                'shows/x/x.s01e01.mkv': ('shows/x', 'shows/y'),
                'movies/f1.2001/f1.2001.en.srt': (
                    'movies/f1.2001',
                    'movies/f1',
                ),
            },
        )

    def test__collection_folders(t) -> None:
        t.carryover._tree = Mock(
            spec=['collections'], collections=frozenset({'c', 'd'})
        )

        ret = t.carryover._collection_folders

        t.assertEqual(ret, frozenset({'movies/c', 'movies/d'}))

    def test__info_folders(t) -> None:
        t.carryover._video_folders = frozenset({'shows/x', 'movies/f1'})
        t.carryover._kept_infos = {'shows/k': {}, 'shows/e': {}}
        t.carryover._kept_videos = {
            'shows/k': ['shows/k/k.s01e01.mkv'],
            'shows/v': ['shows/v/v.s01e01.mkv'],
        }

        ret = t.carryover.info_folders

        t.assertEqual(ret, frozenset({'shows/x', 'movies/f1', 'shows/k'}))

    @patch.object(Carryover, '_twin_keys', new_callable=PropertyMock)
    @patch(f'{SRC}.rekeyed', autospec=True)
    def test__carried_entries(
        t, rekeyed: Mock, _twin_keys: PropertyMock
    ) -> None:
        rekeyed.side_effect = lambda entry, key: f'{entry} as {key}'
        _twin_keys.return_value = []

        with t.subTest('raises ValueError for a kept name of the new folder'):
            t.carryover._kept_entries = {
                'movies/m': {'m.mkv': 'carried'},
                'movies/n': {'n.mkv': 'kept'},
            }
            t.carryover.carried = {'movies/m/m.mkv': 'movies/n/n.mkv'}

            with t.assertRaises(ValueError) as caught:
                t.carryover.carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: n.mkv; '
                'folder movies/n: key n.mkv',
            )

        with t.subTest('raises ValueError for a kept name that moves on'):
            t.carryover.carried = {
                'movies/n/n.mkv': 'movies/o/o.mkv',
                'movies/m/m.mkv': 'movies/n/n.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: n.mkv; '
                'folder movies/n: key n.mkv',
            )

        with t.subTest('raises ValueError for two entries of one new name'):
            t.carryover._kept_entries = {
                'movies/m': {'m.mkv': 'first carried'},
                'movies/n': {'n.mkv': 'second carried'},
            }
            t.carryover.carried = {
                'movies/m/m.mkv': 'movies/o/o.mkv',
                'movies/n/n.mkv': 'movies/o/o.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: o.mkv; '
                'folder movies/o: key o.mkv',
            )

        with t.subTest('raises ValueError for kept names of two new folders'):
            t.carryover._kept_entries = {
                'movies/m': {'m.mkv': 'carried'},
                'movies/n': {'n.mkv': 'kept', 'r.mkv': 'kept'},
                'movies/p': {'p.mkv': 'carried'},
                'movies/q': {'q.mkv': 'kept'},
                'movies/r': {'r.mkv': 'carried'},
            }
            t.carryover.carried = {
                'movies/p/p.mkv': 'movies/q/q.mkv',
                'movies/m/m.mkv': 'movies/n/n.mkv',
                'movies/r/r.mkv': 'movies/n/r.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: q.mkv, n.mkv, r.mkv; '
                'folder movies/n: key n.mkv, r.mkv; '
                'folder movies/q: key q.mkv',
            )

        with t.subTest('names the library folder of a season folder'):
            t.carryover._kept_entries = {
                'shows/y': {'y.mkv': 'carried'},
                'shows/x': {'x.s01e01.mkv': 'kept'},
            }
            t.carryover.carried = {'shows/y/y.mkv': 'shows/x/s01/x.s01e01.mkv'}

            with t.assertRaises(ValueError) as caught:
                t.carryover.carried_entries

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e01.mkv; '
                'folder shows/x: key x.s01e01.mkv',
            )

        with t.subTest('raises ValueError for two kept keys of one new name'):
            _twin_keys.return_value = [('shows/x\ty', 'a\t.mkv', 'b\t.mkv')]
            t.carryover._kept_entries = {}
            t.carryover.carried = {}

            with t.assertRaises(ValueError) as caught:
                t.carryover.carried_entries

            t.assertEqual(
                str(caught.exception),
                '2 kept entries take the key b\\t.mkv in shows/x\\ty/INFO.yaml: '
                'a\\t.mkv, which the plan renames, and b\\t.mkv; give the '
                'renamed video another name by its rule, or take b\\t.mkv out '
                'of kept_entries and out of the old file and its copy, then '
                'scan the drive again',
            )

        t.carryover.__dict__.pop('carried_entries', None)
        _twin_keys.return_value = []
        t.carryover._kept_entries = {
            'movies/m': {'m.mkv': 'carried', 'kept.mkv': 'kept'},
            'shows/x': {'s01e01-s01e02': 'range', 'x.s01e03.mkv': 'episode'},
        }
        t.carryover.carried = {
            'movies/m/m.mkv': 'movies/m/m.en.mkv',
            'shows/x/s01/x.s01e03.mkv': 'shows/y/s01/y.s01e03.title.mkv',
        }

        ret = t.carryover.carried_entries

        t.assertEqual(
            ret,
            {
                'movies/m': {
                    'm.mkv': 'carried as m.en.mkv',
                    'kept.mkv': 'kept',
                },
                'shows/x': {'s01e01-s01e02': 'range'},
                'shows/y': {
                    'y.s01e03.title.mkv': 'episode as y.s01e03.title.mkv',
                },
            },
        )
        t.assertEqual(
            t.carryover._kept_entries['movies/m']['m.mkv'], 'carried'
        )

    def test__kept_crc32(t) -> None:
        values = {'x.s01e01.mkv': '0000000A', 'kept.mkv': '0000000D'}
        t.carryover._old_crc32 = {'shows/x': dict(values)}
        t.carryover._staying_crc32 = {'shows/x': dict(values)}
        t.carryover._moved_crc32 = {}
        t.carryover._renamed = {}
        t.carryover._reflowed = {}
        t.carryover._outside_without_crc32 = []
        t.carryover._covering_codes = []

        ret = t.carryover.kept_crc32

        t.assertEqual(ret, {'shows/x': values})

        with t.subTest('adds the value of a moved video under its new name'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._moved_crc32 = {
                'shows/x': {'x.s02e01.title.mkv': ('0000000B', sentinel.date)},
                'shows/y': {'y.s01e01.mkv': ('0000000E', sentinel.date)},
            }

            ret = t.carryover.kept_crc32

            t.assertEqual(
                ret,
                {
                    'shows/x': {
                        'x.s01e01.mkv': '0000000A',
                        'kept.mkv': '0000000D',
                        'x.s02e01.title.mkv': '0000000B',
                    },
                    'shows/y': {'y.s01e01.mkv': '0000000E'},
                },
            )
            t.assertEqual(t.carryover._staying_crc32, {'shows/x': values})

        with t.subTest('gives a value its key of the new file'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._staying_crc32 = {'shows/x': {'<new key>': '0000000A'}}
            t.carryover._moved_crc32 = {}

            ret = t.carryover.kept_crc32

            t.assertEqual(ret, {'shows/x': {'<new key>': '0000000A'}})

        with t.subTest('raises ValueError for a kept name of the new folder'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._renamed = {'shows/y/y.mkv': 'shows/x/x.s01e01.mkv'}

            with t.assertRaises(ValueError) as caught:
                t.carryover.kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e01.mkv; '
                f'folder shows/x: crc32 x.s01e01.mkv{CRC32_WAY}',
            )

        with t.subTest('raises ValueError for kept names of two folders'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._old_crc32 = {
                'movies/m': {'m.mkv': '0000000F'},
                'shows/x': {
                    'x.s01e01.mkv': '0000000A',
                    'x.s01e02.mkv': '0000000B',
                },
            }
            t.carryover._renamed = {
                'shows/y/y.mkv': 'shows/x/x.s01e01.mkv',
                'movies/n/n.mkv': 'movies/m/m.mkv',
                'shows/z/z.mkv': 'shows/x/x.s01e02.mkv',
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e01.mkv, m.mkv, '
                'x.s01e02.mkv; folder movies/m: crc32 m.mkv; '
                f'folder shows/x: crc32 x.s01e01.mkv, x.s01e02.mkv{CRC32_WAY}',
            )

        with t.subTest('names the library folder of a season folder'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._old_crc32 = {'shows/y': {'y.s01e02.mkv': '0000000C'}}
            t.carryover._renamed = {
                'shows/y/Show.Y.S01E02.mkv': 'shows/y/s01/y.s01e02.mkv'
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: y.s01e02.mkv; '
                f'folder shows/y: crc32 y.s01e02.mkv{CRC32_WAY}',
            )

        with t.subTest('raises ValueError for a renamed kept video'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._old_crc32 = {'shows/x': {'x.s01e001.mkv': '0000000C'}}
            t.carryover._renamed = {}
            t.carryover._reflowed = {
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv'
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e001.mkv; '
                f'folder shows/x: crc32 x.s01e001.mkv{CRC32_WAY}',
            )

        with t.subTest('raises ValueError for the name of an outside video'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._old_crc32 = {'movies/m': {'m.mkv': '0000000F'}}
            t.carryover._reflowed = {}
            t.carryover._outside_without_crc32 = [
                'movies/m/m.mkv',
                'movies/m/m.new.mkv',
            ]

            with t.assertRaises(ValueError) as caught:
                t.carryover.kept_crc32

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: m.mkv; '
                f'folder movies/m: crc32 m.mkv{CRC32_WAY}',
            )

        with t.subTest('raises ValueError for the codes of new videos'):
            t.carryover.__dict__.pop('kept_crc32', None)
            t.carryover._outside_without_crc32 = []
            t.carryover._covering_codes = [
                ('shows/x', 'x.s01e02.mkv', 's01e02'),
                ('shows/x', 'x.s01e02.uncut.mkv', 's01e02'),
            ]

            with t.assertRaises(ValueError) as caught:
                t.carryover.kept_crc32

            t.assertIn(
                'kept entries cover new files: x.s01e02.mkv, '
                'x.s01e02.uncut.mkv; folder shows/x: crc32 s01e02',
                str(caught.exception),
            )

    def test__covering_codes(t) -> None:
        t.carryover._new_codes = [
            ('shows/x', 'x.s01e02.mkv', 's01e02'),
            ('shows/x', 'x.s01e03.mkv', 's01e03'),
            ('shows/y', 'y.s01e03.mkv', 's01e03'),
        ]
        t.carryover._answered_codes = {('shows/x', 's01e03'): '<kept>'}

        ret = t.carryover._covering_codes

        t.assertEqual(
            ret,
            [
                ('shows/x', 'x.s01e02.mkv', 's01e02'),
                ('shows/y', 'y.s01e03.mkv', 's01e03'),
            ],
        )

    def test__staying_crc32(t) -> None:
        t.carryover._old_crc32 = {
            'shows/x': {'s01e02': '0000000A', 's01e03': '0000000B'},
            'shows/y': {'s01e02': '0000000C'},
        }
        t.carryover._answered_codes = {('shows/x', 's01e02'): '<kept>'}

        ret = t.carryover._staying_crc32

        t.assertEqual(
            ret,
            {
                'shows/x': {'<kept>': '0000000A', 's01e03': '0000000B'},
                'shows/y': {'s01e02': '0000000C'},
            },
        )

    @patch(
        f'{SRC}.code_key',
        autospec=True,
        side_effect=lambda keys, codes: keys[0] if codes == [(1, 2)] else None,
    )
    @patch.object(Carryover, '_readings', autospec=True)
    @patch.object(Carryover, '_later_code', autospec=True)
    def test__new_codes(
        t, later_code: Mock, readings: Mock, code_key: Mock
    ) -> None:
        same, other = [(1, 2)], [(1, 5)]
        code = ('shows/x', 's01e02')
        new = [('shows/x', 'x.s01e02.mkv', 's01e02')]
        for name, path, found, named, expected in (
            ('a video from outside', 'in/a.mkv', code, same, new),
            ('a video of another folder', 'shows/y/a.mkv', code, same, new),
            ('a video of another old number', 'shows/x/a.mkv', code, other,
             new),
            ('a video of the code', 'shows/x/s01/a.mkv', code, same, []),
            ('a video without a code', 'in/a.mkv', None, same, []),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover.__dict__.pop('_new_codes', None)
                later_code.return_value = found
                # The rule number does not count.
                readings.return_value = named, same
                t.carryover._videos = [path]
                t.carryover._targets = {path: 'shows/x/s01/x.s01e02.mkv'}

                ret = t.carryover._new_codes

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.key_owner', autospec=True)
    @patch.object(Carryover, '_code_videos', autospec=True)
    def test__answered_codes(t, code_videos: Mock, key_owner: Mock) -> None:
        kept, name = 'shows/x/s01/kept.mkv', 'kept.new.mkv'
        new = f'shows/x/s01/{name}'
        old = {'s01e02': '0000000A'}
        stays = {'shows/x': [kept]}
        answered = {('shows/x', 's01e02'): name}
        t.carryover._new_codes = [('shows/x', '<new name>', 's01e02')]
        t.carryover._targets = {kept: new}

        def owner_of(paths: Collection[str], folder: str, key: str) -> str:
            t.assertEqual(([*paths], folder, key), ([new], 'shows/x', name))
            return owner

        key_owner.side_effect = owner_of
        for case, videos, kept_videos, values, owner, expected in (
            ('the only video of the code', [kept], stays, old, new, answered),
            ('no video of the code', [], stays, old, new, {}),
            ('2 videos of the code', [kept, 'b.mkv'], stays, old, new, {}),
            ('a video that the plan places', [kept], {}, old, new, {}),
            ('a value under the new name', [kept], stays,
             old | {name: '0000000B'}, new, {}),
            ('2 files of the new name', [kept], stays, old, '', {}),
            ('another file owns the new name', [kept], stays, old,
             f'shows/x/{name}', {}),
        ):  # fmt: skip
            with t.subTest(case):
                t.carryover.__dict__.pop('_answered_codes', None)
                code_videos.reset_mock()
                code_videos.return_value = videos
                t.carryover._kept_videos = kept_videos
                t.carryover._kept_infos = {
                    'shows/x': Mock(spec=['crc32'], crc32=values)
                }

                ret = t.carryover._answered_codes

                t.assertEqual(ret, expected)
                code_videos.assert_called_once_with(
                    t.carryover, 'shows/x', 's01e02', values
                )

    @patch(f'{SRC}.code_key', autospec=True)
    @patch(f'{SRC}.episode_codes', autospec=True, return_value=sentinel.new)
    def test__later_code(t, episode_codes: Mock, code_key: Mock) -> None:
        old = {'s01e02': '0000000A'}
        name = 'x.s01e02.mkv'
        moved = {'shows/x': {name: ('0000000B', '')}}
        code = ('shows/x', 's01e02')
        episode = placement('episode')
        t.carryover._placements = {'in/a.mkv': episode}
        t.carryover._targets = {'in/a.mkv': f'shows/x/s01/{name}'}
        for case, key, values, moves, value, expected in (
            ('a new episode', 's01e02', old, {}, '', code),
            ('no key', None, old, {}, '', None),
            ('a value of its name', 's01e02', old, {}, '0000000C', None),
            ('a moved value', 's01e02', old, moved, '', None),
            ('an old value of its new name', 's01e02',
             old | {name: '0000000D'}, {}, '', None),
        ):  # fmt: skip
            with t.subTest(case):
                code_key.reset_mock()
                code_key.return_value = key
                t.carryover._old_crc32 = {'shows/x': values}
                t.carryover._moved_crc32 = moves
                facts = Mock(spec=['value'], value=value)
                t.carryover.video_crc32 = {'in/a.mkv': facts}

                ret = t.carryover._later_code('in/a.mkv')

                t.assertEqual(ret, expected)
                code_key.assert_called_once_with(values, sentinel.new)
                episode_codes.assert_called_with(episode)

        with t.subTest('a new extra'):
            t.carryover._placements = {'in/a.mkv': placement('extra')}
            t.carryover._old_crc32 = {'shows/x': old}

            ret = t.carryover._later_code('in/a.mkv')

            t.assertIsNone(ret)

    @patch.object(Carryover, '_owns', autospec=True, return_value=False)
    def test__old_crc32(t, owns: Mock) -> None:
        with t.subTest('drops the value of each file that the plan drops'):
            crc32 = {
                'x.s01e01.mkv': '0000000A',
                'x.s02e01.mkv': '0000000B',
                'x.clip.mkv': '0000000C',
                'kept.mkv': '0000000D',
            }
            t.carryover._kept_infos = {
                'shows/x': Mock(spec=['crc32'], crc32=crc32)
            }
            t.carryover._placements = {
                'shows/x/x.s02e01.mkv': placement('remove'),
                'shows/x/extras/x.clip.mkv': placement('remove'),
                'shows/y/x.s01e01.mkv': placement('remove'),
                'shows/xy/x.s01e01.mkv': placement('remove'),
                'shows/x/kept.mkv': placement('keep'),
            }
            t.carryover._kept_paths = frozenset({'shows/x/kept.mkv'})
            t.carryover._reflowed = {}

            ret = t.carryover._old_crc32

            t.assertEqual(
                ret,
                {
                    'shows/x': {
                        'x.s01e01.mkv': '0000000A',
                        'kept.mkv': '0000000D',
                    },
                },
            )

        for name, owner, expected in (
            ('keeps the value of a kept file when a namesake leaves',
             False, {'x.s01e02.mkv': '0000000E'}),
            ('drops the value of a namesake that owns the file name',
             True, {}),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover.__dict__.pop('_old_crc32', None)
                crc32 = {'x.s01e02.mkv': '0000000E'}
                t.carryover._kept_infos = {
                    'shows/x': Mock(spec=['crc32'], crc32=crc32)
                }
                t.carryover._placements = {
                    'shows/x/x.s01e02.mkv': placement('keep'),
                    'shows/x/extras/x.s01e02.mkv': placement('remove'),
                }
                t.carryover._kept_paths = frozenset({'shows/x/x.s01e02.mkv'})
                t.carryover._reflowed = {}
                owns.reset_mock()
                owns.return_value = owner

                ret = t.carryover._old_crc32

                t.assertEqual(ret, {'shows/x': expected})
                owns.assert_called_once_with(
                    t.carryover, 'shows/x/extras/x.s01e02.mkv'
                )

        with t.subTest('drops the value of a renamed kept video'):
            t.carryover.__dict__.pop('_old_crc32', None)
            crc32 = {'x.s01e99.d.mkv': '0000000E'}
            t.carryover._kept_infos = {
                'shows/x': Mock(spec=['crc32'], crc32=crc32)
            }
            t.carryover._placements = {
                'shows/x/s01/x.s01e99.d.mkv': placement('keep'),
            }
            t.carryover._kept_paths = frozenset({'shows/x/s01/x.s01e99.d.mkv'})
            t.carryover._reflowed = {
                'shows/x/s01/x.s01e99.d.mkv': 'shows/x/s01/x.s01e099.d.mkv'
            }
            owns.reset_mock()
            owns.return_value = True

            ret = t.carryover._old_crc32

            t.assertEqual(ret, {'shows/x': {}})
            owns.assert_called_once_with(
                t.carryover, 'shows/x/s01/x.s01e99.d.mkv'
            )

        with t.subTest('drops the value that a placed video takes'):
            t.carryover.__dict__.pop('_old_crc32', None)
            crc32 = {'s01e01': '0000000A', 's01e02': '0000000B'}
            t.carryover._kept_infos = {
                'shows/x': Mock(spec=['crc32'], crc32=crc32)
            }
            t.carryover._placements = {}
            t.carryover._videos = ['shows/x/a.mkv', 'shows/y/b.mkv']
            t.carryover._crc32_key = Mock(
                spec=[],
                side_effect=lambda path, _: {'shows/x/a.mkv': 's01e01'}[path],
            )

            ret = t.carryover._old_crc32

            t.assertEqual(ret, {'shows/x': {'s01e02': '0000000B'}})

    @patch.object(
        Carryover,
        '_old_date',
        autospec=True,
        return_value='2001-01-01',
    )
    @patch.object(
        Carryover,
        '_crc32_key',
        autospec=True,
        side_effect=lambda _, path, info: min(info.crc32),
    )
    def test__moved_crc32(t, crc32_key: Mock, old_date: Mock) -> None:
        t.carryover._kept_infos = {
            'movies/m': Mock(
                spec=['crc32', 'verified_on'],
                crc32={'m.mkv': '0000000A'},
                verified_on='2001-02-03',
            ),
            'shows/x': Mock(
                spec=['crc32', 'verified_on'],
                crc32={'s01e01': '0000000B'},
                verified_on='2002-03-04',
            ),
        }
        t.carryover._reflowed = {}

        with t.subTest('returns the old value and date in the new folder'):
            t.carryover._renamed = {
                'movies/m/m.mkv': 'movies/m/m.en.mkv',
                'shows/x/s01/x.s01e01.mkv': 'shows/y/s01/y.s01e01.mkv',
            }

            ret = t.carryover._moved_crc32

            t.assertEqual(
                ret,
                {
                    'movies/m': {'m.en.mkv': ('0000000A', '2001-01-01')},
                    'shows/y': {'y.s01e01.mkv': ('0000000B', '2001-01-01')},
                },
            )
            t.assertCountEqual(
                old_date.mock_calls,
                [
                    call(
                        t.carryover,
                        'movies/m/m.mkv',
                        t.carryover._kept_infos['movies/m'],
                    ),
                    call(
                        t.carryover,
                        'shows/x/s01/x.s01e01.mkv',
                        t.carryover._kept_infos['shows/x'],
                    ),
                ],
            )

        with t.subTest('leaves out a video without a key'):
            t.carryover.__dict__.pop('_moved_crc32', None)
            crc32_key.side_effect = None
            crc32_key.return_value = None
            t.carryover._renamed = {
                'movies/m/other.mkv': 'movies/m/other.en.mkv'
            }

            ret = t.carryover._moved_crc32

            t.assertEqual(ret, {})

        with t.subTest('leaves out a video of a folder without an old file'):
            t.carryover.__dict__.pop('_moved_crc32', None)
            t.carryover._renamed = {
                'shows/y/y.s01e01.mkv': 'shows/y/y.s01e01.a.mkv'
            }

            ret = t.carryover._moved_crc32

            t.assertEqual(ret, {})

        with t.subTest('moves the value of a renamed kept video'):
            t.carryover.__dict__.pop('_moved_crc32', None)
            crc32_key.reset_mock()
            crc32_key.return_value = 's01e01'
            t.carryover._renamed = {}
            t.carryover._reflowed = {
                'shows/x/s01/x.s01e01.mkv': 'shows/x/s01/x.s01e001.mkv'
            }

            ret = t.carryover._moved_crc32

            t.assertEqual(
                ret,
                {'shows/x': {'x.s01e001.mkv': ('0000000B', '2001-01-01')}},
            )
            crc32_key.assert_called_once_with(
                t.carryover,
                'shows/x/s01/x.s01e01.mkv',
                t.carryover._kept_infos['shows/x'],
            )

    @patch.object(Carryover, '_takes_alone', autospec=True)
    @patch.object(Carryover, '_code_key', autospec=True)
    @patch.object(Carryover, '_has_own_key', autospec=True)
    def test__crc32_key(
        t, has_own_key: Mock, code_key: Mock, takes_alone: Mock
    ) -> None:
        info = Mock(spec=['crc32'], crc32={'a.mkv': '', 's01e01': ''})
        t.carryover._kept_entries = {}

        with t.subTest('takes the name that the file owns'):
            has_own_key.return_value = True

            ret = t.carryover._crc32_key('shows/x/a.mkv', info)

            t.assertEqual(ret, 'a.mkv')
            has_own_key.assert_called_once_with(
                t.carryover, 'shows/x/a.mkv', info.crc32
            )

        with t.subTest('takes the code key that it answers alone'):
            has_own_key.reset_mock()
            has_own_key.return_value = False
            code_key.return_value = 's01e01'
            takes_alone.return_value = True

            ret = t.carryover._crc32_key('shows/x/a.mkv', info)

            t.assertEqual(ret, 's01e01')
            code_key.assert_called_once_with(
                t.carryover, 'shows/x/a.mkv', info.crc32
            )
            takes_alone.assert_called_once_with(
                t.carryover, 'shows/x/a.mkv', 's01e01', info.crc32
            )

        with t.subTest('takes no code key that the folder keeps'):
            t.carryover._kept_entries = {'shows/x': {'s01e01': ''}}

            ret = t.carryover._crc32_key('shows/x/a.mkv', info)

            t.assertIsNone(ret)

        with t.subTest('takes no code key that it does not take alone'):
            t.carryover._kept_entries = {}
            takes_alone.reset_mock()
            takes_alone.return_value = False

            ret = t.carryover._crc32_key('shows/x/a.mkv', info)

            t.assertIsNone(ret)

        with t.subTest('takes no key without a code key'):
            code_key.reset_mock()
            code_key.return_value = None

            ret = t.carryover._crc32_key('shows/x/a.mkv', info)

            t.assertIsNone(ret)

    def test_lost_keys(t) -> None:
        t.carryover._open_keys = [('x', 's01e01'), ('x', 's01'), ('y', 's01')]
        t.carryover._refusals = {('x', 's01'): ['x/a.mkv']}

        ret = t.carryover.lost_keys

        t.assertEqual(ret, [('x', 's01e01'), ('y', 's01')])

    @patch.object(
        Carryover,
        '_lacks_value',
        autospec=True,
        side_effect=lambda _, path, folder, key: path == f'{folder}/{key}',
    )
    def test_refused_keys(t, lacks_value: Mock) -> None:
        t.carryover._refusals = {
            ('x', 's01e01'): ['x/given', 'x/s01e01'],
            ('x', 's01'): ['x/given'],
        }

        ret = t.carryover.refused_keys

        t.assertEqual(ret, {('x', 's01e01'): ['x/s01e01']})

    @patch.object(Carryover, 'given_by', autospec=True)
    def test__lacks_value(t, given_by: Mock) -> None:
        entry = {'s01': {'source': 'x', 'group': '', 'video': 'x'}}
        value, both = {'s01': '0000000A'}, ('source', 'video')
        for name, attributes, crc32, kept, given, expected in (
            ('an input gives each value', entry, {}, {}, both, False),
            ('no input gives 1 value', entry, {}, {}, ('source',), True),
            ('a CRC32 value beside given values', entry, value, {}, both,
             True),
            ('a CRC32 value alone', {}, value, {}, (), True),
            ('a CRC32 value that the folder keeps', entry, value, value,
             both, False),
        ):  # fmt: skip
            with t.subTest(name):
                info = Mock(
                    spec=['attributes', 'crc32'],
                    attributes=attributes,
                    crc32=crc32,
                )
                t.carryover.old_infos = {'x': info}
                t.carryover._old_crc32 = {'x': kept}
                given_by.return_value = dict.fromkeys(given, 'rule')

                ret = t.carryover._lacks_value('x/a.mkv', 'x', 's01')

                t.assertIs(ret, expected)

        given_by.assert_called_with(t.carryover, 'x/a.mkv')

    @patch.object(
        Carryover,
        '_unkept_values',
        autospec=True,
        return_value=(['s01e01', 's01-s02', 'own'], ['s01e01', 's01e02']),
    )
    @patch.object(
        Carryover,
        '_placed_videos',
        autospec=True,
        return_value=['a', 'b', 'c', 'own'],
    )
    @patch.object(
        Carryover,
        '_taken_key',
        autospec=True,
        side_effect=lambda _, path, keys: 'own' if path == 'own' else None,
    )
    @patch.object(
        Carryover,
        '_held_key',
        autospec=True,
        side_effect=lambda _, path, keys: {
            ('a', 'entries'): 's01e01',
            ('a', 'crc32'): 's01e01',
            ('b', 'entries'): 's01e01',
            ('b', 'crc32'): 's01e02',
            ('c', 'entries'): 'kept',
            ('own', 'entries'): 'own',
        }.get((path, keys)),
    )
    def test__refusals(
        t,
        held_key: Mock,
        taken_key: Mock,
        placed_videos: Mock,
        unkept_values: Mock,
    ) -> None:
        info = Mock(
            spec=['entries', 'crc32'], entries='entries', crc32='crc32'
        )
        t.carryover.old_infos = {'x': info}

        ret = t.carryover._refusals

        t.assertEqual(
            ret, {('x', 's01e01'): ['a', 'b'], ('x', 's01e02'): ['b']}
        )
        placed_videos.assert_called_once_with(t.carryover, 'x')
        unkept_values.assert_called_once_with(t.carryover, 'x', info)

    @patch.object(
        Carryover,
        '_removed_keys',
        autospec=True,
        return_value=frozenset({'s01e04'}),
    )
    @patch.object(
        Carryover,
        '_unkept_values',
        autospec=True,
        return_value=(
            ['s01e01', 's01', 's02', 's01e04'],
            ['s01e01', 's02', 'b.mkv', 's01e04'],
        ),
    )
    @patch.object(
        Carryover, '_placed_videos', autospec=True, return_value=['x/a.mkv']
    )
    @patch.object(
        Carryover,
        '_crc32_key',
        autospec=True,
        side_effect=lambda _, path, info: {
            'x/a.mkv': 's01e01',
            'x/b.mkv': 'b.mkv',
        }[path],
    )
    def test__open_keys(
        t,
        crc32_key: Mock,
        placed_videos: Mock,
        unkept_values: Mock,
        removed_keys: Mock,
    ) -> None:
        info = Mock(spec=[])
        t.carryover.old_infos = {'x': info}
        t.carryover._taken_entries = {'x': {'s01'}}
        t.carryover._reflowed = {'x/b.mkv': 'x/new.mkv', 'y/c.mkv': 'y/d.mkv'}
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=path.partition('/')[0]
        )
        for name, kept, expected in (
            ('names each key 1 time', {}, ['s01e01', 's02', 'b.mkv']),
            ('leaves out the value of a renamed kept file', {'x': info},
             ['s01e01', 's02']),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover.__dict__.pop('_open_keys', None)
                t.carryover._kept_infos = kept

                ret = t.carryover._open_keys

                t.assertEqual(ret, [('x', key) for key in expected])
        placed_videos.assert_called_with(t.carryover, 'x')
        unkept_values.assert_called_with(t.carryover, 'x', info)
        removed_keys.assert_called_with(t.carryover, 'x', info)
        crc32_key.assert_any_call(t.carryover, 'x/b.mkv', info)

    @patch.object(
        Carryover,
        '_old_items',
        autospec=True,
        side_effect=lambda _, path: [path, f'{path} by rule'],
    )
    @patch(f'{SRC}.naming_keys', autospec=True)
    def test__removed_keys(t, naming_keys: Mock, old_items: Mock) -> None:
        named = {
            'x/gone.mkv': ('s01e01', 'S01E01', 's01e02', 's01e03', 's01'),
            'x/gone.mkv by rule': (),
            'x/kept.mkv': ('s01e02',),
            'x/kept.mkv by rule': (),
            'x/placed.mkv': ('s01',),
            'x/placed.mkv by rule': ('s01e03',),
        }
        naming_keys.side_effect = lambda keys, item: [
            key
            for key in keys
                if key in named[item]
        ]  # fmt: skip
        info = Mock(
            spec=['entries', 'crc32'],
            entries={'s01e01': '', 's01e02': '', 's01e09': ''},
            crc32={'S01E01': '', 's01e03': '', 's01': ''},
        )
        t.carryover._placements = {
            'x/gone.mkv': placement('remove'),
            'x/gone.srt': placement('remove', extension='srt'),
            'x/kept.mkv': placement('keep'),
            'x/placed.mkv': placement('episode'),
            'y/gone.mkv': placement('remove'),
        }
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=path.partition('/')[0]
        )

        ret = t.carryover._removed_keys('x', info)

        t.assertEqual(ret, {'s01e01', 'S01E01'})

    def test__unkept_values(t) -> None:
        info = Mock(
            spec=['entries', 'crc32'],
            entries={
                's01e01': '  s01e01:\n    group: x', 's01e02': '  s01e02:',
                's01e03': '  s01e03:\n    group: x',
            },
            crc32={'s01e01': '0000000A', 's01e02': '0000000B'},
        )  # fmt: skip
        t.carryover._kept_entries = {'x': {'s01e01': ''}}
        t.carryover._old_crc32 = {'x': {'s01e01': '0000000A'}}
        for folder, expected in (
            ('x', (['s01e03'], ['s01e02'])),
            ('y', (['s01e01', 's01e03'], ['s01e01', 's01e02'])),
        ):
            with t.subTest(folder):
                ret = t.carryover._unkept_values(folder, info)

                t.assertEqual(ret, expected)

    def test__placed_videos(t) -> None:
        t.carryover._videos = ['x/a.mkv', 'x/gone.mkv', 'y/b.mkv']
        t.carryover.new_folders = ['z', '', 'x']
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=path.partition('/')[0]
        )

        ret = t.carryover._placed_videos('x')

        t.assertEqual(ret, ['x/a.mkv'])

    @patch.object(Carryover, '_readings', autospec=True)
    @patch.object(Carryover, '_code_videos', autospec=True)
    def test__takes_alone(t, code_videos: Mock, readings: Mock) -> None:
        keys = {'s01e01': ''}
        alone = ['shows/x/a.mkv']
        same = [(1, 1)]
        for name, kind, ruled, videos, expected, calls in (
            ('the only episode', 'episode', same, alone, True, 1),
            ('a kept video', 'keep', same, alone, False, 0),
            ('a video of 2 numbers', 'episode', [(1, 7)], alone, False, 0),
            ('a rule of 2 episodes', 'episode', [*same, (1, 2)], alone,
             False, 0),
            ('1 of 2 videos', 'episode', same, [*alone, 'b'], False, 1),
        ):  # fmt: skip
            with t.subTest(name):
                code_videos.reset_mock()
                code_videos.return_value = videos
                readings.return_value = same, ruled
                t.carryover._placements = {'shows/x/a.mkv': placement(kind)}

                ret = t.carryover._takes_alone('shows/x/a.mkv', 's01e01', keys)

                t.assertIs(ret, expected)
                t.assertEqual(
                    code_videos.mock_calls,
                    [call(t.carryover, 'shows/x', 's01e01', keys)] * calls,
                )

    @patch(f'{SRC}.code_key', autospec=True)
    @patch.object(
        Carryover,
        '_readings',
        autospec=True,
        return_value=([(1, 2)], [(1, 3)]),
    )
    def test__code_key(t, readings: Mock, code_key: Mock) -> None:
        for name, found, expected in (
            ('takes the key of the old name', ['s01e02'], 's01e02'),
            ('takes the key of the rule', [None, 's01e03'], 's01e03'),
            ('takes no key of another video', [None, None], None),
        ):
            with t.subTest(name):
                readings.reset_mock()
                code_key.reset_mock()
                code_key.side_effect = found

                ret = t.carryover._code_key('shows/x/a.mkv', ['<key>'])

                t.assertEqual(ret, expected)
                readings.assert_called_once_with(t.carryover, 'shows/x/a.mkv')
                t.assertEqual(
                    code_key.mock_calls,
                    [call(['<key>'], [(1, 2)]), call(['<key>'], [(1, 3)])][
                        : len(found)
                    ],
                )

    @patch.object(
        Carryover,
        '_has_own_key',
        autospec=True,
        side_effect=lambda _, path, keys: path.rpartition('/')[2] in keys,
    )
    def test__code_videos(t, has_own_key: Mock) -> None:
        keys = {'S01E03E02': '', 'own.mkv': ''}
        t.carryover._episode_videos = {
            ('shows/x', frozenset({(1, 2), (1, 3)})): [
                'shows/x/a.mkv', 'shows/x/own.mkv', 'shows/x/b.mkv',
            ],
        }  # fmt: skip

        with t.subTest('returns the videos without a key of their own'):
            ret = t.carryover._code_videos('shows/x', 'S01E03E02', keys)

            t.assertEqual(ret, ['shows/x/a.mkv', 'shows/x/b.mkv'])

        with t.subTest('returns no video of another folder'):
            ret = t.carryover._code_videos('shows/y', 'S01E03E02', keys)

            t.assertEqual(ret, [])

    @patch.object(
        Carryover,
        '_readings',
        autospec=True,
        side_effect=lambda _, path: {
            'shows/x/a.mkv': ([(1, 2), (1, 3)], [(1, 2), (1, 3)]),
            'shows/x/s01/kept.mkv': ([(1, 3), (1, 2)], [(1, 3), (1, 2)]),
            'shows/x/removed.mkv': ([(1, 2)], [(1, 2)]),
            'shows/x/ruled.mkv': ([], [(1, 2)]),
            'shows/x/both.mkv': ([(1, 264)], [(1, 2)]),
            'shows/x/a.srt': ([(1, 2), (1, 3)], [(1, 2), (1, 3)]),
        }.get(path, ([], [])),
    )
    def test__episode_videos(t, readings: Mock) -> None:
        t.carryover._placements = {
            'shows/x/a.mkv': placement('episode'),
            'shows/x/s01/kept.mkv': placement('keep'),
            'shows/x/removed.mkv': placement('remove'),
            'shows/x/ruled.mkv': placement('episode'),
            'shows/x/both.mkv': placement('episode'),
            'shows/x/a.srt': placement('subtitle', extension='srt'),
            'shows/x/trailer.mkv': placement('extra'),
        }

        ret = t.carryover._episode_videos

        t.assertEqual(
            ret,
            {
                ('shows/x', frozenset({(1, 2), (1, 3)})): [
                    'shows/x/a.mkv',
                    'shows/x/s01/kept.mkv',
                ],
                ('shows/x', frozenset({(1, 2)})): [
                    'shows/x/removed.mkv',
                    'shows/x/ruled.mkv',
                    'shows/x/both.mkv',
                ],
                ('shows/x', frozenset({(1, 264)})): ['shows/x/both.mkv'],
            },
        )

    @patch.object(
        Carryover,
        '_old_date',
        autospec=True,
        return_value='2001-01-01',
    )
    def test__dates(t, old_date: Mock) -> None:
        t.carryover._kept_infos = {
            'shows/x': Mock(spec=['verified_on'], verified_on='2001-02-03'),
        }
        t.carryover._staying_crc32 = {'shows/x': {'x.s01e01.mkv': '0000000A'}}

        with t.subTest('checks the date of each old file with a value'):
            t.carryover._moved_crc32 = {}

            ret = t.carryover.dates

            t.assertEqual(ret, {'shows/x': {'x.s01e01.mkv': '2001-01-01'}})
            old_date.assert_called_once_with(
                t.carryover,
                'shows/x/INFO.yaml',
                t.carryover._kept_infos['shows/x'],
            )

        with t.subTest('gives each moved value its own date'):
            old_date.reset_mock()
            t.carryover.__dict__.pop('dates', None)
            t.carryover._moved_crc32 = {
                'shows/x': {'x.s01e02.mkv': ('0000000B', '2002-03-04')},
                'shows/y': {'y.s01e01.mkv': ('0000000C', '2002-03-04')},
            }

            ret = t.carryover.dates

            t.assertEqual(
                ret,
                {
                    'shows/x': {
                        'x.s01e01.mkv': '2001-01-01',
                        'x.s01e02.mkv': '2002-03-04',
                    },
                    'shows/y': {'y.s01e01.mkv': '2002-03-04'},
                },
            )

        with t.subTest('leaves out the date of an old file without a value'):
            old_date.reset_mock()
            t.carryover.__dict__.pop('dates', None)
            t.carryover._staying_crc32 = {'shows/x': {}}
            t.carryover._moved_crc32 = {
                'shows/x': {'x.s01e03.mkv': ('0000000D', '2002-03-04')},
            }

            ret = t.carryover.dates

            t.assertEqual(ret, {'shows/x': {'x.s01e03.mkv': '2002-03-04'}})

        with t.subTest('returns no date for an old file whose values leave'):
            t.carryover.__dict__.pop('dates', None)
            t.carryover._staying_crc32 = {'shows/x': {}}
            t.carryover._moved_crc32 = {}

            ret = t.carryover.dates

            t.assertEqual(ret, {})

    @patch.object(Carryover, '_old_item', autospec=True)
    def test__kept_files(t, old_item: Mock) -> None:
        old_item.side_effect = lambda library, path: f'item of {path}'
        t.carryover._kept_videos = {
            'movies/m': ['movies/m/m.mkv'],
            'shows/x': ['shows/x/a.mkv', 'shows/x/b.mkv'],
        }

        ret = t.carryover.kept_files

        t.assertEqual(
            ret,
            {
                'movies/m': ['item of movies/m/m.mkv'],
                'shows/x': ['item of shows/x/a.mkv', 'item of shows/x/b.mkv'],
            },
        )

    @patch.object(Carryover, '_taken_key', autospec=True)
    def test__old_key(t, taken_key: Mock) -> None:
        info = Mock(spec=['attributes'], attributes=sentinel.keys)
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.return_value = Mock(
            spec=['folder'], folder='shows/x'
        )
        taken_key.return_value = 's01e01'
        for name, kept, expected in (
            ('takes the key of the video', {}, 's01e01'),
            ('takes no key that the folder keeps', {'s01e01': ''}, None),
        ):
            with t.subTest(name):
                taken_key.reset_mock()
                t.carryover._kept_entries = {'shows/x': kept}

                ret = t.carryover._old_key('shows/x/a.mkv', info)

                t.assertEqual(ret, expected)
                taken_key.assert_called_once_with(
                    t.carryover, 'shows/x/a.mkv', sentinel.keys
                )

    @patch.object(Carryover, '_doubts', autospec=True)
    @patch.object(Carryover, '_takes_alone', autospec=True)
    @patch.object(Carryover, '_has_own_key', autospec=True)
    @patch.object(Carryover, '_held_key', autospec=True)
    def test__taken_key(
        t,
        held_key: Mock,
        has_own_key: Mock,
        takes_alone: Mock,
        doubts: Mock,
    ) -> None:
        t.carryover._sharers = frozenset({'copy', 'sole'})
        t.carryover._sole_videos = frozenset({'sole'})
        t.carryover._dropping_sharers = frozenset({'drops'})
        for name, path, held, own, alone, doubt, expected in (
            ('a wide key that another video shares', 'drops', 's01-s02',
             False, False, False, None),
            ('no key held the video', 'a', None, False, True, False, None),
            ('its file name', 'copy', 'copy', True, False, True, 'copy'),
            ('a code key that it takes alone', 'a', 's01e02', False, True,
             False, 's01e02'),
            ('a code key of 2 videos', 'a', 's01e02', False, False, False,
             None),
            ('a wide key', 'a', 's01-s02', False, False, False, 's01-s02'),
            ('a wide key in doubt', 'a', 's01', False, False, True, None),
            ('a wide key of 2 copies', 'copy', 's01', False, False, False,
             None),
            ('a wide key of a sole copy', 'sole', 's01', False, False, False,
             's01'),
        ):  # fmt: skip
            with t.subTest(name):
                held_key.return_value = held
                has_own_key.return_value = own
                takes_alone.return_value = alone
                doubts.return_value = doubt

                ret = t.carryover._taken_key(path, sentinel.keys)

                t.assertEqual(ret, expected)
                held_key.assert_called_with(t.carryover, path, sentinel.keys)

        has_own_key.assert_called_with(t.carryover, 'sole', sentinel.keys)
        takes_alone.assert_called_with(
            t.carryover, 'a', 's01e02', sentinel.keys
        )
        doubts.assert_called_with(t.carryover, 'sole', sentinel.keys)

    @patch.object(Carryover, '_wide_keys', autospec=True)
    @patch.object(Carryover, '_code_key', autospec=True)
    @patch.object(Carryover, '_readings', autospec=True)
    def test__doubts(
        t, readings: Mock, code_key: Mock, wide_keys: Mock
    ) -> None:
        folder, ranged = [('s01', None)], [('s01-s02', (1, 2))]
        for name, ruled, code, wide, expected in (
            ('1 number', (1, 2), 's01e02', ranged, False),
            ('a code key of 2 numbers', (1, 7), 's01e07', [], True),
            ('a range key of 2 numbers', (1, 7), None, ranged, True),
            ('only a folder key of 2 numbers', (1, 7), None, folder, False),
        ):
            with t.subTest(name):
                readings.return_value = [(1, 2)], [ruled]
                code_key.return_value = code
                wide_keys.return_value = wide

                ret = t.carryover._doubts('shows/x/a.mkv', sentinel.keys)

                t.assertIs(ret, expected)

    @patch(f'{SRC}.wide_key', autospec=True)
    @patch(f'{SRC}.code_key', autospec=True)
    @patch.object(Carryover, '_old_item', autospec=True)
    @patch.object(Carryover, '_has_own_key', autospec=True)
    def test__held_key(
        t, has_own_key: Mock, old_item: Mock, code_key: Mock, wide_key: Mock
    ) -> None:
        item = carryover.InfoItem('a.mkv', (1, 2), {}, '', False, 's01', 2)
        old_item.return_value = item
        for name, own, code, wide, expected in (
            ('its file name first', True, 's01e02', 's01', 'a.mkv'),
            ('then the code key', False, 's01e02', 's01', 's01e02'),
            ('then the wide key', False, None, 's01', 's01'),
            ('no key', False, None, None, None),
        ):
            with t.subTest(name):
                has_own_key.return_value = own
                code_key.return_value = code
                wide_key.return_value = wide

                ret = t.carryover._held_key('shows/x/a.mkv', sentinel.keys)

                t.assertEqual(ret, expected)

        code_key.assert_called_with(sentinel.keys, item.codes)
        wide_key.assert_called_with(sentinel.keys, item)

    @patch.object(Carryover, '_owns', autospec=True)
    def test__has_own_key(t, owns: Mock) -> None:
        with t.subTest('returns True for the key that the file owns'):
            owns.return_value = True

            ret = t.carryover._has_own_key('shows/x/a.mkv', {'a.mkv'})

            t.assertIs(ret, True)
            owns.assert_called_once_with(t.carryover, 'shows/x/a.mkv')

        with t.subTest('returns False for a key that it does not own'):
            owns.reset_mock()
            owns.return_value = False

            ret = t.carryover._has_own_key('shows/x/a.mkv', {'a.mkv'})

            t.assertIs(ret, False)

        with t.subTest('returns False without a key of its name'):
            owns.reset_mock()
            owns.return_value = True

            ret = t.carryover._has_own_key('shows/x/a.mkv', {'s01e01'})

            t.assertIs(ret, False)

    @patch.object(
        Carryover,
        '_old_items',
        autospec=True,
        return_value=[sentinel.named, sentinel.ruled],
    )
    def test__old_item(t, old_items: Mock) -> None:
        ret = t.carryover._old_item('shows/x/a.mkv')

        t.assertIs(ret, sentinel.named)
        old_items.assert_called_once_with(t.carryover, 'shows/x/a.mkv')

    @patch.object(
        Carryover,
        '_readings',
        autospec=True,
        side_effect=lambda _, path: {
            'shows/x/s/pair.mkv': ([(1, 2), (1, 3)], [(1, 7), (1, 8)]),
        }.get(path, ([], [(1, 2)])),
    )
    def test__old_items(t, readings: Mock) -> None:
        t.carryover._tree = Mock(spec=['place'])
        for name, codes in (
            ('pair.mkv', [((1, 2), 2), ((1, 7), 2)]),
            ('clip.mkv', [(None, 1), ((1, 2), 1)]),
        ):
            with t.subTest(f'takes the episodes of the name and rule {name}'):
                t.carryover._tree.place.return_value = Mock(
                    spec=['name', 'sub'], sub='s'
                )
                t.carryover._tree.place.return_value.name = name

                ret = t.carryover._old_items(f'shows/x/s/{name}')

                t.assertEqual(
                    ret,
                    [
                        carryover.InfoItem(
                            name, code, {}, '', False, 's', count
                        )
                        for code, count in codes
                    ],
                )
                t.carryover._tree.place.assert_called_with(f'shows/x/s/{name}')

    def test__sole_videos(t) -> None:
        t.carryover._wide_key_videos = {
            ('shows/x', 's01e01-s01e02', (1, 1)): ['shows/x/double.mkv'],
            ('shows/x', 's01e01-s01e02', (1, 2)): [
                'shows/x/double.mkv',
                'shows/x/second.mkv',
            ],
            ('shows/x', 'extras', None): ['shows/x/extras/alone.mkv'],
        }

        ret = t.carryover._sole_videos

        t.assertEqual(ret, frozenset({'shows/x/extras/alone.mkv'}))

    @patch.object(
        Carryover,
        '_wide_keys',
        autospec=True,
        side_effect=lambda _, path, keys: {
            'shows/x/a.mkv': [('s01e01', (1, 1)), ('s01e02', (1, 2))],
            'shows/x/b.mkv': [('s01e02', (1, 2))],
        }.get(path, []),
    )
    @patch.object(
        Carryover,
        '_has_own_key',
        autospec=True,
        side_effect=lambda _, path, keys: path == 'shows/x/keyed.mkv',
    )
    def test__wide_key_videos(t, has_own_key: Mock, wide_keys: Mock) -> None:
        video = Mock(spec=['extension'], extension='mkv')
        subtitle = Mock(spec=['extension'], extension='srt')
        t.carryover._placements = {
            'shows/x/a.mkv': video,
            'shows/x/a.srt': subtitle,
            'shows/x/b.mkv': video,
            'shows/x/keyed.mkv': video,
            'shows/y/no-info.mkv': video,
        }
        info = Mock(spec=['entries'], entries=sentinel.entries)
        t.carryover.old_infos = {'shows/x': info}

        ret = t.carryover._wide_key_videos

        t.assertEqual(
            ret,
            {
                ('shows/x', 's01e01', (1, 1)): ['shows/x/a.mkv'],
                ('shows/x', 's01e02', (1, 2)): [
                    'shows/x/a.mkv',
                    'shows/x/b.mkv',
                ],
            },
        )
        t.assertEqual(
            has_own_key.mock_calls,
            [
                call(t.carryover, 'shows/x/a.mkv', sentinel.entries),
                call(t.carryover, 'shows/x/b.mkv', sentinel.entries),
                call(t.carryover, 'shows/x/keyed.mkv', sentinel.entries),
            ],
        )
        t.assertEqual(
            wide_keys.mock_calls,
            [
                call(t.carryover, 'shows/x/a.mkv', sentinel.entries),
                call(t.carryover, 'shows/x/b.mkv', sentinel.entries),
            ],
        )

    @patch(f'{SRC}.names_episodes', autospec=True, return_value=False)
    @patch(f'{SRC}.wide_key', autospec=True)
    @patch.object(Carryover, '_code_key', autospec=True, return_value=None)
    @patch.object(Carryover, '_readings', autospec=True)
    def test__wide_keys(
        t,
        readings: Mock,
        code_key: Mock,
        wide_key: Mock,
        names_episodes: Mock,
    ) -> None:
        with t.subTest('returns nothing for a video with a code key'):
            code_key.return_value = 's01e01'

            ret = t.carryover._wide_keys('shows/x/s01/x.s01e01.mkv', {'s01'})

            t.assertEqual(ret, [])
            code_key.assert_called_once_with(
                t.carryover, 'shows/x/s01/x.s01e01.mkv', {'s01'}
            )

        with t.subTest('returns the range key of each episode of the video'):
            code_key.return_value = None
            keys = {'s01e01-s01e01', 's01e02-s01e03', 's01'}
            readings.return_value = [(1, 1)], [(1, 1), (1, 2)]
            wide_key.side_effect = ['s01e01-s01e01', 's01e02-s01e03']

            ret = t.carryover._wide_keys('shows/x/s01/x.s01e01e02.mkv', keys)

            t.assertEqual(
                ret, [('s01e01-s01e01', (1, 1)), ('s01e02-s01e03', (1, 2))]
            )
            readings.assert_called_once_with(
                t.carryover, 'shows/x/s01/x.s01e01e02.mkv'
            )
            t.assertEqual(
                wide_key.mock_calls,
                [
                    call(
                        keys,
                        carryover.InfoItem(
                            'x.s01e01e02.mkv', code, {}, '', False
                        ),
                    )
                    for code in ((1, 1), (1, 2))
                ],
            )

        with t.subTest('returns the folder key without a code'):
            readings.reset_mock()
            readings.return_value = [], []

            ret = t.carryover._wide_keys('shows/x/extras/a.mkv', {'extras'})

            t.assertEqual(ret, [('extras', None)])
            readings.assert_called_once_with(
                t.carryover, 'shows/x/extras/a.mkv'
            )
            names_episodes.assert_called_once_with('extras')

        with t.subTest('returns the folder key without an episode key'):
            readings.reset_mock()
            readings.return_value = [(1, 1)], [(1, 1)]
            wide_key.side_effect = [None]

            ret = t.carryover._wide_keys('shows/x/s01/x.s01e01.mkv', {'s01'})

            t.assertEqual(ret, [('s01', None)])

        with t.subTest('returns no folder key of an episode form'):
            readings.reset_mock()
            readings.return_value = [], []
            names_episodes.return_value = True

            ret = t.carryover._wide_keys('shows/x/s01e01/a.mkv', {'s01e01'})

            t.assertEqual(ret, [])

        with t.subTest('returns nothing for a video without a wide key'):
            readings.reset_mock()
            readings.return_value = [(1, 1)], [(1, 1)]
            wide_key.side_effect = [None]
            names_episodes.return_value = False

            ret = t.carryover._wide_keys('shows/x/x.s01e01.mkv', {'extras'})

            t.assertEqual(ret, [])

    def test__dropping_sharers(t) -> None:
        one, two = [(1, 1)], [(1, 1), (1, 2)]
        t.carryover._placements = {
            path: Mock(
                spec=['old_codes', 'ruled_codes'],
                old_codes=named,
                ruled_codes=ruled,
            )
            for path, named, ruled in (
                ('drops', two, one),
                ('second', one, one),
                ('alone', two, one),
                ('in folder', two, one),
                ('beside it', one, one),
            )
        }
        t.carryover._wide_key_videos = {
            ('shows/x', 's01e01-s01e02', (1, 1)): ['drops'],
            ('shows/x', 's01e01-s01e02', (1, 2)): ['drops', 'second'],
            ('shows/y', 's01e01-s01e02', (1, 1)): ['alone'],
            ('shows/x', 's01', None): ['in folder', 'beside it'],
        }

        ret = t.carryover._dropping_sharers

        t.assertEqual(ret, frozenset({'drops'}))

    def test__readings(t) -> None:
        one, two = [(1, 2)], [(1, 2), (1, 3)]
        for name, named, ruled, expected in (
            ('the first episode of the name', two, one, (two, two)),
            ('the second episode of the name', two, [(1, 3)],
             (two, [(1, 3)])),
            ('more episodes than the name', one, two, (one, two)),
            ('no episode of the rule', two, [], (two, [])),
            ('no episode of the name', [], one, ([], one)),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover._placements = {
                    'shows/x/a.mkv': Mock(
                        spec=['kind', 'old_codes', 'ruled_codes'],
                        kind='episode',
                        old_codes=named,
                        ruled_codes=ruled,
                    )
                }

                ret = t.carryover._readings('shows/x/a.mkv')

                t.assertEqual(ret, expected)

        both, none = ([(1, 2)], [(1, 3)]), ([], [])
        named = [(1, 2)], [(1, 2)]
        for name, path, kind, expected in (
            ('a placed episode', 'shows/x/a.mkv', 'episode', both),
            ('an episode from extras/', 'shows/x/extras/a.mkv', 'episode',
             both),
            ('a kept video', 'shows/x/a.mkv', 'keep', named),
            ('a removed video', 'shows/x/a.mkv', 'remove', named),
            ('a deleted video', 'shows/x/a.mkv', 'delete', named),
            ('a kept video below extras/', 'shows/x/extras/a.mkv', 'keep',
             none),
            ('a placed extra', 'shows/x/a.mkv', 'extra', none),
            ('a placed film', 'shows/x/a.mkv', 'movie', none),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover._placements = {
                    path: Mock(
                        spec=['kind', 'old_codes', 'ruled_codes'],
                        kind=kind,
                        old_codes=[(1, 2)],
                        ruled_codes=[(1, 3)],
                    )
                }

                ret = t.carryover._readings(path)

                t.assertEqual(ret, expected)

    @patch.object(
        Carryover,
        '_old_key',
        autospec=True,
        side_effect=lambda _, path, info: (
            path.rpartition('/')[2]
            if path.rpartition('/')[2] in info.attributes
            else None
        ),
    )
    @patch(f'{SRC}.escaped', autospec=True, side_effect='<{}>'.format)
    @patch.object(
        Carryover,
        'given_by',
        autospec=True,
        side_effect=lambda _, path: (
            {'audio': 'streams'} if path == 'shows/x/g.mkv' else {}
        ),
    )
    def test__old_entries(
        t, given_by: Mock, escaped: Mock, old_key: Mock
    ) -> None:
        with t.subTest('takes the entry of the old name of each video'):
            info = Mock(
                spec=['attributes'],
                attributes={'a.mkv': {'group': 'GRP'}, 'c.mkv': {}},
            )
            t.carryover._old_video_infos = {
                'shows/x/a.mkv': info,
                'shows/x/b.mkv': info,
            }

            ret = t.carryover.old_entries

            t.assertEqual(ret, {'shows/x/a.mkv': {'group': 'GRP'}})

        with t.subTest('stops at an old key that no new entry holds'):
            vars(t.carryover).pop('old_entries')
            odd = {'a.mkv': {'group': 'GRP', 'x': 'x', 'y': 'y'}}
            t.carryover._old_video_infos = {
                'shows/x/a.mkv': Mock(spec=['attributes'], attributes=odd),
            }
            t.carryover._tree = Mock(spec=['place'])
            t.carryover._tree.place.return_value = Mock(
                spec=['folder'], folder='shows/x'
            )

            with t.assertRaises(ValueError) as caught:
                t.carryover.old_entries

            t.assertEqual(
                str(caught.exception),
                'key <x> and 1 more of <a.mkv> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy, '
                'then scan the drive again',
            )

        with t.subTest('tests the line episodes, also a long one'):
            vars(t.carryover).pop('old_entries', None)
            line = {'episodes': 's' * 301}
            t.carryover._old_video_infos = {
                'shows/x/a.mkv': Mock(
                    spec=['attributes'], attributes={'a.mkv': line}
                ),
            }

            with patch.object(
                Carryover, '_refuse_episodes', autospec=True
            ) as _refuse_episodes:
                ret = t.carryover.old_entries

            t.assertEqual(ret, {'shows/x/a.mkv': line})
            _refuse_episodes.assert_called_once_with(
                t.carryover, 'shows/x/a.mkv', 'a.mkv', 's' * 301
            )

        with t.subTest('cuts the first key of the stop'):
            vars(t.carryover).pop('old_entries', None)
            odd = {'a.mkv': {'z' * 400: 'x'}}
            t.carryover._old_video_infos = {
                'shows/x/a.mkv': Mock(spec=['attributes'], attributes=odd),
            }
            t.carryover._tree = Mock(spec=['place'])
            t.carryover._tree.place.return_value = Mock(
                spec=['folder'], folder='shows/x'
            )

            with t.assertRaises(ValueError) as caught:
                t.carryover.old_entries

            t.assertEqual(
                str(caught.exception),
                f'key <{"z" * 300}> of <a.mkv> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy, '
                'then scan the drive again',
            )

        with t.subTest('stops at an old value over the value limit'):
            vars(t.carryover).pop('old_entries', None)
            odd = {'a.mkv': {'group': 'GRP', 'audio': 'x' * 301}}
            t.carryover._old_video_infos = {
                'shows/x/a.mkv': Mock(spec=['attributes'], attributes=odd),
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.old_entries

            t.assertEqual(
                str(caught.exception),
                '<audio> of <a.mkv> in <shows/x/INFO.yaml> over 300 '
                'characters: shorten the line in the old file and its copy, '
                'then scan the drive again',
            )

        with t.subTest('takes a long old value of a given name'):
            vars(t.carryover).pop('old_entries', None)
            given = {'g.mkv': {'group': 'GRP', 'audio': 'x' * 301}}
            t.carryover._old_video_infos = {
                'shows/x/g.mkv': Mock(spec=['attributes'], attributes=given),
            }

            ret = t.carryover.old_entries

            t.assertEqual(ret, {'shows/x/g.mkv': given['g.mkv']})

        with t.subTest('names the key of the old entry in the stop'):
            vars(t.carryover).pop('old_entries', None)
            old_key.side_effect = None
            old_key.return_value = 's01e01-s01e02'
            odd = {'s01e01-s01e02': {'x': 'x'}}
            t.carryover._old_video_infos = {
                'shows/x/x.s01e01.mkv': Mock(
                    spec=['attributes'], attributes=odd
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.old_entries

            t.assertEqual(
                str(caught.exception),
                'key <x> of <s01e01-s01e02> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy, '
                'then scan the drive again',
            )

        with t.subTest('cuts the key of the old entry in the stop'):
            vars(t.carryover).pop('old_entries', None)
            old_key.return_value = 's' * 400
            odd = {'s' * 400: {'x': 'x'}}
            t.carryover._old_video_infos = {
                'shows/x/x.s01e01.mkv': Mock(
                    spec=['attributes'], attributes=odd
                ),
            }

            with t.assertRaises(ValueError) as caught:
                t.carryover.old_entries

            t.assertEqual(
                str(caught.exception),
                f'key <x> of <{"s" * 300}> in <shows/x/INFO.yaml>: a new '
                'INFO.yaml cannot hold it; take the line out of the old file '
                'and its copy, '
                'then scan the drive again',
            )

    @patch.object(Carryover, '_held_codes', autospec=True)
    def test_episode_counts(t, _held_codes: Mock) -> None:
        held = {'more.mkv': 3, 'equal.mkv': 2, 'none.mkv': 0}
        _held_codes.side_effect = lambda _, path: [(1, 1)] * held[path]
        t.carryover._videos = [*held]
        t.carryover._placements = dict.fromkeys(
            held, Mock(spec=['episode_count'], episode_count=2)
        )

        ret = t.carryover.episode_counts

        t.assertEqual(ret, {'more.mkv': 3})

    @patch(f'{SRC}.held_codes', autospec=True)
    @patch.object(Carryover, '_readings', autospec=True)
    def test__held_codes(t, _readings: Mock, held_codes: Mock) -> None:
        t.carryover.old_entries = {
            'line.mkv': {'episodes': 's01e01-s01e02'},
            'entry.mkv': {'group': 'GRP'},
        }
        named, other = [(1, 1), (1, 2)], [(1, 5)]
        for name, path, ruled, count, expected in (
            ('the line of the old entry', 'line.mkv', other, 1,
             held_codes.return_value),
            ('the old name beside an entry', 'entry.mkv', named, 1, named),
            ('the old name without an entry', 'a.mkv', named, 1, named),
            ('the old name for another number', 'a.mkv', other, None, named),
            ('none for another number and a count', 'a.mkv', other, 1, []),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover._rules = {
                    path: Mock(spec=['episode_count'], episode_count=count)
                }
                _readings.return_value = named, ruled

                ret = t.carryover._held_codes(path)

                t.assertEqual(ret, expected)

        held_codes.assert_called_once_with('s01e01-s01e02')

    def test__twin_keys(t) -> None:
        a, b, c = 'shows/x/a.mkv', 'shows/x/b.mkv', 'shows/x/c.mkv'
        t.carryover._kept_entries = {
            'shows/x': {'a.mkv': '', 'b.mkv': ''},
            'shows/y': {'b.mkv': ''},
        }
        for name, carried, expected in (
            ('a kept entry that stays', {a: b},
             [('shows/x', 'a.mkv', 'b.mkv')]),
            ('a kept entry that moves on', {a: b, b: c}, []),
            ('2 entries that change their keys', {a: b, b: a}, []),
            ('the same name', {'shows/x/s01/a.mkv': a}, []),
            ('a free name', {a: c}, []),
            ('another folder', {a: 'shows/y/b.mkv'}, []),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover.carried = carried

                ret = t.carryover._twin_keys

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.episode_codes', autospec=True)
    @patch(f'{SRC}.episodes_stop', autospec=True)
    def test__refuse_episodes(
        t, episodes_stop: Mock, episode_codes: Mock
    ) -> None:
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.return_value = Mock(
            spec=['folder'], folder='shows/x'
        )
        episode_codes.return_value = [(1, 5), (1, 6)]
        clause = (
            '; tidy tests the line by the old name: until the video has its '
            'new name, run tidy without --texts, and with --titles held or '
            '--titles database'
        )
        path, new = 'shows/x/a.mkv', [(1, 5), (1, 6)]
        for name, kind, old, key, codes, end in (
            ('the old number', 'episode', [(1, 5)], 'a.mkv', new, ''),
            ('another number', 'episode', [(1, 1)], 'a.mkv', new, clause),
            ('a key that tidy does not read', 'episode', [(1, 1)], 's01e01',
             new, ''),
            ('an old name without a code', 'episode', [], 'a.mkv', new, ''),
            ('an extra', 'extra', [(1, 1)], 'a.mkv', [], ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover._placements = {
                    path: Mock(
                        spec=['kind', 'old_codes'], kind=kind, old_codes=old
                    )
                }
                episodes_stop.return_value = 'the stop'

                with t.assertRaises(ValueError) as caught:
                    t.carryover._refuse_episodes(path, key, 'value')

                t.assertEqual(str(caught.exception), f'the stop{end}')
                episodes_stop.assert_called_with(
                    'value', codes, key, 'shows/x/INFO.yaml'
                )

        with t.subTest('a line that fits'):
            episodes_stop.return_value = ''

            ret = t.carryover._refuse_episodes(path, 'a.mkv', 'value')

            t.assertIsNone(ret)

    def test__old_video_infos(t) -> None:
        folders = {
            'shows/x/a.mkv': 'shows/x',
            'shows/k/b.mkv': 'shows/k',
            'shows/k/e.mkv': 'shows/k',
            'shows/y/c.mkv': 'shows/y',
            'New/d.mkv': '',
        }
        t.carryover._videos = sorted(folders)
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=folders[path]
        )
        t.carryover.old_infos = {'shows/x': sentinel.x, 'shows/k': sentinel.k}
        t.carryover.carried = {'shows/k/e.mkv': 'shows/k/e.x.mkv'}
        t.carryover._shared_keys = {}

        with t.subTest('takes the old file of each uncarried video'):
            ret = t.carryover._old_video_infos
            t.assertEqual(
                ret,
                {'shows/x/a.mkv': sentinel.x, 'shows/k/b.mkv': sentinel.k},
            )

        with t.subTest('stops at an old key of more than one video'):
            t.carryover._shared_keys = {
                'shows/x/k.mkv': ['shows/x/b/k.mkv', 'shows/x/a/k.mkv'],
            }
            t.carryover.__dict__.pop('_old_video_infos', None)

            with t.assertRaises(ValueError) as caught:
                t.carryover._old_video_infos

            t.assertEqual(
                str(caught.exception),
                'old key k.mkv of shows/x/INFO.yaml names more than one '
                'file: shows/x/a/k.mkv, shows/x/b/k.mkv',
            )

    @patch(f'{SRC}.key_owner', autospec=True)
    def test__shared_keys(t, key_owner: Mock) -> None:
        paths = ['shows/x/a/k.mkv', 'shows/x/b/k.mkv', 'shows/y/k.mkv']
        t.carryover._placements = {
            path: placement('episode') for path in paths
        }
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.side_effect = lambda path: Mock(
            spec=['folder'], folder=path[:7]
        )
        t.carryover._old_keys = {'shows/x': frozenset({'k.mkv'})}

        with t.subTest('takes the files of a key without an owner'):
            key_owner.return_value = ''

            ret = t.carryover._shared_keys

            t.assertEqual(
                ret, {'shows/x/k.mkv': ['shows/x/a/k.mkv', 'shows/x/b/k.mkv']}
            )
            key_owner.assert_called_with(
                t.carryover._placements, 'shows/x', 'k.mkv'
            )

        with t.subTest('takes no key with an owner'):
            key_owner.return_value = 'shows/x/a/k.mkv'
            t.carryover.__dict__.pop('_shared_keys', None)

            ret = t.carryover._shared_keys

            t.assertEqual(ret, {})

    def test__old_keys(t) -> None:
        info = Mock(
            spec=['entries', 'crc32'],
            entries={'a.mkv': '  a.mkv:'},
            crc32={'b.mkv': '0000000B'},
        )
        kept = Mock(
            spec=['entries', 'crc32'],
            entries={'c.mkv': '  c.mkv:', 'd.mkv': '  d.mkv:'},
            crc32={'c.mkv': '0000000C'},
        )
        t.carryover.old_infos = {'shows/x': info, 'shows/k': kept}
        t.carryover._kept_entries = {'shows/k': {'d.mkv': '  d.mkv:'}}

        ret = t.carryover._old_keys

        t.assertEqual(
            ret,
            {
                'shows/x': frozenset({'a.mkv', 'b.mkv'}),
                'shows/k': frozenset({'c.mkv'}),
            },
        )

    def test__fails_crc32(t) -> None:
        t.carryover._carried_crc32 = {'a.mkv': ('0000000A', '')}
        for name, value, results, expected in (
            ('fails a value that the test fails',
             '0000000A', {'a.mkv': 'mismatch'}, True),
            ('fails a tested value other than the old value',
             '0000000B', {'a.mkv': 'ok'}, True),
            ('passes a tested old value', '0000000A', {'a.mkv': 'ok'}, False),
            ('passes an untested value', '0000000B', {}, False),
            ('passes a test without a value of the names',
             '', {'a.mkv': 'ok'}, False),
            ('fails a failed test without a value of the names',
             '', {'a.mkv': 'mismatch'}, True),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover._placements = {
                    'a.mkv': placement('episode', crc32=value),
                }
                t.crc32.results = results

                ret = t.carryover._fails_crc32('a.mkv')

                t.assertEqual(ret, expected)

        with t.subTest('passes a tested value without an old value'):
            t.carryover._carried_crc32 = {}
            t.carryover._placements = {
                'a.mkv': placement('episode', crc32='0000000B'),
            }
            t.crc32.results = {'a.mkv': 'ok'}

            ret = t.carryover._fails_crc32('a.mkv')

            t.assertFalse(ret)

        with t.subTest('fails a failed test without an old value'):
            t.carryover._carried_crc32 = {}
            t.carryover._placements = {
                'a.mkv': placement('episode', crc32='0000000B'),
            }
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.carryover._fails_crc32('a.mkv')

            t.assertTrue(ret)

        with t.subTest('passes a failed test without a value of any source'):
            t.carryover._carried_crc32 = {}
            t.carryover._placements = {'a.mkv': placement('episode', crc32='')}
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.carryover._fails_crc32('a.mkv')

            t.assertFalse(ret)

    def test__carries_crc32(t) -> None:
        t.carryover._carried_crc32 = {'a.mkv': ('0000000A', '')}
        for name, value, results, expected in (
            ('takes no old pair for a passed name without a value',
             '', {'a.mkv': 'ok'}, False),
            ('carries the old pair for a failed name without a value',
             '', {'a.mkv': 'mismatch'}, True),
            ('carries the old pair for an untested name without a value',
             '', {}, True),
            ('carries the old pair over an untested name value',
             '0000000B', {}, True),
            ('takes no old pair over a tested name value',
             '0000000B', {'a.mkv': 'mismatch'}, False),
        ):  # fmt: skip
            with t.subTest(name):
                t.carryover._placements = {
                    'a.mkv': placement('episode', crc32=value)
                }
                t.crc32.results = results

                ret = t.carryover._carries_crc32('a.mkv')

                t.assertEqual(ret, expected)

        with t.subTest('takes no old pair without one'):
            t.carryover._carried_crc32 = {}

            ret = t.carryover._carries_crc32('a.mkv')

            t.assertFalse(ret)

    @patch.object(Carryover, '_fails_crc32', autospec=True)
    @patch.object(Carryover, '_carries_crc32', autospec=True)
    @patch.object(Carryover, '_crc32_of', autospec=True)
    def test_video_crc32(
        t, _crc32_of: Mock, _carries_crc32: Mock, _fails_crc32: Mock
    ) -> None:
        t.carryover._videos = ['a.mkv', 'b.mkv']
        # An old pair of b.mkv under another date, which video_crc32 does
        # not read.
        t.carryover._carried_crc32 = {'b.mkv': ('0000000B', '1999-12-31')}
        _crc32_of.side_effect = lambda _, path: {
            'a.mkv': ('0000000A', True, ''),
            'b.mkv': ('0000000B', False, '2000-01-01'),
        }[path]
        _carries_crc32.side_effect = lambda _, path: path == 'b.mkv'
        _fails_crc32.side_effect = lambda _, path: path == 'a.mkv'

        ret = t.carryover.video_crc32

        t.assertEqual(
            ret,
            {
                'a.mkv': carryover._VideoCrc32(
                    value='0000000A',
                    verified=True,
                    verified_on='',
                    carried=False,
                    failed=True,
                ),
                'b.mkv': carryover._VideoCrc32(
                    value='0000000B',
                    verified=False,
                    verified_on='2000-01-01',
                    carried=True,
                    failed=False,
                ),
            },
        )

    def test__crc32_of(t) -> None:
        t.carryover._placements = {
            'a.mkv': placement('episode', crc32='0000000B'),
        }
        t.carryover._carried_crc32 = {'a.mkv': ('0000000A', '2000-01-01')}

        with t.subTest('takes the name value that the CRC32 test passes'):
            t.crc32.results = {'a.mkv': 'ok'}

            ret = t.carryover._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000B', True, ''))

        with t.subTest('takes the name value that the CRC32 test fails'):
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.carryover._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000B', False, ''))

        with t.subTest('takes the old pair over an untested name value'):
            t.crc32.results = {}

            ret = t.carryover._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000A', False, '2000-01-01'))

        with t.subTest('dates the old value by a passed test of the name'):
            t.carryover._placements = {'a.mkv': placement('episode', crc32='')}
            t.crc32.results = {'a.mkv': 'ok'}

            ret = t.carryover._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000A', True, ''))

        with t.subTest('takes the old pair beside a failed test of the name'):
            t.crc32.results = {'a.mkv': 'mismatch'}

            ret = t.carryover._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000A', False, '2000-01-01'))

        with t.subTest('takes the name value without an old value'):
            t.carryover._placements = {
                'a.mkv': placement('episode', crc32='0000000B'),
            }
            t.carryover._carried_crc32 = {}
            t.crc32.results = {}

            ret = t.carryover._crc32_of('a.mkv')

            t.assertEqual(ret, ('0000000B', False, ''))

    @patch.object(
        Carryover,
        '_old_date',
        autospec=True,
        side_effect=lambda _, path, info: info.verified_on,
    )
    @patch.object(Carryover, '_crc32_key', autospec=True)
    def test__carried_crc32(t, crc32_key: Mock, old_date: Mock) -> None:
        crc32_key.side_effect = lambda _, path, info: (
            's01e01' if path == 'shows/x/a.mkv' else None
        )
        info = Mock(
            spec=['crc32', 'verified_on'],
            crc32={'s01e01': '0000000A', 'c.mkv': '0000000C'},
            verified_on='2000-01-01',
        )
        t.carryover._old_video_infos = {
            'shows/x/a.mkv': info,
            'shows/x/b.mkv': info,
            'shows/x/c.mkv': info,
        }

        ret = t.carryover._carried_crc32

        t.assertEqual(ret, {'shows/x/a.mkv': ('0000000A', '2000-01-01')})

    def test__given_by(t) -> None:
        t.carryover._rules = {'shows/x/a.mkv': Mock(spec=['group'], group='')}
        t.carryover._streams = Mock(spec=['row'])
        row = Mock(spec=['container'], container='Matroska')

        with t.subTest('returns rule for each rule key'):
            t.carryover._damage = Mock(spec=['reasons'], reasons={})
            t.carryover._streams.row.return_value = None

            ret = t.carryover.given_by('shows/x/a.mkv')

            t.assertEqual(ret, {'group': 'rule'})
            t.carryover._streams.row.assert_called_once_with('shows/x/a.mkv')

        with t.subTest('returns damage for a damage record'):
            t.carryover._damage = Mock(
                spec=['reasons'], reasons={'shows/x/a.mkv': 'x'}
            )
            t.carryover._streams.row.return_value = None

            ret = t.carryover.given_by('shows/x/a.mkv')

            t.assertEqual(ret, {'group': 'rule', 'damaged': 'damage'})

        with t.subTest('returns streams for a readable row'):
            t.carryover._damage = Mock(spec=['reasons'], reasons={})
            t.carryover._streams.row.return_value = row

            ret = t.carryover.given_by('shows/x/a.mkv')

            t.assertEqual(
                ret,
                {
                    'group': 'rule',
                    'audio': 'streams',
                    'hdr': 'streams',
                    'languages': 'streams',
                    'resolution': 'streams',
                    'video': 'streams',
                },
            )

        with t.subTest('returns no stream name for a row without a container'):
            t.carryover._damage = Mock(spec=['reasons'], reasons={})
            t.carryover._streams.row.return_value = Mock(
                spec=['container'], container=''
            )

            ret = t.carryover.given_by('shows/x/a.mkv')

            t.assertEqual(ret, {'group': 'rule'})

        with t.subTest('returns rule over a damage record and a readable row'):
            t.carryover._rules = {
                'shows/x/a.mkv': Mock(
                    spec=['damaged', 'audio'], damaged='', audio=''
                ),
            }
            t.carryover._damage = Mock(
                spec=['reasons'], reasons={'shows/x/a.mkv': 'x'}
            )
            t.carryover._streams.row.return_value = row

            ret = t.carryover.given_by('shows/x/a.mkv')

            t.assertEqual(
                ret,
                {
                    'damaged': 'rule',
                    'audio': 'rule',
                    'hdr': 'streams',
                    'languages': 'streams',
                    'resolution': 'streams',
                    'video': 'streams',
                },
            )

        with t.subTest('returns no name for a path without a rule'):
            t.carryover._rules = {'shows/x/a.mkv': None}
            t.carryover._damage = Mock(spec=['reasons'], reasons={})
            t.carryover._streams.row.return_value = None

            ret = t.carryover.given_by('shows/x/a.mkv')

            t.assertEqual(ret, {})

    def test__old_date(t) -> None:
        t.carryover._tree = Mock(spec=['place'])
        t.carryover._tree.place.return_value = Mock(
            spec=['folder'], folder='shows/x'
        )
        t.carryover._run_date = carryover.date(2001, 1, 2)
        for name, text in (
            ('returns the date of the old file', '2001-01-01'),
            ('returns the date of this run', '2001-01-02'),
            ('returns no date for an old file without one', ''),
        ):
            with t.subTest(name):
                info = Mock(spec=['verified_on'], verified_on=text)

                ret = t.carryover._old_date('shows/x/a.mkv', info)

                t.assertEqual(ret, text)

        with t.subTest('stops at a date outside the calendar'):
            info = Mock(spec=['verified_on'], verified_on='2001-13-01')

            with t.assertRaises(ValueError) as caught:
                t.carryover._old_date('shows/x/a.mkv', info)

            t.assertEqual(
                str(caught.exception),
                'crc32_verified 2001-13-01 of shows/x/INFO.yaml: no date of '
                'the calendar; correct the line in the old file and its copy, '
                'then scan the drive again',
            )
            t.carryover._tree.place.assert_called_with('shows/x/a.mkv')

        with t.subTest('stops at a date after the date of this run'):
            info = Mock(spec=['verified_on'], verified_on='2001-01-03')

            with t.assertRaises(ValueError) as caught:
                t.carryover._old_date('shows/x/a.mkv', info)

            t.assertEqual(
                str(caught.exception),
                'crc32_verified 2001-01-03 of shows/x/INFO.yaml: after the '
                'date of this run; correct the line in the old file and its '
                'copy, then scan the drive again',
            )
            t.carryover._tree.place.assert_called_with('shows/x/a.mkv')

    def test__run_date(t) -> None:
        t.carryover._verified_on = '2001-01-02'
        ret = t.carryover._run_date
        t.assertEqual(ret, carryover.date(2001, 1, 2))

    def test_kept_folders(t) -> None:
        t.carryover.old_infos = {'shows/c\tz': Mock(spec=['tmdb'], tmdb=1001)}
        t.carryover._alone_folders = frozenset({'shows/a'})
        t.carryover._dropped_ways = [carryover._WayOut('<way out>')]
        t.carryover._left_out_keys = []
        stops = {
            '_orphans': (
                ['shows/b\tz', 'shows/a'],
                (
                    'kept entries without a new file: shows/b\\tz/INFO.yaml, '
                    'shows/a/INFO.yaml; no new INFO.yaml there'
                ),
            ),
            '_dropped': (
                ['shows/a/a\tz.mkv', 'shows/b/b.mkv'],
                (
                    'kept videos without kept entries: shows/a/a\\tz.mkv, '
                    'shows/b/b.mkv; kept_entries leaves out an entry of '
                    'each; <way out>'
                ),
            ),
            '_lost_folders': (
                ['shows/c\tz', 'shows/d'],
                (
                    'TMDb id 1001 of shows/c\\tz/INFO.yaml reaches no new '
                    'INFO.yaml; keep the old file'
                ),
            ),
            '_lost_held': (
                ['shows/f\tz', 'shows/g'],
                (
                    'held_titles of shows/f\\tz/INFO.yaml reaches no new '
                    'INFO.yaml; keep the old file'
                ),
            ),
            '_dropped_without_file': (
                ['shows/d/d\tz.mkv', 'shows/e/e.mkv'],
                (
                    'kept videos that lose their entries: shows/d/d\\tz.mkv, '
                    'shows/e/e.mkv; keep the old INFO.yaml'
                ),
            ),
        }
        # Each stop raises when the stops before it find nothing.
        for number, (name, (_, text)) in enumerate(stops.items()):
            with t.subTest(f'raises ValueError for {name}'):
                t.carryover.__dict__.pop('kept_folders', None)
                for other, (found, _) in stops.items():
                    setattr(t.carryover, other, found)
                for before in list(stops)[:number]:
                    setattr(t.carryover, before, [])

                with t.assertRaises(ValueError) as caught:
                    t.carryover.kept_folders

                t.assertEqual(str(caught.exception), text)
        with t.subTest('names the keys that kept_entries leaves out'):
            t.carryover.__dict__.pop('kept_folders', None)
            for name in stops:
                setattr(t.carryover, name, [])
            t.carryover._dropped = ['shows/a/a.mkv']
            t.carryover._left_out_keys = [
                's01e02',
                's01\te03',
                'x' * 301,
                *['k'] * 18,
            ]

            with t.assertRaises(ValueError) as caught:
                t.carryover.kept_folders

            t.assertEqual(
                str(caught.exception),
                'kept videos without kept entries: shows/a/a.mkv; '
                'kept_entries leaves out an entry of each: s01e02, '
                f"'s01\\te03', {'x' * 300}..., {', '.join(['k'] * 17)} and 1 "
                'more; <way out>',
            )
        with t.subTest('returns the folders that a kept video holds alone'):
            t.carryover.__dict__.pop('kept_folders', None)
            for name in stops:
                setattr(t.carryover, name, [])

            ret = t.carryover.kept_folders

            t.assertEqual(ret, frozenset({'shows/a'}))

    def test__dropped_ways(t) -> None:
        t.carryover._dropped_folders = frozenset({'shows/b', 'shows/a'})
        t.carryover.old_infos = {
            folder: f'{folder} info' for folder in ('shows/a', 'shows/b')
        }
        t.carryover._way_out = Mock(spec=[], side_effect='<{}: {}>'.format)

        ret = t.carryover._dropped_ways

        t.assertEqual(
            ret, ['<shows/a: shows/a info>', '<shows/b: shows/b info>']
        )

    @patch.object(
        Carryover,
        '_kept_keys',
        autospec=True,
        side_effect=lambda _, folder, info, item: [
            key for key in info.entries if key.startswith(item.name)
        ],
    )
    @patch(f'{SRC}.entry_keys', autospec=True)
    def test__left_out_keys(t, entry_keys: Mock, kept_keys: Mock) -> None:
        # The double finds each key that starts with the name of the item.
        entry_keys.side_effect = lambda keys, item: [
            key for key in keys if key.startswith(item.name)
        ]
        item = carryover.InfoItem('a', None, {}, '', False)
        entries = dict.fromkeys(['a 1', 'a 2', 'b 1'], '')
        t.carryover._dropped_folders = frozenset({'x'})
        t.carryover.old_infos = {'x': Mock(spec=['entries'], entries=entries)}
        t.carryover.kept_files = {'x': [item, item._replace(name='b'), item]}

        for name, kept, expected in (
            (
                'returns the other key of a kept key 1 time',
                {'a 1': ''},
                ['a 2'],
            ),
            ('returns no key of a video without a kept key', {}, []),
        ):
            with t.subTest(name):
                t.carryover.__dict__.pop('_left_out_keys', None)
                t.carryover._kept_entries = {'x': kept}

                ret = t.carryover._left_out_keys

                t.assertEqual(ret, expected)

    def test__dropped_folders(t) -> None:
        t.carryover._dropped = [
            'shows/b/s01/b.mkv', 'shows/a/a.mkv', 'shows/b/c.mkv',
        ]  # fmt: skip

        ret = t.carryover._dropped_folders

        t.assertEqual(ret, frozenset({'shows/a', 'shows/b'}))

    def test__orphans(t) -> None:
        t.carryover._entry_folders = ['shows/c', 'shows/b', 'shows/a']
        t.carryover._alone_folders = frozenset({'shows/b'})

        ret = t.carryover._orphans

        t.assertEqual(ret, ['shows/c', 'shows/a'])

    @patch.object(Carryover, 'kept_crc32', new_callable=PropertyMock)
    def test__entry_folders(t, kept_crc32: PropertyMock) -> None:
        cases = {
            'takes a folder whose new file takes kept entries': (
                {'k.mkv': 'k'}, {}, {}, frozenset(), ['shows/a'],
            ),
            'takes a folder whose new file takes kept CRC32 values': (
                {}, {'shows/a': {'k.mkv': '0000000A'}}, {}, frozenset(),
                ['shows/a'],
            ),
            'takes a folder that keeps a video': (
                {}, {}, {'shows/a': ['shows/a/k.mkv']}, frozenset(),
                ['shows/a'],
            ),
            'leaves out a folder without values and kept videos': (
                {}, {}, {}, frozenset(), [],
            ),
            'leaves out a folder of a new video': (
                {'k.mkv': 'k'}, {}, {}, frozenset({'shows/a'}), [],
            ),
        }  # fmt: skip
        t.carryover._kept_entries = {'shows/a': {'k.mkv': 'k'}}
        for name, case in cases.items():
            held, crc32_values, kept_videos, video_folders, expected = case
            with t.subTest(name):
                t.carryover.__dict__.pop('_entry_folders', None)
                t.carryover.carried_entries = {'shows/a': held}
                kept_crc32.return_value = crc32_values
                t.carryover._kept_videos = kept_videos
                t.carryover._video_folders = video_folders

                ret = t.carryover._entry_folders

                t.assertEqual(ret, expected)
        with t.subTest('keeps the order of the kept entries'):
            t.carryover.__dict__.pop('_entry_folders', None)
            kept_crc32.reset_mock(return_value=True)
            t.carryover._kept_entries = {'shows/b': {}, 'shows/a': {}}
            t.carryover.carried_entries = {
                'shows/b': {'k.mkv': 'k'}, 'shows/a': {'k.mkv': 'k'},
            }  # fmt: skip
            kept_crc32.return_value = {}
            t.carryover._kept_videos = {}
            t.carryover._video_folders = frozenset()

            ret = t.carryover._entry_folders

            t.assertEqual(ret, ['shows/b', 'shows/a'])
        # The last sub-case fails on a read of kept_crc32.
        with t.subTest('reads no CRC32 value of a folder with kept entries'):
            t.carryover.__dict__.pop('_entry_folders', None)
            kept_crc32.reset_mock(return_value=True)
            t.carryover._kept_entries = {'shows/b': {}, 'shows/a': {}}
            t.carryover.carried_entries = {
                'shows/b': {'k.mkv': 'k'}, 'shows/a': {'k.mkv': 'k'},
            }  # fmt: skip
            kept_crc32.side_effect = ValueError('kept crc32')
            t.carryover._kept_videos = {}
            t.carryover._video_folders = frozenset()

            ret = t.carryover._entry_folders

            t.assertEqual(ret, ['shows/b', 'shows/a'])

    def test__video_folders(t) -> None:
        t.carryover.new_folders = ['shows/a', '', 'shows/a', 'movies/m']

        ret = t.carryover._video_folders

        t.assertEqual(ret, frozenset({'shows/a', 'movies/m'}))

    def test__alone_folders(t) -> None:
        cases = {
            'takes a folder whose kept video loses a kept entry': (
                {'k.mkv': 'k'}, frozenset(), True, frozenset({'shows/a'}),
            ),
            'takes a folder that a video leaves without its entry': (
                {'k.mkv': 'k', 'm.mkv': 'm'}, frozenset({'shows/a'}), True,
                frozenset({'shows/a'}),
            ),
            'leaves out a folder that loses no kept entry': (
                {'k.mkv': 'k', 'm.mkv': 'm'}, frozenset(), True, frozenset(),
            ),
            'leaves out a folder without a kept video': (
                {}, frozenset(), False, frozenset(),
            ),
        }  # fmt: skip
        t.carryover._entry_folders = ['shows/a']
        t.carryover._kept_entries = {'shows/a': {'k.mkv': 'k', 'm.mkv': 'm'}}
        for name, case in cases.items():
            held, left, keeps_video, expected = case
            with t.subTest(name):
                t.carryover.__dict__.pop('_alone_folders', None)
                t.carryover.carried_entries = {'shows/a': held}
                t.carryover._left_without_entry = left
                t.carryover._kept_videos = (
                    {'shows/a': ['shows/a/k.mkv']} if keeps_video else {}
                )

                ret = t.carryover._alone_folders

                t.assertEqual(ret, expected)

    @patch.object(Carryover, '_dropped_in', autospec=True)
    def test__dropped(t, dropped_in: Mock) -> None:
        t.carryover._file_folders = sentinel.folders
        dropped_in.return_value = sentinel.dropped

        ret = t.carryover._dropped

        t.assertIs(ret, sentinel.dropped)
        dropped_in.assert_called_once_with(t.carryover, sentinel.folders)

    def test__file_folders(t) -> None:
        t.carryover._video_folders = frozenset({'shows/a'})
        t.carryover._alone_folders = frozenset({'shows/b'})

        ret = t.carryover._file_folders

        t.assertEqual(ret, frozenset({'shows/a', 'shows/b'}))

    @patch.object(Carryover, '_lost_in', autospec=True)
    def test__lost_folders(t, lost_in: Mock) -> None:
        t.carryover._id_folders = sentinel.id_folders

        ret = t.carryover._lost_folders

        t.assertIs(ret, lost_in.return_value)
        lost_in.assert_called_once_with(t.carryover, sentinel.id_folders)

    @patch.object(Carryover, '_lost_in', autospec=True)
    def test__lost_held(t, lost_in: Mock) -> None:
        t.carryover._held_folders = sentinel.held_folders

        ret = t.carryover._lost_held

        t.assertIs(ret, lost_in.return_value)
        lost_in.assert_called_once_with(t.carryover, sentinel.held_folders)

    def test__lost_in(t) -> None:
        t.carryover._file_folders = frozenset({'shows/c'})

        ret = t.carryover._lost_in(
            {
                'shows/d': {'shows/d'},
                'shows/a': {'shows/a', 'shows/c'},
                'shows/b': {'shows/b'},
            }
        )

        t.assertEqual(ret, ['shows/b', 'shows/d'])

    @patch.object(Carryover, '_dropped_in', autospec=True)
    def test__dropped_without_file(t, dropped_in: Mock) -> None:
        t.carryover._kept_videos = {
            'shows/b': ['shows/b/b.mkv'],
            'shows/a': ['shows/a/a.mkv'],
        }
        t.carryover._file_folders = frozenset({'shows/b'})
        dropped_in.return_value = sentinel.dropped

        ret = t.carryover._dropped_without_file

        t.assertIs(ret, sentinel.dropped)
        dropped_in.assert_called_once_with(t.carryover, {'shows/a'})

    @patch.object(Carryover, '_dropped_videos', autospec=True)
    def test__dropped_in(t, dropped_videos: Mock) -> None:
        dropped_videos.side_effect = lambda _, folder: {
            'shows/a': ['shows/a/z.mkv'],
            'shows/b': ['shows/b/c.mkv', 'shows/b/a.mkv'],
        }[folder]

        ret = t.carryover._dropped_in({'shows/b', 'shows/a'})

        t.assertEqual(ret, ['shows/a/z.mkv', 'shows/b/a.mkv', 'shows/b/c.mkv'])
        t.assertEqual(
            dropped_videos.mock_calls,
            [call(t.carryover, 'shows/a'), call(t.carryover, 'shows/b')],
        )


class CoveredErrorTests(TestCase):
    """Unit tests for video_library.carryover._covered_error."""

    def test_names_the_keys_of_each_folder(t) -> None:
        ret = carryover._covered_error(
            ['b.mkv', 'a.mkv', 'c.mkv'],
            {'shows/y': {'c.mkv', 'b.mkv'}, 'movies/m': {'a.mkv'}},
            'crc32',
        )

        t.assertEqual(
            str(ret),
            'kept entries cover new files: b.mkv, a.mkv, c.mkv; '
            'folder movies/m: crc32 a.mkv; '
            f'folder shows/y: crc32 b.mkv, c.mkv{CRC32_WAY}',
        )

    def test_escapes_the_names_folders_and_keys(t) -> None:
        ret = carryover._covered_error(
            ['b\t.mkv', 'a.mkv'],
            {'shows/y\tz': {'b\t.mkv'}, 'movies/m': {'a.mkv'}},
            'key',
        )

        t.assertEqual(
            str(ret),
            'kept entries cover new files: b\\t.mkv, a.mkv; '
            'folder movies/m: key a.mkv; '
            'folder shows/y\\tz: key b\\t.mkv',
        )
