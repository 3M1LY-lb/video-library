from datetime import UTC, date, datetime
from errno import EACCES, ELOOP, ENOENT, ENOTDIR
from os import O_CLOEXEC, O_DIRECTORY, O_NOFOLLOW, O_RDONLY, environ
from pathlib import Path
from time import perf_counter
from unittest import TestCase
from unittest.mock import MagicMock, Mock, PropertyMock, call, patch, sentinel

from video_library import tmdb
from video_library.tmdb import (
    Cache,
    Entry,
    Miss,
    Pins,
    _BadEntry,
    _depth,
    _episode_record,
    _fits,
    _form,
    _is_form,
    _joined,
    _list_problems,
    _members,
    _name_form,
    _object_problems,
    _opened,
    _problems_of,
    _real_title,
    _renamed,
    _season_record,
    _shown_value,
)

SRC = 'video_library.tmdb'
NOW = datetime(2001, 2, 3, 4, 5, 6, tzinfo=UTC)
RULES = {'a': (True, 'rule a'), 'b': (False, 'rule b')}


class Refusal(ValueError):
    """A stand-in for a refusal class of video_library.wholefile."""


def answer_entry(fetched: datetime) -> Mock:
    """Return a double of an answer of the show 7, read at `fetched`."""
    return Mock(
        spec=Entry,
        kind='tv',
        id=7,
        title='x',
        fetched=fetched,
        data=b'data',
        summary='tv 7, 1 season, 1 episode',
    )


class CacheTests(TestCase):
    """Unit tests for video_library.tmdb.Cache."""

    def setUp(t) -> None:
        t.cache = Cache(Path('cache'), NOW)

    @patch.dict(environ, {'HOME': '/home'})
    @patch(f'{SRC}.Path', autospec=True)
    def test_default(t, path: Mock) -> None:
        path.home.return_value = Path('home')

        with t.subTest('opens the cache folder in the home folder'):
            ret = Cache.default(NOW)

            t.assertEqual(
                ret._folder, Path('home', '.cache', 'video-library', 'tmdb')
            )
            t.assertIs(ret._now, NOW)
            t.assertEqual(
                ret._parents,
                (
                    Path('home', '.cache'),
                    Path('home', '.cache', 'video-library'),
                ),
            )

        with t.subTest('opens the cache folder without HOME'):
            del environ['HOME']

            ret = Cache.default(NOW)

            t.assertEqual(
                ret._folder, Path('home', '.cache', 'video-library', 'tmdb')
            )

        for label, home in (('an empty', ''), ('a relative', 'home')):
            with t.subTest(f'raises RuntimeError on {label} HOME'):
                environ['HOME'] = home

                with t.assertRaises(RuntimeError):
                    Cache.default(NOW)

    @patch.object(Cache, '_make', autospec=True)
    @patch(f'{SRC}.write_whole', autospec=True)
    @patch(f'{SRC}.slug', autospec=True, side_effect=str.lower)
    @patch(f'{SRC}.Entry', autospec=True)
    @patch.object(Cache, '_stored', autospec=True)
    @patch.object(Cache, '_kind_folder', autospec=True)
    def test_take(
        t,
        kind_folder: Mock,
        stored: Mock,
        entry_class: Mock,
        slug: Mock,
        write_whole: Mock,
        make: Mock,
    ) -> None:
        with t.subTest('stores the answer of a title without an entry'):
            t.cache._folder = MagicMock(spec=Path)
            kind_folder.return_value = MagicMock(spec=Path)
            entry_class.return_value = answer_entry(NOW)
            stored.side_effect = FileNotFoundError

            ret = t.cache.take(Path('answer.json'), False)

            t.assertEqual(ret, ['taken: tv 7, 1 season, 1 episode'])
            entry_class.assert_called_once_with(
                Path('answer.json'), 'TMDb answer'
            )
            kind_folder.assert_called_once_with(t.cache, 'tv')
            folder = kind_folder.return_value
            make.assert_called_once_with(t.cache, t.cache._folder, folder)
            stored.assert_called_once_with(t.cache, 'tv', 7)
            folder.__truediv__.assert_called_once_with('7.json')
            write_whole.assert_called_once_with(
                folder.__truediv__.return_value,
                b'data',
                'TMDb entry',
                mode=0o600,
                flags=O_NOFOLLOW,
            )

        with t.subTest('replaces the entry of a read at the same time'):
            t.cache._folder = MagicMock(spec=Path)
            kind_folder.return_value = MagicMock(spec=Path)
            entry_class.return_value = answer_entry(NOW)
            stored.side_effect = None
            stored.return_value = Mock(spec=Entry, fetched=NOW, title='X')
            write_whole.reset_mock()

            ret = t.cache.take(Path('answer.json'), False)

            t.assertEqual(ret, ['taken: tv 7, 1 season, 1 episode'])
            write_whole.assert_called_once()

        with t.subTest('replaces a stored entry that does not load'):
            t.cache._folder = MagicMock(spec=Path)
            kind_folder.return_value = MagicMock(spec=Path)
            entry_class.return_value = answer_entry(NOW)
            stored.side_effect = _BadEntry('bad head', 'not JSON')
            write_whole.reset_mock()

            ret = t.cache.take(Path('answer.json'), False)

            t.assertEqual(
                ret,
                [
                    'taken: tv 7, 1 season, 1 episode',
                    'replaced: tv/7.json: not JSON',
                ],
            )
            write_whole.assert_called_once()

        with t.subTest('stores an answer of another title by replace'):
            t.cache._folder = MagicMock(spec=Path)
            kind_folder.return_value = MagicMock(spec=Path)
            entry_class.return_value = answer_entry(NOW)
            stored.side_effect = None
            stored.return_value = Mock(spec=Entry, fetched=NOW, title='y')
            write_whole.reset_mock()

            ret = t.cache.take(Path('answer.json'), True)

            t.assertEqual(ret, ['taken: tv 7, 1 season, 1 episode'])
            write_whole.assert_called_once()

        big = answer_entry(NOW)
        big.data = b' ' * 4194305
        refusals = (
            (
                'refuses an answer of a read after the clock',
                answer_entry(datetime(2001, 2, 3, 4, 5, 7, tzinfo=UTC)),
                FileNotFoundError,
                None,
                (
                    'member fetched: 2001-02-03T04:05:07Z lies after the clock; '
                    'the time of the read, in UTC'
                ),
            ),
            (
                'refuses an answer of a read before the stored entry',
                answer_entry(datetime(2001, 2, 2, tzinfo=UTC)),
                None,
                Mock(spec=Entry, fetched=NOW, title='x'),
                (
                    'member fetched: 2001-02-02T00:00:00Z lies before '
                    '2001-02-03T04:05:06Z of the stored entry; an answer of a '
                    'newer read'
                ),
            ),
            (
                'refuses an answer of another title',
                answer_entry(NOW),
                None,
                Mock(spec=Entry, fetched=NOW, title='y'),
                (
                    'title "x" differs from "y" of the stored entry; give '
                    '--replace to store it'
                ),
            ),
            (
                'refuses an entry of more than 4 MiB',
                big,
                FileNotFoundError,
                None,
                'entry of 4194305 bytes; an entry of at most 4194304 bytes',
            ),
        )
        for label, entry, effect, entry_stored, reason in refusals:
            with t.subTest(label):
                t.cache._folder = MagicMock(spec=Path)
                kind_folder.return_value = MagicMock(spec=Path)
                entry_class.return_value = entry
                stored.side_effect = effect
                stored.return_value = entry_stored
                write_whole.reset_mock()
                make.reset_mock()

                with t.assertRaises(ValueError) as caught:
                    t.cache.take(Path('answer.json'), False)

                t.assertEqual(
                    str(caught.exception),
                    f'bad TMDb answer answer.json: {reason}',
                )
                write_whole.assert_not_called()
                make.assert_not_called()

        with t.subTest('refuses an answer of a read more than 180 days ago'):
            t.cache._folder = MagicMock(spec=Path)
            kind_folder.return_value = MagicMock(spec=Path)
            entry_class.return_value = answer_entry(
                datetime(2000, 8, 1, tzinfo=UTC)
            )
            entry_class.return_value.expiry = datetime(2001, 1, 28, tzinfo=UTC)
            stored.side_effect = FileNotFoundError
            write_whole.reset_mock()

            with t.assertRaises(ValueError) as caught:
                t.cache.take(Path('answer.json'), False)

            t.assertEqual(
                str(caught.exception),
                'bad TMDb answer answer.json: member fetched: '
                '2000-08-01T00:00:00Z expired on 2001-01-28; an answer of a '
                'read in the last 180 days',
            )
            write_whole.assert_not_called()

    @patch.object(Cache, '_stored', autospec=True)
    def test_entry(t, stored: Mock) -> None:
        with t.subTest('returns the entry of the title'):
            stored.return_value = Mock(spec=Entry, fetched=NOW)

            ret = t.cache.entry('movie', 5)

            t.assertIs(ret, stored.return_value)
            stored.assert_called_once_with(t.cache, 'movie', 5)

        with t.subTest('raises a miss for an expired entry'):
            stored.return_value = Mock(
                spec=Entry,
                fetched=datetime(2000, 8, 1, tzinfo=UTC),
                expiry=datetime(2001, 1, 28, tzinfo=UTC),
            )

            with t.assertRaises(Miss) as caught:
                t.cache.entry('movie', 5)

            t.assertEqual(
                caught.exception.lines,
                [
                    (
                        'miss: movie 5 expired on 2001-01-28; hand over a '
                        "new website answer with 'lookup take'"
                    )
                ],
            )

        with t.subTest('raises a miss for a title without an entry'):
            stored.side_effect = FileNotFoundError('no file')

            with t.assertRaises(Miss) as caught:
                t.cache.entry('movie', 5)

            t.assertEqual(
                caught.exception.lines,
                [
                    "miss: movie 5; hand over the website answer with 'lookup take'"
                ],
            )

        with t.subTest('refuses an entry that does not load'):
            stored.side_effect = _BadEntry('bad head', 'not JSON')

            with t.assertRaises(ValueError) as caught:
                t.cache.entry('movie', 5)

            t.assertEqual(
                str(caught.exception),
                'bad head: not JSON; hand over a new website answer with '
                "'lookup take'",
            )

    @patch.object(Cache, '_stored', autospec=True)
    def test_read(t, stored: Mock) -> None:
        with t.subTest('returns the records of the title'):
            stored.side_effect = None
            stored.return_value = Mock(spec=Entry, fetched=NOW)

            ret = t.cache.read('tv', 7, None)

            t.assertIs(ret, stored.return_value.lines)
            stored.assert_called_once_with(t.cache, 'tv', 7)

        with t.subTest('returns the records of the episodes of a season'):
            stored.side_effect = None
            stored.return_value = Mock(spec=Entry, fetched=NOW)
            entry = stored.return_value

            ret = t.cache.read('tv', 7, 1)

            t.assertIs(ret, entry.episode_lines.return_value)
            entry.episode_lines.assert_called_once_with(1)

        with t.subTest('raises a miss for an expired entry'):
            stored.side_effect = None
            stored.return_value = Mock(
                spec=Entry,
                fetched=datetime(2000, 8, 1, tzinfo=UTC),
                expiry=datetime(2001, 1, 28, tzinfo=UTC),
            )

            with t.assertRaises(Miss) as caught:
                t.cache.read('tv', 7, None)

            t.assertEqual(
                caught.exception.lines,
                [
                    (
                        'miss: tv 7 expired on 2001-01-28; hand over a new website '
                        "answer with 'lookup take'"
                    )
                ],
            )

        with t.subTest('raises a miss for a title without an entry'):
            stored.side_effect = FileNotFoundError('no file')

            with t.assertRaises(Miss) as caught:
                t.cache.read('movie', 5, None)

            t.assertEqual(
                caught.exception.lines,
                [
                    "miss: movie 5; hand over the website answer with 'lookup take'"
                ],
            )

        with t.subTest('refuses an entry that does not load'):
            stored.side_effect = _BadEntry('bad head', 'not JSON')

            with t.assertRaises(ValueError) as caught:
                t.cache.read('tv', 7, None)

            t.assertEqual(
                str(caught.exception),
                'bad head: not JSON; hand over a new website answer with '
                "'lookup take'",
            )

    @patch(f'{SRC}.record', autospec=True)
    @patch(f'{SRC}.slug', autospec=True, return_value='x')
    @patch.object(Cache, '_stored', autospec=True)
    @patch.object(Cache, '_pins', new_callable=PropertyMock)
    @patch.object(Cache, '_entries', autospec=True)
    def test_find(
        t,
        entries: Mock,
        pins: PropertyMock,
        stored: Mock,
        slug: Mock,
        record: Mock,
    ) -> None:
        old = datetime(2000, 8, 1, tzinfo=UTC)
        with t.subTest('returns the id of the one match of a name and year'):
            pins.return_value = Mock(spec=Pins, ids={})
            entries.return_value = [
                Mock(spec=Entry, id=7, names={'x'}, year=2001, fetched=NOW),
                Mock(spec=Entry, id=8, names={'x'}, year=2002, fetched=NOW),
                Mock(spec=Entry, id=9, names={'y'}, year=2002, fetched=NOW),
            ]

            ret = t.cache.find('tv', 'X!', 2002)

            t.assertEqual(ret, 8)
            slug.assert_called_once_with('X!')
            entries.assert_called_once_with(t.cache, 'tv')

        with t.subTest('raises a miss with a candidate record per match'):
            pins.return_value = Mock(spec=Pins, ids={})
            entries.return_value = [
                Mock(spec=Entry, names={'x'}, fetched=NOW, candidate='a'),
                Mock(spec=Entry, names={'x'}, fetched=NOW, candidate='b'),
            ]

            with t.assertRaises(Miss) as caught:
                t.cache.find('tv', 'x', None)

            t.assertEqual(caught.exception.lines, ['a', 'b'])

        with t.subTest('leaves out an expired match'):
            pins.return_value = Mock(spec=Pins, ids={})
            entries.return_value = [
                Mock(spec=Entry, id=7, names={'x'}, fetched=NOW),
                Mock(spec=Entry, id=8, names={'x'}, fetched=old),
            ]

            ret = t.cache.find('tv', 'x', None)

            t.assertEqual(ret, 7)

        with t.subTest('raises a miss that names the last expiry'):
            pins.return_value = Mock(spec=Pins, ids={})
            entries.return_value = [
                Mock(
                    spec=Entry,
                    names={'x'},
                    fetched=old,
                    expiry=datetime(2001, 1, 28, tzinfo=UTC),
                ),
                Mock(
                    spec=Entry,
                    names={'x'},
                    fetched=old,
                    expiry=datetime(2001, 1, 20, tzinfo=UTC),
                ),
            ]

            with t.assertRaises(Miss) as caught:
                t.cache.find('tv', 'x', None)

            t.assertEqual(
                caught.exception.lines,
                [
                    (
                        "miss: tv 'x' expired on 2001-01-28; hand over a new "
                        "website answer with 'lookup take'"
                    )
                ],
            )

        with t.subTest('raises a miss for a name without a match'):
            pins.return_value = Mock(spec=Pins, ids={})
            entries.return_value = []

            with t.assertRaises(Miss) as caught:
                t.cache.find('movie', 'x', 2003)

            t.assertEqual(
                caught.exception.lines,
                [
                    "miss: movie 'x'; hand over the website answer with 'lookup take'"
                ],
            )

        for label, stated, skipped, absent in (
            ('is absent beside another year', 2003, [], True),
            ('is a doubt with an entry without a year', None, [], False),
            ('is a doubt with a bad entry', 2003, ['skipped: tv/9.json'], False),
        ):  # fmt: skip
            with t.subTest(f'a miss {label}'):
                entry = Mock(spec=Entry, names={'x'}, year=stated)
                entries.side_effect = lambda cache, _, held=entry, lines=skipped: (
                    cache.skipped.extend(lines) or [held]
                )  # fmt: skip

                with t.assertRaises(Miss) as caught:
                    t.cache.find('tv', 'X', 2001)

                t.assertIs(isinstance(caught.exception, tmdb.Absent), absent)
        entries.side_effect = None

        with t.subTest('returns the id of a pinned name, after its record'):
            t.cache.pinned = []
            pins.return_value = Mock(spec=Pins, ids={'tv:x': 9})
            entries.reset_mock()
            entries.return_value = [
                Mock(spec=Entry, id=7, names={'x'}, year=None, fetched=NOW)
            ]

            ret = t.cache.find('tv', 'X', None)

            t.assertEqual(ret, 9)
            t.assertEqual(t.cache.pinned, [record.return_value])
            record.assert_called_once_with('pin', kind='tv', name='x', id=9)
            entries.assert_not_called()
            stored.assert_not_called()

        for label, effect, stated in (
            ('of the year', None, 2001),
            ('of an entry without a year', None, None),
            ('without an entry', FileNotFoundError, None),
        ):
            with t.subTest(f'returns a pinned id {label} with --year'):
                t.cache.pinned = []
                pins.return_value = Mock(spec=Pins, ids={'tv:x': 9})
                entries.return_value = [
                    Mock(spec=Entry, names={'x'}, year=2001, fetched=NOW)
                ]
                stored.reset_mock()
                stored.side_effect = effect
                stored.return_value = Mock(spec=Entry, year=stated)

                ret = t.cache.find('tv', 'X', 2001)

                t.assertEqual(ret, 9)
                stored.assert_called_once_with(t.cache, 'tv', 9)

        with t.subTest('stops on a pinned entry of another year'):
            t.cache.pinned = []
            pins.return_value = Mock(spec=Pins, ids={'tv:x': 9})
            entries.return_value = [
                Mock(spec=Entry, names={'x'}, year=2001, fetched=NOW)
            ]
            stored.side_effect = None
            stored.return_value = Mock(spec=Entry, year=2003)

            with t.assertRaises(ValueError) as caught:
                t.cache.find('tv', 'X', 2001)

            t.assertEqual(
                str(caught.exception),
                'pin tv:x holds id 9 of year 2003, not 2001; remove the pin '
                "with 'lookup pin --kind tv --name x --remove'",
            )
            t.assertEqual(t.cache.pinned, [])

        with t.subTest('names the kind of a film pin in the stop'):
            pins.return_value = Mock(spec=Pins, ids={'movie:x': 9})

            with t.assertRaises(tmdb.OtherYear) as caught:
                t.cache.find('movie', 'X', 2001)

            t.assertEqual(
                str(caught.exception),
                'pin movie:x holds id 9 of year 2003, not 2001; remove the '
                "pin with 'lookup pin --kind film --name x --remove'",
            )

    @patch(f'{SRC}.Cache._pins', new_callable=PropertyMock)
    def test_is_pinned(t, pins: PropertyMock) -> None:
        pins.return_value = Mock(spec=Pins, ids={'tv:show.x': 9})
        for kind, name, expected in (
            ('tv', 'Show X', True),
            ('movie', 'Show X', False),
            ('tv', 'Show', False),
        ):
            with t.subTest(kind=kind, name=name):
                ret = t.cache.is_pinned(kind, name)

                t.assertIs(ret, expected)

    def test__kind_folder(t) -> None:
        with t.subTest('returns the folder of a kind'):
            t.cache._folder = MagicMock(spec=Path)
            folder = t.cache._folder.__truediv__.return_value
            folder.is_symlink.return_value = False

            ret = t.cache._kind_folder('tv')

            t.assertIs(ret, folder)
            t.cache._folder.__truediv__.assert_called_once_with('tv')

        with t.subTest('refuses a symbolic link'):
            t.cache._folder = MagicMock(spec=Path)
            folder = t.cache._folder.__truediv__.return_value
            folder.is_symlink.return_value = True
            folder.__str__.return_value = 'cache/tv'

            with t.assertRaises(ValueError) as caught:
                t.cache._kind_folder('tv')

            t.assertEqual(
                str(caught.exception),
                'cache folder cache/tv is a symbolic link; a folder that '
                'lookup take makes',
            )

    @patch(f'{SRC}.Entry', autospec=True)
    @patch.object(Cache, '_kind_folder', autospec=True)
    def test__stored(t, kind_folder: Mock, entry_class: Mock) -> None:
        with t.subTest('returns the entry at the place of its title'):
            kind_folder.return_value = MagicMock(spec=Path)
            entry_class.return_value = Mock(
                spec=Entry, kind='tv', id=7, fetched=NOW
            )

            ret = t.cache._stored('tv', 7)

            t.assertIs(ret, entry_class.return_value)
            kind_folder.assert_called_once_with(t.cache, 'tv')
            folder = kind_folder.return_value
            folder.__truediv__.assert_called_once_with('7.json')
            entry_class.assert_called_once_with(
                folder.__truediv__.return_value, 'TMDb entry'
            )

        with t.subTest('refuses an entry of another title'):
            kind_folder.return_value = MagicMock(spec=Path)
            path = kind_folder.return_value.__truediv__.return_value
            path.__str__.return_value = 'cache/tv/7.json'
            entry_class.return_value = Mock(spec=Entry, kind='tv', id=8)

            with t.assertRaises(ValueError) as caught:
                t.cache._stored('tv', 7)

            t.assertEqual(
                str(caught.exception),
                'bad TMDb entry cache/tv/7.json: holds tv 8; the entry of tv '
                '7 only',
            )

        with t.subTest('refuses an entry of a read after the clock'):
            kind_folder.return_value = MagicMock(spec=Path)
            path = kind_folder.return_value.__truediv__.return_value
            path.__str__.return_value = 'cache/tv/7.json'
            entry_class.return_value = Mock(
                spec=Entry,
                kind='tv',
                id=7,
                fetched=datetime(2001, 2, 3, 4, 5, 7, tzinfo=UTC),
            )

            with t.assertRaises(ValueError) as caught:
                t.cache._stored('tv', 7)

            t.assertEqual(
                caught.exception.reason,
                'member fetched: 2001-02-03T04:05:07Z lies after the clock; '
                'the time of the read, in UTC',
            )

    @patch.object(Cache, '_stored', autospec=True)
    @patch.object(Cache, '_kind_folder', autospec=True)
    def test__entries(t, kind_folder: Mock, stored: Mock) -> None:
        folder = kind_folder.return_value
        stored.side_effect = lambda cache, kind, ident: f'{kind} {ident}'

        with t.subTest('yields nothing without a folder'):
            folder.is_dir.return_value = False

            ret = list(t.cache._entries('tv'))

            t.assertEqual(ret, [])
            kind_folder.assert_called_once_with(t.cache, 'tv')

        with t.subTest('yields the entry of each file of an entry name'):
            folder.is_dir.return_value = True
            names = ('7.json', '12.json', '07.json', '0.json', 'x.json')
            others = ('8.txt',)
            folder.iterdir.return_value = [
                Path('tv', name) for name in (*names, *others)
            ]

            ret = list(t.cache._entries('tv'))

            t.assertEqual(ret, ['tv 12', 'tv 7'])

        with t.subTest('skips an entry that does not load'):
            folder.is_dir.return_value = True
            folder.iterdir.return_value = [
                Path('tv', '8.json'),
                Path('tv', '7.json'),
            ]
            stored.side_effect = ['tv 7', _BadEntry('bad head', 'not JSON')]

            ret = list(t.cache._entries('tv'))

            t.assertEqual(ret, ['tv 7'])
            t.assertEqual(t.cache.skipped, ['skipped: tv/8.json: not JSON'])

    @patch(f'{SRC}.record', autospec=True)
    @patch(f'{SRC}._name_form', autospec=True, return_value='x.y')
    @patch.object(Cache, '_pins', new_callable=PropertyMock)
    @patch.object(Cache, '_make', autospec=True)
    def test_pin(
        t, make: Mock, pins: PropertyMock, name_form: Mock, record: Mock
    ) -> None:
        rows = (
            (
                'pins a name',
                {'tv:y': 3},
                False,
                None,
                {'tv:y': 3, 'tv:x.y': 5},
            ),
            (
                'pins the same id again',
                {'tv:x.y': 5},
                False,
                None,
                {'tv:x.y': 5},
            ),
            ('replaces another id', {'tv:x.y': 4}, True, 4, {'tv:x.y': 5}),
        )
        for label, ids, replace, replaced, written in rows:
            with t.subTest(label):
                make.reset_mock()
                record.reset_mock()
                name_form.reset_mock()
                pins.return_value = Mock(spec=Pins, ids=ids)

                ret = t.cache.pin('tv', 'X Y!', 5, replace)

                t.assertEqual(ret, [record.return_value])
                name_form.assert_called_once_with('X Y!')
                record.assert_called_once_with(
                    'pinned', kind='tv', name='x.y', id=5, replaced=replaced
                )
                make.assert_called_once_with(t.cache, Path('cache'))
                pins.return_value.write.assert_called_once_with(written)

        with t.subTest('refuses another id without replace'):
            make.reset_mock()
            pins.return_value = Mock(spec=Pins, ids={'tv:x.y': 4})

            with t.assertRaises(ValueError) as caught:
                t.cache.pin('tv', 'x', 5, False)

            t.assertEqual(
                str(caught.exception),
                'pin tv:x.y holds id 4, not 5; compare both ids, then give '
                '--replace to pin the new id',
            )
            pins.return_value.write.assert_not_called()
            make.assert_not_called()

        with t.subTest('refuses an id out of range'):
            pins.return_value = Mock(spec=Pins, ids={})

            with t.assertRaises(ValueError) as caught:
                t.cache.pin('tv', 'x', 1000000000, False)

            t.assertEqual(
                str(caught.exception),
                'id 1000000000; a whole number from 1 to 999999999',
            )
            pins.return_value.write.assert_not_called()

    @patch(f'{SRC}.record', autospec=True)
    @patch(f'{SRC}._name_form', autospec=True, return_value='x.y')
    @patch.object(Cache, '_pins', new_callable=PropertyMock)
    def test_unpin(
        t, pins: PropertyMock, name_form: Mock, record: Mock
    ) -> None:
        with t.subTest('removes the pin of a name'):
            pins.return_value = Mock(
                spec=Pins, ids={'tv:x.y': 5, 'movie:x.y': 6}
            )

            ret = t.cache.unpin('tv', 'X Y!')

            t.assertEqual(ret, [record.return_value])
            name_form.assert_called_once_with('X Y!')
            record.assert_called_once_with(
                'unpinned', kind='tv', name='x.y', id=5
            )
            pins.return_value.write.assert_called_once_with({'movie:x.y': 6})

        with t.subTest('refuses a name without a pin'):
            name_form.reset_mock()
            record.reset_mock()
            pins.return_value = Mock(spec=Pins, ids={'movie:x.y': 6})

            with t.assertRaises(ValueError) as caught:
                t.cache.unpin('tv', 'x')

            t.assertEqual(
                str(caught.exception), 'no pin tv:x.y; the name of a pin'
            )
            pins.return_value.write.assert_not_called()

    @patch.object(tmdb.Cache, '_expired', autospec=True)
    @patch.object(tmdb.Cache, '_entries', autospec=True)
    def test_named(t, entries: Mock, expired: Mock) -> None:
        held = Mock(spec=tmdb.Entry, joined_names={'xy', 'z'})
        other = Mock(spec=tmdb.Entry, joined_names={'z'})
        old = Mock(spec=tmdb.Entry, joined_names={'xy'})
        entries.return_value = [held, other, old]
        expired.side_effect = lambda _, entry: entry is old

        ret = t.cache.named('tv', 'X Y')

        t.assertEqual(ret, [held])
        entries.assert_called_once_with(t.cache, 'tv')

    def test_pin_names(t) -> None:
        t.cache._pins = Mock(spec=Pins)

        ret = t.cache.pin_names('tv', 7)

        t.assertEqual(ret, t.cache._pins.names.return_value)
        t.cache._pins.names.assert_called_once_with('tv', 7)

    @patch(f'{SRC}.Pins', autospec=True)
    def test__pins(t, pins_class: Mock) -> None:
        t.cache._root = Path('root')

        ret = t.cache._pins
        again = t.cache._pins

        t.assertIs(ret, pins_class.return_value)
        t.assertIs(again, ret)
        pins_class.assert_called_once_with(Path('root', 'pins.json'))

    @patch.object(Cache, '_remove', autospec=True)
    @patch.object(Cache, '_pruned_record', autospec=True)
    @patch.object(Cache, '_entries', autospec=True)
    def test_prune(
        t, entries: Mock, pruned_record: Mock, remove: Mock
    ) -> None:
        old = datetime(2000, 8, 1, tzinfo=UTC)
        tv = [
            Mock(spec=Entry, id=7, fetched=old),
            Mock(spec=Entry, id=8, fetched=NOW),
        ]
        movie = [Mock(spec=Entry, id=5, fetched=old)]
        walk = {'tv': tv, 'movie': movie}
        with t.subTest('returns an expired record per entry past its date'):
            entries.side_effect = lambda cache, kind: iter(walk[kind])
            pruned_record.side_effect = ['tv 7', 'movie 5']

            ret = t.cache.prune(False)

            t.assertEqual(ret, ['tv 7', 'movie 5'])
            t.assertEqual(
                pruned_record.mock_calls,
                [
                    call(t.cache, 'expired', 'tv', tv[0]),
                    call(t.cache, 'expired', 'movie', movie[0]),
                ],
            )
            remove.assert_not_called()

        with t.subTest('removes each file after each record is built'):
            entries.side_effect = lambda cache, kind: iter(walk[kind])
            pruned_record.reset_mock()
            pruned_record.side_effect = ['tv 7', 'movie 5']
            calls = Mock(spec=['record', 'remove'])
            calls.attach_mock(pruned_record, 'record')
            calls.attach_mock(remove, 'remove')

            ret = t.cache.prune(True)

            t.assertEqual(ret, ['tv 7', 'movie 5'])
            t.assertEqual(
                calls.mock_calls,
                [
                    call.record(t.cache, 'removed', 'tv', tv[0]),
                    call.record(t.cache, 'removed', 'movie', movie[0]),
                    call.remove(t.cache, 'tv', 7),
                    call.remove(t.cache, 'movie', 5),
                ],
            )

        with t.subTest('keeps the record of each file that it removed'):
            t.cache.skipped = []
            entries.side_effect = lambda cache, kind: iter(walk[kind])
            pruned_record.side_effect = ['tv 7', 'movie 5']
            failure = PermissionError(EACCES, 'Permission denied')
            remove.side_effect = [None, failure]

            ret = t.cache.prune(True)

            t.assertEqual(ret, ['tv 7'])
            t.assertEqual(
                t.cache.skipped,
                [
                    (
                        'skipped: movie/5.json: Permission denied; a file '
                        'that the tool can remove'
                    )
                ],
            )

    @patch(f'{SRC}.record', autospec=True)
    @patch.object(Cache, '_pins', new_callable=PropertyMock)
    def test__pruned_record(t, pins: PropertyMock, record: Mock) -> None:
        entry = Mock(
            spec=Entry, id=7, expiry=datetime(2001, 1, 28, tzinfo=UTC)
        )
        rows = (
            ('names each pin of the id', 'removed', ['x', 'x.y'], 'x,x.y'),
            ('leaves out the pin field without a pin', 'expired', [], None),
        )
        for label, head, names, pin in rows:
            with t.subTest(label):
                record.reset_mock()
                pins.return_value = Mock(spec=Pins)
                pins.return_value.names.return_value = names

                ret = t.cache._pruned_record(head, 'tv', entry)

                t.assertIs(ret, record.return_value)
                record.assert_called_once_with(
                    head, kind='tv', id=7, expiry='2001-01-28', pin=pin
                )
                pins.return_value.names.assert_called_once_with('tv', 7)

    @patch(f'{SRC}.unlink', autospec=True)
    @patch(f'{SRC}._opened', autospec=True)
    def test__remove(t, opened: Mock, unlink: Mock) -> None:
        t.cache._root = Path('root')

        t.cache._remove('tv', 7)

        opened.assert_called_once_with(Path('root', 'tv'))
        unlink.assert_called_once_with(
            '7.json', dir_fd=opened.return_value.__enter__.return_value
        )

    @patch(f'{SRC}.realpath', autospec=True, return_value='real/cache')
    def test__root(t, realpath: Mock) -> None:
        ret = t.cache._root
        again = t.cache._root

        t.assertEqual(ret, Path('real', 'cache'))
        t.assertIs(again, ret)
        realpath.assert_called_once_with(Path('cache'))

    @patch(f'{SRC}.fchmod', autospec=True)
    @patch(f'{SRC}._opened', autospec=True)
    def test__make(t, opened: Mock, fchmod: Mock) -> None:
        descriptor = opened.return_value.__enter__.return_value
        with t.subTest('makes each folder and sets mode 700 on it'):
            folders = [MagicMock(spec=Path), MagicMock(spec=Path)]

            t.cache._make(*folders)

            for folder in folders:
                folder.mkdir.assert_called_once_with(0o700)
            t.assertEqual(
                opened.call_args_list, [call(each) for each in folders]
            )
            t.assertEqual(fchmod.mock_calls, [call(descriptor, 0o700)] * 2)

        with t.subTest('keeps the mode of a folder that exists'):
            opened.reset_mock()
            fchmod.reset_mock()
            folder = MagicMock(spec=Path)
            folder.mkdir.side_effect = FileExistsError

            t.cache._make(folder)

            opened.assert_not_called()
            fchmod.assert_not_called()

        with t.subTest('refuses a cache folder without a parent folder'):
            t.cache._folder = MagicMock(spec=Path)
            t.cache._folder.__str__.return_value = 'gone/cache'
            folder = MagicMock(spec=Path)
            folder.mkdir.side_effect = FileNotFoundError

            with t.assertRaises(ValueError) as caught:
                t.cache._make(folder)

            t.assertEqual(
                str(caught.exception),
                'cache folder gone/cache has no parent folder; make its '
                'parent folder first, or give another --cache',
            )

        with t.subTest('makes each parent folder of the default path first'):
            opened.reset_mock()
            parent = MagicMock(spec=Path)
            folder = MagicMock(spec=Path)
            t.cache._parents = (parent,)

            t.cache._make(folder)

            parent.mkdir.assert_called_once_with(0o700)
            folder.mkdir.assert_called_once_with(0o700)
            t.assertEqual(opened.call_args_list, [call(parent), call(folder)])

    def test__expired(t) -> None:
        rows = (
            (
                'keeps an entry of 180 days',
                datetime(2000, 8, 7, 4, 5, 6, tzinfo=UTC),
                False,
            ),
            (
                'expires an entry of 180 days and 1 second',
                datetime(2000, 8, 7, 4, 5, 5, tzinfo=UTC),
                True,
            ),
        )
        for label, fetched, expired in rows:
            with t.subTest(label):
                entry = Mock(spec=Entry, fetched=fetched)

                ret = t.cache._expired(entry)

                t.assertIs(ret, expired)


class EntryTests(TestCase):
    """Unit tests for video_library.tmdb.Entry."""

    def setUp(t) -> None:
        t.entry = Entry(Path('answer.json'), 'TMDb answer')

    def test_kind(t) -> None:
        t.entry._document = {'kind': 'tv'}
        ret = t.entry.kind
        t.assertEqual(ret, 'tv')

    @patch.object(
        Entry, '_head', new_callable=PropertyMock, return_value='bad head'
    )
    @patch.object(Entry, '_problem', new_callable=PropertyMock)
    def test__document(t, problem: PropertyMock, head: PropertyMock) -> None:
        with t.subTest('returns the parsed document of the entry form'):
            t.entry._parsed = {'kind': 'tv'}
            problem.return_value = None

            ret = t.entry._document

            t.assertEqual(ret, {'kind': 'tv'})

        with t.subTest('raises the first problem of the document'):
            t.entry.__dict__.pop('_document', None)
            problem.return_value = 'member problem'

            with t.assertRaises(ValueError) as caught:
                t.entry._document

            t.assertEqual(str(caught.exception), 'bad head: member problem')

    @patch.object(Entry, '_facts_problem', new_callable=PropertyMock)
    @patch(f'{SRC}._object_problems', autospec=True)
    def test__problem(
        t, object_problems: Mock, facts_problem: PropertyMock
    ) -> None:
        with t.subTest('names a document that is no object'):
            t.entry._parsed = ['x']

            ret = t.entry._problem

            t.assertEqual(
                ret,
                'not a JSON object; an object with format, version, kind, '
                'id, language, fetched, feeder, pages, facts',
            )

        with t.subTest('returns the first problem of the members'):
            t.entry._parsed = {'kind': 'tv'}
            object_problems.return_value = iter(['member', 'other member'])

            ret = t.entry._problem

            t.assertEqual(ret, 'member')
            object_problems.assert_called_once_with(
                {'kind': 'tv'}, tmdb._ENTRY, ''
            )

        with t.subTest('returns the problem of the facts after the members'):
            t.entry._parsed = {'kind': 'tv'}
            object_problems.return_value = iter([])
            facts_problem.return_value = 'facts problem'

            ret = t.entry._problem

            t.assertEqual(ret, 'facts problem')

        with t.subTest('returns None for a document of the entry form'):
            t.entry._parsed = {'kind': 'tv'}
            object_problems.return_value = iter([])
            facts_problem.return_value = None

            ret = t.entry._problem

            t.assertIsNone(ret)

    @patch(f'{SRC}.BadMember', Refusal)
    @patch(f'{SRC}._depth', autospec=True)
    @patch(f'{SRC}._members', autospec=True)
    @patch.object(Entry, '_text', new_callable=PropertyMock)
    @patch.object(
        Entry, '_head', new_callable=PropertyMock, return_value='bad head'
    )
    def test__parsed(
        t, head: PropertyMock, text: PropertyMock, members: Mock, depth: Mock
    ) -> None:
        with t.subTest('parses the JSON text of the file'):
            t.entry.__dict__.pop('_parsed', None)
            text.return_value = '{"a": [1.5]}'
            depth.return_value = 6
            members.side_effect = dict

            ret = t.entry._parsed

            t.assertEqual(ret, {'a': [1.5]})
            depth.assert_called_once_with('{"a": [1.5]}')
            members.assert_called_once_with([('a', [1.5])])

        with t.subTest('refuses more than 6 levels of objects and lists'):
            t.entry.__dict__.pop('_parsed', None)
            text.return_value = '[]'
            depth.return_value = 7
            members.reset_mock()

            with t.assertRaises(ValueError) as caught:
                t.entry._parsed

            t.assertEqual(
                str(caught.exception),
                'bad head: more than 6 levels of objects and lists; a JSON '
                'object of the entry form',
            )
            members.assert_not_called()

        with t.subTest('refuses a member that _members refuses'):
            t.entry.__dict__.pop('_parsed', None)
            text.return_value = '{"a": 1}'
            depth.return_value = 1
            members.side_effect = Refusal('member detail')

            with t.assertRaises(ValueError) as caught:
                t.entry._parsed

            t.assertEqual(caught.exception.reason, 'member detail')

        with t.subTest('refuses a text that is not JSON'):
            t.entry.__dict__.pop('_parsed', None)
            text.return_value = '{'
            depth.return_value = 1

            with t.assertRaises(ValueError) as caught:
                t.entry._parsed

            t.assertRegex(
                str(caught.exception),
                r'^bad head: not JSON: .+; a JSON object of the entry form$',
            )

    @patch(f'{SRC}.BadFile', Refusal)
    @patch(f'{SRC}.read_whole', autospec=True)
    @patch.object(
        Entry, '_head', new_callable=PropertyMock, return_value='bad head'
    )
    def test__text(t, head: PropertyMock, read_whole: Mock) -> None:
        with t.subTest('reads the text of the file without a link'):
            t.entry.__dict__.pop('_text', None)
            t.entry._path = Mock(spec=Path)
            t.entry._path.is_symlink.return_value = False
            read_whole.return_value = 'é'.encode()

            ret = t.entry._text

            t.assertEqual(ret, 'é')
            read_whole.assert_called_once_with(
                t.entry._path, 4194304, 'TMDb answer', flags=O_NOFOLLOW
            )

        with t.subTest('keeps the error of a missing file'):
            t.entry.__dict__.pop('_text', None)
            t.entry._path = Mock(spec=Path)
            t.entry._path.is_symlink.return_value = False
            read_whole.side_effect = FileNotFoundError

            with t.assertRaises(FileNotFoundError):
                t.entry._text

        rows = (
            (
                'refuses a symbolic link',
                True,
                None,
                b'{}',
                'a symbolic link; a regular file',
            ),
            (
                'refuses a file that read_whole refuses',
                False,
                Refusal('file detail'),
                b'{}',
                'file detail',
            ),
            (
                'refuses a file that cannot be read',
                False,
                PermissionError(13, 'Permission denied'),
                b'{}',
                'Permission denied; a file that the tool can read',
            ),
            (
                'refuses a text that is not UTF-8',
                False,
                None,
                b'{"a": "' + bytes([255]) + b'"}',
                (
                    "not UTF-8: 'utf-8' codec can't decode byte 0xff in position "
                    '7: invalid start byte; a JSON object of the entry form'
                ),
            ),
        )
        for label, link, refusal, data, reason in rows:
            with t.subTest(label):
                t.entry.__dict__.pop('_text', None)
                t.entry._path = Mock(spec=Path)
                t.entry._path.is_symlink.return_value = link
                read_whole.side_effect = refusal
                read_whole.return_value = data

                with t.assertRaises(ValueError) as caught:
                    t.entry._text

                t.assertEqual(caught.exception.reason, reason)

    def test__head(t) -> None:
        ret = t.entry._head
        t.assertEqual(ret, 'bad TMDb answer answer.json')

    @patch.object(Entry, '_facts_rules', new_callable=PropertyMock)
    @patch(f'{SRC}._object_problems', autospec=True)
    def test__facts_problem(
        t, object_problems: Mock, facts_rules: PropertyMock
    ) -> None:
        with t.subTest('returns the first problem of the facts'):
            t.entry._parsed = {'facts': sentinel.facts}
            facts_rules.return_value = sentinel.rules
            object_problems.return_value = iter(['facts', 'other facts'])

            ret = t.entry._facts_problem

            t.assertEqual(ret, 'facts')
            object_problems.assert_called_once_with(
                sentinel.facts, sentinel.rules, 'facts'
            )

        with t.subTest('returns None for facts that meet their rules'):
            t.entry._parsed = {'facts': sentinel.facts}
            object_problems.return_value = iter([])

            ret = t.entry._facts_problem

            t.assertIsNone(ret)

    def test__facts_rules(t) -> None:
        t.entry._parsed = {'kind': 'movie'}
        ret = t.entry._facts_rules
        t.assertEqual(
            list(ret), ['title', 'original_title', 'year', 'runtime']
        )

    def test_id(t) -> None:
        t.entry._document = {'id': 7}
        ret = t.entry.id
        t.assertEqual(ret, 7)

    def test_title(t) -> None:
        t.entry._document = {'facts': {'title': 'x'}}
        ret = t.entry.title
        t.assertEqual(ret, 'x')

    def test_fetched(t) -> None:
        t.entry._document = {'fetched': '2001-02-03T04:05:06Z'}
        ret = t.entry.fetched
        t.assertEqual(ret, NOW)

    def test_data(t) -> None:
        t.entry._document = {'b': 'é', 'a': 1}
        ret = t.entry.data
        t.assertEqual(ret, '{"b":"é","a":1}\n'.encode())

    def test_summary(t) -> None:
        with t.subTest('names a film by its kind and id'):
            t.entry._document = {'kind': 'movie', 'id': 5}

            ret = t.entry.summary

            t.assertEqual(ret, 'movie 5')

        with t.subTest('counts the seasons and episodes of a show'):
            t.entry._document = {
                'kind': 'tv',
                'id': 7,
                'facts': {
                    'seasons': [{'episodes': [1, 2]}, {'episodes': [3]}]
                },
            }

            ret = t.entry.summary

            t.assertEqual(ret, 'tv 7, 2 seasons, 3 episodes')

        with t.subTest('names 1 season and 1 episode in the singular'):
            t.entry._document = {
                'kind': 'tv',
                'id': 7,
                'facts': {'seasons': [{'episodes': [1]}]},
            }

            ret = t.entry.summary

            t.assertEqual(ret, 'tv 7, 1 season, 1 episode')

    def test__season_count(t) -> None:
        t.entry._document = {'facts': {'seasons': [{}, {}, {}]}}
        ret = t.entry._season_count
        t.assertEqual(ret, 3)

    def test__facts(t) -> None:
        t.entry._document = {'facts': {'title': 'x'}}
        ret = t.entry._facts
        t.assertEqual(ret, {'title': 'x'})

    def test__episode_count(t) -> None:
        t.entry._document = {
            'facts': {'seasons': [{'episodes': [1, 2]}, {'episodes': [3]}]}
        }
        ret = t.entry._episode_count
        t.assertEqual(ret, 3)

    @patch.object(
        Entry, '_film_record', new_callable=PropertyMock, return_value='film'
    )
    @patch.object(
        Entry, '_title_record', new_callable=PropertyMock, return_value='title'
    )
    @patch(
        f'{SRC}._season_record',
        autospec=True,
        side_effect=lambda season: f'season {season["number"]}',
    )
    def test_lines(t, season_record: Mock, *_: PropertyMock) -> None:
        with t.subTest('holds the record of a film'):
            t.entry._document = {'kind': 'movie'}

            ret = t.entry.lines

            t.assertEqual(ret, ['film'])

        with t.subTest('holds the record of a show and of each season'):
            t.entry._document = {
                'kind': 'tv',
                'facts': {'seasons': [{'number': 0}, {'number': 1}]},
            }

            ret = t.entry.lines

            t.assertEqual(ret, ['title', 'season 0', 'season 1'])

    @patch(f'{SRC}.record', autospec=True)
    def test__film_record(t, record: Mock) -> None:
        t.entry._document = {
            'id': 5,
            'fetched': '2001-02-03T04:05:06Z',
            'facts': {'title': 'f', 'year': 2002, 'runtime': 90},
        }

        ret = t.entry._film_record

        t.assertIs(ret, record.return_value)
        record.assert_called_once_with(
            'film',
            id=5,
            title='f',
            original_title=None,
            year=2002,
            runtime=90,
            fetched='2001-02-03T04:05:06Z',
        )

    @patch(f'{SRC}.record', autospec=True)
    def test__title_record(t, record: Mock) -> None:
        t.entry._document = {
            'id': 7,
            'fetched': '2001-02-03T04:05:06Z',
            'facts': {'title': 'x', 'original_title': 'w'},
        }

        ret = t.entry._title_record

        t.assertIs(ret, record.return_value)
        record.assert_called_once_with(
            'title',
            id=7,
            title='x',
            original_title='w',
            year=None,
            fetched='2001-02-03T04:05:06Z',
        )

    @patch(
        f'{SRC}._episode_record',
        autospec=True,
        side_effect=lambda season, episode: f'{season} {episode["number"]}',
    )
    def test_episode_lines(t, episode_record: Mock) -> None:
        t.entry._document = {
            'kind': 'tv',
            'id': 7,
            'facts': {
                'seasons': [
                    {'number': 0, 'episodes': [{'number': 1}]},
                    {'number': 1, 'episodes': [{'number': 1}, {'number': 2}]},
                ]
            },
        }

        with t.subTest('returns the record of each episode of the season'):
            ret = t.entry.episode_lines(1)

            t.assertEqual(ret, ['1 1', '1 2'])

        with t.subTest('refuses a season that the show lacks'):
            with t.assertRaises(ValueError) as caught:
                t.entry.episode_lines(2)

            t.assertEqual(
                str(caught.exception),
                'tv 7 holds no season 2; run lookup show without --season '
                'for its seasons',
            )

    def test_expiry(t) -> None:
        t.entry._document = {'fetched': '2001-02-03T04:05:06Z'}
        ret = t.entry.expiry
        t.assertEqual(ret, datetime(2001, 8, 2, 4, 5, 6, tzinfo=UTC))

    @patch(
        f'{SRC}.slug',
        autospec=True,
        side_effect=lambda text: text.lower().strip('!'),
    )
    @patch.object(Entry, '_titles', new_callable=PropertyMock)
    def test_names(t, titles: PropertyMock, slug: Mock) -> None:
        rows = (
            ('holds the slug of each title', ('X', 'W'), {'x', 'w'}),
            ('leaves out an empty slug', ('!!', ''), set()),
        )
        for label, both, names in rows:
            with t.subTest(label):
                titles.return_value = both

                ret = t.entry.names

                t.assertEqual(ret, names)

    @patch(f'{SRC}.Entry._titles', new_callable=PropertyMock)
    def test_joined_names(t, titles: PropertyMock) -> None:
        titles.return_value = ('Word Word', '')
        ret = t.entry.joined_names
        t.assertEqual(ret, {'wordword'})

    def test__titles(t) -> None:
        rows = (
            (
                'holds the title and the original title',
                {'title': 'x', 'original_title': 'w'},
                ('x', 'w'),
            ),
            (
                'holds an empty text without an original title',
                {'title': 'x'},
                ('x', ''),
            ),
        )
        for label, facts, titles in rows:
            with t.subTest(label):
                t.entry._document = {'facts': facts}

                ret = t.entry._titles

                t.assertEqual(ret, titles)

    def test_year(t) -> None:
        for facts, year in (({'year': 2001}, 2001), ({}, None)):
            with t.subTest(year):
                t.entry._document = {'facts': facts}

                ret = t.entry.year

                t.assertEqual(ret, year)

    @patch(f'{SRC}.record', autospec=True)
    def test_candidate(t, record: Mock) -> None:
        t.entry._document = {'id': 7, 'facts': {'title': 'x', 'year': 2001}}

        ret = t.entry.candidate

        t.assertIs(ret, record.return_value)
        record.assert_called_once_with('candidate', id=7, title='x', year=2001)

    def test_regular_seasons(t) -> None:
        t.entry._document = {
            'facts': {
                'seasons': [
                    {'number': 0, 'episodes': []},
                    {'number': 1, 'episodes': []},
                    {'number': 2, 'episodes': []},
                ]
            }
        }

        ret = t.entry.regular_seasons

        t.assertEqual(ret, 2)

    @patch(
        f'{SRC}._real_title',
        autospec=True,
        side_effect=lambda title: f'<{title}>',
    )
    def test_episodes(t, _real_title: Mock) -> None:
        t.entry._document = {
            'facts': {
                'seasons': [
                    {
                        'number': 1,
                        'episodes': [
                            {'number': 1, 'title': 'f1'},
                            {'number': 2},
                        ],
                    },
                ]
            }
        }

        ret = t.entry.episodes

        t.assertEqual(ret, {(1, 1): '<f1>', (1, 2): '<>'})


class PinsTests(TestCase):
    """Unit tests for video_library.tmdb.Pins."""

    def setUp(t) -> None:
        t.path = MagicMock(spec=Path)
        t.path.__str__.return_value = 'cache/pins.json'
        t.pins = Pins(t.path)

    @patch.object(Pins, '_parsed', new_callable=PropertyMock)
    def test_ids(t, parsed: PropertyMock) -> None:
        with t.subTest('returns the id of each key'):
            parsed.return_value = {'tv:x.y': 5, 'movie:a-b.c': 999999999}

            ret = t.pins.ids

            t.assertEqual(ret, {'tv:x.y': 5, 'movie:a-b.c': 999999999})

        for error in (
            FileNotFoundError(ENOENT, 'x'),
            NotADirectoryError(ENOTDIR, 'x'),
            OSError(ELOOP, 'x'),
        ):
            with t.subTest('returns no key without a pin file', error=error):
                parsed.side_effect = error

                ret = t.pins.ids

                t.assertEqual(ret, {})

        with t.subTest('stops on a pin file that the tool cannot read'):
            parsed.side_effect = PermissionError(EACCES, 'Permission denied')

            with t.assertRaises(ValueError) as caught:
                t.pins.ids

            t.assertEqual(
                str(caught.exception),
                'bad pin file cache/pins.json: Permission denied; a file that '
                'the tool can read',
            )

        form = 'a JSON object of keys tv:<name form> or movie:<name form>, each with an id from 1 to 999999999'
        rows = (
            ('not an object', [1], f'a list of 1 item; {form}'),
            (
                'a key of a path form',
                {'tv:../x': 1},
                f'member "tv:../x": 1; {form}',
            ),
            (
                'a key of another kind',
                {'show:x': 1},
                f'member "show:x": 1; {form}',
            ),
            (
                'a key with a control character',
                {'tv:x\x01': 1},
                f'member "tv:x\\u0001": 1; {form}',
            ),
            ('an id as a text', {'tv:x': '5'}, f'member "tv:x": "5"; {form}'),
            (
                'an id as a list',
                {'tv:x': [5]},
                f'member "tv:x": a list of 1 item; {form}',
            ),
            ('an id of 0', {'tv:x': 0}, f'member "tv:x": 0; {form}'),
            ('an id of true', {'tv:x': True}, f'member "tv:x": true; {form}'),
        )
        for label, value, reason in rows:
            with t.subTest(label):
                parsed.side_effect = None
                parsed.return_value = value

                with t.assertRaises(ValueError) as caught:
                    t.pins.ids

                t.assertEqual(
                    str(caught.exception),
                    f'bad pin file cache/pins.json: {reason}',
                )

    @patch.object(Pins, 'ids', new_callable=PropertyMock)
    def test_names(t, ids: PropertyMock) -> None:
        ids.return_value = {'tv:x.y': 7, 'tv:a': 7, 'movie:x': 7, 'tv:b': 8}

        ret = t.pins.names('tv', 7)

        t.assertEqual(ret, ['a', 'x.y'])

    @patch(f'{SRC}.read_whole', autospec=True)
    def test__parsed(t, read_whole: Mock) -> None:
        with t.subTest('returns the JSON text of the file'):
            t.path.is_symlink.return_value = False
            read_whole.side_effect = [b'{"tv:x":5}']

            ret = t.pins._parsed

            t.assertEqual(ret, {'tv:x': 5})
            read_whole.assert_called_once_with(
                t.path, 1048576, 'pin file', flags=O_NOFOLLOW
            )

        with t.subTest('raises FileNotFoundError without the file'):
            t.path.is_symlink.return_value = False
            read_whole.side_effect = FileNotFoundError

            with t.assertRaises(FileNotFoundError):
                t.pins._parsed

        rows = (
            ('a symbolic link', True, b'', 'a symbolic link; a regular file'),
            ('a refused file', False, tmdb.BadFile('a reason'), 'a reason'),
            (
                'a repeated key',
                False,
                b'{"tv:x":1,"tv:x":2}',
                'member "tv:x" 2 times; one value per member',
            ),
            (
                'not JSON',
                False,
                b'{',
                (
                    'not JSON: Expecting property name enclosed in double quotes: '
                    'line 1 column 2 (char 1); a JSON object of keys tv:<name form> or movie:<name form>, each with an id from 1 to 999999999'
                ),
            ),
        )
        for label, link, effect, reason in rows:
            with t.subTest(label):
                t.path.is_symlink.return_value = link
                read_whole.side_effect = [effect]

                with t.assertRaises(ValueError) as caught:
                    t.pins._parsed

                t.assertEqual(
                    str(caught.exception),
                    f'bad pin file cache/pins.json: {reason}',
                )

    def test__head(t) -> None:
        ret = t.pins._head

        t.assertEqual(ret, 'bad pin file cache/pins.json')

    @patch(f'{SRC}.write_whole', autospec=True)
    def test_write(t, write_whole: Mock) -> None:
        with t.subTest('writes the ids in the order of the keys'):
            t.pins.write({'tv:x': 5, 'movie:a': 6})

            write_whole.assert_called_once_with(
                t.path,
                b'{"movie:a":6,"tv:x":5}\n',
                'pin file',
                mode=0o600,
                flags=O_NOFOLLOW,
            )

        with t.subTest('refuses a text of more than 1 MiB'):
            write_whole.reset_mock()

            with t.assertRaises(ValueError) as caught:
                t.pins.write({'tv:' + 'x' * 1048576: 5})

            t.assertEqual(
                str(caught.exception),
                'pin file cache/pins.json of 1048586 bytes; a pin file of at '
                'most 1048576 bytes: remove a pin first',
            )
            write_whole.assert_not_called()


class PinCommandTests(TestCase):
    """Unit tests for video_library.tmdb.pin_command."""

    def test_command(t) -> None:
        with t.subTest('default parameters'):
            ret = tmdb.pin_command('x')
            t.assertEqual(ret, 'lookup pin --kind tv --name x --id <id>')

        with t.subTest('gives the name form and the id'):
            ret = tmdb.pin_command('Show X (2001)', 7)
            t.assertEqual(
                ret, 'lookup pin --kind tv --name show.x.2001 --id 7'
            )

        with t.subTest('gives the kind'):
            ret = tmdb.pin_command('x', 7, kind='film')
            t.assertEqual(ret, 'lookup pin --kind film --name x --id 7')

        with t.subTest('replaces a held pin'):
            ret = tmdb.pin_command('x', 7, replace=True)
            t.assertEqual(
                ret, 'lookup pin --kind tv --name x --replace --id 7'
            )

        with t.subTest('removes a pin'):
            ret = tmdb.pin_command('x', kind='film', remove=True)
            t.assertEqual(ret, 'lookup pin --kind film --name x --remove')

        for kind, placeholder in (('tv', '<show>'), ('film', '<movie>')):
            with t.subTest('leaves the name to give', kind=kind):
                ret = tmdb.pin_command(None, 7, kind=kind)
                t.assertEqual(
                    ret,
                    f'lookup pin --kind {kind} --id 7 --name {placeholder}',
                )


class MissTests(TestCase):
    """Unit tests for video_library.tmdb.Miss."""

    def test_holds_the_lines_that_it_prints(t) -> None:
        ret = Miss('miss: tv 7', 'candidate\tid=7')

        t.assertIsInstance(ret, ValueError)
        t.assertEqual(str(ret), 'miss: tv 7')
        t.assertEqual(ret.lines, ['miss: tv 7', 'candidate\tid=7'])


class BadEntryTests(TestCase):
    """Unit tests for video_library.tmdb._BadEntry."""

    def test_holds_the_stop_line_and_its_reason(t) -> None:
        ret = _BadEntry('bad head', 'not JSON')

        t.assertIsInstance(ret, ValueError)
        t.assertEqual(str(ret), 'bad head: not JSON')
        t.assertEqual(ret.reason, 'not JSON')


class RenamedTests(TestCase):
    """Unit tests for video_library.tmdb._renamed."""

    @patch(f'{SRC}.slug', autospec=True)
    def test_compares_the_slugs_or_the_titles(t, slug: Mock) -> None:
        slugs = {'A b': 'a-b', 'a: B': 'a-b', 'C': 'c', 'ΑΒ': '', 'αβ': ''}
        rows = (
            ('a title of the same slug', 'A b', 'a: B', False),
            ('a title of another slug', 'A b', 'C', True),
            ('a title without a slug in another case', 'ΑΒ', 'αβ', False),
            ('another title without a slug', 'ΑΒ', 'ΓΔ', True),
            ('a title without a slug over a title with one', 'ΑΒ', 'C', True),
        )
        for label, title, stored, expected in rows:
            with t.subTest(label):
                slug.side_effect = lambda text: slugs.get(text, '')
                ret = _renamed(title, stored)
                t.assertIs(ret, expected)


class NameFormTests(TestCase):
    """Unit tests for video_library.tmdb._name_form."""

    @patch(f'{SRC}.slug', autospec=True, return_value='x.y')
    def test_returns_the_name_form_of_a_name(t, slug: Mock) -> None:
        ret = _name_form('X Y!')

        t.assertEqual(ret, 'x.y')
        slug.assert_called_once_with('X Y!')

    @patch(f'{SRC}.slug', autospec=True, return_value='')
    def test_refuses_a_name_with_an_empty_name_form(t, slug: Mock) -> None:
        with t.assertRaises(ValueError) as caught:
            _name_form('\t!')

        t.assertEqual(
            str(caught.exception),
            'name "\\t!" has an empty name form; pin the name that the '
            'library folder uses',
        )


class OpenedTests(TestCase):
    """Unit tests for video_library.tmdb._opened."""

    @patch(f'{SRC}.close', autospec=True)
    @patch(f'{SRC}.os_open', autospec=True)
    def test_yields_a_descriptor_that_refuses_a_link(
        t, os_open: Mock, close: Mock
    ) -> None:
        with _opened(Path('cache')) as ret:
            closed_inside = close.call_count

        t.assertEqual(closed_inside, 0)
        t.assertIs(ret, os_open.return_value)
        os_open.assert_called_once_with(
            Path('cache'), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC
        )
        close.assert_called_once_with(os_open.return_value)

    @patch(f'{SRC}.close', autospec=True)
    @patch(f'{SRC}.os_open', autospec=True)
    def test_closes_the_descriptor_after_a_stop(
        t, os_open: Mock, close: Mock
    ) -> None:
        with t.assertRaises(OSError), _opened(Path('cache')):
            raise OSError

        close.assert_called_once_with(os_open.return_value)


class DepthTests(TestCase):
    """Unit tests for video_library.tmdb._depth."""

    def test_counts_the_levels_of_objects_and_lists(t) -> None:
        rows = (
            ('a value without a level', '7', 0),
            ('an object in a list', '[{"a": 1}, []]', 2),
            ('brackets in a text', '{"a": "[[{\\"]]"}', 1),
            ('50000 levels', '[' * 50000 + ']' * 50000, 50000),
            ('a text without its closing quote', '[{"a": "[[', 2),
        )
        for label, text, expected in rows:
            with t.subTest(label):
                ret = _depth(text)
                t.assertEqual(ret, expected)

    def test_scans_an_open_text_in_linear_time(t) -> None:
        text = '"' + '\\"' * 32767
        start = perf_counter()

        ret = _depth(text)

        t.assertEqual(ret, 0)
        t.assertLess(perf_counter() - start, 1)


class MembersTests(TestCase):
    """Unit tests for video_library.tmdb._members."""

    def test_returns_the_object_of_the_members(t) -> None:
        ret = _members([('a', 1), ('b', chr(0xD800))])
        t.assertEqual(ret, {'a': 1, 'b': chr(0xD800)})

    def test_refuses_a_member_that_comes_2_times(t) -> None:
        with t.assertRaises(ValueError) as caught:
            _members([('a', 1), ('a', 2)])

        t.assertEqual(
            str(caught.exception), 'member "a" 2 times; one value per member'
        )


class ShownValueTests(TestCase):
    """Unit tests for video_library.tmdb._shown_value."""

    @patch(f'{SRC}.shown', autospec=True, side_effect=lambda text: f'<{text}>')
    @patch(
        f'{SRC}.counted',
        autospec=True,
        side_effect=lambda count, noun: f'{count} {noun}',
    )
    def test_shows_a_value_for_a_stop_line(
        t, counted: Mock, shown: Mock
    ) -> None:
        rows = (
            ('an object by its size', {'NOTE': 1}, 'an object of 1 member'),
            ('a list by its size', [{'NOTE': 1}, 2], 'a list of 2 item'),
            ('another value in its JSON form', 'x', '<"x">'),
        )
        for label, value, expected in rows:
            with t.subTest(label):
                ret = _shown_value(value)
                t.assertEqual(ret, expected)


class ObjectProblemsTests(TestCase):
    """Unit tests for video_library.tmdb._object_problems."""

    @patch(f'{SRC}._form', autospec=True, return_value='the form')
    @patch(f'{SRC}._problems_of', autospec=True)
    def test_yields_each_problem_of_an_object(
        t, problems_of: Mock, form: Mock
    ) -> None:
        with t.subTest('yields a value that is no object'):
            ret = list(_object_problems(['a'], RULES, 'facts'))

            t.assertEqual(
                ret, ['member facts: a list of 1 item; an object with a, b']
            )

        with t.subTest('yields an unknown member'):
            problems_of.return_value = iter([])

            ret = list(_object_problems({'a': 1, 'c': 2}, RULES, 'facts'))

            t.assertEqual(
                ret, ['member "facts.c": unknown; an object with a, b']
            )

        with t.subTest('yields an unknown member name in its JSON form'):
            problems_of.return_value = iter([])

            ret = list(
                _object_problems({'x\u200b': 1, 'x\\u200b': 2}, RULES, '')
            )

            t.assertEqual(
                ret,
                [
                    'member "x\\u200b": unknown; an object with a, b',
                    'member "x\\\\u200b": unknown; an object with a, b',
                    'member a: missing; the form',
                ],
            )

        with t.subTest('yields a missing member that its rule requires'):
            form.reset_mock()

            ret = list(_object_problems({}, RULES, ''))

            t.assertEqual(ret, ['member a: missing; the form'])
            form.assert_called_once_with('rule a')

        with t.subTest('yields the problems of each member by its rule'):
            problems_of.reset_mock()
            problems_of.side_effect = [
                iter(['a problem']),
                iter(['b problem']),
            ]

            ret = list(_object_problems({'a': 1, 'b': 2}, RULES, 'facts'))

            t.assertEqual(ret, ['a problem', 'b problem'])
            t.assertEqual(
                problems_of.mock_calls,
                [call(1, 'rule a', 'facts.a'), call(2, 'rule b', 'facts.b')],
            )


class JoinedTests(TestCase):
    """Unit tests for video_library.tmdb._joined."""

    def test_returns_the_member_path_of_a_member(t) -> None:
        with t.subTest('names a member of the document by its name'):
            ret = _joined('', 'kind')
            t.assertEqual(ret, 'kind')

        with t.subTest('names a member of an object by its path'):
            ret = _joined('facts', 'title')
            t.assertEqual(ret, 'facts.title')


class ProblemsOfTests(TestCase):
    """Unit tests for video_library.tmdb._problems_of."""

    @patch(f'{SRC}._list_problems', autospec=True)
    @patch(f'{SRC}._object_problems', autospec=True)
    def test_yields_the_problems_of_an_object_or_a_list(
        t, object_problems: Mock, list_problems: Mock
    ) -> None:
        with t.subTest('passes an object to _object_problems'):
            object_problems.return_value = iter(['object problem'])

            ret = list(_problems_of(sentinel.value, RULES, 'facts'))

            t.assertEqual(ret, ['object problem'])
            object_problems.assert_called_once_with(
                sentinel.value, RULES, 'facts'
            )

        with t.subTest('passes a list to _list_problems with its list rule'):
            list_problems.return_value = iter(['list problem'])

            ret = list(
                _problems_of(sentinel.value, [sentinel.rule, 1, 9], 'pages')
            )

            t.assertEqual(ret, ['list problem'])
            list_problems.assert_called_once_with(
                sentinel.value, [sentinel.rule, 1, 9], 'pages'
            )

    @patch(f'{SRC}._form', autospec=True, return_value='the form')
    @patch(f'{SRC}._fits', autospec=True)
    def test_yields_a_value_that_breaks_its_rule(
        t, fits: Mock, form: Mock
    ) -> None:
        with t.subTest('yields nothing for a value that fits'):
            fits.return_value = True

            ret = list(_problems_of('x', '', 'facts.title'))

            t.assertEqual(ret, [])
            fits.assert_called_once_with('x', '')

        with t.subTest('yields the member, the value and the form'):
            fits.return_value = False

            ret = list(_problems_of('x', '', 'facts.title'))

            t.assertEqual(ret, ['member facts.title: "x"; the form'])
            form.assert_called_once_with('')

    @patch(f'{SRC}._fits', autospec=True, return_value=True)
    def test_yields_the_first_refused_character_of_a_text(t, *_: Mock) -> None:
        refused = (
            ('a control character', 'x' + chr(0x7) + chr(0xE000), 'U+0007'),
            ('a C1 control character', 'x' + chr(0x85), 'U+0085'),
            ('a lone surrogate', 'x' + chr(0xD800), 'U+D800'),
            ('a line separator', 'x' + chr(0x2028), 'U+2028'),
            ('a paragraph separator', 'x' + chr(0x2029), 'U+2029'),
            ('an override of text direction', 'x' + chr(0x202E), 'U+202E'),
            ('an isolate of text direction', 'x' + chr(0x2066), 'U+2066'),
            ('a private-use character', 'x' + chr(0xE000), 'U+E000'),
            ('a plane-16 private-use character', chr(0x10FFFD), 'U+10FFFD'),
        )
        for label, text, code in refused:
            with t.subTest(f'refuses {label}'):
                ret = list(_problems_of(text, '', 'w'))
                t.assertEqual(
                    ret, [f'member w: holds {code}; remove it from the answer']
                )
        accepted = (
            ('a zero-width non-joiner', 'x' + chr(0x200C)),
            ('a soft hyphen', 'x' + chr(0xAD)),
            ('a right-to-left mark', 'x' + chr(0x200F)),
            ('an unassigned code point', 'x' + chr(0x378)),
        )
        for label, text in accepted:
            with t.subTest(f'accepts {label}'):
                ret = list(_problems_of(text, '', 'w'))
                t.assertEqual(ret, [])


class ListProblemsTests(TestCase):
    """Unit tests for video_library.tmdb._list_problems."""

    @patch(f'{SRC}._form', autospec=True, return_value='the form')
    @patch(f'{SRC}._problems_of', autospec=True)
    def test_yields_each_problem_of_a_list(
        t, problems_of: Mock, form: Mock
    ) -> None:
        rule = [sentinel.rule, 1, 2]
        cases = (
            ('yields a value that is no list', 'x', 'member pages: "x"'),
            ('yields an empty list', [], 'member pages: a list of 0 items'),
            (
                'yields a list over the most items',
                [1] * 3,
                'member pages: a list of 3 items',
            ),
        )
        for label, value, start in cases:
            with t.subTest(label):
                form.reset_mock()

                ret = list(_list_problems(value, rule, 'pages'))

                t.assertEqual(ret, [f'{start}; the form'])
                form.assert_called_once_with(rule)

        with t.subTest('yields nothing for an empty list that fits'):
            ret = list(_list_problems([], [sentinel.rule, 0, 2], 'pages'))
            t.assertEqual(ret, [])

        with t.subTest('yields the problems of each item by the item rule'):
            problems_of.side_effect = [iter(['first problem']), iter([])]

            ret = list(_list_problems(['a', 'b'], rule, 'pages'))

            t.assertEqual(ret, ['first problem'])
            t.assertEqual(
                problems_of.mock_calls,
                [
                    call('a', sentinel.rule, 'pages.1'),
                    call('b', sentinel.rule, 'pages.2'),
                ],
            )

        with t.subTest('yields a number that 2 items hold'):
            problems_of.side_effect = None
            problems_of.return_value = iter([])
            items = [{'number': 1}, {'number': 1}]

            ret = list(_list_problems(items, rule, 'facts.seasons'))

            t.assertEqual(
                ret,
                [
                    'member facts.seasons.2.number: 1 2 times; one item per number'
                ],
            )


class FormTests(TestCase):
    """Unit tests for video_library.tmdb._form."""

    def test_returns_the_form_that_a_rule_asks_for(t) -> None:
        cases = (
            (range(1, 10), 'a whole number from 1 to 9'),
            (('tv', 'movie'), '"tv" or "movie"'),
            (['', 2, 9], 'a list of 2 to 9 items'),
            (dict, 'an object'),
            (date, 'a day in the form YYYY-MM-DD'),
            (
                datetime,
                'a time in UTC from 2000 on, in the form YYYY-MM-DDTHH:MM:SSZ',
            ),
            (
                'https://w/',
                'a text of at most 300 characters that starts with https://w/',
            ),
            ('', 'a text of 1 to 300 characters'),
        )
        for rule, expected in cases:
            with t.subTest(expected):
                ret = _form(rule)
                t.assertEqual(ret, expected)


class FitsTests(TestCase):
    """Unit tests for video_library.tmdb._fits."""

    def test_returns_whether_a_value_meets_its_rule(t) -> None:
        cases = (
            ('a whole number in the range', 5, range(1, 10), True),
            ('a number out of the range', 10, range(1, 10), False),
            ('true in place of a number', True, range(2), False),
            ('a float in place of a number', 1.0, range(2), False),
            ('one of the allowed values', 'tv', ('tv', 'movie'), True),
            ('another value', 'other', ('tv', 'movie'), False),
            ('true in place of 1', True, (1,), False),
            ('an object', {}, dict, True),
            ('a list in place of an object', [], dict, False),
            ('a text', 'x', '', True),
            ('an empty text', '', '', False),
            ('a text of 301 characters', 'x' * 301, '', False),
            ('a number in place of a text', 5, '', False),
            (
                'a text with the start of its rule',
                'https://w/x',
                'https://w/',
                True,
            ),
            ('a text with another start', 'http://w/x', 'https://w/', False),
        )
        for label, value, rule, expected in cases:
            with t.subTest(label):
                ret = _fits(value, rule)
                t.assertIs(ret, expected)

    @patch(f'{SRC}._is_form', autospec=True, return_value=True)
    def test_tests_a_day_or_a_time_by_its_form(t, is_form: Mock) -> None:
        with t.subTest('a day'):
            ret = _fits('2001-02-03', date)

            t.assertIs(ret, True)
            is_form.assert_called_once_with('2001-02-03', '%Y-%m-%d')

        with t.subTest('a time'):
            is_form.reset_mock()

            ret = _fits('2001-02-03T04:05:06Z', datetime)

            t.assertIs(ret, True)
            is_form.assert_called_once_with(
                '2001-02-03T04:05:06Z', '%Y-%m-%dT%H:%M:%SZ'
            )

        with t.subTest('a time before 2000'):
            is_form.reset_mock()

            ret = _fits('1999-12-31T23:59:59Z', datetime)

            t.assertIs(ret, False)
            is_form.assert_called_once_with(
                '1999-12-31T23:59:59Z', '%Y-%m-%dT%H:%M:%SZ'
            )


class IsFormTests(TestCase):
    """Unit tests for video_library.tmdb._is_form."""

    def test_returns_whether_a_text_is_in_its_form(t) -> None:
        cases = (
            ('a day', '2001-02-03', '%Y-%m-%d', True),
            ('a day that the calendar lacks', '2001-02-30', '%Y-%m-%d', False),
            ('a day without its zeros', '2001-2-3', '%Y-%m-%d', False),
            ('a text that is no day', 'x', '%Y-%m-%d', False),
            ('a time', '2001-02-03T04:05:06Z', '%Y-%m-%dT%H:%M:%SZ', True),
            (
                'a time that the clock lacks',
                '2001-02-03T24:00:00Z',
                '%Y-%m-%dT%H:%M:%SZ',
                False,
            ),
        )
        for label, text, form, expected in cases:
            with t.subTest(label):
                ret = _is_form(text, form)
                t.assertIs(ret, expected)


class SeasonRecordTests(TestCase):
    """Unit tests for video_library.tmdb._season_record."""

    @patch(f'{SRC}.record', autospec=True)
    def test_builds_the_record_of_a_season(t, record: Mock) -> None:
        with t.subTest('counts the episodes of the season'):
            season = {'number': 1, 'name': 'Season 1', 'episodes': [{}, {}]}

            ret = _season_record(season)

            t.assertIs(ret, record.return_value)
            record.assert_called_once_with(
                'season', number=1, name='Season 1', episodes=2
            )

        with t.subTest('passes None for a season without a name'):
            record.reset_mock()

            ret = _season_record({'number': 0, 'episodes': []})

            t.assertIs(ret, record.return_value)
            record.assert_called_once_with(
                'season', number=0, name=None, episodes=0
            )


class RealTitleTests(TestCase):
    """Unit tests for video_library.tmdb._real_title."""

    def test_placeholder(t) -> None:
        for title in (
            'Episode 5',
            'episode 05',
            'EPISODE 105',
            ' Episode 5 ',
            'Episode  5',
        ):
            with t.subTest(title):
                ret = _real_title(title)
                t.assertEqual(ret, '')

    def test_real_title(t) -> None:
        for title in (
            '',
            'Pilot',
            'Episode',
            'Episode Five',
            'Episode5',
            'Episode 5: The End',
            'The Episode 5',
            'Episode \u0665',
        ):
            with t.subTest(title):
                ret = _real_title(title)
                t.assertEqual(ret, title)


class EpisodeRecordTests(TestCase):
    """Unit tests for video_library.tmdb._episode_record."""

    @patch(f'{SRC}.record', autospec=True)
    def test_builds_the_record_of_an_episode(t, record: Mock) -> None:
        with t.subTest('names the episode by its season and number'):
            episode = {
                'number': 2,
                'title': 'x two',
                'air_date': '2001-01-02',
                'runtime': 24,
            }

            ret = _episode_record(1, episode)

            t.assertIs(ret, record.return_value)
            record.assert_called_once_with(
                'episode',
                code='s01e02',
                title='x two',
                air_date='2001-01-02',
                runtime=24,
            )

        with t.subTest('passes None for each absent fact'):
            record.reset_mock()

            ret = _episode_record(0, {'number': 1})

            t.assertIs(ret, record.return_value)
            record.assert_called_once_with(
                'episode',
                code='s00e01',
                title=None,
                air_date=None,
                runtime=None,
            )
