import re
from os import O_NOFOLLOW
from pathlib import Path
from unittest import TestCase
from unittest.mock import (
    MagicMock,
    Mock,
    PropertyMock,
    call,
    patch,
    sentinel,
)

from video_library import tidy

SRC = 'video_library.tidy'
QUESTION = (
    'question: the cache holds no single show for the folder: look up the '
    "show 'x' and hand over the answer with 'lookup take', or pin 1 show "
    "with 'lookup pin --kind tv --name x --id <id>'\tpath=shows/x"
)


def listed(path: str, size: int) -> Mock:
    """Return a double of the listed file at `path`."""
    return Mock(spec=['path', 'size'], path=path, size=size)


def entry_of(title: str, year: int | None) -> Mock:
    """Return a double of the cache entry of the show `title` of `year`,
    with the id 1001 and 1 regular season."""
    return Mock(
        spec=['id', 'title', 'year', 'regular_seasons', 'episodes'],
        id=1001,
        title=title,
        year=year,
        regular_seasons=1,
        episodes={(1, 1): 'Pilot One'},
    )


KEYS = 'show = "x"\n'
REMOVE = 'action = "remove"\n'
KEEP = 'action = "keep"\n'


def placement_of(
    kind: str,
    season: int | None = None,
    episode: int | None = None,
    count: int = 1,
) -> Mock:
    """Return a double of the placement of a file of `kind` with the code
    of `season` and `episode` and `count` episodes."""
    numbers = () if episode is None else range(episode, episode + count)
    return Mock(
        spec=[
            'kind', 'season', 'episode', 'episode_count', 'old_codes', 'title',
        ],
        kind=kind,
        season=season,
        episode=episode,
        episode_count=count,
        old_codes=[(season, number) for number in numbers],
    )  # fmt: skip


def row_of(action: str, old: str, new: str) -> Mock:
    """Return a double of a plan row of `action` from `old` to `new`."""
    return Mock(spec=['action', 'old', 'new'], action=action, old=old, new=new)


class _TidyTests(TestCase):
    """Unit tests for video_library.tidy._Tidy."""

    def setUp(t) -> None:
        t.tidy = tidy._Tidy('shows/Show.X', sentinel.batch, sentinel.cache)

    @patch(f'{SRC}._Tidy._pin_question', 'question: p')
    def test_question_of_a_pin(t) -> None:
        ret = t.tidy.question

        t.assertEqual(ret, 'question: p')

    @patch(f'{SRC}._Tidy._info_question', 'question: q')
    @patch(f'{SRC}._Tidy._split_folders', [])
    @patch(f'{SRC}._Tidy._extra_question', 'question: e')
    @patch(f'{SRC}._Tidy._pin_question', '')
    def test_question_of_an_extra(t) -> None:
        ret = t.tidy.question

        t.assertEqual(ret, 'question: e')

    @patch(f'{SRC}._Tidy._info_kept', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._held_clauses', new_callable=PropertyMock)
    def test__extra_question(
        t, _held_clauses: PropertyMock, _info_kept: PropertyMock
    ) -> None:
        for label, clauses, stays, kept, question in (
            (
                'asks for each way out',
                ['a: b', 'c: d'],
                False,
                False,
                (
                    "question: a: b; c: d; then run 'inspect scan' and "
                    "'tidy' again"
                ),
            ),
            (
                'asks nothing in a folder that keeps its name',
                ['a: b'],
                True,
                False,
                '',
            ),
            (
                'asks nothing when the catalog keeps the folder',
                ['a: b'],
                False,
                True,
                '',
            ),
            ('asks nothing when each extra moves along', [], False, False, ''),
        ):
            with t.subTest(label):
                _held_clauses.return_value = clauses
                _info_kept.return_value = kept
                t.tidy._stays = stays

                ret = t.tidy._extra_question

                t.assertEqual(ret, question)

    @patch.object(
        tidy._Tidy,
        '_is_lone',
        autospec=True,
        side_effect=lambda _, path: path.endswith(('.srt', '.nfo')),
    )
    @patch(f'{SRC}._Tidy._held_extras', new_callable=PropertyMock)
    def test__held_clauses(
        t, _held_extras: PropertyMock, _is_lone: Mock
    ) -> None:
        held = (
            'cannot move along into the new folder: give the file, or its sub '
            'folder when that name is at fault, another name (a subtitle or '
            'an .nfo file takes the stem of a video beside it), or move the '
            'file out of the show or film folder'
        )
        lone = (
            'has no video of its own: move it out of the show or film folder'
        )
        for label, paths, clauses in (
            (
                'names each file with its way out',
                ['x/a.mkv', 'x/b.srt', 'x/c.pdf', 'x/d.nfo'],
                [f'x/a.mkv, x/c.pdf {held}', f'x/b.srt, x/d.nfo {lone}'],
            ),
            (
                'escapes a hidden character',
                ['x/\u200b.mkv'],
                [rf'x/\u200b.mkv {held}'],
            ),
            (
                'leaves out a way without a file',
                ['x/b.srt'],
                [f'x/b.srt {lone}'],
            ),
            ('is empty without a held file', [], []),
        ):
            with t.subTest(label):
                _held_extras.return_value = paths

                ret = t.tidy._held_clauses

                t.assertEqual(ret, clauses)

    def test__held_extras(t) -> None:
        held = tidy._Step('ruling', KEEP, 'held-extra')
        for label, steps, expected in (
            (
                'names the videos before the other files',
                {'a.srt': held, 'b.mkv': held, 'c.pdf': held, 'd.mkv': held},
                ['b.mkv', 'd.mkv', 'a.srt', 'c.pdf'],
            ),
            (
                'passes a file that moves along',
                {'a.mkv': tidy._Step('extra'), 'b.pdf': held},
                ['b.pdf'],
            ),
        ):
            with t.subTest(label):
                t.tidy._placed_steps = steps

                ret = t.tidy._held_extras

                t.assertEqual(ret, expected)

    def test__pin_question(t) -> None:
        t.tidy._folder = 'shows/x'
        t.tidy._entry = sentinel.entry
        t.tidy._hand_way = 'h'
        t.tidy._library_name = Mock(
            spec=['is_of_other', 'pin', 'pinned_id'], pinned_id=1001
        )
        t.tidy._library_name.pin.return_value = 'p'
        question = (
            'question: a pin gives the new name of this folder to another '
            'title (id 1001): when the folder of that pin is gone or has '
            'another name, give the name to the title of this folder with '
            "'p', then run tidy again; else h; tidy asks again while the old "
            'pin stays\tpath=shows/x'
        )
        for label, is_other, expected in (
            ('asks who has the name', True, question),
            ('asks nothing without such a pin', False, ''),
        ):
            with t.subTest(label):
                t.tidy._library_name.is_of_other.return_value = is_other

                ret = t.tidy._pin_question

                t.assertEqual(ret, expected)
        t.tidy._library_name.is_of_other.assert_called_with(sentinel.entry)
        t.tidy._library_name.pin.assert_called_once_with(sentinel.entry)

    @patch(f'{SRC}._Tidy._info_question', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._split_text', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._target_in_scan', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._clash', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._split_folders', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._extra_question', '')
    @patch(f'{SRC}._Tidy._pin_question', '')
    def test_question(
        t,
        _split_folders: PropertyMock,
        _clash: PropertyMock,
        _target_in_scan: PropertyMock,
        _split_text: PropertyMock,
        _info_question: PropertyMock,
    ) -> None:
        _info_question.return_value = 'question: q'
        _split_text.return_value = 'question: s'
        for label, folders, clash, held, question in (
            (
                'asks for the rename of each folder that the plan splits',
                [('shows/Show.X', 'show.x')],
                False,
                False,
                (
                    'question: s; rename each folder to its target name, '
                    "then run 'inspect scan' and 'tidy' again"
                ),
            ),
            (
                'gives no remedy when 2 target paths clash',
                [('shows/Show.X', 'show.x')],
                True,
                True,
                (
                    'question: s; 2 or more files take target paths that '
                    'differ only in letter case, so this version cannot '
                    'tidy the folder'
                ),
            ),
            (
                'gives no remedy when the scan holds the target folder',
                [('shows/Show.X/S01', 's01')],
                False,
                True,
                (
                    'question: s; the scan holds a folder of the target '
                    'name, so this version cannot tidy the folder'
                ),
            ),
            (
                'asks the INFO.yaml question when the plan splits no folder',
                [],
                False,
                False,
                'question: q',
            ),
        ):
            with t.subTest(label):
                _split_folders.return_value = folders
                _clash.return_value = clash
                _target_in_scan.return_value = held

                ret = t.tidy.question

                t.assertEqual(ret, question)

    @patch(f'{SRC}._Tidy._unmoved_folders', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._new_folders', new_callable=PropertyMock)
    def test__split_folders(
        t, _new_folders: PropertyMock, _unmoved_folders: PropertyMock
    ) -> None:
        saved = [
            'shows',
            'shows/Show.X',
            'shows/Show.X/S01',
            'shows/Show.X/s02',
        ]
        for label, twins, folders, unmoved, split in (
            (
                'pairs each folder of another case with its target name',
                [],
                {
                    'shows/show.x/s02',
                    'shows/show.x/s01',
                    'shows/show.x',
                    'shows',
                },
                set(),
                [('shows/Show.X', 'show.x'), ('shows/Show.X/S01', 's01')],
            ),
            (
                'passes a folder of another name',
                [],
                {'shows/Show.X/S1'},
                set(),
                [],
            ),
            (
                'passes a folder that no file stays in beside its target',
                ['shows/Show.X/s01'],
                {'shows/Show.X/s01'},
                {'shows', 'shows/Show.X'},
                [],
            ),
            (
                'pairs a folder that a file stays in beside its target',
                ['shows/Show.X/s01'],
                {'shows/Show.X/s01'},
                {'shows/Show.X/S01'},
                [('shows/Show.X/S01', 's01')],
            ),
            (
                'passes such a folder below a parent of another case',
                ['shows/Show.X/s01'],
                {'shows/show.x/s01'},
                {'shows', 'shows/Show.X'},
                [],
            ),
            (
                'passes a top folder that no file stays in beside its target',
                ['Shows'],
                {'shows'},
                {'shows', 'shows/Show.X'},
                [],
            ),
        ):
            with t.subTest(label):
                t.tidy._batch = Mock(spec=['folders'], folders=saved + twins)
                _new_folders.return_value = frozenset(folders)
                _unmoved_folders.return_value = frozenset(unmoved)

                ret = t.tidy._split_folders

                t.assertEqual(ret, split)

    @patch(f'{SRC}._Tidy._new_paths', new_callable=PropertyMock)
    def test__new_folders(t, _new_paths: PropertyMock) -> None:
        _new_paths.return_value = ['shows/show.x/s01/b.mkv', 'shows/w/c.txt']

        ret = t.tidy._new_folders

        t.assertEqual(
            ret,
            frozenset(
                {'shows', 'shows/show.x', 'shows/show.x/s01', 'shows/w'}
            ),
        )

    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy.note', new_callable=PropertyMock)
    def test__new_paths(
        t, note: PropertyMock, _draft_plan: PropertyMock
    ) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'shows/Show.X/a.mkv', 'shows/show.x/b.mkv'),
                row_of('move', 'shows/Y/c.nfo', 'shows/y/C.nfo'),
                row_of('create', '', 'shows/w/d.txt'),
                row_of('create', '', 'shows/w/INFO.yaml'),
                row_of('remove', 'shows/Show.X/e.txt', '_removed/shows/e.txt'),
            ],
        )
        with t.subTest('holds the path of each move and new file'):
            note.return_value = ''

            ret = t.tidy._new_paths

            t.assertEqual(ret, ['shows/show.x/b.mkv', 'shows/w/d.txt'])

        with t.subTest('is empty when the plan stops'):
            note.return_value = 'note: n'

            ret = t.tidy._new_paths

            t.assertEqual(ret, [])

    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    def test__unmoved_folders(t, _draft_plan: PropertyMock) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'm/X/S1/a.mkv', 'm/x/s1/A.mkv'),
                row_of('keep', 'm/X/b.nfo', 'm/X/b.nfo'),
                row_of('move', 'm/X/S2/c.mkv', 'm/x/s2/d.mkv'),
                row_of('create', '', 'm/x/INFO.yaml'),
                row_of('rmdir', 'm/X/S2', ''),
            ],
        )

        ret = t.tidy._unmoved_folders

        t.assertEqual(ret, frozenset({'m', 'm/X', 'm/X/S1'}))

    @patch(f'{SRC}._Tidy._info_kept', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._info_remedy', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._info_part', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._info_name', new_callable=PropertyMock)
    def test__info_question(
        t,
        _info_name: PropertyMock,
        _info_part: PropertyMock,
        _info_remedy: PropertyMock,
        _info_kept: PropertyMock,
    ) -> None:
        _info_remedy.return_value = ': r'
        _info_kept.return_value = False
        for label, name, part, question in (
            (
                'asks for the rename of a folder that loses its INFO.yaml',
                'show.x',
                ('', ''),
                (
                    'question: the name of shows/Show.X differs from the '
                    'target name show.x only in letter case, and the plan '
                    'removes its INFO.yaml without a new one: rename the '
                    "folder to show.x, then run 'inspect scan' and 'tidy' "
                    'again'
                ),
            ),
            (
                'asks the question of the part that keeps the videos',
                '',
                ('shows/Show.X/A.mkv', 'a.mkv'),
                (
                    'question: the name of shows/Show.X/A.mkv differs from '
                    'the target name a.mkv only in letter case, and the plan '
                    'removes shows/Show.X/INFO.yaml without a new one: r'
                ),
            ),
            (
                'is empty when the plan writes a new INFO.yaml',
                '',
                ('', ''),
                '',
            ),
        ):
            with t.subTest(label):
                _info_name.return_value = name
                _info_part.return_value = part

                ret = t.tidy._info_question

                t.assertEqual(ret, question)

        with t.subTest('is empty when the catalog keeps the INFO.yaml'):
            _info_kept.return_value = True
            _info_name.return_value = 'show.x'

            ret = t.tidy._info_question

            t.assertEqual(ret, '')

    @patch(f'{SRC}._Tidy._own_paths', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._placed_steps', new_callable=PropertyMock)
    def test__info_kept(
        t, _placed_steps: PropertyMock, _own_paths: PropertyMock
    ) -> None:
        info = {'shows/Show.X/INFO.yaml': tidy._Step('remove', 'r')}
        title = tidy._Step('title', 'k')
        nfo = tidy._Step('keep', KEEP)
        for label, steps, own, kept in (
            (
                'holds when the plan keeps each video at its own path',
                {'shows/Show.X/a.mkv': title, 'shows/Show.X/tvshow.nfo': nfo},
                {'shows/Show.X/a.mkv'},
                True,
            ),
            (
                'fails for a video that the catalog places',
                {'shows/Show.X/a.mkv': title, 'shows/Show.X/b.mkv': title},
                {'shows/Show.X/a.mkv'},
                False,
            ),
            (
                'fails without a video at its own path',
                {'shows/Show.X/tvshow.nfo': nfo},
                set(),
                False,
            ),
            (
                'fails for another file that the catalog places',
                {
                    'shows/Show.X/a.mkv': title,
                    'shows/Show.X/a.srt': tidy._Step('show'),
                },
                {'shows/Show.X/a.mkv'},
                False,
            ),
            (
                'holds beside a file under the rule of the extras',
                {
                    'shows/Show.X/a.mkv': title,
                    'shows/Show.X/extras/b.mkv': tidy._Step('extra'),
                },
                {'shows/Show.X/a.mkv'},
                True,
            ),
            (
                'holds for a video that its own step keeps',
                {'shows/Show.X/extras/b.mkv': tidy._Step('keep', KEEP)},
                set(),
                True,
            ),
            (
                'holds for a video that a ruling keeps',
                {
                    'shows/Show.X/extras/b.mkv': tidy._Step(
                        'ruling', KEEP, 'held-extra'
                    )
                },
                set(),
                True,
            ),
            (
                'fails for videos under the rule of the extras alone',
                {'shows/Show.X/extras/b.mkv': tidy._Step('extra')},
                set(),
                False,
            ),
        ):
            with t.subTest(label):
                _placed_steps.return_value = info | steps
                _own_paths.return_value = frozenset(own)

                ret = t.tidy._info_kept

                t.assertEqual(ret, kept)

    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._files', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._info_path', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy.note', new_callable=PropertyMock)
    def test__info_name(
        t,
        note: PropertyMock,
        _info_path: PropertyMock,
        _files: PropertyMock,
        _draft_plan: PropertyMock,
    ) -> None:
        old = 'shows/Show.X/INFO.yaml'
        new = 'shows/show.x/INFO.yaml'
        _info_path.return_value = old
        for label, stop, files, created, name in (
            ('takes the folder of a new file of another case', '', [old], new,
             'show.x'),
            ('passes a new file at the saved path', '', [old], old, ''),
            ('passes a folder without an INFO.yaml', '', [], new, ''),
            ('is empty when the plan stops', 'note: n', [old], new, ''),
        ):  # fmt: skip
            with t.subTest(label):
                note.return_value = stop
                _files.return_value = files
                _draft_plan.return_value = Mock(
                    spec=['rows'],
                    rows=[
                        row_of('remove', old, f'_removed/{old}'),
                        row_of('create', '', created),
                    ],
                )

                ret = t.tidy._info_name

                t.assertEqual(ret, name)

    def test__info_path(t) -> None:
        ret = t.tidy._info_path

        t.assertEqual(ret, 'shows/Show.X/INFO.yaml')

    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._own_paths', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._placed_videos', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._files', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._info_path', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy.note', new_callable=PropertyMock)
    @patch(f'{SRC}._case_part', autospec=True)
    def test__info_part(
        t,
        _case_part: Mock,
        note: PropertyMock,
        _info_path: PropertyMock,
        _files: PropertyMock,
        _placed_videos: PropertyMock,
        _own_paths: PropertyMock,
        _draft_plan: PropertyMock,
    ) -> None:
        info = 'm/x/INFO.yaml'
        videos = [('m/x/A.mkv', 'm/x/a.mkv'), ('m/x/B.mkv', 'm/x/b.mkv')]
        both = {'m/x/A.mkv', 'm/x/B.mkv'}
        empty = ('', '')
        _info_path.return_value = info
        _case_part.return_value = ('m/x/A.mkv', 'a.mkv')
        for label, stop, files, placed, own, new, part in (
            ('takes the part of the first video', '', [info], videos,
             both, info, ('m/x/A.mkv', 'a.mkv')),
            ('passes a video that the catalog places', '', [info], videos,
             {'m/x/A.mkv'}, info, empty),
            ('passes a folder without a placed video', '', [info], [],
             set(), info, empty),
            ('passes a plan without a new INFO.yaml there', '', [info],
             videos, both, 'm/x/b.txt', empty),
            ('passes a folder without an INFO.yaml', '', [], videos, both,
             info, empty),
            ('is empty when the plan stops', 'note: n', [info], videos,
             both, info, empty),
        ):  # fmt: skip
            with t.subTest(label):
                note.return_value = stop
                _files.return_value = files
                _placed_videos.return_value = placed
                _own_paths.return_value = frozenset(own)
                _draft_plan.return_value = Mock(
                    spec=['rows'], rows=[row_of('create', '', new)]
                )

                ret = t.tidy._info_part

                t.assertEqual(ret, part)
        _case_part.assert_called_once_with('m/x/A.mkv', 'm/x/a.mkv')

    @patch.object(
        tidy._Tidy,
        '_in_extras',
        autospec=True,
        side_effect=lambda _, path: '/extras/' in path,
    )
    @patch(f'{SRC}._Tidy._files', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    def test__placed_videos(
        t,
        _draft_plan: PropertyMock,
        _files: PropertyMock,
        _in_extras: Mock,
    ) -> None:
        paths = [
            'm/x/A.mkv',
            'm/x/b.mkv',
            'm/x/c.mkv',
            'm/x/d.srt',
            'm/x/extras/f.mkv',
        ]
        _files.return_value = paths
        t.tidy._placed_steps = dict.fromkeys(paths, tidy._Step('keep'))
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'm/x/A.mkv', 'm/x/a.mkv'),
                row_of('keep', 'm/x/b.mkv', 'm/x/b.mkv'),
                row_of('keep', 'm/x/extras/f.mkv', 'm/x/extras/f.mkv'),
                row_of('remove', 'm/x/c.mkv', '_removed/m/x/c.mkv'),
                row_of('move', 'm/x/d.srt', 'm/x/a.srt'),
                row_of('keep', '_removed/m/x/e.mkv', '_removed/m/x/e.mkv'),
            ],
        )

        ret = t.tidy._placed_videos

        t.assertEqual(
            ret, [('m/x/A.mkv', 'm/x/a.mkv'), ('m/x/b.mkv', 'm/x/b.mkv')]
        )
        _files.assert_not_called()

    @patch(f'{SRC}._Tidy._info_part', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._info_target', new_callable=PropertyMock)
    def test__info_remedy(
        t, _info_target: PropertyMock, _info_part: PropertyMock
    ) -> None:
        t.tidy._batch = Mock(spec=['folders'], folders=['shows/x/s01'])
        _info_part.return_value = ('shows/x/S01', 's01')
        for label, target, remedy in (
            (
                'asks for the rename of the part',
                'shows/x/s02',
                ": rename it to s01, then run 'inspect scan' and 'tidy' again",
            ),
            (
                'gives no remedy when the scan holds the target folder',
                'shows/x/s01',
                (
                    '; the scan holds a folder of the target name, so this '
                    'version cannot tidy the folder'
                ),
            ),
        ):
            with t.subTest(label):
                _info_target.return_value = target

                ret = t.tidy._info_remedy

                t.assertEqual(ret, remedy)

        with t.subTest('asks for the rename of a video and of its key'):
            _info_target.return_value = 'shows/Show.X/a.x.mkv'
            _info_part.return_value = ('shows/Show.X/A.X.mkv', 'a.x.mkv')

            ret = t.tidy._info_remedy

            t.assertEqual(
                ret,
                ': rename it to a.x.mkv and each other file of the stem A.X '
                'to the stem a.x, rename the key A.X.mkv to a.x.mkv in '
                'shows/Show.X/INFO.yaml and in its text copy, under crc32 '
                'and also under files when files holds that key, then run '
                "'inspect scan' and 'tidy' again",
            )

    @patch(f'{SRC}._Tidy._info_part', new_callable=PropertyMock)
    def test__part_name(t, _info_part: PropertyMock) -> None:
        _info_part.return_value = ('shows/Show.X/A.X.mkv', 'a.x.mkv')

        ret = t.tidy._part_name

        t.assertEqual(ret, 'A.X.mkv')

    @patch(f'{SRC}._Tidy._info_part', new_callable=PropertyMock)
    def test__info_target(t, _info_part: PropertyMock) -> None:
        for label, part, target in (
            (
                'takes the folder of the part',
                ('shows/x/S01', 's01'),
                'shows/x/s01',
            ),
            ('takes a part at the top of the scan', ('X', 'x'), 'x'),
        ):
            with t.subTest(label):
                _info_part.return_value = part
                ret = t.tidy._info_target
                t.assertEqual(ret, target)

    @patch(f'{SRC}._Tidy._kept_keys', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._target_keys', new_callable=PropertyMock)
    def test__clash(
        t, _target_keys: PropertyMock, _kept_keys: PropertyMock
    ) -> None:
        for label, keys, kept, clash in (
            (
                'holds when 2 keys are equal',
                ['m/x/a.srt', 'm/x/a.srt'],
                set(),
                True,
            ),
            (
                'passes distinct keys',
                ['m/x/a.srt', 'm/x/b.srt'],
                set(),
                False,
            ),
            (
                'holds when a key meets a kept path',
                ['m/x/a.srt'],
                {'m/x/a.srt', 'm/x/b.srt'},
                True,
            ),
            (
                'passes kept paths that only meet each other',
                ['m/x/c.srt'],
                {'m/x/a.srt', 'm/x/b.srt'},
                False,
            ),
        ):
            with t.subTest(label):
                _target_keys.return_value = keys
                _kept_keys.return_value = frozenset(kept)

                ret = t.tidy._clash

                t.assertEqual(ret, clash)

    @patch(f'{SRC}._Tidy._kept_paths', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    def test__target_keys(
        t, _draft_plan: PropertyMock, _kept_paths: PropertyMock
    ) -> None:
        _kept_paths.return_value = frozenset({'m/X/A.srt'})
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('keep', 'm/X/A.srt', 'm/X/A.srt'),
                row_of('move', 'm/X/s/a.srt', 'm/x/b.srt'),
                row_of('create', '', 'm/x/C.srt'),
                row_of('rmdir', 'm/X/s', ''),
            ],
        )

        ret = t.tidy._target_keys

        t.assertEqual(ret, ['m/x/b.srt', 'm/x/c.srt'])

    @patch(f'{SRC}._Tidy._own_paths', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    def test__kept_paths(
        t, _draft_plan: PropertyMock, _own_paths: PropertyMock
    ) -> None:
        _own_paths.return_value = frozenset({'m/X/b.srt'})
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('keep', 'm/X/A.srt', 'm/X/A.srt'),
                row_of('move', 'm/X/b.srt', 'm/x/b.srt'),
                row_of('move', 'm/X/s/c.srt', 'm/x/c.srt'),
                row_of('create', '', 'm/x/INFO.yaml'),
            ],
        )

        ret = t.tidy._kept_paths

        t.assertEqual(ret, frozenset({'m/X/A.srt', 'm/X/b.srt'}))

    @patch(f'{SRC}._Tidy._kept_paths', new_callable=PropertyMock)
    def test__kept_keys(t, _kept_paths: PropertyMock) -> None:
        _kept_paths.return_value = frozenset({'m/X/A.srt', 'm/X/a.srt'})

        ret = t.tidy._kept_keys

        t.assertEqual(ret, frozenset({'m/x/a.srt'}))

    @patch(f'{SRC}._Tidy._split_folders', new_callable=PropertyMock)
    def test__target_in_scan(t, _split_folders: PropertyMock) -> None:
        for label, split, saved, held in (
            (
                'holds when the scan holds the target folder',
                [('shows/Show.X/S01', 's01')],
                ['shows/Show.X/s01'],
                True,
            ),
            (
                'holds a target folder at the top of the scan',
                [('Shows', 'shows')],
                ['Shows', 'shows'],
                True,
            ),
            (
                'passes a target folder outside the scan',
                [('shows/Show.X/S01', 's01')],
                ['shows/Show.X/s02'],
                False,
            ),
        ):
            with t.subTest(label):
                _split_folders.return_value = split
                t.tidy._batch = Mock(spec=['folders'], folders=saved)

                ret = t.tidy._target_in_scan

                t.assertEqual(ret, held)

    @patch(f'{SRC}._Tidy._split_folders', new_callable=PropertyMock)
    def test__split_text(t, _split_folders: PropertyMock) -> None:
        start = (
            'question: the plan puts a file into a folder whose name differs '
            'only in letter case from a folder of the scan: '
        )
        for label, folders, text in (
            (
                'names each folder with its target name in turn',
                [('shows/Show.X', 'show.x'), ('shows/Show.X/S01', 's01')],
                (
                    f'{start}shows/Show.X (target name show.x), '
                    'shows/Show.X/S01 (target name s01)'
                ),
            ),
            (
                'escapes a control character of a folder name',
                [('shows/Show\x07X', 'show\x07x')],
                f'{start}shows/Show\\x07X (target name show\\x07x)',
            ),
        ):
            with t.subTest(label):
                _split_folders.return_value = folders

                ret = t.tidy._split_text

                t.assertEqual(ret, text)

    @patch(f'{SRC}._Tidy._stays', new_callable=PropertyMock, create=True)
    @patch(f'{SRC}._Tidy._entries_line', new_callable=PropertyMock)
    def test_entries_note(
        t, _entries_line: PropertyMock, _stays: PropertyMock
    ) -> None:
        for label, line, stays, note in (
            (
                'gives the hand step of the line of _entries_line',
                '<entries line>',
                True,
                (
                    'note: if plan stops on kept videos without kept '
                    'entries, remove the # before <entries line> in the '
                    'rule of shows/Show.X/INFO.yaml in catalog.toml, then '
                    'run plan again; where the old entry has an episode '
                    'code or a range key over kept videos only, put that '
                    'key in place of the file name; for a range key that '
                    'also covers a placed video, the stop of plan names '
                    'the step'
                ),
            ),
            (
                'keeps the INFO.yaml of a folder that gets a new name',
                '<entries line>',
                False,
                (
                    'note: if plan stops on kept videos without kept '
                    'entries, write action = "keep" in place of action = '
                    '"remove" in the rule of shows/Show.X/INFO.yaml in '
                    'catalog.toml, then run plan again: the file stays in '
                    'the old folder with the kept videos'
                ),
            ),
            ('is empty without the line of _entries_line', '', False, ''),
        ):
            with t.subTest(label):
                _entries_line.return_value = line
                _stays.return_value = stays

                ret = t.tidy.entries_note

                t.assertEqual(ret, note)

    @patch(f'{SRC}.entries_line', autospec=True, side_effect='<{}>'.format)
    @patch(f'{SRC}._Tidy._kept_names', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._files', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._info_kept', new_callable=PropertyMock)
    def test__entries_line(
        t,
        _info_kept: PropertyMock,
        _files: PropertyMock,
        _kept_names: PropertyMock,
        entries_line: MagicMock,
    ) -> None:
        info = ['shows/Show.X/INFO.yaml']
        for label, kept, files, names, line, calls in (
            (
                'names the file name of each kept video as a TOML text',
                False,
                info,
                ['a.mkv', 'b.mkv'],
                "<['a.mkv', 'b.mkv']>",
                [call(['a.mkv', 'b.mkv'])],
            ),
            (
                'is empty when the catalog keeps the INFO.yaml',
                True,
                info,
                ['a.mkv'],
                '',
                [],
            ),
            (
                'is empty without an old INFO.yaml',
                False,
                [],
                ['a.mkv'],
                '',
                [],
            ),
            ('is empty without a kept video', False, info, [], '', []),
        ):
            with t.subTest(label):
                entries_line.reset_mock()
                _info_kept.return_value = kept
                _files.return_value = files
                _kept_names.return_value = names

                ret = t.tidy._entries_line

                t.assertEqual(ret, line)
                t.assertEqual(entries_line.mock_calls, calls)

    @patch(f'{SRC}._Tidy._own_paths', new_callable=PropertyMock)
    def test__kept_names(t, _own_paths: PropertyMock) -> None:
        own = ['s02/b.mkv', 'a.mkv', 'a.srt']
        t.tidy._placed_steps = {
            **{f'shows/Show.X/{name}': tidy._Step('show') for name in own},
            'shows/Show.X/c.mkv': tidy._Step('ruling', KEEP, 'label-title'),
            'shows/Show.X/c.srt': tidy._Step('keep', KEEP),
            'shows/Show.X/d.mkv': tidy._Step('title', KEYS),
            'shows/Show.X/extras/e.mkv': tidy._Step('keep', KEEP),
        }
        _own_paths.return_value = frozenset(
            f'shows/Show.X/{name}' for name in own
        )

        ret = t.tidy._kept_names

        t.assertEqual(ret, ['a.mkv', 'b.mkv', 'c.mkv'])

    @patch(f'{SRC}._Tidy.long_videos', new_callable=PropertyMock)
    def test_long_name_notes(t, long_videos: PropertyMock) -> None:
        for label, videos, notes in (
            ('is empty without a long video', [], []),
            (
                'names each long video',
                ['x/a.mkv', 'x/b.mkv'],
                [
                    (
                        'note: a new name of x/a.mkv or of a file that '
                        'follows it passes 255 bytes, which check refuses: '
                        'set the key title of the rule of the video, or the '
                        'key show of each rule of the show, in catalog.toml '
                        'to a shorter text, then run plan again'
                    ),
                    (
                        'note: a new name of x/b.mkv or of a file that '
                        'follows it passes 255 bytes, which check refuses: '
                        'set the key title of the rule of the video, or the '
                        'key show of each rule of the show, in catalog.toml '
                        'to a shorter text, then run plan again'
                    ),
                ],
            ),
        ):
            with t.subTest(label):
                long_videos.return_value = videos

                ret = t.tidy.long_name_notes

                t.assertEqual(ret, notes)

    @patch(f'{SRC}._Tidy._is_long', autospec=True)
    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy.note', new_callable=PropertyMock, return_value='')
    def test_long_videos(
        t,
        note: PropertyMock,
        _draft_plan: PropertyMock,
        _is_long: Mock,
    ) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'x/a.mkv', 'x/s.a.mkv'),
                row_of('move', 'x/b.mkv', 'x/s.b.mkv'),
                row_of('move', 'x/b-thumb.jpg', 'x/s.b-thumb.jpg'),
                row_of('move', 'x/c.mkv', 'x/s.c.mkv'),
                row_of('move', 'x/d.srt', 'x/s.d.srt'),
                row_of('create', '', 'x/INFO.yaml'),
            ],
        )
        _is_long.side_effect = lambda _, new: new != 'x/s.c.mkv'

        with t.subTest('holds each video of a long new name'):
            ret = t.tidy.long_videos

            t.assertEqual(ret, ['x/a.mkv', 'x/b.mkv'])

        with t.subTest('holds no path when the plan stops'):
            note.return_value = 'note: n'

            ret = t.tidy.long_videos

            t.assertEqual(ret, [])

    @patch(f'{SRC}._Tidy._long_paths', new_callable=PropertyMock)
    def test__is_long(t, _long_paths: PropertyMock) -> None:
        for label, path, found in (
            ('holds the new path of the video', 'x/s.copy1.mkv', True),
            ('holds an .nfo file', 'x/s.copy1.nfo', True),
            ('holds a subtitle with tags', 'x/s.copy1.en.forced.srt', True),
            ('holds a thumb', 'x/s.copy1-thumb.jpg', True),
            ('holds no path of copy 10 for copy 1', 'x/s.copy10.mkv', False),
        ):
            with t.subTest(label):
                _long_paths.return_value = ['x/a.mkv', path]

                ret = t.tidy._is_long('x/s.copy1.mkv')

                t.assertIs(ret, found)

    @patch(f'{SRC}.long_names', autospec=True)
    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    def test__long_paths(
        t, _draft_plan: PropertyMock, long_names: Mock
    ) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'x/a.mkv', 'x/s.a.mkv'),
                row_of('move', 'x/b.mkv', 'x/s.b.mkv'),
                row_of('rmdir', 'x/Sample', ''),
            ],
        )
        long_names.side_effect = lambda path: (
            [path] if path == 'x/s.b.mkv' else []
        )

        ret = t.tidy._long_paths

        t.assertEqual(ret, ['x/s.b.mkv'])
        t.assertEqual(
            long_names.mock_calls,
            [call('x/s.a.mkv'), call('x/s.b.mkv'), call('')],
        )

    @patch(
        f'{SRC}._Tidy._extras_table',
        new_callable=PropertyMock,
        return_value='<extras>',
    )
    def test__extras_tables(t, _extras_table: Mock) -> None:
        for label, word, tables in (
            ('holds the rule of a placed extra', 'extra', ['<extras>']),
            ('is empty without a placed extra', 'keep', []),
        ):
            with t.subTest(label):
                steps = {
                    'shows/Show.X/a.srt': tidy._Step('show'),
                    'shows/Show.X/extras/b.mkv': tidy._Step(word),
                }

                ret = t.tidy._extras_tables(steps)

                t.assertEqual(ret, tables)

    @patch.object(
        tidy._Tidy, '_pattern', autospec=True, return_value='<match>'
    )
    def test__extras_table(t, _pattern: Mock) -> None:
        t.tidy._folder_keys = '<keys>\n'

        ret = t.tidy._extras_table

        t.assertEqual(ret, '[[rule]]\nmatch = <match>\n<keys>\nextra = true\n')
        _pattern.assert_called_once_with(t.tidy, 'shows/Show.X/extras')

    @patch(f'{SRC}.Catalog', autospec=True)
    @patch(
        f'{SRC}._Tidy._extras_table',
        new_callable=PropertyMock,
        return_value='<extras>',
    )
    def test__extras_rule(t, _extras_table: Mock, Catalog: Mock) -> None:
        ret = t.tidy._extras_rule

        t.assertEqual(ret, Catalog.return_value.rule.return_value)
        Catalog.assert_called_once_with('<extras>')
        Catalog.return_value.rule.assert_called_once_with(
            'shows/Show.X/extras/'
        )

    @patch(f'{SRC}.Placement', autospec=True)
    def test__extra_placement(t, Placement: Mock) -> None:
        t.tidy._extras_rule = sentinel.rule
        t.tidy._videos = sentinel.videos

        ret = t.tidy._extra_placement('shows/Show.X/extras/a.srt')

        t.assertEqual(ret, Placement.return_value)
        Placement.assert_called_once_with(
            'shows/Show.X/extras/a.srt',
            sentinel.rule,
            listed_videos=sentinel.videos,
        )

    def test__in_extras(t) -> None:
        for label, path, below in (
            ('finds a file', 'shows/Show.X/extras/a.mkv', True),
            ('finds a file of a sub folder', 'shows/Show.X/extras/b/a', True),
            ('passes another case', 'shows/Show.X/Extras/a.mkv', False),
            ('passes a season', 'shows/Show.X/s01/extras/a.mkv', False),
        ):
            with t.subTest(label):
                ret = t.tidy._in_extras(path)
                t.assertEqual(ret, below)

    @patch(
        f'{SRC}._Tidy._named_extras',
        new_callable=PropertyMock,
        return_value=frozenset(
            f'shows/Show.X/extras/{name}'
            for name in (
                'a.mkv',
                'b/a.pdf',
                'a.sfv',
                'INFO.yaml',
                'a.jpg',
                'a.nfo',
                'a.srt',
            )
        ),
    )
    @patch.object(
        tidy._Tidy, '_keeps_extra', autospec=True, return_value=False
    )
    @patch.object(tidy._Tidy, '_is_lone', autospec=True, return_value=False)
    @patch.object(tidy._Tidy, '_stem_video', autospec=True, return_value='')
    @patch.object(tidy._Tidy, '_subtitle_video', autospec=True)
    @patch.object(tidy._Tidy, '_extra_placement', autospec=True)
    def test__is_extra(
        t,
        _extra_placement: Mock,
        _subtitle_video: Mock,
        _stem_video: Mock,
        _is_lone: Mock,
        _keeps_extra: Mock,
        _named_extras: Mock,
    ) -> None:
        extras = 'shows/Show.X/extras'
        kinds = {'srt': 'subtitle', 'SRT': 'subtitle', 'yaml': 'unplanned'}
        _extra_placement.side_effect = lambda _, path: placement_of(
            kinds.get(path.rpartition('.')[2], 'extra')
        )
        for label, path, placed in (
            ('places a video', f'{extras}/a.mkv', True),
            ('places a book', f'{extras}/b/a.pdf', True),
            ('leaves clutter to plan', f'{extras}/a.sfv', True),
            ('passes a file without its own name', f'{extras}/$.mkv', False),
            ('passes an INFO.yaml', f'{extras}/INFO.yaml', False),
            ('passes a sample', f'{extras}/Sample/a.mkv', False),
            ('passes a file outside extras/', 'shows/Show.X/a.mkv', False),
        ):
            with t.subTest(label):
                ret = t.tidy._is_extra(path)
                t.assertEqual(ret, placed)

        for label, video, placed in (
            ('goes with a placed video', f'{extras}/a.mkv', True),
            ('goes with a video that is not placed', f'{extras}/$.mkv', False),
        ):
            with t.subTest('a subtitle ' + label):
                _subtitle_video.return_value = video

                ret = t.tidy._is_extra(f'{extras}/a.srt')

                t.assertEqual(ret, placed)

            with t.subTest('an image ' + label):
                _stem_video.side_effect = lambda _, path, video=video: (
                    video if path.endswith('.jpg') else ''
                )

                ret = t.tidy._is_extra(f'{extras}/a.jpg')

                t.assertEqual(ret, placed)

        with t.subTest('passes an image without its own name'):
            _stem_video.side_effect = lambda _, path: (
                f'{extras}/a.mkv' if path.endswith('.JPG') else ''
            )

            ret = t.tidy._is_extra(f'{extras}/a.JPG')

            t.assertEqual(ret, False)

        with t.subTest('passes a subtitle without its own name'):
            _subtitle_video.return_value = f'{extras}/a.mkv'

            ret = t.tidy._is_extra(f'{extras}/a.SRT')

            t.assertEqual(ret, False)

        _is_lone.return_value = True
        with t.subTest('passes a file without its video'):
            ret = t.tidy._is_extra(f'{extras}/a.nfo')
            t.assertEqual(ret, False)

        _keeps_extra.return_value = True
        for label, name, placed in (
            ('takes a kept file without its own name', '$.mkv', True),
            ('takes a kept subtitle without its video', 'b.srt', True),
            ('passes a kept INFO.yaml', 'INFO.yaml', False),
            ('passes a kept sample', 'sample/a.mkv', False),
        ):
            with t.subTest(label):
                ret = t.tidy._is_extra(f'{extras}/{name}')
                t.assertEqual(ret, placed)

    @patch.object(tidy._Tidy, '_stem_video', autospec=True)
    @patch.object(tidy._Tidy, '_subtitle_video', autospec=True)
    @patch.object(tidy._Tidy, '_extra_placement', autospec=True)
    @patch(f'{SRC}.Placement', autospec=True)
    def test__is_lone(
        t,
        Placement: Mock,
        _extra_placement: Mock,
        _subtitle_video: Mock,
        _stem_video: Mock,
    ) -> None:
        t.tidy._extras_rule = sentinel.rule
        for label, name, kind, subtitle_video, stem_video, lone in (
            ('finds a subtitle', 'a.srt', 'subtitle', '', 'a.mkv', True),
            ('finds an .nfo file', 'a.NFO', 'nfo', 'a.mkv', '', True),
            ('passes a subtitle of a video', 'a.srt', 'subtitle', 'a.mkv', '',
             False),
            ('passes an .nfo file of a video', 'a.nfo', 'nfo', '', 'a.mkv',
             False),
            ('passes the tvshow.nfo of a show', 'tvshow.nfo', 'tvshow', '',
             '', False),
            ('passes a book', 'a.pdf', 'extra_file', '', '', False),
        ):  # fmt: skip
            with t.subTest(label):
                Placement.return_value = placement_of(kind)
                _extra_placement.return_value = placement_of(kind)
                _subtitle_video.return_value = subtitle_video
                _stem_video.return_value = stem_video

                ret = t.tidy._is_lone(f'shows/Show.X/extras/{name}')

                t.assertEqual(ret, lone)

        with t.subTest('reads the .nfo file under the rule of the extras'):
            Placement.assert_called_with(
                'shows/Show.X/extras/tvshow.nfo',
                sentinel.rule,
                movie_nfo=True,
            )

    @patch.object(
        tidy._Tidy,
        '_extra_key',
        autospec=True,
        side_effect=lambda _, path: path.rpartition('/')[2].strip('$'),
    )
    @patch(f'{SRC}._Tidy._files', new_callable=PropertyMock)
    def test__named_extras(t, _files: PropertyMock, _extra_key: Mock) -> None:
        extras = 'shows/Show.X/extras'
        _files.return_value = [
            f'{extras}/{name}'
            for name in ('own', '$', '1/shared', '2/shared', 'Sample/own')
        ]

        ret = t.tidy._named_extras

        t.assertEqual(ret, frozenset({f'{extras}/own'}))

    @patch(f'{SRC}.rule_folder', autospec=True)
    @patch(f'{SRC}.extra_path', autospec=True)
    @patch.object(tidy._Tidy, '_extra_placement', autospec=True)
    @patch.object(tidy._Tidy, '_stem_video', autospec=True, return_value='')
    def test__extra_key(
        t,
        _stem_video: Mock,
        _extra_placement: Mock,
        extra_path: Mock,
        rule_folder: Mock,
    ) -> None:
        t.tidy._extras_rule = sentinel.rule
        old = 'shows/Show.X/extras/b/Old 1.mkv'
        for label, kind, name, new, key in (
            ('takes the new file name of a video', 'extra', 'old.1',
             'shows/x/extras/x.old.1.mkv', 'x.old.1.mkv'),
            ('takes the name of a held video', 'extra', '', old,
             'Old 1.mkv'),
            ('takes the new path of a book', 'extra_file', '',
             'shows/x/extras/b/old.1.pdf', 'shows/x/extras/b/old.1.pdf'),
            ('folds the letter case of a new path', 'extra_file', '',
             'shows/x/extras/.Notes', 'shows/x/extras/.notes'),
            ('takes the path of a held book', 'extra_file', '', old, old),
        ):  # fmt: skip
            with t.subTest(label):
                extra_path.reset_mock()
                extra_path.return_value = new
                placement = Mock(
                    spec=['kind', 'extra_name'], kind=kind, extra_name=name
                )
                _extra_placement.return_value = placement

                ret = t.tidy._extra_key(old)

                t.assertEqual(ret, key)
                extra_path.assert_called_once_with(
                    rule_folder.return_value, placement
                )
                rule_folder.assert_called_with(sentinel.rule)

        _extra_placement.return_value = placement_of('extra')
        for label, folder, name, key in (
            ('is empty for the word sample', 'x', 'x.a.sample.mkv', ''),
            (
                'passes the word sample of the folder',
                'x.sample',
                'x.sample.a.mkv',
                'x.sample.a.mkv',
            ),
        ):
            with t.subTest(label):
                rule_folder.return_value = f'shows/{folder}'
                extra_path.return_value = f'shows/{folder}/extras/{name}'

                ret = t.tidy._extra_key(old)

                t.assertEqual(ret, key)

        with t.subTest('takes the name of a sample that keeps its path'):
            path = 'shows/x/extras/a.sample.mkv'
            rule_folder.return_value = 'shows/x'
            extra_path.return_value = path
            ret = t.tidy._extra_key(path)
            t.assertEqual(ret, 'a.sample.mkv')

        with t.subTest('is empty for a book without a name'):
            extra_path.side_effect = ValueError
            ret = t.tidy._extra_key('shows/Show.X/extras/$.pdf')
            t.assertEqual(ret, '')

        for label, kind, name, stays, key in (
            ('folds the extension of a subtitle', 'subtitle', 'A.en.SRT',
             False, 'A.en.srt'),
            ('folds the extension of an .nfo file', 'remove', 'A.NFO', False,
             'A.nfo'),
            ('takes the path of a held subtitle', 'subtitle', 'A.en.SRT',
             True, 'A.en.SRT'),
            ('takes the path of a held .nfo file', 'remove', 'A.NFO', True,
             'A.NFO'),
        ):  # fmt: skip
            with t.subTest(label):
                _extra_placement.return_value = placement_of(kind)
                t.tidy._stays = stays

                ret = t.tidy._extra_key(f'shows/Show.X/extras/{name}')

                t.assertEqual(ret, f'shows/Show.X/extras/{key}')

        with t.subTest('takes the stem of the video of an .nfo file'):
            _extra_placement.return_value = placement_of('remove')
            _stem_video.return_value = 'shows/Show.X/extras/A.mkv'
            t.tidy._stays = False

            ret = t.tidy._extra_key('shows/Show.X/extras/A.en.nfo')

            t.assertEqual(ret, 'shows/Show.X/extras/A.nfo')

        with t.subTest('takes the old path of clutter'):
            _extra_placement.return_value = placement_of('remove')
            ret = t.tidy._extra_key('shows/Show.X/extras/a.sfv')
            t.assertEqual(ret, 'shows/Show.X/extras/a.sfv')

    @patch.object(tidy._Tidy, '_extra_placement', autospec=True)
    def test__stem_video(t, _extra_placement: Mock) -> None:
        extras = 'shows/Show.X/extras'
        t.tidy._stem_videos = {f'{extras}/a': f'{extras}/a.mkv'}
        for label, name, kind, video in (
            ('finds the video of an image', 'a-b.jpg', 'image', 'a.mkv'),
            ('finds the video of a thumb', 'a-thumb.jpg', 'thumb', 'a.mkv'),
            ('finds the video of an .nfo file', 'a.NFO', 'remove', 'a.mkv'),
            ('is empty without a video', 'b.nfo', 'remove', ''),
            ('is empty for a book', 'a.pdf', 'extra_file', ''),
        ):
            with t.subTest(label):
                _extra_placement.return_value = Mock(
                    spec=['kind', 'image_owner'],
                    kind=kind,
                    image_owner=f'{extras}/a',
                )

                ret = t.tidy._stem_video(f'{extras}/{name}')

                t.assertEqual(ret, video and f'{extras}/{video}')

    @patch(f'{SRC}._Tidy._folder_videos', new_callable=PropertyMock)
    def test__stem_videos(t, _folder_videos: PropertyMock) -> None:
        _folder_videos.return_value = {
            'x': ['x/a.mkv', 'x/a.mp4', 'x/b.c.avi'],
            'x/y': ['x/y/a.mkv'],
        }

        first = t.tidy._stem_videos
        second = t.tidy._stem_videos

        t.assertEqual(
            first,
            {'x/a': 'x/a.mkv', 'x/b.c': 'x/b.c.avi', 'x/y/a': 'x/y/a.mkv'},
        )
        t.assertIs(second, first)
        _folder_videos.assert_called_once_with()

    @patch(f'{SRC}.matching_video', autospec=True)
    def test__subtitle_video(t, matching_video: Mock) -> None:
        extras = 'shows/Show.X/extras'
        t.tidy._folder_videos = {
            extras: [f'{extras}/a.mkv'],
            f'{extras}/b': [f'{extras}/b/c.mkv'],
        }
        for label, name, stem, key, in_subs in (
            ('beside its video', 'a.en.srt', 'a.en', '', False),
            ('in a subtitle folder', 'Subs/a.srt', 'a', '', True),
            ('below a subtitle folder', 'Subs/a/2.srt', '2', 'a', True),
        ):
            with t.subTest(label):
                matching_video.reset_mock()

                ret = t.tidy._subtitle_video(f'{extras}/{name}')

                t.assertEqual(ret, matching_video.return_value)
                matching_video.assert_called_once_with(
                    [f'{extras}/a.mkv'], stem, key, in_subs, False
                )

        with t.subTest('passes no video for a folder without a video'):
            matching_video.reset_mock()

            ret = t.tidy._subtitle_video(f'{extras}/d/a.srt')

            t.assertEqual(ret, matching_video.return_value)
            matching_video.assert_called_once_with([], 'a', '', False, False)

    @patch(f'{SRC}._Tidy._files', new_callable=PropertyMock)
    def test__folder_videos(t, _files: PropertyMock) -> None:
        _files.return_value = [
            'x/b.mkv',
            'x/a.MP4',
            'x/a.srt',
            'x/Y/c.mkv',
            'x/z/d.jpg',
        ]

        first = t.tidy._folder_videos
        second = t.tidy._folder_videos

        t.assertEqual(
            first, {'x': ['x/b.mkv', 'x/a.MP4'], 'x/Y': ['x/Y/c.mkv']}
        )
        t.assertIs(second, first)
        _files.assert_called_once_with()

    @patch.object(tidy._Tidy, '_is_clutter', autospec=True)
    def test__keeps_extra(t, _is_clutter: Mock) -> None:
        t.tidy._case_only = Mock(spec=[])
        for label, stays, case_only, clutter, kept in (
            ('keeps an extra of a folder of another case', True, True,
             False, True),
            ('leaves clutter to plan', True, True, True, False),
            ('passes a folder that has its name', True, False, False,
             False),
            ('passes a folder that gets a new name', False, True, False,
             False),
        ):  # fmt: skip
            with t.subTest(label):
                t.tidy._stays = stays
                t.tidy._case_only.return_value = case_only
                _is_clutter.return_value = clutter

                ret = t.tidy._keeps_extra('shows/Show.X/extras/a.mkv')

                t.assertEqual(ret, kept)

    @patch.object(tidy._Tidy, '_extra_placement', autospec=True)
    def test__is_clutter(t, _extra_placement: Mock) -> None:
        extras = 'shows/Show.X/extras'
        t.tidy._videos = frozenset({f'{extras}/a'})
        for label, name, kind, clutter in (
            ('finds a file that plan moves out', 'a.sfv', 'remove', True),
            ('finds an .nfo file alone', 'b.nfo', 'remove', True),
            ('passes the .nfo file of a video', 'a.NFO', 'remove', False),
            ('passes a video', 'a.mkv', 'extra', False),
        ):
            with t.subTest(label):
                _extra_placement.return_value = placement_of(kind)

                ret = t.tidy._is_clutter(f'{extras}/{name}')

                t.assertEqual(ret, clutter)

    @patch.object(
        tidy._Tidy,
        '_is_clutter',
        autospec=True,
        side_effect=lambda _, path: path.endswith('.sfv'),
    )
    @patch(f'{SRC}._Tidy._info_kept', new_callable=PropertyMock)
    def test__kept_extras(
        t, _info_kept: PropertyMock, _is_clutter: Mock
    ) -> None:
        extras = 'shows/Show.X/extras'
        t.tidy._placed_steps = {
            'shows/Show.X/a.mkv': tidy._Step('title', KEYS),
            f'{extras}/a.mkv': tidy._Step('extra'),
            f'{extras}/b.sfv': tidy._Step('extra'),
        }
        for label, info_kept, kept in (
            ('holds each extra that stays', True, {f'{extras}/a.mkv'}),
            ('is empty beside a new INFO.yaml', False, set()),
        ):
            with t.subTest(label):
                vars(t.tidy).pop('_kept_extras', None)
                _info_kept.return_value = info_kept

                ret = t.tidy._kept_extras

                t.assertEqual(ret, kept)

    @patch.object(
        tidy._Tidy, '_keeps_extra', autospec=True, return_value=False
    )
    @patch.object(tidy._Tidy, '_is_extra', autospec=True, return_value=False)
    def test__placed_step(t, _is_extra: Mock, _keeps_extra: Mock) -> None:
        t.tidy._nomedia = frozenset({'shows/Show.X/extras/.nomedia'})
        t.tidy._step = Mock(spec=[], return_value=tidy._Step('<step>'))

        with t.subTest('keeps a .nomedia file without a rule'):
            ret = t.tidy._placed_step('shows/Show.X/extras/.nomedia')
            t.assertEqual(ret, tidy._Step('keep'))

        with t.subTest('gives each other file the step of its title'):
            ret = t.tidy._placed_step('shows/Show.X/a.mkv')

            t.assertEqual(ret, tidy._Step('<step>'))
            t.tidy._step.assert_called_once_with('shows/Show.X/a.mkv')

        with t.subTest('gives an extra the rule of the extras'):
            _is_extra.reset_mock()
            _is_extra.return_value = True

            ret = t.tidy._placed_step('shows/Show.X/extras/a.mkv')

            t.assertEqual(ret, tidy._Step('extra'))
            _is_extra.assert_called_once_with(
                t.tidy, 'shows/Show.X/extras/a.mkv'
            )

        with t.subTest('keeps an extra of a folder of another case'):
            _keeps_extra.reset_mock()
            _keeps_extra.return_value = True

            ret = t.tidy._placed_step('shows/Show.X/extras/a.mkv')

            t.assertEqual(ret, tidy._Step('keep', KEEP))
            _keeps_extra.assert_called_once_with(
                t.tidy, 'shows/Show.X/extras/a.mkv'
            )

    @patch(f'{SRC}._Tidy._image_pairs', new_callable=PropertyMock)
    def test_image_notes(t, _image_pairs: PropertyMock) -> None:
        with t.subTest('names each pair and the way out'):
            _image_pairs.return_value = [
                ('x/s1/a.jpg', 'x/a.jpg', 'x/a.png'),
                ('x/s1/\u200b.png', 'x/b.png', 'x/b.jpg'),
            ]

            ret = t.tidy.image_notes

            t.assertEqual(
                ret,
                [
                    (
                        'note: check refuses a new image beside a kept image '
                        'of the same stem: x/s1/a.jpg takes the new path '
                        r'x/a.jpg beside x/a.png; x/s1/\u200b.png takes the '
                        'new path x/b.png beside x/b.jpg; give 1 image of '
                        "each pair a rule with action = 'remove' above the "
                        'other rules in catalog.toml, then run plan'
                    )
                ],
            )

        with t.subTest('is empty without a pair'):
            _image_pairs.return_value = []
            ret = t.tidy.image_notes
            t.assertEqual(ret, [])

    @patch(f'{SRC}._Tidy._draft_plan', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy.note', new_callable=PropertyMock, return_value='')
    def test__image_pairs(
        t, note: PropertyMock, _draft_plan: PropertyMock
    ) -> None:
        new = row_of('move', 'x/s1/poster.jpg', 'x/poster.jpg')
        kept = row_of('keep', 'x/Poster.png', 'x/Poster.png')
        for label, rows, pairs in (
            (
                'finds a new image beside a kept image',
                [new, kept],
                [('x/s1/poster.jpg', 'x/poster.jpg', 'x/Poster.png')],
            ),
            (
                'finds an image that changes only in letter case',
                [new, row_of('move', 'x/Poster.png', 'x/poster.png')],
                [('x/s1/poster.jpg', 'x/poster.jpg', 'x/Poster.png')],
            ),
            (
                'passes 2 new images',
                [new, row_of('move', 'x/s1/poster.png', 'x/poster.png')],
                [],
            ),
            (
                'passes 2 kept images',
                [
                    row_of('keep', 'x/poster.jpg', 'x/poster.jpg'),
                    row_of('keep', 'x/poster.png', 'x/poster.png'),
                ],
                [],
            ),
            (
                'passes a removed image',
                [
                    row_of('remove', 'x/poster.jpg', '_removed/x/poster.jpg'),
                    row_of('keep', 'x/poster.png', 'x/poster.png'),
                ],
                [],
            ),
            (
                'passes a kept image of another stem',
                [new, row_of('keep', 'x/fanart.png', 'x/fanart.png')],
                [],
            ),
            (
                'passes a kept image of the same path',
                [new, row_of('keep', 'x/Poster.jpg', 'x/Poster.jpg')],
                [],
            ),
            (
                'passes a kept file of another kind',
                [new, row_of('keep', 'x/poster.pdf', 'x/poster.pdf')],
                [],
            ),
            (
                'passes an image that moves away',
                [new, row_of('move', 'x/poster.png', 'x/s1/poster.png')],
                [],
            ),
            (
                'passes a letter case change beside a kept image',
                [
                    row_of('move', 'x/Poster.png', 'x/poster.png'),
                    row_of('keep', 'x/poster.jpg', 'x/poster.jpg'),
                ],
                [],
            ),
        ):
            with t.subTest(label):
                _draft_plan.return_value = Mock(spec=['rows'], rows=rows)

                ret = t.tidy._image_pairs

                t.assertEqual(ret, pairs)

        with t.subTest('is empty when the plan stops'):
            note.return_value = 'note: s'
            _draft_plan.return_value = Mock(spec=['rows'], rows=[new, kept])
            ret = t.tidy._image_pairs
            t.assertEqual(ret, [])

    def test_actor_notes(t) -> None:
        ret = t.tidy.actor_notes
        t.assertEqual(ret, [])


class TidyTests(TestCase):
    """Unit tests for video_library.tidy.Tidy."""

    def setUp(t) -> None:
        t.batch = Mock(spec=['files', 'folders', 'folder_sizes', 'root'])
        t.batch.folder_sizes = {
            '_removed/shows/x': 10,
            'shows': 11,
            'shows/x': 12,
            'shows/x/s1': 13,
            'shows/xy': 14,
        }
        t.batch.folders = list(t.batch.folder_sizes)
        t.batch.files = [
            listed('shows/x/s1/a.mkv', 3),
            listed('shows/xy/b.mkv', 4),
            listed('_removed/shows/x/c.srt', 5),
            listed('shows/x/d.srt', 6),
        ]
        t.cache = Mock(spec=['find', 'entry', 'is_pinned'])
        t.tidy = tidy.Tidy('shows/x', t.batch, t.cache)
        t.tidy._parts = {}

    @patch(f'{SRC}.write_whole', autospec=True)
    @patch.object(tidy.Tidy, '_inside_root', autospec=True, return_value=False)
    @patch(
        f'{SRC}.Tidy._outputs',
        new_callable=PropertyMock,
        return_value={
            'listing.tsv': 'd\t0\tshows/x\n',
            'no-streams.tsv': 'path\n',
        },
    )
    def test_write(
        t, _outputs: PropertyMock, _inside_root: Mock, write_whole: Mock
    ) -> None:
        with t.subTest('writes each file into the new folder'):
            out = MagicMock(spec=Path)
            out.exists.return_value = False

            t.tidy.write(out)

            out.mkdir.assert_called_once_with(parents=True)
            t.assertEqual(
                out.__truediv__.mock_calls,
                [call('listing.tsv'), call('no-streams.tsv')],
            )
            t.assertEqual(
                write_whole.mock_calls,
                [
                    call(
                        out.__truediv__.return_value,
                        data,
                        name,
                        new=True,
                        mode=mode,
                        flags=O_NOFOLLOW,
                    )
                    for name, data, mode in (
                        ('listing.tsv', b'd\t0\tshows/x\n', None),
                        ('no-streams.tsv', b'path\n', 0o644),
                    )
                ],
            )

        with t.subTest('stops on a hidden character of --out'):
            out = MagicMock(spec=Path)
            out.__str__.return_value = 'a\x1bb'

            with t.assertRaises(ValueError) as caught:
                t.tidy.write(out)

            t.assertEqual(
                str(caught.exception),
                '--out holds a hidden character: a\\x1bb; choose an --out '
                'path without a hidden character',
            )
            out.mkdir.assert_not_called()

    def test__listing(t) -> None:
        with t.subTest('lists each entry of the folder and of its twin'):
            ret = t.tidy._listing

            t.assertEqual(
                ret,
                [
                    'd\t10\t_removed/shows/x',
                    'f\t5\t_removed/shows/x/c.srt',
                    'd\t12\tshows/x',
                    'f\t6\tshows/x/d.srt',
                    'd\t13\tshows/x/s1',
                    'f\t3\tshows/x/s1/a.mkv',
                ],
            )

        for label, folder, message in (
            (
                'stops on a folder outside shows/',
                'x/y',
                'tidy takes a folder shows/<name>: x/y',
            ),
            (
                'stops on a folder below a show folder',
                'shows/x/s1',
                'tidy takes a folder shows/<name>: shows/x/s1',
            ),
            (
                'stops on a folder without a saved file',
                'shows/y',
                'the save file holds no file below shows/y',
            ),
        ):
            with t.subTest(label):
                t.tidy = tidy.Tidy(folder, t.batch, t.cache)

                with t.assertRaises(ValueError) as caught:
                    t.tidy._listing

                t.assertEqual(str(caught.exception), message)

    @patch.object(
        tidy.Path, 'resolve', autospec=True, side_effect=lambda path: path
    )
    @patch(f'{SRC}.samefile', autospec=True)
    def test__inside_root(t, samefile: Mock, resolve: Mock) -> None:
        t.batch.root = '/r'
        with t.subTest('finds the root by the resolved path'):
            ret = t.tidy._inside_root(Path('/r/out'))

            t.assertTrue(ret)

        with t.subTest('finds the root at another path of it'):
            samefile.side_effect = lambda folder, root: folder == Path('/m/x')

            ret = t.tidy._inside_root(Path('/m/x/out'))

            t.assertTrue(ret)

        with t.subTest('is outside when no folder above is the root'):
            samefile.side_effect = lambda folder, root: False

            ret = t.tidy._inside_root(Path('/m/x/out'))

            t.assertFalse(ret)

        with t.subTest('is outside when a folder does not exist'):
            samefile.side_effect = FileNotFoundError

            ret = t.tidy._inside_root(Path('/m/x/out'))

            t.assertFalse(ret)

        with t.subTest('stops on a save file without a root'):
            t.batch.root = None

            with t.assertRaises(ValueError) as caught:
                t.tidy._inside_root(Path('/m/x/out'))

            t.assertEqual(
                str(caught.exception),
                'the save file names no library root: give the save file '
                'of a library',
            )

    @patch(f'{SRC}.Tidy._catalog', new_callable=PropertyMock, return_value='c')
    @patch(f'{SRC}.Tidy.question', new_callable=PropertyMock)
    @patch(
        f'{SRC}.Tidy._listing',
        new_callable=PropertyMock,
        return_value=['a', 'b'],
    )
    def test__outputs(
        t, _listing: PropertyMock, question: PropertyMock, _catalog: Mock
    ) -> None:
        with t.subTest('holds the listing, the catalog and the empty inputs'):
            question.return_value = ''

            ret = t.tidy._outputs

            t.assertEqual(
                ret,
                {
                    'listing.tsv': 'a\nb\n',
                    'catalog.toml': 'c',
                    'no-streams.tsv': 'path\n',
                    'no-damage.tsv': '',
                    'no-crc32.tsv': 'path\tsize\texpected\tactual\tresult\n',
                },
            )

        with t.subTest('holds the listing alone with a question'):
            t.tidy.__dict__.pop('_outputs', None)
            question.return_value = 'question: q'

            ret = t.tidy._outputs

            t.assertEqual(ret, {'listing.tsv': 'a\nb\n'})

    @patch(
        f'{SRC}.Tidy._name_question',
        new_callable=PropertyMock,
        return_value='',
    )
    @patch(
        f'{SRC}.Tidy._title_question',
        new_callable=PropertyMock,
        return_value='',
    )
    @patch(
        f'{SRC}._Tidy.question',
        new_callable=PropertyMock,
        return_value='question: q',
    )
    @patch(
        f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='show.x'
    )
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._undecided', new_callable=PropertyMock)
    @patch(f'{SRC}._Tidy._pin_question', '')
    def test_question(
        t,
        _undecided: PropertyMock,
        _entry: PropertyMock,
        _show: PropertyMock,
        base_question: PropertyMock,
        _title_question: PropertyMock,
        _name_question: PropertyMock,
    ) -> None:
        _undecided.return_value = ''
        t.cache.is_pinned.return_value = False
        with t.subTest('asks for a show that the cache lacks'):
            t.tidy._show_folder = Mock(spec=['question'], question='')
            _entry.side_effect = tidy.Miss('miss: tv x')

            ret = t.tidy.question

            t.assertEqual(ret, QUESTION)

        with t.subTest('gives the name form of a name with a quote'):
            t.tidy._folder = "shows/X 'q'"

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: the cache holds no single show for the folder: '
                "look up the show 'x.q' and hand over the answer with "
                "'lookup take', or pin 1 show with 'lookup pin --kind tv "
                "--name x.q --id <id>'\tpath=shows/X 'q'",
            )

        with t.subTest('names the pin alone for a year without a title'):
            t.tidy._folder = 'shows/!!.2001'

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: the cache holds no single show for the folder: '
                "pin 1 show with 'lookup pin --kind tv --name 2001 --id "
                "<id>'\tpath=shows/!!.2001",
            )

        with t.subTest('replaces the pin of a show that the cache lacks'):
            t.cache.is_pinned.return_value = True

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: the cache holds no single show for the folder: '
                "look up the show '2001' and hand over the answer with "
                "'lookup take', or pin 1 show with 'lookup pin --kind tv "
                "--name 2001 --replace --id <id>'\tpath=shows/!!.2001",
            )

        rename = (
            'question: the name of shows/あ holds no Latin letter and no '
            'digit: rename the folder to a name with a Latin letter or a digit'
        )
        with t.subTest('asks for another name of a folder without a form'):
            t.tidy._folder = 'shows/あ'

            ret = t.tidy.question

            t.assertEqual(ret, rename)

        with t.subTest('asks for the show of a year word'):
            t.tidy._show_folder.question = 'question: y'

            ret = t.tidy.question

            t.assertEqual(ret, 'question: y\tpath=shows/あ')

        with t.subTest('asks for a rule of a title without a form'):
            t.tidy._folder = 'shows/x'
            t.batch.folders = ['shows/x', 'shows/あ']
            _entry.side_effect = None
            _entry.return_value = entry_of('Ψ \\ Ω', 2001)
            _show.return_value = ''

            ret = t.tidy.question

            t.assertEqual(
                ret,
                "question: the title 'Ψ \\\\ Ω' of the show of shows/x gives "
                'no folder name, as it holds no Latin letter and no digit: '
                'write the rule of the show by hand',
            )

        with t.subTest('asks the question of _Tidy for a show of the cache'):
            t.batch.folders = ['shows/x']
            _show.return_value = 'show.x'
            _entry.return_value = entry_of('Show X', 2001)

            ret = t.tidy.question

            t.assertEqual(ret, 'question: q')

        with t.subTest('asks for the choice of the titles'):
            _title_question.return_value = 'question: t'

            ret = t.tidy.question

            t.assertEqual(ret, 'question: t')

        with t.subTest('asks for a name by hand before the titles'):
            _name_question.return_value = 'question: n'

            ret = t.tidy.question

            t.assertEqual(ret, 'question: n')

        with (
            t.subTest('asks for a show name of another show folder'),
            patch.object(tidy.Tidy, '_owner_way', 'w'),
        ):
            t.batch.folders = ['shows/x', 'shows/Show.X']

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: the show takes the name show.x of another show '
                'folder: w\tpath=shows/x\tother=shows/Show.X',
            )

        with t.subTest('asks for the video of a file beside a held 3D copy'):
            t.tidy._folder = 'shows/x'
            _name_question.return_value = ''
            _title_question.return_value = ''
            t.batch.folders = ['shows/x']
            _undecided.return_value = 'shows/x/a.srt'

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: tidy cannot tell the video of shows/x/a.srt, '
                'because a video keeps its name: give the file the stem of '
                "its video, then run 'inspect scan' and 'tidy' again",
            )

    @patch(f'{SRC}.Tidy._show', 'show.x')
    @patch(f'{SRC}.LibraryName', autospec=True)
    def test__library_name(t, library_name: Mock) -> None:
        ret = t.tidy._library_name

        t.assertIs(ret, library_name.return_value)
        library_name.assert_called_once_with('show.x', 'tv', t.tidy._cache)

    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__hand_way(t, _entry: PropertyMock) -> None:
        _entry.return_value = Mock(spec=['id'], id=7)

        ret = t.tidy._hand_way

        t.assertEqual(
            ret,
            'write the rule of the show by hand, with another show name, and '
            "pin that name with 'lookup pin --kind tv --id 7 --name <show>'",
        )

    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__hand_pin(t, _entry: PropertyMock) -> None:
        _entry.return_value = Mock(spec=['id'], id=7)

        ret = t.tidy._hand_pin

        t.assertEqual(ret, 'lookup pin --kind tv --id 7 --name <show>')

    def test__lookup_way(t) -> None:
        for label, name, is_pinned, expected in (
            (
                'names the lookup of a title',
                'Show X (2001)',
                False,
                (
                    "look up the show 'show.x.2001' and hand over the "
                    "answer with 'lookup take', or "
                ),
            ),
            (
                'names the lookup of a title that is a year',
                '2001',
                False,
                (
                    "look up the show '2001' and hand over the answer with "
                    "'lookup take', or "
                ),
            ),
            ('names no lookup without a title', '!!.2001', False, ''),
            (
                'names the lookup beside the pin of such a name',
                '!!.2001',
                True,
                (
                    "look up the show '2001' and hand over the answer with "
                    "'lookup take', or "
                ),
            ),
        ):
            with t.subTest(label):
                t.tidy._folder = f'shows/{name}'
                t.cache.is_pinned.return_value = is_pinned

                ret = t.tidy._lookup_way

                t.assertEqual(ret, expected)
                t.cache.is_pinned.assert_called_with('tv', name)

    @patch(f'{SRC}.Tidy._is_one_show', sentinel.certain)
    @patch(f'{SRC}.Tidy._namesake_show', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._show', 'show.x')
    @patch(f'{SRC}.Tidy._entry', sentinel.entry)
    @patch(f'{SRC}._shared_way', autospec=True)
    @patch(f'{SRC}.Tidy._show_pin', autospec=True)
    def test__owner_way(
        t, _show_pin: Mock, shared_way: Mock, _namesake_show: PropertyMock
    ) -> None:
        _show_pin.side_effect = lambda _, name: f'pin {name}'
        _namesake_show.return_value = Mock(spec=['holds'])
        holds = _namesake_show.return_value.holds

        ret = t.tidy._owner_way

        t.assertIs(ret, shared_way.return_value)
        holds.assert_called_once_with(sentinel.entry)
        shared_way.assert_called_once_with(
            'show',
            ('pin x', 'pin show.x'),
            holds.return_value,
            is_certain=sentinel.certain,
        )

    def test__show_pin(t) -> None:
        for is_pinned, flag in ((False, ''), (True, ' --replace')):
            with t.subTest(is_pinned=is_pinned):
                t.cache.is_pinned.return_value = is_pinned

                ret = t.tidy._show_pin('Show X')

                t.assertEqual(
                    ret,
                    f'lookup pin --kind tv --name show.x{flag} --id <id>',
                )
        t.cache.is_pinned.assert_called_with('tv', 'Show X')

    @patch(f'{SRC}.Tidy._namesake', 'shows/Show.X')
    @patch(f'{SRC}.ShowFolder', autospec=True)
    def test__namesake_show(t, show_folder: Mock) -> None:
        ret = t.tidy._namesake_show

        t.assertIs(ret, show_folder.return_value)
        show_folder.assert_called_once_with('Show.X', t.tidy._cache)

    @patch(f'{SRC}.Tidy._namesake_show', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._show', 'show.x')
    @patch(f'{SRC}.Tidy._entry', entry_of('Show X', 2001))
    def test__is_one_show(t, _namesake_show: PropertyMock) -> None:
        t.tidy._cache = Mock(spec=['is_pinned'])
        for label, pinned, year, expected in (
            ('2 pins', {'x', 'show.x'}, None, True),
            ('a pin beside the year of the show', {'x'}, 2001, True),
            ('a pin beside a name without a year', {'x'}, None, False),
            ('no pin of the target folder', {'show.x'}, 2001, False),
        ):
            with t.subTest(label):
                _namesake_show.return_value = Mock(spec=['year'], year=year)
                t.tidy._cache.is_pinned.side_effect = (
                    lambda _, name, pins=pinned: name in pins
                )

                ret = t.tidy._is_one_show

                t.assertIs(ret, expected)
        t.tidy._cache.is_pinned.assert_called_with('tv', 'x')

    @patch(f'{SRC}.Tidy._named_videos', ['v'])
    @patch(f'{SRC}.Tidy._other_names', ['s2'])
    @patch(f'{SRC}.Tidy._entry', sentinel.entry)
    def test__name_question(t) -> None:
        t.tidy._show_folder = Mock(spec=['name_question'])
        asked = t.tidy._show_folder.name_question
        for label, fields, expected in (
            (
                'asks',
                ['question: q', 'path=shows/x'],
                'question: q\tpath=shows/x',
            ),
            ('asks nothing', [], ''),
        ):
            with t.subTest(label):
                asked.return_value = fields

                ret = t.tidy._name_question

                t.assertEqual(ret, expected)

        asked.assert_called_with(sentinel.entry, ['s2'], ['v'])

    @patch(f'{SRC}.Tidy._open_titles', new_callable=PropertyMock)
    def test__title_question(t, _open_titles: PropertyMock) -> None:
        question = (
            'question: the choice of the titles can change the name of 2 of '
            'the videos, and tidy did not read the INFO.yaml of the show: '
            'give --texts, or --titles held, or --titles database'
        )
        info = 'shows/x/INFO.yaml'
        for label, titles, read_text, choice, path, ret_text in (
            ('asks', ['a', 'b'], None, None, info, question),
            ('is empty with equal titles', [], None, None, info, ''),
            ('is empty with a reader', ['a'], sentinel.read, None, info, ''),
            ('is empty with a choice', ['a'], None, 'database', info, ''),
            ('is empty without a file', ['a'], None, None, 'shows/x/a', ''),
        ):
            with t.subTest(label):
                _open_titles.return_value = titles
                t.tidy._read_text = read_text
                t.tidy._title_choice = choice
                t.batch.files = [listed(path, 1)]
                t.tidy.__dict__.pop('_entries', None)

                ret = t.tidy._title_question

                t.assertEqual(ret, ret_text)

    @patch(f'{SRC}.Tidy._open_titles', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._other_titles', new_callable=PropertyMock)
    def test__differ_text(
        t, _other_titles: PropertyMock, _open_titles: PropertyMock
    ) -> None:
        one = '1 held title differs from the database'
        two = '2 held titles differ from the database'
        for differ, titles, text in (
            (['a'], ['a'], one),
            (['a', 'b'], ['a', 'b'], two),
            ([], ['a'], f'{one} or has a code that the cache lacks'),
            (['a'], ['a', 'b'], f'{two} or have a code that the cache lacks'),
        ):
            with t.subTest(text):
                _other_titles.return_value = differ
                _open_titles.return_value = titles

                ret = t.tidy._differ_text

                t.assertEqual(ret, text)

    @patch(f'{SRC}.Tidy._open_titles', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._other_titles', new_callable=PropertyMock)
    def test__given_text(
        t, _other_titles: PropertyMock, _open_titles: PropertyMock
    ) -> None:
        _open_titles.return_value = ['a', 'b']
        for differ, text in (
            (['a', 'b'], 'the database title'),
            (
                ['a'],
                (
                    'the database title, or for such a code the words of the '
                    'old name before its first release word or its '
                    'label'
                ),
            ),
        ):
            with t.subTest(text):
                _other_titles.return_value = differ

                ret = t.tidy._given_text

                t.assertEqual(ret, text)

    @patch.object(tidy.Tidy, '_title_differs', autospec=True)
    @patch.object(tidy.Tidy, '_has_episodes', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch.object(tidy.Tidy, '_held_title', autospec=True)
    def test__open_titles(
        t,
        _held_title: Mock,
        _placement: Mock,
        _has_episodes: Mock,
        _title_differs: Mock,
    ) -> None:
        t.batch.files = [listed('shows/x/a.mkv', 1)]
        for label, held, cached, differs, count in (
            ('another title', 'a.tale', True, True, 1),
            ('an equal title', 'a.tale', True, False, 0),
            ('a code that the cache lacks', 'a.tale', False, False, 1),
            ('no held title', '', False, False, 0),
        ):
            with t.subTest(label):
                _held_title.return_value = held
                _has_episodes.return_value = cached
                _title_differs.return_value = differs
                t.tidy.__dict__.pop('_open_titles', None)

                ret = t.tidy._open_titles

                t.assertEqual(ret, ['shows/x/a.mkv'] * count)

    def test__has_episodes(t) -> None:
        t.tidy._episodes = {(1, 1): ''}
        for code, held in (((1, 1), True), ((1, 1, 2), False)):
            with t.subTest(code):
                ret = t.tidy._has_episodes(
                    'a.mkv', placement_of('episode', *code)
                )

                t.assertIs(ret, held)

    @patch.object(tidy.Tidy, '_step', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch.object(tidy.Tidy, '_rule_title', autospec=True)
    @patch.object(tidy.Tidy, '_held_title', autospec=True)
    @patch.object(tidy.Tidy, '_is_sub_episode', autospec=True)
    def test__other_titles(
        t,
        _is_sub_episode: Mock,
        _held_title: Mock,
        _rule_title: Mock,
        _placement: Mock,
        _step: Mock,
    ) -> None:
        for label, path, held, title, counts in (
            ('counts another title', 'a.mkv', 'a.tale', 'Pilot', True),
            ('counts a title that the database lacks', 'a.mkv', 'a', '', True),
            ('leaves out an equal title', 'a.mkv', 'a.tale', 'A Tale', False),
            ('leaves out no held title', 'a.mkv', '', 'Pilot', False),
            ('leaves out a lacking code', 'a.mkv', 'a.tale', None, False),
            ('leaves out a kept name', 'kept.mkv', 'a', 'Pilot', False),
            ('leaves out a sub-episode', 'a.mkv', 'a', '5 Tales', False),
            ('leaves out no video', 'a.srt', 'a.tale', 'Pilot', False),
            ('leaves out an extra', 'extras/a.mkv', 'a', 'Pilot', False),
            ('leaves out a sample', 'Sample/a.mkv', 'a', 'Pilot', False),
        ):
            with t.subTest(label):
                t.tidy.__dict__.pop('_other_titles', None)
                t.tidy.__dict__.pop('_entries', None)
                t.batch.files = [listed(f'shows/x/{path}', 1)]
                _held_title.return_value = held
                _rule_title.return_value = title
                _is_sub_episode.return_value = title == '5 Tales'
                _step.return_value = Mock(
                    spec=['is_kept'], is_kept=path == 'kept.mkv'
                )

                ret = t.tidy._other_titles

                t.assertEqual(ret, [f'shows/x/{path}'] if counts else [])

    def test__entry(t) -> None:
        t.tidy._show_folder = Mock(spec=['id'], id=1001)

        ret = t.tidy._entry

        t.assertEqual(ret, t.cache.entry.return_value)
        t.cache.entry.assert_called_once_with('tv', 1001)

    @patch(f'{SRC}.ShowFolder', autospec=True)
    def test__show_folder(t, show_folder: Mock) -> None:
        t.tidy._folder = 'shows/Show X (2001)'

        ret = t.tidy._show_folder

        t.assertIs(ret, show_folder.return_value)
        show_folder.assert_called_once_with('Show X (2001)', t.cache)

    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__show_table(t, _entry: PropertyMock) -> None:
        _entry.return_value = entry_of('x', 2001)
        t.tidy._show = 'x'

        ret = t.tidy._show_table

        t.assertEqual(
            ret,
            '[[rule]]\nmatch = "^shows/x/"\nshow = "x"\nregular_seasons = 1\n'
            'tmdb = 1001\n',
        )

    @patch(
        f'{SRC}.Tidy._show_keys', new_callable=PropertyMock, return_value=KEYS
    )
    def test__folder_keys(t, _show_keys: Mock) -> None:
        ret = t.tidy._folder_keys
        t.assertEqual(ret, KEYS)

    @patch(
        f'{SRC}.Tidy._held_key', new_callable=PropertyMock, return_value='h\n'
    )
    @patch(f'{SRC}.key_lines', autospec=True, return_value='k\n')
    @patch(f'{SRC}.show_keys', autospec=True)
    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__show_keys(
        t,
        _entry: PropertyMock,
        _show: PropertyMock,
        show_keys: Mock,
        key_lines: Mock,
        _held_key: PropertyMock,
    ) -> None:
        ret = t.tidy._show_keys

        t.assertEqual(ret, 'k\nh\n')
        key_lines.assert_called_once_with(show_keys.return_value)
        show_keys.assert_called_once_with(
            _show.return_value, _entry.return_value
        )

    @patch(f'{SRC}.Tidy._reads_choice', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._keeps_titles', new_callable=PropertyMock)
    def test__held_key(
        t, _keeps_titles: PropertyMock, _reads_choice: PropertyMock
    ) -> None:
        for label, choice, keeps, key in (
            ('is empty without a choice', None, False, ''),
            ('marks the held titles', None, True, 'held_titles = true\n'),
            ('unmarks them', 'database', False, 'held_titles = false\n'),
            ('records a read choice', 'read', False, 'held_titles = false\n'),
        ):
            with t.subTest(label):
                _reads_choice.return_value = choice == 'read'
                t.tidy._title_choice = None if choice == 'read' else choice
                _keeps_titles.return_value = keeps

                ret = t.tidy._held_key

                t.assertEqual(ret, key)

    @patch(f'{SRC}.Tidy._hand_name', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__show(t, _entry: PropertyMock, _hand_name: PropertyMock) -> None:
        show_folder = Mock(spec=['library_name'])
        show_folder.library_name.return_value = 'library'
        t.tidy._show_folder = show_folder
        t.tidy._folder = 'shows/x.2003'
        t.batch.folders = ['shows/x.2003', 'shows/Show.X', 'shows/Show.X/s01']
        for label, hand_name, expected in (
            ('keeps the name by hand', 'hand', 'hand'),
            ('takes the library name', '', 'library'),
        ):
            with t.subTest(label):
                vars(t.tidy).pop('_show', None)
                _hand_name.return_value = hand_name

                ret = t.tidy._show

                t.assertEqual(ret, expected)

        show_folder.library_name.assert_called_once_with(
            _entry.return_value, ['Show.X']
        )

    @patch(f'{SRC}.film_videos', autospec=True)
    @patch(f'{SRC}.Tidy._files', ['f'])
    def test__named_videos(t, film_videos: Mock) -> None:
        t.tidy._folder = 'shows/x'

        ret = t.tidy._named_videos

        t.assertIs(ret, film_videos.return_value)
        film_videos.assert_called_once_with('shows/x', ['f'])

    @patch(f'{SRC}.Tidy._named_videos', ['v'])
    @patch(f'{SRC}.Tidy._other_names', ['s2'])
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__hand_name(t, _entry: PropertyMock) -> None:
        t.tidy._show_folder = Mock(spec=['hand_name'])

        ret = t.tidy._hand_name

        t.assertIs(ret, t.tidy._show_folder.hand_name.return_value)
        t.tidy._show_folder.hand_name.assert_called_once_with(
            _entry.return_value, ['s2'], ['v']
        )

    @patch(f'{SRC}.Tidy._owner', autospec=True, return_value='shows/Show X')
    @patch(
        f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='show.x'
    )
    def test__namesake(t, _show: PropertyMock, _owner: Mock) -> None:
        ret = t.tidy._namesake
        t.assertEqual(ret, 'shows/Show X')
        _owner.assert_called_once_with(t.tidy, 'show.x')

    @patch(
        f'{SRC}._folder_name',
        autospec=True,
        side_effect=lambda folder: folder.rpartition('/')[2],
    )
    @patch(
        f'{SRC}.Tidy._other_folders',
        new_callable=PropertyMock,
        return_value=['shows/a', 'shows/b'],
    )
    def test__owner(
        t, _other_folders: PropertyMock, _folder_name: Mock
    ) -> None:
        for label, name, owner in (
            ('finds another folder of the name', 'b', 'shows/b'),
            ('is empty without such a folder', 'c', ''),
        ):
            with t.subTest(label):
                ret = t.tidy._owner(name)
                t.assertEqual(ret, owner)

    def test__folder_name(t) -> None:
        ret = tidy._folder_name('shows/Show X')
        t.assertEqual(ret, 'show.x')

    @patch(
        f'{SRC}.Tidy._show_table',
        new_callable=PropertyMock,
        return_value='[[rule]]\nshow\n',
    )
    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    @patch(f'{SRC}.toml_value', autospec=True, side_effect=lambda v: f'<{v}>')
    @patch(
        f'{SRC}.match_line',
        autospec=True,
        side_effect=lambda path: f'match = <^{re.escape(path)}\\Z>',
    )
    @patch.object(
        tidy.Tidy,
        '_recommendation',
        autospec=True,
        side_effect=lambda _, path: path.rpartition('/')[2],
    )
    @patch(
        f'{SRC}.Tidy._extras_table',
        new_callable=PropertyMock,
        return_value='[[rule]]\nextras\n',
    )
    def test__catalog(
        t,
        _extras_table: Mock,
        _recommendation: Mock,
        match_line: Mock,
        toml_value: Mock,
        _steps: PropertyMock,
        _show_table: Mock,
    ) -> None:
        _steps.return_value = {
            'shows/x/a.mkv': tidy._Step('ruling', REMOVE, 'no-code'),
            'shows/x/b.srt': tidy._Step('show'),
            'shows/x/c.mkv': tidy._Step('title', KEYS),
            'shows/x/d.mkv': tidy._Step('ruling', REMOVE, 'no-code'),
            'shows/x/extras/e.mkv': tidy._Step('extra'),
        }

        ret = t.tidy._catalog

        t.assertEqual(
            ret,
            '[[ruling]]\nid = <no-code.1>\n'
            'case = <shows/x/a.mkv: a video without an episode code; when '
            'the old INFO.yaml holds an entry of it, keep also needs '
            'that key in kept_entries>\n'
            'options = [<remove>, <keep>]\nrecommendation = <a.mkv>\n'
            '\n[[ruling]]\nid = <no-code.2>\n'
            'case = <shows/x/d.mkv: a video without an episode code; when '
            'the old INFO.yaml holds an entry of it, keep also needs '
            'that key in kept_entries>\n'
            'options = [<remove>, <keep>]\nrecommendation = <d.mkv>\n'
            '\n[[rule]]\nmatch = <^shows/x/a\\.mkv\\Z>\n'
            'action = "remove"\nruling = <no-code.1>\n'
            '\n[[rule]]\nmatch = <^shows/x/c\\.mkv\\Z>\nshow = "x"\n'
            '\n[[rule]]\nmatch = <^shows/x/d\\.mkv\\Z>\n'
            'action = "remove"\nruling = <no-code.2>\n'
            '\n[[rule]]\nextras\n'
            '\n[[rule]]\nshow\n',
        )

    @patch.object(
        tidy.Tidy, '_follows_held', autospec=True, return_value=False
    )
    @patch.object(tidy.Tidy, '_orphan', autospec=True, return_value=False)
    @patch.object(
        tidy.Tidy, '_held_title_step', autospec=True, return_value=None
    )
    @patch.object(tidy.Tidy, '_video_step', autospec=True)
    @patch(f'{SRC}.Placement', autospec=True)
    @patch(f'{SRC}.Tidy._show_rule', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='x')
    def test__step(
        t,
        _show: PropertyMock,
        _show_rule: PropertyMock,
        Placement: Mock,
        _video_step: Mock,
        _held_title_step: Mock,
        _orphan: Mock,
        _follows_held: Mock,
    ) -> None:
        t.batch.files = [listed('shows/x/x.s01e01.mkv', 1)]

        with t.subTest('reads the placement under the show rule'):
            Placement.return_value = placement_of('subtitle')

            ret = t.tidy._step('shows/x/x.s01e01.srt')

            t.assertEqual(ret, tidy._Step('show'))
            Placement.assert_called_once_with(
                'shows/x/x.s01e01.srt',
                _show_rule.return_value,
                listed_videos=frozenset({'shows/x/x.s01e01'}),
            )

        for label, path, kind, step in (
            (
                'rules a file in a sample folder',
                'shows/x/Sample/x.mkv',
                'episode',
                tidy._Step('ruling', REMOVE, 'sample'),
            ),
            (
                'removes the old INFO.yaml',
                'shows/x/INFO.yaml',
                'unplanned',
                tidy._Step('remove', REMOVE),
            ),
            (
                'rules another spelling of INFO.yaml',
                'shows/x/Info.YAML',
                'unplanned',
                tidy._Step('ruling', REMOVE, 'unknown'),
            ),
            (
                'keeps tvshow.nfo of a folder that stays',
                'shows/x/tvshow.nfo',
                'remove',
                tidy._Step('keep', KEEP),
            ),
            (
                'keeps the show artwork of a folder that stays',
                'shows/x/poster.jpg',
                'artwork',
                tidy._Step('keep', KEEP),
            ),
            (
                'places the artwork of a season folder by the show rule',
                'shows/x/s1/poster.jpg',
                'artwork',
                tidy._Step('show'),
            ),
            (
                'rules a file that plan does not place',
                'shows/x/notes.txt',
                'unplanned',
                tidy._Step('ruling', REMOVE, 'unknown'),
            ),
            (
                'keeps a file of extras/ under a ruling',
                'shows/x/extras/x.s01e01.mkv',
                'episode',
                tidy._Step('ruling', KEEP, 'held-extra'),
            ),
        ):
            with t.subTest(label):
                Placement.return_value = placement_of(kind)

                ret = t.tidy._step(path)

                t.assertEqual(ret, step)

        with t.subTest('gives a video its video step'):
            Placement.return_value = placement_of('episode', 1, 1)

            ret = t.tidy._step('shows/x/x.s01e01.mkv')

            t.assertEqual(ret, _video_step.return_value)
            _video_step.assert_called_once_with(
                t.tidy, 'shows/x/x.s01e01.mkv', Placement.return_value
            )

        with t.subTest(
            'places tvshow.nfo of a renamed folder by the show rule'
        ):
            _show.return_value = 'show.x'
            Placement.return_value = placement_of('remove')

            ret = t.tidy._step('shows/x/tvshow.nfo')

            t.assertEqual(ret, tidy._Step('show'))

        with t.subTest('gives a video the step of its held title'):
            _held_title_step.reset_mock()
            _held_title_step.return_value = tidy._Step('title', title='held')
            Placement.return_value = placement_of('episode', 1, 1)

            ret = t.tidy._step('shows/x/x.s01e01.mkv')

            t.assertEqual(ret, tidy._Step('title', title='held'))
            _held_title_step.assert_called_once_with(
                t.tidy, 'shows/x/x.s01e01.mkv', Placement.return_value
            )

        with t.subTest('rules a file of an episode without its video'):
            _orphan.reset_mock()
            _orphan.return_value = True
            Placement.return_value = placement_of('subtitle', 1, 9)

            ret = t.tidy._step('shows/x/x.s01e09.srt')

            t.assertEqual(ret, tidy._Step('ruling', REMOVE, 'orphan'))
            _orphan.assert_called_once_with(
                t.tidy, 'shows/x/x.s01e09.srt', Placement.return_value
            )

        with t.subTest('keeps a file that follows a held 3D copy'):
            _follows_held.reset_mock()
            _follows_held.return_value = True

            ret = t.tidy._step('shows/x/x.s01e09.srt')

            t.assertEqual(ret, tidy._Step('keep', KEEP))
            _follows_held.assert_called_once_with(
                t.tidy, 'shows/x/x.s01e09.srt'
            )

    @patch.object(tidy.Tidy, '_kept_count', autospec=True)
    @patch(f'{SRC}.Placement', autospec=True)
    @patch(f'{SRC}.Tidy._show_rule', new_callable=PropertyMock)
    def test__placement(
        t, _show_rule: PropertyMock, Placement: Mock, _kept_count: Mock
    ) -> None:
        path, videos = 'shows/x/s1/a.mkv', frozenset({'shows/x/s1/a'})
        rule = _show_rule.return_value = Mock(spec=['_replace'])
        under_show = call(path, rule, listed_videos=videos)
        under_count = call(
            path, rule._replace.return_value, listed_videos=videos
        )
        for label, count, calls in (
            ('under the show rule', 0, [under_show]),
            ('with the count of its codes', 2, [under_show, under_count]),
        ):
            with t.subTest(label):
                Placement.reset_mock()
                _kept_count.return_value = count

                ret = t.tidy._placement(path)

                t.assertEqual(ret, Placement.return_value)
                t.assertEqual(Placement.call_args_list, calls)
        rule._replace.assert_called_once_with(episode_count=2)

    @patch.object(tidy.Tidy, '_held_codes', autospec=True)
    def test__kept_count(t, _held_codes: Mock) -> None:
        _held_codes.side_effect = lambda _, path, placement: [
            *placement.old_codes, *[(1, 9)] * ('line' in path),
        ]  # fmt: skip
        for choice, name, codes, count in (
            ('held', 'x.s01e01e02.a.mkv', (1, 1, 2), 2),
            ('held', 'x.s01e01e02.mkv', (1, 1, 2), 2),
            ('held', 'x.s01e01.a.mkv', (1, 1), 0),
            ('held', 'x.s01e01.line.mkv', (1, 1), 0),
            ('held', 'X.S01E01E02.A.mkv', (1, 1, 2), 0),
            ('held', 'x.s01e01e02.a.srt', (1, 1, 2), 0),
            ('first', 'x.s01e01e02.a.mkv', (1, 1, 2), 0),
            ('all', 'x.s01e01e02.a.mkv', (1, 1, 2), 2),
            ('all', 'X.S01E01E02.A.mkv', (1, 1, 2), 2),
            ('all', 'x.s01e01.line.mkv', (1, 1), 2),
            ('all', 'x.s01e01.a.mkv', (1, 1), 0),
            ('all', 'x.s01e01e02.a.srt', (1, 1, 2), 0),
        ):
            with t.subTest(name, choice=choice):
                t.tidy._code_choice = choice
                placement = placement_of('episode', *codes)

                ret = t.tidy._kept_count(f'shows/x/{name}', placement)

                t.assertEqual(ret, count)

    @patch.object(tidy.Tidy, '_held_codes', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__count_key(t, _placement: Mock, _held_codes: Mock) -> None:
        placement = _placement.return_value = Mock(spec=['episode_count'])
        for label, kept, held, line in (
            ('a kept count', 2, 3, 'episode_count = 2\n'),
            ('a comment', 1, 3, '# episode_count = 3\n'),
            ('1 episode', 1, 1, ''),
        ):
            with t.subTest(label):
                placement.episode_count = kept
                _held_codes.return_value = [(1, 1)] * held

                ret = t.tidy._count_key('a.mkv')

                t.assertEqual(ret, line)
        _placement.assert_called_with(t.tidy, 'a.mkv')
        _held_codes.assert_called_with(t.tidy, 'a.mkv', placement)

    @patch(
        f'{SRC}.Tidy._show_keys',
        new_callable=PropertyMock,
        return_value='show = "x"\n',
    )
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_count_key', autospec=True, return_value='')
    @patch.object(tidy.Tidy, '_whole_title', autospec=True, return_value=None)
    @patch.object(
        tidy.Tidy, '_any_label', autospec=True, return_value='3d.hsbs'
    )
    @patch.object(tidy.Tidy, '_label_case', autospec=True, return_value='')
    @patch.object(tidy.Tidy, '_held_step', autospec=True)
    @patch.object(tidy.Tidy, '_sub_episode_step', autospec=True)
    @patch.object(
        tidy.Tidy, '_is_sub_episode', autospec=True, return_value=False
    )
    @patch.object(tidy.Tidy, '_own_title', autospec=True, return_value='own')
    def test__video_step(
        t,
        _own_title: Mock,
        _is_sub_episode: Mock,
        _sub_episode_step: Mock,
        _held_step: Mock,
        _label_case: Mock,
        _any_label: Mock,
        _whole_title: Mock,
        _count_key: Mock,
        _entry: PropertyMock,
        _show_keys: Mock,
    ) -> None:
        _entry.return_value = entry_of('x', 2001)
        path = 'shows/x/s1/a.mkv'
        label_key = 'label = "3d.hsbs"\n'
        title = f'title = "Pilot One"\n{label_key}'
        for label, placement, step in (
            (
                'rules a video without a code',
                placement_of('episode'),
                tidy._Step('ruling', REMOVE, 'no-code'),
            ),
            (
                'titles a video of a cached code',
                placement_of('episode', 1, 1),
                tidy._Step('title', KEYS + title, title='Pilot One'),
            ),
            (
                'rules a video of 2 episodes',
                placement_of('episode', 1, 1, 2),
                tidy._Step('ruling', KEYS + title, 'two-codes', 'Pilot One'),
            ),
            (
                'rules a video of a code that the cache lacks',
                placement_of('episode', 1, 3),
                tidy._Step(
                    'ruling',
                    f'{KEYS}title = "own"\n{label_key}',
                    'missing-code',
                    'own',
                ),
            ),
        ):
            with t.subTest(label):
                ret = t.tidy._video_step(path, placement)

                t.assertEqual(ret, step)

        with t.subTest('reads the label of the video for each title'):
            t.assertEqual(
                _any_label.mock_calls,
                [
                    call(t.tidy, path, title)
                    for title in ('Pilot One', 'Pilot One', 'own')
                ],
            )

        with t.subTest('leaves the title of a lacking code to plan'):
            _own_title.return_value = None
            _any_label.return_value = ''

            ret = t.tidy._video_step(path, placement_of('episode', 1, 3))

            t.assertEqual(ret, tidy._Step('ruling', KEYS, 'missing-code'))

        with t.subTest('rules a video of 2 episodes by its line'):
            _any_label.return_value = '3d.hsbs'
            t.tidy._episode_lines = {path: 's01e01-s01e02'}

            ret = t.tidy._video_step(path, placement_of('episode', 1, 1))

            t.tidy._episode_lines = {}
            keys = KEYS + title
            t.assertEqual(
                ret, tidy._Step('ruling', keys, 'two-codes', 'Pilot One')
            )

        with t.subTest('titles a video of 2 episodes with their title'):
            _whole_title.reset_mock()
            _whole_title.return_value = 'Whole'
            placement = placement_of('episode', 1, 1, 2)

            ret = t.tidy._video_step(path, placement)

            t.assertEqual(
                ret,
                tidy._Step(
                    'title',
                    f'{KEYS}title = "Whole"\n{label_key}',
                    title='Whole',
                    parts=2,
                ),
            )
            _any_label.assert_called_with(t.tidy, path, 'Whole')
            _whole_title.assert_called_with(t.tidy, path, placement)

        with t.subTest('titles a video by its line `episodes`'):
            t.tidy._episode_lines = {path: 's01e01-s01e03'}

            ret = t.tidy._video_step(path, placement_of('episode', 1, 1))

            t.assertEqual(
                ret,
                tidy._Step(
                    'title',
                    f'{KEYS}title = "Whole"\n{label_key}',
                    title='Whole',
                    parts=3,
                    by_line=True,
                ),
            )
            t.tidy._episode_lines = {}

        with t.subTest('counts no part of a video of equal titles'):
            _whole_title.return_value = 'Pilot One'

            ret = t.tidy._video_step(path, placement_of('episode', 1, 1, 2))

            t.assertEqual(
                ret, tidy._Step('title', KEYS + title, title='Pilot One')
            )

        with t.subTest('gives 2 episodes without a title an empty title'):
            _whole_title.reset_mock()
            t.tidy._episodes = {(1, 1): ''}
            _whole_title.return_value = ''

            ret = t.tidy._video_step(path, placement_of('episode', 1, 1, 2))

            keys = f'{KEYS}title = ""\n{label_key}'
            t.assertEqual(ret, tidy._Step('title', keys))

        for label, whole, count, title in (
            ('of 1 episode', None, 1, 'Pilot One'),
            ('of 2 episodes with a title', 'Whole', 2, 'Whole'),
            ('of 2 episodes without a title of all', None, 2, 'Pilot One'),
        ):
            with t.subTest(f'keeps a 3D copy {label} under a ruling'):
                t.tidy._episodes = {(1, 1): 'Pilot One'}
                _whole_title.return_value = whole
                _label_case.reset_mock()
                _label_case.return_value = 'label-part'

                ret = t.tidy._video_step(
                    path, placement_of('episode', 1, 1, count)
                )

                t.assertEqual(ret, _held_step.return_value)
                _label_case.assert_called_once_with(t.tidy, path, title)
                _held_step.assert_called_with(t.tidy, path, 'label-part')

        with t.subTest('gives a sub-episode name its step'):
            t.tidy._episodes = {(1, 1): 'Pilot One'}
            _whole_title.return_value = None
            _is_sub_episode.return_value = True
            placement = placement_of('episode', 1, 1)
            for case in ('', 'label-form', 'label-twice'):
                _label_case.return_value = case

                ret = t.tidy._video_step(path, placement)

                t.assertEqual(ret, _sub_episode_step.return_value)
                _is_sub_episode.assert_called_with(
                    t.tidy, placement, 'Pilot One'
                )
                _sub_episode_step.assert_called_with(t.tidy, path, placement)

        with t.subTest('keeps the ruling of a 3D part of a sub-episode name'):
            t.tidy._episodes = {(1, 1): 'Pilot One'}
            _whole_title.return_value = None
            _is_sub_episode.return_value = True
            placement = placement_of('episode', 1, 1)
            _label_case.return_value = 'label-part'

            ret = t.tidy._video_step(path, placement)

            t.assertEqual(ret, _held_step.return_value)

    def test__own_title(t) -> None:
        t.tidy._held_names = {'a.mkv': tidy.HeldName('a', 'extended')}
        placement = placement_of('episode', 1, 3)
        for label, path, words, expected in (
            ('the title of a held name', 'a.mkv', 'a.extended', 'a'),
            ('the words before a copy label', 'b.mkv', 'b.copy1', 'b'),
            ('none for another name', 'b.mkv', 'b.extended', None),
        ):
            with t.subTest(label):
                placement.title = words

                ret = t.tidy._own_title(path, placement)

                t.assertEqual(ret, expected)

        with t.subTest('the words before the word of a part'):
            t.tidy._parts = {'b.mkv': 1}
            placement.title = 'b.cd1'

            ret = t.tidy._own_title('b.mkv', placement)

            t.assertEqual(ret, 'b')

    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock)
    @patch(f'{SRC}.holds_sub_episode', autospec=True)
    def test__is_sub_episode(
        t, holds_sub_episode: Mock, _show: PropertyMock
    ) -> None:
        _show.return_value = 'show.x'
        placement = placement_of('episode', 1, 2, 2)
        placement.title = 'b.tale'
        for label, title, name in (
            ('reads the name of a title', '5 Tales', 'show.x.s1e2e3.5.tales'),
            ('reads the words of the old name', None, 'show.x.s1e2e3.b.tale'),
        ):
            with t.subTest(label):
                ret = t.tidy._is_sub_episode(placement, title)

                t.assertEqual(ret, holds_sub_episode.return_value)
                holds_sub_episode.assert_called_with(f'{name}.mkv')

    @patch.object(tidy.Tidy, '_title_keys', autospec=True)
    @patch.object(tidy.Tidy, '_hand_title', autospec=True)
    def test__sub_episode_step(
        t, _hand_title: Mock, _title_keys: Mock
    ) -> None:
        path = 'shows/x/s1/a.mkv'
        placement = placement_of('episode', 1, 1)
        with t.subTest('keeps the name under a ruling'):
            _hand_title.return_value = ''

            ret = t.tidy._sub_episode_step(path, placement)

            t.assertEqual(ret, tidy._Step('ruling', KEEP, 'sub-episode'))

        with t.subTest('keeps a title by hand'):
            _hand_title.return_value = 'hand'
            _title_keys.return_value = 'title = "hand"\n'

            ret = t.tidy._sub_episode_step(path, placement)

            t.assertEqual(
                ret, tidy._Step('title', 'title = "hand"\n', title='hand')
            )
            _hand_title.assert_called_with(t.tidy, path, placement)
            _title_keys.assert_called_once_with(t.tidy, path, 'hand')

    @patch.object(tidy.Tidy, '_held_title', autospec=True)
    def test__hand_title(t, _held_title: Mock) -> None:
        placement = placement_of('episode', 1, 1)
        for label, words, release, held, title in (
            ('gives a held title', 'hand', 'hand', 'hand', 'hand'),
            ('gives one beside a label', 'a.3d.tab', 'a.3d.tab', 'a', 'a'),
            ('drops release words', 'a.1080p', 'a', 'a.1080p', ''),
            ('drops a word 3D', 'a.3D', 'a.3d', 'a.3D', ''),
            ('gives no title without one', '5.tales', '5.tales', '', ''),
        ):
            with t.subTest(label):
                path = f'shows/x/x.s01e01.{words}.mkv'
                placement.title = release
                _held_title.return_value = held

                ret = t.tidy._hand_title(path, placement)

                t.assertEqual(ret, title)
                _held_title.assert_called_with(t.tidy, path, placement)

    @patch(
        f'{SRC}.Tidy._show_keys',
        new_callable=PropertyMock,
        return_value='show = "x"\n',
    )
    @patch.object(
        tidy.Tidy, '_count_key', autospec=True, return_value='count\n'
    )
    @patch.object(tidy.Tidy, '_any_label', autospec=True)
    def test__title_keys(
        t, _any_label: Mock, _count_key: Mock, _show_keys: PropertyMock
    ) -> None:
        path = 'shows/x/s1/a.mkv'
        for label, title, name_label, keys in (
            ('no title and no label', None, '', f'{KEYS}count\n'),
            ('a title', 'A', '', f'{KEYS}title = "A"\ncount\n'),
            (
                'a title and a label',
                'A',
                '3d.tab',
                f'{KEYS}title = "A"\ncount\nlabel = "3d.tab"\n',
            ),
        ):
            with t.subTest(label):
                _any_label.reset_mock()
                _any_label.return_value = name_label

                ret = t.tidy._title_keys(path, title)

                t.assertEqual(ret, keys)
                _any_label.assert_called_once_with(t.tidy, path, title)
        _count_key.assert_called_with(t.tidy, path)

        with t.subTest('a title and a part'):
            t.tidy._parts = {path: 2}
            _any_label.return_value = ''

            ret = t.tidy._title_keys(path, 'A')

            t.assertEqual(ret, f'{KEYS}title = "A"\npart = 2\ncount\n')

    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='x')
    @patch.object(tidy.Tidy, '_label', autospec=True, return_value='')
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}._untitled', autospec=True)
    def test__label_case_of_a_bare_word(
        t,
        _untitled: Mock,
        _entry: PropertyMock,
        _label: Mock,
        _show: PropertyMock,
    ) -> None:
        path = 'shows/x/s1/a.mkv'
        _entry.return_value = entry_of('Show X', 2001)
        for label, words, title, case in (
            ('a word 3d without a label', 'x.3d.a', 'A', 'label-form'),
            ('no title for a rule', 'x.3d.a', '', 'label-title'),
            ('a 3D part in the title', 'x.3d.a', '3D Tab', 'label-part'),
            ('a word that holds 3d', 'x.3dx.a', 'A', ''),
            ('an episode outside the cache', 'x.3d.a', None, ''),
        ):
            with t.subTest(label):
                _untitled.return_value = words

                ret = t.tidy._label_case(path, title)

                t.assertEqual(ret, case)
                if title is not None:
                    _untitled.assert_called_with(path, ('Show X', title))

    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='x')
    @patch.object(tidy.Tidy, '_label', autospec=True, return_value='')
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}._hides_label', autospec=True, return_value=True)
    def test__label_case_of_a_hidden_label(
        t,
        _hides_label: Mock,
        _entry: PropertyMock,
        _label: Mock,
        _show: PropertyMock,
    ) -> None:
        path = 'shows/x/s1/a.mkv'
        _entry.return_value = entry_of('Show X', 2001)
        for title, case in (
            ('3D Tab', 'label-part'),
            ('Tab', 'label-form'),
            ('3D', 'label-form'),
            ('3D-Tab', 'label-form'),
        ):
            with t.subTest(title):
                ret = t.tidy._label_case(path, title)

                t.assertEqual(ret, case)
                _hides_label.assert_called_with(path, ('Show X', title))

    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._label_counts', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_labelled_code', autospec=True)
    @patch.object(tidy.Tidy, '_label', autospec=True)
    def test__label_case(
        t,
        _label: Mock,
        _labelled_code: Mock,
        _label_counts: PropertyMock,
        _show: PropertyMock,
    ) -> None:
        t.tidy._entry = entry_of('x', 2001)
        code = (1, 1, 1, 'a', '3d.hsbs')
        path = 'shows/x/s1/a.mkv'
        _labelled_code.return_value = code
        for label, name_label, title, show, count, case in (
            ('no case without a label', '', '', '3d.tab', 2, ''),
            ('no case of 1 3D copy', '3d.hsbs', 'A B', 'x', 1, ''),
            ('no title', '3d.hsbs', '', 'x', 1, 'label-title'),
            ('a title of no word', '3d.hsbs', '\u7b2c', 'x', 1, 'label-title'),
            ('a 3D part in the title', '3d.hsbs', '3D Tab', 'x', 1,
             'label-part'),
            ('a 3D part in the show', '3d.hsbs', 'A', '3d.tab', 1,
             'label-part'),
            ('words of the show and of the title', '3d.hsbs', 'Tab', 'x.3d',
             1, ''),
            ('3D at the start of the title', '3d.hsbs', '3D Tale', 'x', 1,
             ''),
            ('3D at the start of the show', '3d.hsbs', 'A', '3d', 1, ''),
            ('2 copies of 1 layout', '3d.hsbs', 'A', 'x', 2, 'label-twice'),
        ):  # fmt: skip
            with t.subTest(label):
                _label.reset_mock()
                _label.return_value = name_label
                _show.return_value = show
                _label_counts.return_value = {code: count}

                ret = t.tidy._label_case(path, title)

                t.assertEqual(ret, case)
                _label.assert_called_once_with(t.tidy, path, title)
        _labelled_code.assert_called_with(t.tidy, path)

    @patch(f'{SRC}.Tidy._name', new_callable=PropertyMock, return_value='x')
    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._show_keys', new_callable=PropertyMock)
    @patch.object(
        tidy.Tidy, '_count_key', autospec=True, return_value='count\n'
    )
    def test__held_step(
        t,
        _count_key: Mock,
        _show_keys: PropertyMock,
        _show: PropertyMock,
        _name: PropertyMock,
    ) -> None:
        _show_keys.return_value = KEYS
        ruled = 'x.s01e01.the.first.3d.tab.mkv'
        keys = f'{KEYS}title = "the.first"\ncount\nlabel = "3d.tab"\n'
        for label, name, show, case, step in (
            (
                'a ruling for an old name',
                'X.S01E01.3D.Tab.mkv',
                'x',
                'label-title',
                ('ruling', KEEP, 'label-title'),
            ),
            (
                'the keys that a library name gives',
                ruled,
                'x',
                'label-title',
                ('title', keys),
            ),
            (
                'a ruling for a library name with a label and no title',
                'x.s01e01.hsbs.3d.mkv',
                'x',
                'label-title',
                ('ruling', KEEP, 'label-title'),
            ),
            (
                'a ruling where the cache gives the title',
                ruled,
                'x',
                'label-twice',
                ('ruling', KEEP, 'label-twice'),
            ),
            (
                'keep beside a show name with a 3D part',
                ruled,
                '3d.tab',
                'label-part',
                ('keep', KEEP),
            ),
            (
                'a ruling for a name of another show',
                f'y.{ruled}',
                '3d.tab',
                'label-part',
                ('ruling', KEEP, 'label-part'),
            ),
        ):
            with t.subTest(label):
                _show.return_value = show

                ret = t.tidy._held_step(f'shows/x/{name}', case)

                t.assertEqual(ret, tidy._Step(*step))

        with t.subTest('a ruling in a target folder with a 3D part'):
            _name.return_value = '3d.tab'
            _show.return_value = '3d.tab.2001'

            ret = t.tidy._held_step(
                'shows/3d.tab/3d.tab.s01e01.the.first.3d.hsbs.mkv',
                'label-part',
            )

            t.assertEqual(ret, tidy._Step('ruling', KEEP, 'label-part'))

    @patch.object(tidy.Tidy, '_whole_title', autospec=True)
    @patch(f'{SRC}.Tidy._episodes', new_callable=PropertyMock)
    def test__rule_title(
        t, _episodes: PropertyMock, _whole_title: Mock
    ) -> None:
        _episodes.return_value = {(1, 1): 'A'}
        placement = placement_of('episode', 1, 1, 1)
        for whole, title in ((None, 'A'), ('', ''), ('Whole', 'Whole')):
            with t.subTest(whole=whole):
                _whole_title.return_value = whole

                ret = t.tidy._rule_title('a.mkv', placement)

                t.assertEqual(ret, title)
                _whole_title.assert_called_with(t.tidy, 'a.mkv', placement)

        with t.subTest('a video without an episode code'):
            ret = t.tidy._rule_title('a.mkv', placement_of('other'))

            t.assertIsNone(ret)

    @patch(f'{SRC}._label_beside', autospec=True, return_value='3d.tab')
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__label(t, _entry: PropertyMock, _label_beside: Mock) -> None:
        _entry.return_value = entry_of('Show X', 2001)

        with t.subTest('no label without a title in the rule'):
            ret = t.tidy._label('shows/x/a.mkv', None)

            t.assertEqual(ret, '')
            _label_beside.assert_not_called()

        with t.subTest('the label beside the titles'):
            ret = t.tidy._label('shows/x/a.mkv', 'A')

            t.assertEqual(ret, '3d.tab')
            _label_beside.assert_called_once_with(
                'shows/x/a.mkv', ('Show X', 'A')
            )

        with t.subTest('the whole label of a library name'):
            ret = t.tidy._label('shows/x/x.s01e01.a.copy1.3d.tab.mkv', 'A')

            t.assertEqual(ret, 'copy1.3d.tab')

    @patch.object(tidy.Tidy, '_label', autospec=True, return_value='3d.tab')
    @patch.object(tidy.Tidy, '_new_title', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__labelled_code(
        t, _placement: Mock, _new_title: Mock, _label: Mock
    ) -> None:
        _placement.return_value = placement_of('episode', 1, 2, 3)
        for title, words in (('A Tale', 'a.tale'), (None, '')):
            with t.subTest(title):
                _new_title.return_value = title

                ret = t.tidy._labelled_code('shows/x/s1/a.mkv')

                t.assertEqual(ret, (1, 2, 3, words, '3d.tab'))
                _placement.assert_called_with(t.tidy, 'shows/x/s1/a.mkv')
                _new_title.assert_called_with(
                    t.tidy, 'shows/x/s1/a.mkv', _placement.return_value
                )
                _label.assert_called_with(t.tidy, 'shows/x/s1/a.mkv', title)

    @patch.object(tidy.Tidy, '_label', autospec=True)
    @patch.object(tidy.Tidy, '_rule_title', autospec=True)
    def test__unlabelled(t, _rule_title: Mock, _label: Mock) -> None:
        path = 'shows/x/x.s01e01.mkv'
        for words, rule, name_label, title in (
            ('a.tale.3d.hsbs', 'Pilot', '3d.hsbs', 'a.tale'),
            ('a.tale.3d.hsbs', None, '', 'a.tale'),
            ('a.tale.hsbs.3d', 'Pilot', '3d.hsbs', 'a.tale'),
            ('a.tale.b.3d.hsbs', 'A Tale', 'b.3d.hsbs', 'a.tale'),
            ('3d.hsbs', 'Pilot', '3d.hsbs', ''),
            ('a.tale.hsbs', 'Pilot', '3d.hsbs', ''),
            ('a.3d.tab.tale.3d.hsbs', 'Pilot', '3d.hsbs', ''),
        ):
            with t.subTest(words, rule=rule):
                _rule_title.return_value = rule
                _label.return_value = name_label

                ret = t.tidy._unlabelled(
                    path, placement_of('episode', 1, 1), words
                )

                t.assertEqual(ret, title)

    @patch(f'{SRC}.Tidy._keeps_titles', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_rule_title', autospec=True, return_value='A')
    @patch.object(tidy.Tidy, '_held_title', autospec=True)
    def test__new_title(
        t, _held_title: Mock, _rule_title: Mock, _keeps_titles: PropertyMock
    ) -> None:
        for label, keeps, held, title in (
            ('gives the held title', True, 'b', 'b'),
            ('gives the database title without one', True, '', 'A'),
            ('gives the database title without the choice', False, 'b', 'A'),
        ):
            with t.subTest(label):
                _keeps_titles.return_value = keeps
                _held_title.return_value = held

                ret = t.tidy._new_title(
                    'shows/x/a.mkv', placement_of('episode', 1, 1)
                )

                t.assertEqual(ret, title)

    @patch(f'{SRC}.Tidy._held_stems', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_named_stems', autospec=True)
    def test__follows_held(
        t, _named_stems: Mock, _held_stems: PropertyMock
    ) -> None:
        _held_stems.return_value = frozenset({'shows/x/a', 'shows/x/b'})
        for stems, follows in (
            (('a',), True),
            (('a', 'b'), True),
            (('a', 'c'), False),
            ((), False),
        ):
            with t.subTest(stems):
                _named_stems.return_value = frozenset(
                    f'shows/x/{stem}' for stem in stems
                )

                ret = t.tidy._follows_held('shows/x/a.srt')

                t.assertEqual(ret, follows)
                _named_stems.assert_called_with(t.tidy, 'shows/x/a.srt')

    @patch(f'{SRC}.Tidy._stem_codes', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__named_stems(
        t, _placement: Mock, _stem_codes: PropertyMock
    ) -> None:
        _placement.return_value = placement_of('subtitle')
        _stem_codes.return_value = {
            'shows/x/s1/a.3d': (1, 1),
            'shows/x/s1/a.3d.tab': (1, 1),
            'shows/x/s1/b': (1, 2),
            'shows/x/c': (1, 2),
            'shows/x/s2/d': (2, 1),
        }
        for name, stems in (
            ('s2/Subs/2_English.srt', ['s2/d']),
            ('s2/en.srt', ['s2/d']),
            ('s2/X.S02E02.en.srt', []),
            ('s1/a.3d.tab.en.srt', ['s1/a.3d.tab']),
            ('s1/a.3d.tab-thumb.jpg', ['s1/a.3d.tab']),
            ('s1/a.3d.tablet.srt', ['s1/a.3d']),
            ('s1/Subs/b.srt', ['s1/b']),
            ('s1/Subs/b/2_English.srt', ['s1/b']),
            ('s1/X.S01E01.en.srt', ['s1/a.3d', 's1/a.3d.tab']),
            ('s1/Subs/X.S01E02/2_English.srt', ['s1/b']),
            ('s1/Subs/2_English.srt', []),
            ('X.S01E01.srt', []),
        ):
            with t.subTest(name):
                ret = t.tidy._named_stems(f'shows/x/{name}')

                t.assertEqual(ret, {f'shows/x/{stem}' for stem in stems})
                _placement.assert_called_with(t.tidy, f'shows/x/{name}')

        with t.subTest('no follower of the 1 video of a folder'):
            _placement.return_value = placement_of('artwork')

            ret = t.tidy._named_stems('shows/x/s2/poster.jpg')

            t.assertEqual(ret, frozenset())

    @patch(f'{SRC}.Tidy._stem_codes', new_callable=PropertyMock)
    def test__folder_stems(t, _stem_codes: PropertyMock) -> None:
        _stem_codes.return_value = {
            'shows/x/a': (1, 1),
            'shows/x/s1/b': (1, 2),
            'shows/x/s1/c': (1, 3),
        }

        ret = t.tidy._folder_stems

        t.assertEqual(
            ret,
            {
                'shows/x': {'shows/x/a': (1, 1)},
                'shows/x/s1': {
                    'shows/x/s1/b': (1, 2),
                    'shows/x/s1/c': (1, 3),
                },
            },
        )

    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__stem_codes(t, _placement: Mock) -> None:
        _placement.return_value = placement_of('episode', 1, 2, 3)
        t.batch.files = [
            listed('shows/x/a.mkv', 1),
            listed('shows/x/a.srt', 1),
        ]

        ret = t.tidy._stem_codes

        t.assertEqual(ret, {'shows/x/a': (1, 2)})
        _placement.assert_called_once_with(t.tidy, 'shows/x/a.mkv')

    @patch(f'{SRC}.Tidy._stem_codes', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._held_stems', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._placed_steps', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_named_stems', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__undecided(
        t,
        _placement: Mock,
        _named_stems: Mock,
        _placed_steps: PropertyMock,
        _held_stems: PropertyMock,
        _stem_codes: PropertyMock,
    ) -> None:
        held, other, away = 'shows/x/a', 'shows/x/b', 'shows/x/s1/c'
        _stem_codes.return_value = dict.fromkeys((held, other, away))
        beside = 'shows/x/f.srt'
        for label, path, kind, rule, named, stems, found in (
            ('no name', beside, 'subtitle', 'show', [], [held], True),
            ('no held 3D copy', beside, 'subtitle', 'show', [], [], False),
            ('a step of its own', beside, 'subtitle', 'keep', [], [held], False),
            ('no follower', beside, 'artwork', 'show', [], [held], False),
            ('2 copies', beside, 'thumb', 'show', [held, other], [held], True),
            ('another video', beside, 'subtitle', 'show', [other], [held], False),
            ('a held copy in another folder', 'shows/x/s1/f.srt', 'subtitle',
             'show', [], [held], False),
            ('a folder without a video', 'shows/x/s2/f.srt', 'subtitle',
             'show', [], [held], True),
        ):  # fmt: skip
            with t.subTest(label):
                _placement.return_value = placement_of(kind)
                _named_stems.return_value = frozenset(named)
                _placed_steps.return_value = {path: tidy._Step(rule)}
                _held_stems.return_value = frozenset(stems)

                ret = t.tidy._undecided

                t.assertEqual(ret, path if found else '')

    @patch.object(tidy.Tidy, '_step', autospec=True)
    def test__held_stems(t, _step: Mock) -> None:
        steps = {
            'shows/x/a.mkv': tidy._Step('ruling', KEEP, 'label-title'),
            'shows/x/b.mkv': tidy._Step('ruling', KEYS, 'two-codes'),
            'shows/x/c.mkv': tidy._Step('title', KEYS),
            'shows/x/d.mkv': tidy._Step('keep', KEEP),
            'shows/x/extras/e.mkv': tidy._Step('ruling', KEEP, 'held-extra'),
        }
        t.batch.files = [listed(path, 1) for path in (*steps, 'shows/x/a.srt')]
        _step.side_effect = lambda _, path: steps[path]

        ret = t.tidy._held_stems

        t.assertEqual(ret, {'shows/x/a', 'shows/x/d'})

    @patch.object(tidy.Tidy, '_step', autospec=True)
    def test__removed_stems(t, _step: Mock) -> None:
        steps = {
            'shows/x/a.mkv': tidy._Step('ruling', REMOVE, 'no-code'),
            'shows/x/b.mkv': tidy._Step('ruling', KEEP, 'label-title'),
            'shows/x/c.mkv': tidy._Step('title', KEYS),
        }
        t.batch.files = [listed(path, 1) for path in (*steps, 'shows/x/a.srt')]
        _step.side_effect = lambda _, path: steps[path]

        ret = t.tidy._removed_stems

        t.assertEqual(ret, {'shows/x/a'})

    @patch.object(tidy.Tidy, '_labelled_code', autospec=True)
    def test__label_counts(t, _labelled_code: Mock) -> None:
        code = (1, 1, 1, 'a', '3d.tab')
        _labelled_code.return_value = code
        t.batch.files = [
            listed('shows/x/a.mkv', 1),
            listed('shows/x/a.srt', 1),
            listed('shows/x/s1/a.mkv', 1),
            listed('shows/x/s1/Sample/a.mkv', 1),
            listed('shows/x/extras/a.mkv', 1),
        ]

        ret = t.tidy._label_counts

        t.assertEqual(ret, {code: 2})
        t.assertEqual(
            _labelled_code.mock_calls,
            [
                call(t.tidy, 'shows/x/a.mkv'),
                call(t.tidy, 'shows/x/s1/a.mkv'),
            ],
        )

    @patch.object(tidy.Tidy, '_title_keys', autospec=True, return_value=KEYS)
    @patch(f'{SRC}.Tidy._keeps_titles', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_held_title', autospec=True)
    @patch.object(tidy.Tidy, '_held_step', autospec=True)
    @patch.object(tidy.Tidy, '_label_case', autospec=True, return_value='')
    def test__held_title_step(
        t,
        _label_case: Mock,
        _held_step: Mock,
        _held_title: Mock,
        _keeps_titles: PropertyMock,
        _title_keys: Mock,
    ) -> None:
        path = 'shows/x/x.mkv'
        t.tidy._episodes = {(1, 1): '', (1, 2): 'Second'}
        kept = tidy._Step('title', KEYS, title='a.tale')
        missing = tidy._Step('ruling', KEYS, 'missing-code', 'a.tale')
        for label, choice, held, code, step in (
            ('titles a video', True, 'a.tale', (1, 1), kept),
            ('titles a video of 2 episodes', True, 'a.tale', (1, 1, 2), kept),
            ('rules a code the cache lacks', True, 'a.tale', (1, 3), missing),
            ('rules a lacking last code', True, 'a.tale', (1, 2, 2), missing),
            ('returns None without a held title', True, '', (1, 1), None),
            ('returns None without the choice', False, 'a.tale', (1, 1), None),
        ):
            with t.subTest(label):
                _keeps_titles.return_value = choice
                _held_title.return_value = held

                ret = t.tidy._held_title_step(
                    path, placement_of('episode', *code)
                )

                t.assertEqual(ret, step)
        _title_keys.assert_called_with(t.tidy, path, 'a.tale')

        with t.subTest('keeps a 3D copy under a ruling'):
            _keeps_titles.return_value = True
            _held_title.return_value = 'a.tale'
            _label_case.return_value = 'label-part'

            ret = t.tidy._held_title_step(path, placement_of('episode', 1, 1))

            t.assertEqual(ret, _held_step.return_value)
            _label_case.assert_called_with(t.tidy, path, 'a.tale')
            _held_step.assert_called_once_with(t.tidy, path, 'label-part')

    @patch(f'{SRC}.Tidy._marked', new_callable=PropertyMock)
    def test__keeps_titles(t, _marked: PropertyMock) -> None:
        for choice, marked, keeps in (
            (None, False, False), (None, True, True),
            ('held', False, True), ('database', True, False),
        ):  # fmt: skip
            with t.subTest(choice, marked=marked):
                t.tidy._title_choice = choice
                _marked.return_value = marked

                ret = t.tidy._keeps_titles

                t.assertIs(ret, keeps)

    @patch(f'{SRC}.Tidy._reads_choice', new_callable=PropertyMock)
    @patch(f'{SRC}.old_info', autospec=True)
    def test__marked(t, old_info: Mock, _reads_choice: PropertyMock) -> None:
        t.tidy._read_text = sentinel.read_text
        old_info.return_value = Mock(spec=['held_titles'], held_titles=True)
        with t.subTest('is False for a run that reads no choice'):
            _reads_choice.return_value = False

            ret = t.tidy._marked

            t.assertIs(ret, False)
            old_info.assert_not_called()

        with t.subTest('reads the text copy'):
            t.tidy.__dict__.pop('_marked', None)
            _reads_choice.return_value = True
            t.tidy._entries = [
                ('f', 1, 'shows/x/a.mkv'),
                ('f', 5, 'shows/x/INFO.yaml'),
            ]

            ret = t.tidy._marked

            t.assertIs(ret, True)
            old_info.assert_called_once_with(
                sentinel.read_text, 'shows/x/INFO.yaml', 5
            )

    def test__reads_choice(t) -> None:
        info = 'shows/x/INFO.yaml'
        for label, read_text, choice, path, reads in (
            ('reads a listed file', sentinel.read_text, None, info, True),
            ('without a reader', None, None, info, False),
            ('with a choice', sentinel.read_text, 'held', info, False),
            ('without a file', sentinel.read_text, None, 'shows/x/a', False),
        ):
            with t.subTest(label):
                t.tidy._read_text = read_text
                t.tidy._title_choice = choice
                t.tidy.__dict__.pop('_entries', None)
                t.batch.files = [listed(path, 1)]

                ret = t.tidy._reads_choice

                t.assertIs(ret, reads)

    @patch(f'{SRC}.episodes', autospec=True)
    @patch(f'{SRC}.EpisodeName', autospec=True)
    @patch.object(tidy.Tidy, '_unlabelled', autospec=True)
    def test__name_title(
        t, _unlabelled: Mock, EpisodeName: Mock, episodes: Mock
    ) -> None:
        name = EpisodeName.return_value
        name.code = 's01e01'
        t.tidy._show = 'show.x'
        t.tidy._held_names = {}
        for label, codes, words, code, title in (
            ('gives the words', [(1, 1)], 'a.tale', (1, 1), 'a.tale'),
            ('of 2 episodes', [(1, 1), (1, 2)], 'pair', (1, 1, 2), 'pair'),
            ('is empty without words', [(1, 1)], None, (1, 1), ''),
            ('is empty without a letter', [(1, 1)], 'あ', (1, 1), ''),
            ('is empty for a lost letter', [(1, 1)], 'a.あ', (1, 1), ''),
            ('is empty for a lost digit', [(1, 1)], 'a.\u0663', (1, 1), ''),
            ('is empty for another code', [(1, 2)], 'a.tale', (1, 1), ''),
            ('is empty without a code', [(1, 1)], 'a.tale', (), ''),
            ('without a copy label', [(1, 1)], 'a.copy2', (1, 1), 'a'),
            ('is empty for a copy label', [(1, 1)], 'copy1', (1, 1), ''),
        ):
            with t.subTest(label):
                EpisodeName.reset_mock()
                episodes.return_value = ('', [(*pair, 0) for pair in codes])
                name.codes = codes
                name.words = words

                ret = t.tidy._name_title(
                    'shows/x/x.s01e01.mkv', placement_of('episode', *code)
                )

                t.assertEqual(ret, title)

        with t.subTest('without the 3D label'):
            placement = placement_of('episode', 1, 1)
            _unlabelled.return_value = 'a.tale'
            episodes.return_value = ('', [(1, 1, 0)])
            name.codes = [(1, 1)]
            name.words = 'A.Tale.3D.HSBS'

            ret = t.tidy._name_title('shows/x/x.s01e01.mkv', placement)

            t.assertEqual(ret, 'a.tale')
            _unlabelled.assert_called_once_with(
                t.tidy,
                'shows/x/x.s01e01.mkv',
                placement,
                'a.tale.3d.hsbs',
            )

        for label, words, title, read in (
            ('is empty for a new name of a part', '(2)', '2', [(1, 1, 2)]),
            (
                'is empty for a new name of 2 codes',
                'a.s01e02',
                'a.s01e02',
                [(1, 1, 0), (1, 2, 0)],
            ),
        ):
            with t.subTest(label):
                episodes.return_value = ('', read)
                name.codes = [(1, 1)]
                name.words = words

                ret = t.tidy._name_title(
                    'shows/x/x.s01e01.mkv', placement_of('episode', 1, 1)
                )

                t.assertEqual(ret, '')
                episodes.assert_called_with(f'show.x.s01e01.{title}.mkv')

        with t.subTest('takes the title of the held name'):
            episodes.return_value = ('', [(1, 1, 0)])
            name.words = 'a.tale.extended'
            t.tidy._held_names = {'a.mkv': tidy.HeldName('a.tale', 'extended')}

            ret = t.tidy._name_title('a.mkv', placement_of('episode', 1, 1))

            t.assertEqual(ret, 'a.tale')

        with t.subTest('gives the words before the word of a part'):
            name.words = 'A Tale (Part 1)'
            t.tidy._parts = {'b.mkv': 1}

            ret = t.tidy._name_title('b.mkv', placement_of('episode', 1, 1))

            t.assertEqual(ret, 'A Tale')

        with t.subTest('reads the file name'):
            EpisodeName.reset_mock()

            t.tidy._name_title(
                'shows/x/x.s01e01.mkv', placement_of('episode', 1, 1)
            )

            EpisodeName.assert_called_once_with('x.s01e01.mkv')

    @patch.object(tidy.Tidy, '_copies_of', autospec=True)
    @patch(f'{SRC}.Tidy._code_videos', new_callable=PropertyMock)
    def test__held_names(
        t, _code_videos: PropertyMock, _copies_of: Mock
    ) -> None:
        _code_videos.return_value = {(1, 1): ['a', 'b'], (1, 2): ['b', 'c']}
        _copies_of.side_effect = lambda _, paths: Mock(
            spec=['names'], names={path: paths[0] for path in paths}
        )

        ret = t.tidy._held_names

        t.assertEqual(ret, {'a': 'a', 'b': 'a', 'c': 'b'})

        with t.subTest('leaves out the parts of an episode'):
            del t.tidy._held_names
            t.tidy._parts = {'c': 1}

            ret = t.tidy._held_names

            t.assertEqual(ret, {'a': 'a', 'b': 'a'})

    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch.object(tidy.Tidy, '_name_title', autospec=True)
    @patch(f'{SRC}.Tidy._code_videos', new_callable=PropertyMock)
    def test__held_title(
        t, _code_videos: PropertyMock, _name_title: Mock, _placement: Mock
    ) -> None:
        _code_videos.return_value = {(1, 1): ['a', 'b'], (1, 2): ['c']}
        t.tidy._parts = {'a': 1, 'b': 2}
        for name, path, titles, expected in (
            ('gives the title of a part', 'a',
             {'a': 'tale', 'b': 'Tale', 'c': ''}, 'tale'),
            ('is empty for a part beside a part without a title', 'a',
             {'a': 'tale', 'b': ''}, ''),
            ('gives the title of a file that is no part', 'c',
             {'b': '', 'c': 'yarn'}, 'yarn'),
        ):  # fmt: skip
            with t.subTest(name):
                _name_title.side_effect = lambda _, path, __, titles=titles: (
                    titles[path]
                )

                ret = t.tidy._held_title(path, placement_of('episode', 1, 1))

                t.assertEqual(ret, expected)

        with t.subTest('reads each part under its own placement'):
            _name_title.reset_mock()
            _name_title.side_effect = None
            _name_title.return_value = 'tale'

            ret = t.tidy._held_title('a', placement_of('episode', 1, 1))

            t.assertEqual(ret, 'tale')
            _name_title.assert_any_call(t.tidy, 'b', _placement.return_value)

    @patch.object(tidy.Tidy, '_part_numbers', autospec=True)
    @patch(f'{SRC}.Tidy._code_videos', new_callable=PropertyMock)
    def test__parts(
        t, _code_videos: PropertyMock, _part_numbers: Mock
    ) -> None:
        sets = {'ab': {'a': 1, 'b': 2}, 'abc': {}, 'de': {'d': 2, 'e': 1}}
        _part_numbers.side_effect = lambda _, paths: sets[''.join(paths)]
        for name, groups, expected in (
            ('each full set', ['ab', 'de'], {'a': 1, 'b': 2, 'd': 2, 'e': 1}),
            ('no set beside a whole file of 1 of its episodes',
             ['ab', 'abc', 'de'], {'d': 2, 'e': 1}),
        ):  # fmt: skip
            with t.subTest(name):
                del t.tidy._parts
                _code_videos.return_value = dict(enumerate(map(list, groups)))

                ret = t.tidy._parts

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.HeldParts', autospec=True)
    @patch.object(tidy.Tidy, '_rule_title', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__part_numbers(
        t, _placement: Mock, _rule_title: Mock, HeldParts: Mock
    ) -> None:
        paths = ['x/S01E01.A.CD1.mkv', 'x/S01E01.A.CD2.mkv']
        HeldParts.return_value = Mock(spec=['numbers'], numbers={'a': 1})
        with t.subTest('gives the numbers of the files'):
            _placement.return_value = placement_of('episode', 1, 1)

            ret = t.tidy._part_numbers(paths)

            t.assertEqual(ret, {'a': 1})
            HeldParts.assert_called_once_with(
                {paths[0]: '.A.CD1', paths[1]: '.A.CD2'},
                ['', ''],
                _rule_title.return_value,
            )
            _rule_title.assert_called_once_with(
                t.tidy, paths[0], _placement.return_value
            )

        with t.subTest('reads each word of a library name'):
            HeldParts.reset_mock()
            paths_ = ['x/x.s01e01.a.cd1.720p.mkv', 'x/x.s01e01.a.cd2.mkv']

            ret = t.tidy._part_numbers(paths_)

            t.assertEqual(ret, {'a': 1})
            HeldParts.assert_called_once_with(
                {paths_[0]: 'a.cd1.720p', paths_[1]: 'a.cd2'},
                ['x.', 'x.'],
                _rule_title.return_value,
            )

        with t.subTest('gives none for a file of 2 episodes beside 1'):
            _placement.side_effect = [
                placement_of('episode', 1, 1), placement_of('episode', 1, 1, 2)
            ]  # fmt: skip

            ret = t.tidy._part_numbers(paths)

            t.assertEqual(ret, {})

    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch(f'{SRC}.Tidy._episode_videos', new_callable=PropertyMock)
    def test__code_videos(
        t, _episode_videos: PropertyMock, _placement: Mock
    ) -> None:
        placements = {
            'a': placement_of('episode', 1, 1),
            'pair': placement_of('episode', 1, 1, 2),
            'none': placement_of('episode'),
        }
        _episode_videos.return_value = list(placements)
        _placement.side_effect = lambda _, path: placements[path]

        ret = t.tidy._code_videos

        t.assertEqual(ret, {(1, 1): ['a', 'pair'], (1, 2): ['pair']})

    @patch(f'{SRC}.HeldCopies', autospec=True)
    @patch(f'{SRC}.Tidy._keeps_titles', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_rule_title', autospec=True)
    @patch.object(tidy.Tidy, '_copy_words', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__copies_of(
        t,
        _placement: Mock,
        _copy_words: Mock,
        _rule_title: Mock,
        _keeps_titles: PropertyMock,
        HeldCopies: Mock,
    ) -> None:
        _copy_words.side_effect = lambda _, path: f'{path}.words'
        _rule_title.side_effect = lambda _, path, __: f'{path} title'

        ret = t.tidy._copies_of(['a', 'b'])

        t.assertEqual(ret, HeldCopies.return_value)
        HeldCopies.assert_called_once_with(
            {'a': 'a.words', 'b': 'b.words'},
            {'a': 'a title', 'b': 'b title'},
            keeps_titles=_keeps_titles.return_value,
        )
        _rule_title.assert_called_with(t.tidy, 'b', _placement.return_value)

    @patch(f'{SRC}._library_words', autospec=True, return_value='words')
    @patch(f'{SRC}._gives_codes', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__copy_words(
        t, _placement: Mock, _gives_codes: Mock, _library_words: Mock
    ) -> None:
        _placement.return_value = placement_of('episode', 1, 1)
        for label, reads, expected in (
            ('gives the words', True, 'words'),
            ('gives none for another code', False, ''),
        ):
            with t.subTest(label):
                _gives_codes.return_value = reads

                ret = t.tidy._copy_words('shows/x/a.mkv')

                t.assertEqual(ret, expected)
                _gives_codes.assert_called_with('a.mkv', [(1, 1)])
        _library_words.assert_called_once_with('shows/x/a.mkv')

    @patch.object(tidy.Tidy, '_label', autospec=True)
    def test__any_label(t, _label: Mock) -> None:
        t.tidy._held_names = {'a.mkv': tidy.HeldName('a', 'extended')}
        for label, path, name_label, expected in (
            ('the 3D label', 'a.mkv', '3d.tab', '3d.tab'),
            ('the label of a held name', 'a.mkv', '', 'extended'),
            ('no label', 'b.mkv', '', ''),
        ):
            with t.subTest(label):
                _label.reset_mock()
                _label.return_value = name_label

                ret = t.tidy._any_label(path, 'A')

                t.assertEqual(ret, expected)
                _label.assert_called_once_with(t.tidy, path, 'A')

        with t.subTest('the label of a held name without a title'):
            ret = t.tidy._any_label('a.mkv', None)

            t.assertEqual(ret, 'extended')

    @patch(f'{SRC}.held_codes', autospec=True)
    @patch(f'{SRC}.episodes_stop', autospec=True)
    def test__held_codes(t, episodes_stop: Mock, held_codes: Mock) -> None:
        path, placement = 'shows/x/a.mkv', placement_of('episode', 1, 1)
        t.tidy._episode_lines = {path: 'line'}
        for name, video, stop, expected in (
            ('the name without a line', 'shows/x/b.mkv', '',
             placement.old_codes),
            ('the line', path, '', held_codes.return_value),
        ):  # fmt: skip
            with t.subTest(name):
                episodes_stop.return_value = stop

                ret = t.tidy._held_codes(video, placement)

                t.assertEqual(ret, expected)

        with t.subTest('stops at a line that plan refuses'):
            episodes_stop.return_value = 'the stop'

            with t.assertRaisesRegex(ValueError, '^the stop$'):
                t.tidy._held_codes(path, placement)

            held_codes.assert_called_once_with('line')
            episodes_stop.assert_called_with(
                'line',
                placement.old_codes,
                'a.mkv',
                t.tidy._info_path,
            )

    @patch(
        f'{SRC}.key_owner',
        autospec=True,
        side_effect=lambda paths, folder, key: f'{len(paths)} {folder} {key}',
    )
    @patch(f'{SRC}.Tidy._key_lines', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._files', new_callable=PropertyMock)
    def test__episode_lines(
        t, _files: PropertyMock, _key_lines: PropertyMock, key_owner: Mock
    ) -> None:
        folder = t.tidy._folder
        _files.return_value = ['a', 'b']
        _key_lines.return_value = {'a.mkv': 'line', 's01e02': 'other'}

        ret = t.tidy._episode_lines

        t.assertEqual(
            ret,
            {f'2 {folder} a.mkv': 'line', f'2 {folder} s01e02': 'other'},
        )

    @patch(f'{SRC}.Tidy._old_info', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._files', new_callable=PropertyMock)
    def test__key_lines(
        t, _files: PropertyMock, _old_info: PropertyMock
    ) -> None:
        info = t.tidy._info_path
        lines = {'a.mkv': 'line', 's01e02': 'other'}
        _old_info.return_value = Mock(
            spec=['episode_lines'], episode_lines=lines
        )
        files = [info, 'shows/x/s01/a.mkv']
        for name, read_text, saved, expected in (
            ('no reader', None, files, {}),
            ('no saved INFO.yaml', sentinel.read_text, files[1:], {}),
            ('the line of each key', sentinel.read_text, files, lines),
        ):  # fmt: skip
            with t.subTest(name):
                t.tidy._read_text = read_text
                _files.return_value = saved

                ret = t.tidy._key_lines

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.WholeTitle', autospec=True)
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__whole_title(t, _entry: PropertyMock, WholeTitle: Mock) -> None:
        _entry.return_value = entry_of('x', 2001)
        WholeTitle.return_value.text = 'Whole'
        placement = placement_of('episode', 1, 1, 2)

        ret = t.tidy._whole_title('a.mkv', placement)

        t.assertEqual(ret, 'Whole')
        WholeTitle.assert_called_once_with(['Pilot One', None])

    @patch.object(tidy.Tidy, '_long_name_way', autospec=True, return_value='!')
    @patch(
        f'{SRC}._Tidy.long_videos',
        new_callable=PropertyMock,
        return_value=['shows/x/a.mkv'],
    )
    def test_long_name_notes(
        t, long_videos: PropertyMock, _long_name_way: Mock
    ) -> None:
        [ret] = t.tidy.long_name_notes

        t.assertTrue(ret.endswith(', then run plan again!'), ret)
        _long_name_way.assert_called_once_with(t.tidy, 'shows/x/a.mkv')

    @patch(f'{SRC}.Tidy._keeps_titles', new_callable=PropertyMock)
    @patch(
        f'{SRC}.Tidy._other_titles',
        new_callable=PropertyMock,
        return_value=['shows/x/a.mkv'],
    )
    @patch(f'{SRC}.Tidy._held_tidy', new_callable=PropertyMock)
    def test__long_name_way(
        t,
        _held_tidy: PropertyMock,
        _other_titles: PropertyMock,
        _keeps_titles: PropertyMock,
    ) -> None:
        held_tidy = Mock(spec=['long_videos', 'note'])
        _held_tidy.return_value = held_tidy
        way = (
            ', or run tidy again with --titles held to keep the held titles '
            'of the show'
        )
        for label, name, keeps, note, long, text in (
            ('names the option for a title that differs',
             'a', False, '', 'b', way),
            ('is empty for another video', 'b', False, '', 'c', ''),
            ('is empty with the choice', 'a', True, '', 'b', ''),
            ('is empty for a long held name', 'a', False, '', 'a', ''),
            ('is empty for a plan that stops', 'a', False, 'note: s', 'b', ''),
        ):  # fmt: skip
            with t.subTest(label):
                _keeps_titles.return_value = keeps
                held_tidy.note = note
                held_tidy.long_videos = [f'shows/x/{long}.mkv']

                ret = t.tidy._long_name_way(f'shows/x/{name}.mkv')

                t.assertEqual(ret, text)

    @patch(f'{SRC}.Tidy', autospec=True)
    def test__held_tidy(t, Tidy: Mock) -> None:
        t.tidy._code_choice = 'all'

        ret = t.tidy._held_tidy

        t.assertEqual(ret, Tidy.return_value)
        Tidy.assert_called_once_with(
            'shows/x',
            t.batch,
            t.tidy._cache,
            read_text=t.tidy._read_text,
            titles='held',
            codes='all',
        )

    @patch(f'{SRC}.Tidy._record_note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._unlisted_note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._unread_note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._differ_note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._hand_note', new_callable=PropertyMock)
    def test_title_notes(t, *members: PropertyMock) -> None:
        held = ['note: h', 'note: d', 'note: w', 'note: l', 'note: r']
        for notes in (held, []):
            with t.subTest(notes):
                for member, note in zip(members, notes or [''] * 5):
                    member.return_value = note

                ret = t.tidy.title_notes

                t.assertEqual(ret, notes)

    @patch(f'{SRC}.hand_note', autospec=True)
    @patch(f'{SRC}.Tidy._hand_name', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__hand_note(
        t, _entry: PropertyMock, _hand_name: PropertyMock, hand_note: Mock
    ) -> None:
        _entry.return_value = entry_of('Show X', 2001)
        for label, name, expected in (
            ('gives the note', 'show.y', hand_note.return_value),
            ('is empty for a library name', '', ''),
        ):
            with t.subTest(label):
                _hand_name.return_value = name

                ret = t.tidy._hand_note

                t.assertEqual(ret, expected)

        hand_note.assert_called_once_with('show.y', 'Show X')

    @patch(f'{SRC}.Tidy._keeps_titles', new_callable=PropertyMock)
    @patch(
        f'{SRC}.Tidy._differ_text',
        new_callable=PropertyMock,
        return_value='2 held titles differ',
    )
    @patch(
        f'{SRC}.Tidy._given_text',
        new_callable=PropertyMock,
        return_value='a title',
    )
    @patch(f'{SRC}.Tidy._open_titles', new_callable=PropertyMock)
    def test__differ_note(
        t,
        _open_titles: PropertyMock,
        _given_text: PropertyMock,
        _differ_text: PropertyMock,
        _keeps_titles: PropertyMock,
    ) -> None:
        start = 'note: 2 held titles differ, and '
        keep = f'{start}shows/x keeps its held titles'
        give = (
            f'{start}the plan gives a title: to keep the held titles of the '
            'show, run tidy again with --titles held'
        )
        for folder, name in (
            ('shows/x\u2800', 'shows/x\\u2800'),
            ('shows/x\ny', 'shows/x\\ny'),
        ):
            with t.subTest('escapes the folder', name=name):
                t.tidy._folder = folder
                _open_titles.return_value = ['a']
                _keeps_titles.return_value = True

                ret = t.tidy._differ_note

                t.assertEqual(ret, f'{start}{name} keeps its held titles')

        t.tidy._folder = 'shows/x'
        for label, titles, keeps, note in (
            ('is empty with equal titles', [], True, ''),
            ('says that the show keeps its held titles', ['a'], True, keep),
            ('names the option of the held titles', ['a'], False, give),
        ):
            with t.subTest(label):
                _open_titles.return_value = titles
                _keeps_titles.return_value = keeps

                ret = t.tidy._differ_note

                t.assertEqual(ret, note)

    @patch(f'{SRC}.Tidy._keeps_titles', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._unread_titles', new_callable=PropertyMock)
    def test__unread_note(
        t, _unread_titles: PropertyMock, _keeps_titles: PropertyMock
    ) -> None:
        end = (
            ' words that tidy cannot keep, and the new name lacks them: to '
            'give another title, set the key title of the rule of the video '
            'in catalog.toml, then run plan'
        )
        for label, titles, keeps, note in (
            ('of 1 video', ['a'], True, f'note: 1 video holds{end}'),
            ('of 2 videos', ['a', 'b'], True, f'note: 2 videos hold{end}'),
            ('is empty without such a video', [], True, ''),
            ('is empty without the choice', ['a'], False, ''),
        ):
            with t.subTest(label):
                _unread_titles.return_value = titles
                _keeps_titles.return_value = keeps

                ret = t.tidy._unread_note

                t.assertEqual(ret, note)

    @patch.object(tidy.Tidy, '_loses_words', autospec=True)
    @patch(f'{SRC}.Tidy._episode_videos', new_callable=PropertyMock)
    def test__unread_titles(
        t, _episode_videos: PropertyMock, _loses_words: Mock
    ) -> None:
        _episode_videos.return_value = ['a', 'b']
        _loses_words.side_effect = [False, True]

        ret = t.tidy._unread_titles

        t.assertEqual(ret, ['b'])

    @patch.object(tidy.Tidy, '_any_label', autospec=True)
    @patch(f'{SRC}.ReleaseName', autospec=True)
    @patch.object(tidy.Tidy, '_rule_title', autospec=True)
    @patch.object(tidy.Tidy, '_step', autospec=True)
    @patch.object(tidy.Tidy, '_held_title', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__loses_words(
        t,
        _placement: Mock,
        _held_title: Mock,
        _step: Mock,
        _rule_title: Mock,
        ReleaseName: Mock,
        _any_label: Mock,
    ) -> None:
        named = placement_of('episode', 1, 1)
        named.title = 'c'
        step = tidy._Step('title', KEYS)
        kept = tidy._Step('ruling', KEEP, 'label-form')
        t.tidy._parts = {'shows/x/part.mkv': 1}
        with t.subTest('the word of a part'):
            _placement.return_value = named
            _held_title.return_value = ''
            _step.return_value = step
            _rule_title.return_value = 'A'
            ReleaseName.return_value.other_words = '.cd1'
            _any_label.return_value = ''

            ret = t.tidy._loses_words('shows/x/part.mkv')

            t.assertIs(ret, False)

        for label, placement, held, a_step, title, words, name_label, ret_ in (
            ('other words', named, '', step, 'A', 'b', '', True),
            ('words before no title', named, '', step, '', 'b', '', True),
            ('more words', named, '', step, 'A', 'a.b', '', True),
            ('a symbol', named, '', step, 'A', 'a.\u2603', '', True),
            ('a digit', named, '', step, 'A', 'a.\u0663', '', True),
            ('a letter', named, '', step, 'A', 'a.\u3044', '', True),
            ('an apostrophe', named, '', step, 'A', 'a\u02bc', '', False),
            ('a joiner', named, '', step, 'A', ' + a', '', False),
            ('no words', named, '', step, 'A', '', '', False),
            ('a title word', named, '', step, 'A B', 'b', '', False),
            ('the same words', named, '', step, 'A', 'a', '', False),
            ('a label', named, '', step, 'A', 'a.3d.tab', '3d.tab', False),
            ('a held title', named, 'b', step, 'A', 'b', '', False),
            ('a kept name', named, '', kept, 'A', 'b', '', False),
            ('a lacking code', named, '', step, None, 'c.d', '', True),
            ('a kept word', named, '', step, None, 'c', '', False),
            ('no code', placement_of('episode'), '', step, 'A', 'b', '',
             False),
        ):  # fmt: skip
            with t.subTest(label):
                _placement.return_value = placement
                _held_title.return_value = held
                _step.return_value = a_step
                _rule_title.return_value = title
                ReleaseName.return_value.other_words = words
                _any_label.return_value = name_label

                ret = t.tidy._loses_words('shows/x/a.mkv')

                t.assertIs(ret, ret_)

        ReleaseName.assert_called_with('a.mkv')

    @patch(f'{SRC}.Tidy._loose_part_note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._part_note', new_callable=PropertyMock)
    def test_part_notes(t, *members: PropertyMock) -> None:
        for notes in (['note: p', 'note: l'], []):
            with t.subTest(notes):
                for member, note in zip(members, notes or [''] * 2):
                    member.return_value = note

                ret = t.tidy.part_notes

                t.assertEqual(ret, notes)

    @patch(f'{SRC}.Tidy._part_episodes', new_callable=PropertyMock)
    def test__part_note(t, _part_episodes: PropertyMock) -> None:
        end = 'holds the keys title and part:\tx.s01e01'
        for episodes, expected in (
            ([], ''),
            (['x.s01e01'],
             f'note: 1 episode is in parts, and each of its rules {end}'),
            (['x.s01e01', 'x.s01e02'],
             ('note: 2 episodes are in parts, and each of their rules '
             f'{end}\tx.s01e02')),
        ):  # fmt: skip
            with t.subTest(episodes):
                _part_episodes.return_value = episodes

                ret = t.tidy._part_note

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='x')
    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._code_videos', new_callable=PropertyMock)
    def test__part_episodes(
        t, _code_videos: PropertyMock, _steps: PropertyMock, _show: Mock
    ) -> None:
        titled = tidy._Step('title', KEYS)
        kept = tidy._Step('keep', KEEP)
        _steps.return_value = {
            'a1': titled, 'a2': kept, 'b1': kept, 'b2': kept, 'c1': titled,
            'd1': tidy._Step('ruling', KEYS, 'missing-code'),
        }  # fmt: skip
        t.tidy._parts = dict.fromkeys(('a1', 'a2', 'b1', 'b2', 'd1'), 1)
        _code_videos.return_value = {
            (1, 12): ['a2', 'a1'], (1, 3): ['a1'], (1, 4): ['b1', 'b2'],
            (1, 5): ['c1'], (1, 6): ['d1'],
        }  # fmt: skip

        ret = t.tidy._part_episodes

        t.assertEqual(ret, ['x.s01e03', 'x.s01e12'])

    @patch(f'{SRC}.Tidy._loose_parts', new_callable=PropertyMock)
    def test__loose_part_note(t, _loose_parts: PropertyMock) -> None:
        end = 'no full set of parts:\tshows/x/a\\t.mkv'
        for paths, expected in (
            ([], ''),
            (['shows/x/a\t.mkv'],
             ('note: 1 video holds a part number, but its episode has '
             f'{end}')),
            (['shows/x/a\t.mkv', 'b'],
             ('note: 2 videos hold a part number, but their episodes have '
             f'{end}')),
        ):  # fmt: skip
            with t.subTest(paths):
                _loose_parts.return_value = paths

                ret = t.tidy._loose_part_note

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_rule_title', autospec=True)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch(f'{SRC}.Tidy._code_videos', new_callable=PropertyMock)
    def test__loose_parts(
        t,
        _code_videos: PropertyMock,
        _placement: Mock,
        _rule_title: Mock,
        _steps: PropertyMock,
    ) -> None:
        titled, kept = tidy._Step('title', KEYS), tidy._Step('keep', KEEP)
        for name, title, step, parts, expected in (
            ('a lost number', 'A', titled, {}, True),
            ('a lost number without a title', None, titled, {}, True),
            ('another number in the title', 'A, Part 1', titled, {}, True),
            ('the number in the title', 'A, Part 2', titled, {}, False),
            ('a kept name', 'A', kept, {}, False),
            ('a part of a full set', 'A', titled, {'s/S01E01.CD2.mkv': 2},
             False),
        ):  # fmt: skip
            with t.subTest(name):
                path = 's/S01E01.CD2.mkv'
                _code_videos.return_value = {
                    (1, 1): ['s/S01E01.mkv', path], (1, 2): [path]
                }  # fmt: skip
                _steps.return_value = {path: step, 's/S01E01.mkv': titled}
                t.tidy.__dict__.pop('_loose_parts', None)
                _rule_title.return_value = title
                t.tidy._parts = parts

                ret = t.tidy._loose_parts

                t.assertEqual(ret, [path] if expected else [])

    def test__unlisted_note(t) -> None:
        for folder, name in (
            ('shows/x', 'shows/x'),
            ('shows/x\u2800', 'shows/x\\u2800'),
            ('shows/x\ny', 'shows/x\\ny'),
        ):
            note = (
                f'note: the save file lists no {name}/INFO.yaml, so tidy '
                'read no choice of the titles: when the show has that file as '
                "a regular file of that exact name, run 'inspect scan' and "
                "'tidy' again"
            )
            for label, read_text, choice, file, text in (
                ('no file', sentinel.read, None, 'a.mkv', note),
                ('a file', sentinel.read, None, 'INFO.yaml', ''),
                ('a choice', sentinel.read, 'held', 'a.mkv', ''),
                ('no reader', None, None, 'a.mkv', ''),
            ):
                with t.subTest(label, folder=folder):
                    t.tidy._folder = folder
                    t.tidy._read_text = read_text
                    t.tidy._title_choice = choice
                    t.tidy.__dict__.pop('_entries', None)
                    t.batch.files = [listed(f'{folder}/{file}', 1)]

                    ret = t.tidy._unlisted_note

                    t.assertEqual(ret, text)

    @patch(f'{SRC}.Tidy._info_kept', new_callable=PropertyMock)
    def test__record_note(t, _info_kept: PropertyMock) -> None:
        start = (
            'note: the plan writes no new shows/x/INFO.yaml, so it does not '
            'record the choice --titles '
        )
        add = (
            f'{start}held: write the line held_titles: true into that file '
            "and its text copy by hand, then run 'inspect scan' again"
        )
        take = (
            f'{start}database: take a line held_titles: true out of that '
            "file and its text copy by hand, then run 'inspect scan' again"
        )
        info = 'shows/x/INFO.yaml'
        for label, kept, choice, path, note in (
            ('names the line to write', True, 'held', info, add),
            (
                'names the line to write into a new file',
                True,
                'held',
                'a',
                add,
            ),
            ('names the line to take out', True, 'database', info, take),
            ('is empty without a file', True, 'database', 'a', ''),
            ('is empty without a choice', True, None, info, ''),
            ('is empty with a new INFO.yaml', False, 'held', info, ''),
        ):
            with t.subTest(label):
                _info_kept.return_value = kept
                t.tidy._title_choice = choice
                t.batch.files = [listed(path, 1)]
                t.tidy.__dict__.pop('_entries', None)

                ret = t.tidy._record_note

                t.assertEqual(ret, note)

        for folder, name in (
            ('shows/x\u2800', 'shows/x\\u2800'),
            ('shows/x\ny', 'shows/x\\ny'),
        ):
            with t.subTest('escapes the folder', name=name):
                t.tidy._folder = folder
                t.tidy._title_choice = 'held'
                _info_kept.return_value = True

                ret = t.tidy._record_note

                t.assertEqual(ret, add.replace('shows/x', name))

    @patch(f'{SRC}.Tidy._unread_line_note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._kept_codes_note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._first_code_note', new_callable=PropertyMock)
    def test_code_notes(t, *members: PropertyMock) -> None:
        for notes in (['note: f', 'note: k', 'note: u'], []):
            with t.subTest(notes):
                for member, note in zip(members, notes or [''] * 3):
                    member.return_value = note

                ret = t.tidy.code_notes

                t.assertEqual(ret, notes)

    @patch(f'{SRC}.Tidy._coded_videos', new_callable=PropertyMock)
    def test__first_code_note(t, _coded_videos: PropertyMock) -> None:
        end = (
            '; to keep each code, remove the # before episode_count in the '
            'rule of the video in catalog.toml, or run tidy again with '
            '--codes all'
        )
        many = {f'{number}.mkv': 1 for number in range(10, 31)}
        names = ', '.join([*many][:20])
        for label, videos, note in (
            ('1 video', {'a\u2800.mkv': 1, 'b.mkv': 2},
             f'note: 1 video gets only its first code: a\\u2800.mkv{end}'),
            ('2 videos', {'a.mkv': 1, 'b.mkv': 1},
             f'note: 2 videos get only their first code: a.mkv, b.mkv{end}'),
            ('more than 20 videos', many,
             f'note: 21 videos get only their first code: {names} and 1 more'
             + end),
            ('no such video', {'b.mkv': 2}, ''),
        ):  # fmt: skip
            with t.subTest(label):
                _coded_videos.return_value = videos

                ret = t.tidy._first_code_note

                t.assertEqual(ret, note)

    @patch(f'{SRC}.Tidy._old_codes', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._info_path', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._key_lines', new_callable=PropertyMock)
    def test__unread_line_note(
        t,
        _key_lines: PropertyMock,
        _info_path: PropertyMock,
        _old_codes: PropertyMock,
    ) -> None:
        _old_codes.return_value = {(1, number) for number in range(1, 31)}
        _info_path.return_value = 'shows/x\ty/INFO.yaml'
        start = (
            'note: a line episodes stands under a key with 1 code, so tidy '
            'does not read it: '
        )
        end = (
            ' in shows/x\\ty/INFO.yaml; to count the episodes of the line, '
            'put the file name of the video in place of the key, or move the '
            'line into the entry of that file name when the INFO.yaml holds '
            'one, in the old file and its copy, then scan the drive again'
        )
        many = [f's01e{number}' for number in range(10, 31)]
        for name, keys, note in (
            ('1 key', ['s01e01'], f'{start}s01e01{end}'),
            ('2 keys', ['S01E01', 's01e02'], f'{start}S01E01, s01e02{end}'),
            ('more than 20 keys', many,
             f'{start}{", ".join(many[:20])} and 1 more{end}'),
            ('a key of an episode without a video', ['s01e01', 's01e31'],
             f'{start}s01e01{end}'),
            ('keys of other forms',
             ['x.s01e01.mkv', 's01e01e02', 's01e01-s01e02', 's01'], ''),
            ('a number of 5000 digits', [f's01e{"1" * 5000}'], ''),
        ):  # fmt: skip
            with t.subTest(name):
                _key_lines.return_value = dict.fromkeys(keys, 's01e01-s01e02')

                ret = t.tidy._unread_line_note

                t.assertEqual(ret, note)

        with t.subTest('videos without a code'):
            _old_codes.return_value = set()
            _key_lines.side_effect = ValueError('no text copy')

            ret = t.tidy._unread_line_note

            t.assertEqual(ret, '')

    @patch(f'{SRC}.Tidy._coded_videos', new_callable=PropertyMock)
    def test__kept_codes_note(t, _coded_videos: PropertyMock) -> None:
        end = (
            '; to give each video its first code, run tidy again with --codes '
            'first; for a # by hand before episode_count in the rule of the '
            'video, also take the keep rules of the files of that video out '
            'of catalog.toml, because plan stops at a keep rule that parts a '
            'file from its video'
        )
        for label, choice, videos, note in (
            ('1 video', 'held', {'a\u2800.mkv': 2, 'b.mkv': 1},
             f'note: 1 video keeps each code of its name: a\\u2800.mkv{end}'),
            ('2 videos', 'held', {'a.mkv': 2, 'b.mkv': 3},
             f'note: 2 videos keep each code of their names: a.mkv, b.mkv{end}'),
            ('no such video', 'held', {'b.mkv': 1}, ''),
            ('another choice', 'all', {'a.mkv': 2}, ''),
        ):  # fmt: skip
            with t.subTest(label):
                t.tidy._code_choice = choice
                _coded_videos.return_value = videos

                ret = t.tidy._kept_codes_note

                t.assertEqual(ret, note)

    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    def test__coded_videos(t, _steps: PropertyMock, _placement: Mock) -> None:
        two = tidy._Step('title', KEYS)
        _steps.return_value = {
            'b.mkv': two,
            'a.mkv': tidy._Step('ruling', KEYS, 'two-codes'),
            'one.mkv': two,
            'kept.mkv': tidy._Step('ruling', KEEP, 'label-form'),
            'removed.mkv': tidy._Step('ruling', REMOVE, 'sample'),
            'extra.mkv': tidy._Step('extra'),
            'b.srt': tidy._Step('show'),
        }
        _placement.side_effect = lambda _, path: Mock(
            spec=['old_codes', 'episode_count'],
            old_codes=[(1, 1), (1, 2)][: 1 if path == 'one.mkv' else 2],
            episode_count=2 if path == 'a.mkv' else 1,
        )

        ret = t.tidy._coded_videos

        t.assertEqual([*ret.items()], [('a.mkv', 2), ('b.mkv', 1)])

    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch(f'{SRC}.Tidy._episode_videos', new_callable=PropertyMock)
    def test__old_codes(
        t, _episode_videos: PropertyMock, _placement: Mock
    ) -> None:
        codes = {'a.mkv': [(1, 1), (1, 2)], 'b.mkv': [(1, 2)], 'c.mkv': []}
        _episode_videos.return_value = [*codes]
        _placement.side_effect = lambda _, path: Mock(
            spec=['old_codes'], old_codes=codes[path]
        )

        ret = t.tidy._old_codes

        t.assertEqual(ret, {(1, 1), (1, 2)})

    @patch(f'{SRC}.symbol_note', autospec=True)
    @patch(f'{SRC}.Tidy._titles', new_callable=PropertyMock)
    def test_symbol_notes(t, _titles: PropertyMock, symbol_note: Mock) -> None:
        _titles.return_value = [('a', '<key>'), ('b', '<key>'), ('a', '<key>')]
        symbol_note.side_effect = ['note: a', '']

        ret = t.tidy.symbol_notes

        t.assertEqual(ret, ['note: a'])
        t.assertEqual(
            symbol_note.mock_calls, [call('a', '<key>'), call('b', '<key>')]
        )

    @patch(f'{SRC}.Tidy._loose_layouts', new_callable=PropertyMock)
    def test_layout_notes(t, _loose_layouts: PropertyMock) -> None:
        text = 'a layout word that stands without 3D in the old name: '
        way = (
            '; to keep such a word as a 3D label, set the key label of the rule '
            'of the video in catalog.toml, such as label = "3d.tab", then run '
            'plan'
        )
        for label, words, notes in (
            ('no word', {}, []),
            (
                '1 word',
                {'a\t.mkv': 'ou'},
                [f'note: 1 new name lacks {text}a\\t.mkv (ou){way}'],
            ),
            (
                '2 words',
                {'a.mkv': 'tab', 'b.mkv': 'sbs'},
                [
                    f'note: 2 new names lack {text}a.mkv (tab), b.mkv (sbs){way}'
                ],
            ),
        ):
            with t.subTest(label):
                _loose_layouts.return_value = words

                ret = t.tidy.layout_notes

                t.assertEqual(ret, notes)

    @patch(f'{SRC}.Tidy._episode_videos', ['a.mkv', 'b.mkv'])
    @patch(f'{SRC}.Tidy._renamed', frozenset(('a.mkv',)))
    @patch(f'{SRC}.Tidy.note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_lost_layout', autospec=True)
    def test__loose_layouts(
        t, _lost_layout: Mock, _steps: PropertyMock, note: PropertyMock
    ) -> None:
        placed = tidy._Step('title', KEYS, title='A')
        kept = tidy._Step('ruling', KEEP, 'sub-episode')
        for label, step, word, stop, expected in (
            ('a video of a new name', placed, 'sbs', '', {'a.mkv': 'sbs'}),
            ('no layout word', placed, '', '', {}),
            ('a video that keeps its name', kept, 'sbs', '', {}),
            (
                'each video when the plan stops',
                placed,
                'ou',
                'note: n',
                {'a.mkv': 'ou', 'b.mkv': 'ou'},
            ),
        ):
            with t.subTest(label):
                _steps.return_value = {'a.mkv': step, 'b.mkv': step}
                _lost_layout.return_value = word
                note.return_value = stop

                ret = t.tidy._loose_layouts

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_placement', autospec=True)
    @patch.object(tidy.Tidy, '_held_title', autospec=True)
    @patch(f'{SRC}._loose_layout', autospec=True)
    def test__lost_layout(
        t,
        _loose_layout: Mock,
        _held_title: Mock,
        _placement: Mock,
        _steps: PropertyMock,
        _entry: PropertyMock,
    ) -> None:
        _entry.return_value = Mock(spec=['title'], title='Show X')
        _placement.return_value = Mock(spec=['title'], title='old.words')
        _held_title.return_value = 'held.words'
        for label, title, given in (
            ('the title of the step', 'The Tab', 'the.tab'),
            ('the old words without a title', '', 'old.words'),
        ):
            with t.subTest(label):
                _held_title.reset_mock()
                _loose_layout.reset_mock()
                _steps.return_value = {
                    'a.mkv': tidy._Step('title', KEYS, title=title)
                }

                ret = t.tidy._lost_layout('a.mkv')

                t.assertIs(ret, _loose_layout.return_value)
                _loose_layout.assert_called_with(
                    'a.mkv', (given, 'held.words'), _entry.return_value
                )
                _held_title.assert_called_with(
                    t.tidy, 'a.mkv', _placement.return_value
                )

    @patch(f'{SRC}.Tidy.note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._renamed', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    def test_whole_title_notes(
        t,
        _steps: PropertyMock,
        _renamed: PropertyMock,
        note: PropertyMock,
    ) -> None:
        whole = tidy._Step('title', KEYS, title='Whole \\ Tale', parts=2)
        equal = tidy._Step('title', KEYS, title='Equal')
        ruling = tidy._Step('ruling', KEYS, 'two-codes', 'First')
        video = 'shows/x/a\t.mkv'
        moved = (video,)
        line = (
            "note: the video 'shows/x/a\\t.mkv' of 2 episodes takes the title "
            "'Whole \\\\ Tale', without its part markers"
        )
        for label, step, renamed, stop, notes in (
            ('names a video of a new name', whole, moved, '', [line]),
            ('is empty for a video of no new name', whole, (), '', []),
            (
                'names each video when the plan stops',
                whole,
                (),
                'note: n',
                [line],
            ),
            ('is empty for equal titles', equal, moved, '', []),
            ('is empty for a ruling', ruling, moved, '', []),
        ):
            with t.subTest(label):
                _steps.return_value = {video: step}
                _renamed.return_value = frozenset(renamed)
                note.return_value = stop

                ret = t.tidy.whole_title_notes

                t.assertEqual(ret, notes)

        with t.subTest('names the line that gives the count'):
            _steps.return_value = {video: whole._replace(by_line=True)}
            _renamed.return_value = frozenset(moved)

            ret = t.tidy.whole_title_notes

            t.assertEqual(
                ret,
                [
                    (
                        "note: the video 'shows/x/a\\t.mkv' of 2 episodes by "
                        "its line episodes takes the title 'Whole \\\\ Tale', "
                        'without its part markers'
                    )
                ],
            )

    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._entry', new_callable=PropertyMock)
    def test__titles(t, _entry: PropertyMock, _steps: PropertyMock) -> None:
        _entry.return_value = entry_of('<show>', 2001)
        _steps.return_value = {
            'shows/x/a.mkv': tidy._Step('title', KEYS, title='<episode>'),
            'shows/x/b.srt': tidy._Step('show'),
        }

        ret = t.tidy._titles

        t.assertEqual(
            ret,
            [
                ('<show>', 'show of each rule of the show in catalog.toml'),
                (
                    '<episode>',
                    'title of each rule with this title in catalog.toml',
                ),
            ],
        )

    @patch(f'{SRC}.NfoText', autospec=True)
    def test__holds_episode(t, NfoText: Mock) -> None:
        path = 'shows/x/season01.nfo'
        read_text = Mock(spec=['__call__'], return_value='<text>')
        t.tidy._read_text = read_text
        for label, root, holds in (
            ('finds the text of an episode', 'episodedetails', True),
            ('passes another text', 'season', False),
        ):
            with t.subTest(label):
                read_text.reset_mock()
                NfoText.return_value.values = Mock(spec=['root'], root=root)

                ret = t.tidy._holds_episode(path)

                t.assertEqual(ret, holds)
                read_text.assert_called_once_with(path, 1_048_576, None)
                NfoText.assert_called_with('<text>', path)

        NfoText.return_value.values = Mock(
            spec=['root'], root='episodedetails'
        )
        with t.subTest('passes tvshow.nfo'):
            ret = t.tidy._holds_episode('shows/x/TVShow.nfo')
            t.assertEqual(ret, False)

        for error in (OSError, ValueError):
            with t.subTest('passes a copy that plan cannot read', error=error):
                read_text.side_effect = error
                ret = t.tidy._holds_episode(path)
                t.assertEqual(ret, False)

        with t.subTest('passes a run without a reader'):
            t.tidy._read_text = None
            ret = t.tidy._holds_episode(path)
            t.assertEqual(ret, False)

    @patch.object(
        tidy.Tidy,
        '_holds_episode',
        autospec=True,
        side_effect=lambda _, path: path.endswith('/season02.nfo'),
    )
    @patch(
        f'{SRC}.Tidy._removed_stems',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/c', 'shows/x/season01'}),
    )
    @patch(
        f'{SRC}.Tidy._videos',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/a', 'shows/x/c', 'shows/x/season01'}),
    )
    @patch(
        f'{SRC}.Tidy._video_codes',
        new_callable=PropertyMock,
        return_value=frozenset({('shows/x', 1, 1)}),
    )
    def test__orphan(
        t,
        _video_codes: PropertyMock,
        _videos: PropertyMock,
        _removed_stems: PropertyMock,
        _holds_episode: Mock,
    ) -> None:
        for label, path, placement, orphan in (
            (
                'finds the .nfo file of a season that holds an episode',
                'shows/x/s2/season02.nfo',
                placement_of('file'),
                True,
            ),
            (
                'finds a subtitle without the video of its episode',
                'shows/x/a.srt',
                placement_of('subtitle', 1, 2),
                True,
            ),
            (
                'finds a thumb without the video of its episode',
                'shows/x/a-thumb.jpg',
                placement_of('thumb', 1, 2),
                True,
            ),
            (
                'finds an .nfo file without a video of its stem',
                'shows/x/b.nfo',
                placement_of('file', 1, 1),
                True,
            ),
            (
                'passes an .nfo file beside the video of its stem',
                'shows/x/a.nfo',
                placement_of('file', 1, 2),
                False,
            ),
            (
                'finds an .nfo file beside a video of its stem that goes',
                'shows/x/c.nfo',
                placement_of('file'),
                True,
            ),
            (
                'passes the .nfo file of a season beside such a video',
                'shows/x/season01.nfo',
                placement_of('file'),
                False,
            ),
            (
                'passes tvshow.nfo',
                'shows/x/s1/TVShow.nfo',
                placement_of('tvshow'),
                False,
            ),
            (
                'passes the .nfo file of a season',
                'shows/x/s1/season.nfo',
                placement_of('file'),
                False,
            ),
            (
                'finds the video of the episode only in the same folder',
                'shows/x/s1/a.srt',
                placement_of('subtitle', 1, 1),
                True,
            ),
            (
                'passes a subtitle beside the video of its episode',
                'shows/x/a.srt',
                placement_of('subtitle', 1, 1),
                False,
            ),
            (
                'passes a subtitle in a subtitle folder of that video',
                'shows/x/Subs/a.srt',
                placement_of('subtitle', 1, 1),
                False,
            ),
            (
                'passes a file without an episode code',
                'shows/x/a.srt',
                placement_of('subtitle', 1),
                False,
            ),
            (
                'passes a file that follows no video',
                'shows/x/a.jpg',
                placement_of('artwork', 1, 2),
                False,
            ),
        ):
            with t.subTest(label):
                ret = t.tidy._orphan(path, placement)

                t.assertEqual(ret, orphan)

    @patch.object(tidy.Tidy, '_placement', autospec=True)
    def test__video_codes(t, _placement: Mock) -> None:
        _placement.return_value = placement_of('episode', 1, 2)

        ret = t.tidy._video_codes

        t.assertEqual(ret, frozenset({('shows/x/s1', 1, 2)}))
        _placement.assert_called_once_with(t.tidy, 'shows/x/s1/a.mkv')

    @patch(
        f'{SRC}.Tidy._kept_extras',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/extras/d.mkv'}),
    )
    @patch(f'{SRC}.Tidy._info_step', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._own_paths', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._placed_steps', new_callable=PropertyMock)
    def test__steps(
        t,
        _placed_steps: PropertyMock,
        _own_paths: PropertyMock,
        _info_step: PropertyMock,
        _kept_extras: Mock,
    ) -> None:
        _placed_steps.return_value = {
            'shows/x/INFO.yaml': tidy._Step('remove', 'r'),
            'shows/x/a.srt': tidy._Step('show'),
            'shows/x/b.srt': tidy._Step('show'),
            'shows/x/extras/c.pdf': tidy._Step('extra'),
            'shows/x/extras/d.mkv': tidy._Step('extra'),
        }
        held = tidy._Step('ruling', KEEP, 'held-extra')
        _placed_steps.return_value['shows/x/extras/e.srt'] = held
        _placed_steps.return_value['shows/x/.nomedia'] = tidy._Step('keep')
        _own_paths.return_value = frozenset(
            {
                'shows/x/a.srt',
                'shows/x/.nomedia',
                'shows/x/extras/c.pdf',
                'shows/x/extras/e.srt',
            }
        )
        t.tidy._nomedia_step = Mock(
            spec=[], return_value=tidy._Step('<nomedia step>')
        )
        _info_step.return_value = tidy._Step('<info step>')
        t.batch.files = [listed('shows/x/.nomedia', 1)]

        ret = t.tidy._steps

        t.assertEqual(
            ret,
            {
                'shows/x/INFO.yaml': tidy._Step('<info step>'),
                'shows/x/a.srt': tidy._Step('keep', KEEP),
                'shows/x/b.srt': tidy._Step('show'),
                'shows/x/extras/c.pdf': tidy._Step('extra'),
                'shows/x/extras/d.mkv': tidy._Step('keep', KEEP),
                'shows/x/extras/e.srt': held,
                'shows/x/.nomedia': tidy._Step('<nomedia step>'),
            },
        )
        t.tidy._nomedia_step.assert_called_once_with('shows/x/.nomedia')

    def test__nomedia_step(t) -> None:
        t.tidy._removed_paths = frozenset({'shows/x/extras/.nomedia'})
        for path, word in (
            ('shows/x/.nomedia', 'keep'),
            ('shows/x/extras/.nomedia', 'remove'),
        ):
            with t.subTest(word):
                ret = t.tidy._nomedia_step(path)
                t.assertEqual(ret, tidy._Step(word))

    def test__removed_paths(t) -> None:
        t.tidy._draft_plan = Mock(
            spec=['rows'],
            rows=[
                row_of('remove', 'shows/x/.nomedia', '_removed/x'),
                row_of('keep', 'shows/x/a.srt', 'shows/x/a.srt'),
            ],
        )

        with t.subTest('holds the old path of each remove row'):
            t.tidy.note = ''
            ret = t.tidy._removed_paths
            t.assertEqual(ret, frozenset({'shows/x/.nomedia'}))

        with t.subTest('holds no path when the plan stops'):
            vars(t.tidy).pop('_removed_paths', None)
            t.tidy.note = 'note: <stop>'

            ret = t.tidy._removed_paths

            t.assertEqual(ret, frozenset())

    @patch.object(
        tidy.Tidy, '_step', autospec=True, return_value=tidy._Step('<step>')
    )
    def test__placed_steps(t, _step: Mock) -> None:
        t.batch.files = [
            listed('shows/x/s01/a.mkv', 1),
            listed('shows/x/extras/.nomedia', 1),
        ]

        ret = t.tidy._placed_steps

        t.assertEqual(
            ret,
            {
                'shows/x/extras/.nomedia': tidy._Step('keep'),
                'shows/x/s01/a.mkv': tidy._Step('<step>'),
            },
        )
        _step.assert_called_once_with(t.tidy, 'shows/x/s01/a.mkv')

    @patch(f'{SRC}.toml_value', autospec=True, side_effect='<{}>'.format)
    def test__pattern(t, toml_value: Mock) -> None:
        with t.subTest('matches each path below the folder'):
            ret = t.tidy._pattern('shows/x')
            t.assertEqual(ret, '<^shows/x/>')

        with t.subTest('matches no .nomedia file of the folder'):
            t.tidy.__dict__.pop('_entries', None)
            t.tidy.__dict__.pop('_nomedia', None)
            t.batch.files = [listed('shows/x/extras/.nomedia', 1)]

            ret = t.tidy._pattern('shows/x')

            t.assertEqual(ret, r'<^shows/x/(?!(?:.*/)?\.nomedia\Z)>')

    def test__nomedia(t) -> None:
        t.batch.files = [
            listed('shows/x/.nomedia', 1),
            listed('shows/x/a.nomedia', 1),
            listed('shows/x/extras/.nomedia', 1),
            listed('shows/y/.nomedia', 1),
        ]

        ret = t.tidy._nomedia

        t.assertEqual(
            ret, frozenset({'shows/x/.nomedia', 'shows/x/extras/.nomedia'})
        )

    @patch(f'{SRC}.Tidy._stays', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._entries_line', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._info_kept', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._placed_info_step', new_callable=PropertyMock)
    def test__info_step(
        t,
        _placed_info_step: PropertyMock,
        _info_kept: PropertyMock,
        _entries_line: PropertyMock,
        _stays: PropertyMock,
    ) -> None:
        placed = ('<rule>', '<keys>')
        _placed_info_step.return_value = tidy._Step(*placed)
        for label, kept, line, stays, step in (
            ('keeps the file of _info_kept', True, '', True, ('keep', KEEP)),
            ('gives the placed step', False, '', True, placed),
            (
                'gives it in a folder of a new name',
                False,
                '<l>',
                False,
                placed,
            ),
            (
                'writes the line of _entries_line as a comment',
                False,
                '<entries line>',
                True,
                ('<rule>', '<keys># <entries line>\n'),
            ),
        ):
            with t.subTest(label):
                _info_kept.return_value = kept
                _entries_line.return_value = line
                _stays.return_value = stays

                ret = t.tidy._info_step

                t.assertEqual(ret, tidy._Step(*step))

    @patch(f'{SRC}.Tidy._placed_steps', new_callable=PropertyMock)
    def test__placed_info_step(t, _placed_steps: PropertyMock) -> None:
        _placed_steps.return_value = {
            'shows/x/INFO.yaml': tidy._Step('<info step>'),
            'shows/x/a.srt': tidy._Step('<other step>'),
        }

        ret = t.tidy._placed_info_step

        t.assertEqual(ret, tidy._Step('<info step>'))

    @patch(f'{SRC}.Tidy.note', new_callable=PropertyMock, return_value='')
    @patch(
        f'{SRC}.Tidy._own_videos',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/d'}),
    )
    @patch(f'{SRC}.Tidy._draft_plan', new_callable=PropertyMock)
    def test__own_paths(
        t,
        _draft_plan: PropertyMock,
        _own_videos: PropertyMock,
        note: PropertyMock,
    ) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'shows/x/a.srt', 'shows/x/a.srt'),
                row_of('move', 'shows/x/b.srt', 'shows/x/c.srt'),
                row_of('keep', 'shows/x/d.mkv', 'shows/x/d.mkv'),
                row_of('keep', 'shows/x/h.ass', 'shows/x/h.ass'),
                row_of('keep', 'shows/x/j.srt', 'shows/x/j.srt'),
                row_of('keep', 'shows/x/k.sub', 'shows/x/k.sub'),
                row_of('keep', 'shows/x/l.SMI', 'shows/x/l.SMI'),
                row_of('move', 'shows/x/e.mkv', 'shows/x/f.mkv'),
                row_of('move', 'shows/x/G.srt', 'shows/x/g.srt'),
            ],
        )
        t.batch.files = [
            listed('shows/x/d.nfo', 1),
            listed('shows/x/e.nfo', 1),
            listed('shows/x/s1/d.nfo', 1),
        ]

        with t.subTest('holds the files at their own paths in the plan'):
            ret = t.tidy._own_paths

            t.assertEqual(
                ret,
                frozenset(
                    {
                        'shows/x/a.srt',
                        'shows/x/G.srt',
                        'shows/x/d.nfo',
                        'shows/x/h.ass',
                    }
                ),
            )

        with t.subTest('holds a video moved onto its path in another case'):
            t.tidy.__dict__.pop('_own_paths', None)
            t.tidy.__dict__.pop('_case_starts', None)
            _draft_plan.return_value = Mock(
                spec=['rows'],
                rows=[
                    row_of('move', 'shows/x/I.mkv', 'shows/x/i.mkv'),
                    row_of('keep', 'shows/x/i.en.srt', 'shows/x/i.en.srt'),
                    row_of('keep', 'shows/x/ij.srt', 'shows/x/ij.srt'),
                ],
            )

            ret = t.tidy._own_paths

            t.assertEqual(
                ret,
                frozenset(
                    {'shows/x/I.mkv', 'shows/x/i.en.srt', 'shows/x/d.nfo'}
                ),
            )

        with t.subTest('holds no path when the plan stops'):
            t.tidy.__dict__.pop('_own_paths', None)
            note.return_value = 'note: n'

            ret = t.tidy._own_paths

            t.assertEqual(ret, frozenset())

    def test__is_ruled(t) -> None:
        t.tidy._case_starts = ('shows/x/a.',)
        for label, path, expected in (
            ('a text subtitle', 'shows/x/b.SRT', True),
            ('a subtitle of a video of a new case', 'shows/x/A.srt', False),
            ('another kind of file', 'shows/x/b.idx', False),
        ):
            with t.subTest(label):
                ret = t.tidy._is_ruled(path)

                t.assertIs(ret, expected)

    @patch(f'{SRC}.Tidy._draft_plan', new_callable=PropertyMock)
    def test__case_starts(t, _draft_plan: PropertyMock) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'shows/x/A.b.mkv', 'shows/x/a.b.mkv'),
                row_of('move', 'shows/x/C.mkv', 'shows/x/d.mkv'),
                row_of('move', 'shows/x/E.srt', 'shows/x/e.srt'),
                row_of('keep', 'shows/x/f.mkv', 'shows/x/f.mkv'),
            ],
        )

        ret = t.tidy._case_starts

        t.assertEqual(ret, ('shows/x/a.b.',))

    @patch(f'{SRC}.Tidy._draft_plan', new_callable=PropertyMock)
    def test_note(t, _draft_plan: PropertyMock) -> None:
        with t.subTest('is empty when the plan has its rows'):
            _draft_plan.return_value = Mock(spec=['rows'], rows=[])

            ret = t.tidy.note

            t.assertEqual(ret, '')

        with t.subTest('carries the stop of the plan'):
            t.tidy.__dict__.pop('note', None)
            draft_plan = Mock(spec=['rows'])
            type(draft_plan).rows = PropertyMock(
                side_effect=ValueError('thumb without a video: shows/x/a.jpg')
            )
            _draft_plan.return_value = draft_plan

            ret = t.tidy.note

            t.assertEqual(
                ret,
                'note: tidy keeps no file at its own path, because the plan '
                'of the catalog stops: thumb without a video: shows/x/a.jpg',
            )

    @patch(f'{SRC}.Crc32Table', autospec=True)
    @patch(f'{SRC}.DamageRecord', autospec=True)
    @patch(f'{SRC}.StreamTable', autospec=True)
    @patch(f'{SRC}.Catalog', autospec=True)
    @patch(f'{SRC}.Listing', autospec=True)
    @patch(f'{SRC}.Library', autospec=True)
    @patch(f'{SRC}.Tidy._draft', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._listing', new_callable=PropertyMock)
    def test__draft_plan(
        t,
        _listing: PropertyMock,
        _draft: PropertyMock,
        Library: Mock,
        Listing: Mock,
        Catalog: Mock,
        StreamTable: Mock,
        DamageRecord: Mock,
        Crc32Table: Mock,
    ) -> None:
        ret = t.tidy._draft_plan

        t.assertEqual(ret, Library.return_value)
        Library.assert_called_once_with(
            Listing.return_value,
            Catalog.return_value,
            StreamTable.return_value,
            DamageRecord.return_value,
            Crc32Table.return_value,
            tidy._no_text,
            '',
        )
        Listing.assert_called_once_with(_listing.return_value)
        Catalog.assert_called_once_with(_draft.return_value)
        StreamTable.assert_called_once_with(['path'])
        DamageRecord.assert_called_once_with([])
        Crc32Table.assert_called_once_with(
            ['path\tsize\texpected\tactual\tresult'], Path('crc32.tsv')
        )

    @patch(
        f'{SRC}._rule_table',
        autospec=True,
        side_effect=lambda path, keys, ruling: f'<{path} {keys}{ruling}>',
    )
    @patch(
        f'{SRC}.Tidy._show_table',
        new_callable=PropertyMock,
        return_value='<show>',
    )
    @patch(
        f'{SRC}.Tidy._extras_table',
        new_callable=PropertyMock,
        return_value='<extras>',
    )
    @patch(f'{SRC}.Tidy._placed_steps', new_callable=PropertyMock)
    def test__draft(
        t,
        _placed_steps: PropertyMock,
        _extras_table: Mock,
        _show_table: Mock,
        _rule_table: Mock,
    ) -> None:
        _placed_steps.return_value = {
            'shows/x/a.mkv': tidy._Step('ruling', REMOVE, 'no-code'),
            'shows/x/b.srt': tidy._Step('show'),
            'shows/x/extras/c.mkv': tidy._Step('extra'),
        }

        ret = t.tidy._draft

        t.assertEqual(ret, f'<shows/x/a.mkv {REMOVE}>\n<extras>\n<show>')

    @patch(f'{SRC}.Tidy._draft_plan', new_callable=PropertyMock)
    def test__own_videos(t, _draft_plan: PropertyMock) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('keep', 'shows/x/a.mkv', 'shows/x/a.mkv'),
                row_of('move', 'shows/x/b.mkv', 'shows/x/b.mkv'),
                row_of('move', 'shows/x/c.mkv', 'shows/x/d.mkv'),
                row_of('keep', 'shows/x/e.srt', 'shows/x/e.srt'),
                row_of('move', 'shows/x/G.mkv', 'shows/x/g.mkv'),
            ],
        )

        ret = t.tidy._own_videos

        t.assertEqual(ret, frozenset({'shows/x/a', 'shows/x/b', 'shows/x/G'}))

    @patch(f'{SRC}.Catalog', autospec=True)
    @patch(
        f'{SRC}.Tidy._show_table',
        new_callable=PropertyMock,
        return_value='[[rule]]\nshow\n',
    )
    def test__show_rule(t, _show_table: Mock, Catalog: Mock) -> None:
        ret = t.tidy._show_rule

        t.assertEqual(ret, Catalog.return_value.rule.return_value)
        Catalog.assert_called_once_with('[[rule]]\nshow\n')
        Catalog.return_value.rule.assert_called_once_with('shows/x/')

    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock)
    def test__stays(t, _show: PropertyMock) -> None:
        for label, show, stays in (
            ('stays when the show has the folder name', 'x', True),
            ('stays when the names differ only in case', 'X', True),
            ('moves when the show has another name', 'show.x', False),
        ):
            with t.subTest(label):
                _show.return_value = show

                ret = t.tidy._stays

                t.assertEqual(ret, stays)

    def test__no_text(t) -> None:
        ret = tidy._no_text(
            'shows/x/a.srt',
            10,
            cut=True,
            encoding='cp437',
            errors='strict',
        )

        t.assertEqual(ret, 'files:\n')

    def test__code(t) -> None:
        placement = placement_of('subtitle', 1, 2)
        for label, path, folder in (
            (
                'takes the folder of the file',
                'shows/x/s1/a.srt',
                'shows/x/s1',
            ),
            (
                'takes the folder above a subtitle folder',
                'shows/x/Subs/a.srt',
                'shows/x',
            ),
            (
                'takes the folder above a language folder of subtitles',
                'shows/x/subs/en/a.srt',
                'shows/x',
            ),
        ):
            with t.subTest(label):
                ret = tidy._code(path, placement)

                t.assertEqual(ret, (folder, 1, 2))

    @patch(
        f'{SRC}.record_fields',
        autospec=True,
        side_effect=lambda head, **values: [head, values],
    )
    @patch(
        f'{SRC}.Tidy._renamed',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/s1/a.mkv'}),
    )
    @patch(
        f'{SRC}.Tidy._case_paths',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/d.srt'}),
    )
    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    @patch.object(
        tidy.Tidy, '_recommendation', autospec=True, return_value='keep'
    )
    def test_records(
        t,
        _recommendation: Mock,
        _steps: PropertyMock,
        _case_paths: PropertyMock,
        _renamed: PropertyMock,
        record_fields: Mock,
    ) -> None:
        _steps.return_value = {
            'shows/x/d.srt': tidy._Step('keep', KEEP),
            'shows/x/s1/a.mkv': tidy._Step('ruling', REMOVE, 'no-code'),
        }

        ret = t.tidy.records

        t.assertEqual(
            ret,
            [
                [
                    'file',
                    {
                        'path': '_removed/shows/x/c.srt',
                        'rule': 'removed',
                        'ruling': None,
                        'name': None,
                        'renamed': None,
                    },
                ],
                [
                    'file',
                    {
                        'path': 'shows/x/d.srt',
                        'rule': 'keep',
                        'ruling': None,
                        'name': 'differs from the target only in case',
                        'renamed': None,
                    },
                ],
                [
                    'file',
                    {
                        'path': 'shows/x/s1/a.mkv',
                        'rule': 'ruling',
                        'ruling': 'no-code.1',
                        'name': None,
                        'renamed': 'yes',
                    },
                ],
                [
                    'ruling',
                    {
                        'id': 'no-code.1',
                        'path': 'shows/x/s1/a.mkv',
                        'case': 'no-code',
                        'recommendation': 'keep',
                    },
                ],
            ],
        )

    @patch(f'{SRC}.Tidy._steps', new_callable=PropertyMock)
    def test__recommendation(t, _steps: PropertyMock) -> None:
        _steps.return_value = {
            'shows/x/a.mkv': tidy._Step('ruling', REMOVE, 'no-code')
        }

        ret = t.tidy._recommendation('shows/x/a.mkv')

        t.assertEqual(ret, 'remove')

    @patch(f'{SRC}.Tidy.records', new_callable=PropertyMock)
    def test_counts(t, records: PropertyMock) -> None:
        records.return_value = [['file', 'a'], ['file', 'b'], ['ruling', 'c']]

        ret = t.tidy.counts

        t.assertEqual(ret, {'file': 2, 'ruling': 1})

    @patch(f'{SRC}.Tidy._case_only', autospec=True)
    @patch(f'{SRC}.Tidy._placed_steps', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._case_stems', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._own_paths', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._stays', new_callable=PropertyMock)
    def test__case_paths(
        t,
        _stays: PropertyMock,
        _own_paths: PropertyMock,
        _case_stems: PropertyMock,
        _placed_steps: PropertyMock,
        _case_only: Mock,
    ) -> None:
        _own_paths.return_value = frozenset(
            {'shows/x/A.nfo', 'shows/x/A.srt', 'shows/x/b.srt'}
        )
        _case_stems.return_value = frozenset({'shows/x/A'})
        _placed_steps.return_value = {
            'shows/x/A.nfo': tidy._Step('show'),
            'shows/x/fanart.jpg': tidy._Step('keep'),
            'shows/x/poster.jpg': tidy._Step('keep'),
        }
        _case_only.side_effect = lambda _, path: path == 'shows/x/poster.jpg'

        with t.subTest('holds a kept file of a folder that stays'):
            _stays.return_value = True

            ret = t.tidy._case_paths

            t.assertEqual(
                ret,
                frozenset(
                    {'shows/x/A.nfo', 'shows/x/A.srt', 'shows/x/poster.jpg'}
                ),
            )
            t.assertEqual(
                [made.args[1] for made in _case_only.call_args_list],
                ['shows/x/fanart.jpg', 'shows/x/poster.jpg'],
            )

        with t.subTest('holds no kept file of a folder of another name'):
            vars(t.tidy).pop('_case_paths')
            _stays.return_value = False

            ret = t.tidy._case_paths

            t.assertEqual(ret, frozenset({'shows/x/A.nfo', 'shows/x/A.srt'}))

    @patch(f'{SRC}._Tidy._info_name', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy.note', new_callable=PropertyMock)
    @patch(f'{SRC}.Tidy._files', new_callable=PropertyMock)
    @patch.object(tidy.Tidy, '_keeps_extra', autospec=True)
    @patch.object(
        tidy.Tidy,
        '_is_extra',
        autospec=True,
        side_effect=lambda _, path: '/extras/' in path,
    )
    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock, return_value='X')
    def test__info_name(
        t,
        _show: PropertyMock,
        _is_extra: Mock,
        _keeps_extra: Mock,
        _files: PropertyMock,
        note: PropertyMock,
        _info_name: PropertyMock,
    ) -> None:
        info, clip = 'shows/x/INFO.yaml', 'shows/x/extras/a.mkv'
        for label, found, stop, files, keeps, name in (
            ('takes the folder of a new file', 'y', '', [info, clip], True,
             'y'),
            ('takes the show name beside a kept extra video', '', '',
             [info, clip], True, 'X'),
            ('passes a folder that keeps its name', '', '', [info, clip],
             False, ''),
            ('passes a folder without an extra video', '', '',
             [info, 'shows/x/a.mkv', 'shows/x/extras/a.pdf'], True, ''),
            ('passes a folder without an INFO.yaml', '', '', [clip], True,
             ''),
            ('is empty when the plan stops', '', 'note: n', [info, clip],
             True, ''),
        ):  # fmt: skip
            with t.subTest(label):
                _info_name.return_value = found
                note.return_value = stop
                _files.return_value = files
                _keeps_extra.return_value = keeps

                ret = t.tidy._info_name

                t.assertEqual(ret, name)

    @patch(f'{SRC}.Tidy._show', new_callable=PropertyMock)
    def test__case_only(t, _show: PropertyMock) -> None:
        for label, show, case_only in (
            ('finds a folder name in another case', 'X', True),
            ('passes a folder of the show name', 'x', False),
        ):
            with t.subTest(label):
                _show.return_value = show
                ret = t.tidy._case_only('shows/x/poster.jpg')
                t.assertEqual(ret, case_only)

    @patch(f'{SRC}.Tidy._draft_plan', new_callable=PropertyMock)
    def test__case_stems(t, _draft_plan: PropertyMock) -> None:
        _draft_plan.return_value = Mock(
            spec=['rows'],
            rows=[
                row_of('move', 'shows/x/A.mkv', 'shows/x/a.mkv'),
                row_of('keep', 'shows/x/b.srt', 'shows/x/b.srt'),
                row_of('move', 'shows/x/C.srt', 'shows/x/d.srt'),
            ],
        )

        ret = t.tidy._case_stems

        t.assertEqual(ret, frozenset({'shows/x/A'}))

    @patch(f'{SRC}.Tidy.note', new_callable=PropertyMock, return_value='')
    @patch(f'{SRC}.Tidy._draft_plan', new_callable=PropertyMock)
    def test__renamed(
        t, _draft_plan: PropertyMock, note: PropertyMock
    ) -> None:
        with t.subTest('holds each video that takes a new name or folder'):
            _draft_plan.return_value = Mock(
                spec=['rows'],
                rows=[
                    row_of('move', 'shows/x/a.mkv', 'shows/x/b.mkv'),
                    row_of('move', 'shows/x/c.mkv', 'shows/x/s1/c.mkv'),
                    row_of('move', 'shows/x/D.mkv', 'shows/x/d.mkv'),
                    row_of('keep', 'shows/x/e.mkv', 'shows/x/e.mkv'),
                    row_of('move', 'shows/x/f.srt', 'shows/x/g.srt'),
                    row_of('remove', 'shows/x/h.mkv', '_removed/h.mkv'),
                ],
            )

            ret = t.tidy._renamed

            t.assertEqual(ret, frozenset({'shows/x/a.mkv', 'shows/x/c.mkv'}))

        with t.subTest('holds no path when the plan stops'):
            t.tidy.__dict__.pop('_renamed', None)
            note.return_value = 'note: n'

            ret = t.tidy._renamed

            t.assertEqual(ret, frozenset())

    @patch(
        f'{SRC}.Tidy._case_paths',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/A.mkv', 'shows/x/A.srt'}),
    )
    def test_case_only_count(t, _case_paths: PropertyMock) -> None:
        ret = t.tidy.case_only_count
        t.assertEqual(ret, 2)

    @patch(
        f'{SRC}.Tidy._renamed',
        new_callable=PropertyMock,
        return_value=frozenset({'shows/x/a.mkv', 'shows/x/b.mkv'}),
    )
    def test_renamed_count(t, _renamed: PropertyMock) -> None:
        ret = t.tidy.renamed_count
        t.assertEqual(ret, 2)


VIDEOS = frozenset({'movies/x/a', 'movies/x/Sample/s', 'movies/x/Extras/e'})


class FilmTidyTests(TestCase):
    """Unit tests for video_library.tidy.FilmTidy."""

    def setUp(t) -> None:
        t.batch = Mock(spec=['files', 'folders', 'folder_sizes', 'root'])
        t.batch.folder_sizes = {'movies': 0, 'movies/x': 0, 'movies/y': 0}
        t.batch.folders = list(t.batch.folder_sizes)
        t.batch.files = [
            listed('movies/x/a.mkv', 1),
            listed('movies/x/a.srt', 1),
            listed('movies/x/Sample/s.mkv', 1),
            listed('movies/x/Extras/e.mkv', 1),
            listed('movies/xy/b.mkv', 1),
        ]
        t.cache = Mock(spec=['find', 'entry', 'is_pinned'])
        t.cache.is_pinned.return_value = False
        t.tidy = tidy.FilmTidy('movies/x', t.batch, t.cache)

    @patch(f'{SRC}.FilmTidy._copies', new_callable=PropertyMock)
    def test__folders(t, _copies: PropertyMock) -> None:
        with t.subTest('takes a film folder and its twin'):
            _copies.return_value = ['movies/x/a.mkv']

            ret = t.tidy._folders

            t.assertEqual(ret, ('movies/x', '_removed/movies/x'))

        for label, folder, copies, message in (
            (
                'stops on movies',
                'movies',
                [],
                (
                    'tidy takes a film folder movies/<name>; a later version '
                    'plans movies'
                ),
            ),
            (
                'stops on a folder in a collection folder',
                'movies/c/x',
                [],
                (
                    'movies/c/x lies in a collection folder: a later version '
                    'plans it'
                ),
            ),
            (
                'stops on a folder without a video of its own',
                'movies/c',
                ['movies/c/x/a.mkv'],
                (
                    'movies/c holds no video of its own, as a collection '
                    'folder: a later version plans it'
                ),
            ),
            (
                'stops on 2 videos',
                'movies/x',
                ['movies/x/a.mkv', 'movies/x/b.mkv'],
                (
                    'movies/x holds 2 or more videos: movies/x/a.mkv, '
                    'movies/x/b.mkv; a later version plans such a folder'
                ),
            ),
        ):
            with t.subTest(label):
                _copies.return_value = copies
                t.tidy._folder = folder
                t.tidy.__dict__.pop('_folders', None)

                with t.assertRaises(ValueError) as caught:
                    t.tidy._folders

                t.assertEqual(str(caught.exception), message)

    @patch(f'{SRC}.film_videos', autospec=True)
    def test__copies(t, film_videos: Mock) -> None:
        t.batch.files = [listed('movies/x/a.mkv', 1), listed('movies/b', 1)]

        ret = t.tidy._copies

        t.assertIs(ret, film_videos.return_value)
        film_videos.assert_called_once_with(
            'movies/x', ['movies/x/a.mkv', 'movies/b']
        )

    def test__in_folder(t) -> None:
        for label, path, found in (
            ('finds a folder of a name', 'movies/x/Sample/a.mkv', True),
            ('finds a folder below a folder', 'movies/x/b/extras/a.mkv', True),
            ('passes a file of a name', 'movies/x/sample', False),
            ('passes the title folder', 'movies/extras/a.mkv', False),
        ):
            with t.subTest(label):
                ret = tidy._in_folder(path, ('sample', 'extras'))

                t.assertEqual(ret, found)

    @patch(
        f'{SRC}._Tidy.question',
        new_callable=PropertyMock,
        return_value='question: q',
    )
    @patch(f'{SRC}.FilmTidy._name_owner', new_callable=PropertyMock)
    @patch(
        f'{SRC}.FilmTidy._other_films',
        new_callable=PropertyMock,
        return_value='',
    )
    @patch(f'{SRC}.FilmTidy._other_year', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._movie', new_callable=PropertyMock)
    @patch(
        f'{SRC}.FilmTidy._year', new_callable=PropertyMock, return_value=2003
    )
    @patch(f'{SRC}.FilmTidy._of_year', new_callable=PropertyMock)
    @patch(
        f'{SRC}.FilmTidy._read_title',
        new_callable=PropertyMock,
        return_value='Film X',
    )
    @patch(
        f'{SRC}.FilmTidy._label_fault',
        new_callable=PropertyMock,
        return_value='',
    )
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(
        f'{SRC}.FilmTidy._misread_question',
        new_callable=PropertyMock,
        return_value='',
    )
    @patch(
        f'{SRC}.FilmTidy._bare_3d',
        new_callable=PropertyMock,
        return_value=False,
    )
    @patch(f'{SRC}.FilmTidy._owner_way', 'w')
    @patch(f'{SRC}.FilmTidy._taken_question', '')
    @patch(f'{SRC}.FilmTidy._cut_question', '')
    @patch(f'{SRC}.FilmTidy._year_way', 'y')
    @patch(f'{SRC}._Tidy._pin_question', '')
    def test_question(
        t,
        _bare_3d: PropertyMock,
        _misread_question: PropertyMock,
        _entry: PropertyMock,
        _label_fault: PropertyMock,
        _read_title: PropertyMock,
        _of_year: PropertyMock,
        _year: PropertyMock,
        _movie: PropertyMock,
        _other_year: PropertyMock,
        _other_films: PropertyMock,
        _name_owner: PropertyMock,
        base_question: PropertyMock,
    ) -> None:
        t.tidy._titled_films = []
        t.tidy._film_folder = Mock(
            spec=['candidates', 'pin_name', 'hand_name', 'pinned_id'],
            candidates=[],
            pinned_id=None,
            pin_name='Film X',
        )
        t.tidy._film_folder.hand_name.return_value = ''
        for label, of_year, question in (
            (
                'asks for a film that the cache lacks',
                ' of 2001',
                (
                    'question: the cache holds no single film for the folder: look '
                    "up the film 'film.x' of 2001 and hand over the answer with "
                    "'lookup take', or pin 1 film with 'lookup pin --kind film "
                    "--name film.x --id <id>'\tpath=movies/x"
                ),
            ),
            (
                'asks without a year when the name has none',
                '',
                (
                    'question: the cache holds no single film for the folder: look '
                    "up the film 'film.x' and hand over the answer with 'lookup "
                    "take', or pin 1 film with 'lookup pin --kind film --name "
                    "film.x --id <id>'\tpath=movies/x"
                ),
            ),
        ):
            with t.subTest(label):
                _entry.side_effect = tidy.Miss('miss: movie x')
                _of_year.return_value = of_year

                ret = t.tidy.question

                t.assertEqual(ret, question)

        with (
            t.subTest('asks for the pinned film that the cache lacks'),
            patch.object(t.tidy._film_folder, 'pinned_id', 1009),
            patch.object(
                tidy.FilmTidy, '_pinned_question', autospec=True
            ) as pinned_question,
        ):
            ret = t.tidy.question

            t.assertEqual(ret, pinned_question.return_value)
            pinned_question.assert_called_once_with(t.tidy, _entry.side_effect)

        with t.subTest('asks for the year of a name beside other films'):
            _other_films.return_value = "'Film X' of 1991"

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: the cache holds no film of 2003 for movies/x, but '
                "'Film X' of 1991: look up the film of 2003 and hand over the "
                "answer with 'lookup take', or correct the year of the folder "
                'name',
            )

        with (
            t.subTest('asks for the film of a folder that 2 films fit'),
            patch.object(tidy.FilmTidy, '_candidates_question', 'question: c'),
        ):
            t.tidy._film_folder.candidates = [sentinel.film, sentinel.other]

            ret = t.tidy.question

            t.assertEqual(ret, 'question: c')

        with t.subTest('asks for another name of a title without a form'):
            _read_title.return_value = 'あ'

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: the title of movies/x holds no Latin letter and no '
                'digit: rename the folder to a title with a Latin letter or a '
                'digit',
            )
            _read_title.return_value = 'Film Y'

        for label, title, movie, other_year, owner, question in (
            (
                'asks for a cache title that gives no folder name',
                'Ψ \\ Ω',
                '',
                '',
                '',
                (
                    "question: the title 'Ψ \\\\ Ω' of the film of movies/x "
                    'gives no folder name, as it holds no Latin letter and no '
                    'digit: write the rule of the film by hand'
                ),
            ),
            (
                'asks for the film of the year of the name',
                'Film \\ X',
                'film.x',
                ' of 1990',
                '',
                (
                    'question: the cache holds no film of 2003 for movies/x, '
                    "but the film 'Film \\\\ X' of 1990: look up the film of "
                    "2003 and hand over the answer with 'lookup take', or y"
                ),
            ),
            (
                'asks for the year of a film without a year',
                'Film X',
                'film.x',
                ' without a year',
                '',
                (
                    'question: the cache holds no film of 2003 for movies/x, '
                    "but the film 'Film X' without a year: look up the film "
                    "of 2003 and hand over the answer with 'lookup take', or y"
                ),
            ),
            (
                'asks for a name that another folder holds',
                'Film X',
                'film.x',
                '',
                'movies/Film X',
                (
                    'question: the film takes the name film.x of another film '
                    'folder: w\tpath=movies/x\tother=movies/Film X'
                ),
            ),
            (
                'asks the question of _Tidy for a film of the cache',
                'Film X',
                'film.x',
                '',
                '',
                'question: q',
            ),
        ):
            with t.subTest(label):
                _entry.side_effect = None
                _entry.return_value = entry_of(title, 2001)
                _movie.return_value = movie
                _other_year.return_value = other_year
                _name_owner.return_value = owner

                ret = t.tidy.question

                t.assertEqual(ret, question)

        with (
            t.subTest('asks about a pin beside the film of the year'),
            patch.object(tidy.FilmTidy, '_year_film_question', 'question: y'),
        ):
            _other_year.return_value = ' of 1990'
            t.tidy._titled_films = [entry_of('Film X', 2003)]

            ret = t.tidy.question

            t.assertEqual(ret, 'question: y')
            _other_year.return_value = ''

        with (
            t.subTest('asks for a name of no other film'),
            patch.object(tidy.FilmTidy, '_taken_question', 'question: t'),
        ):
            _name_owner.return_value = ''

            ret = t.tidy.question

            t.assertEqual(ret, 'question: t')

        with (
            t.subTest('asks for the way out of a 3D label with a fault'),
            patch.object(tidy.FilmTidy, '_copies', ['movies/x/a.mkv']),
        ):
            _name_owner.return_value = ''
            _label_fault.return_value = 'a fault; a way out'

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: movies/x/a.mkv is a 3D copy, and a fault; a way '
                'out',
            )

        with (
            t.subTest('asks for the layout of a 3D copy'),
            patch.object(tidy.FilmTidy, '_copies', ['movies/x/a.mkv']),
        ):
            _label_fault.return_value = ''
            _bare_3d.return_value = True
            _movie.return_value = 'film.x.2001'

            ret = t.tidy.question

            t.assertEqual(
                ret,
                'question: movies/x/a.mkv holds the word 3D, and tidy reads '
                'no layout from it: give the video the name of the film '
                "and the layout, such as 'film.x.2001.3d.hsbs', or take the "
                "word out, then run 'inspect scan' and 'tidy' again",
            )

        with t.subTest('asks for a name that Kodi reads whole'):
            _bare_3d.return_value = False
            _misread_question.return_value = 'question: m'

            ret = t.tidy.question

            t.assertEqual(ret, 'question: m')

    @patch(f'{SRC}.FilmTidy._folder_pin', 'p')
    def test__pinned_question(t) -> None:
        ret = t.tidy._pinned_question(tidy.Miss('miss: movie 1009; a way'))

        t.assertEqual(
            ret,
            'question: a pin gives the folder to a film without a valid cache '
            "entry: miss: movie 1009; a way, or pin another film with 'p'"
            '\tpath=movies/x',
        )

    @patch(f'{SRC}.FilmTidy._film_pin', autospec=True)
    def test__folder_pin(t, _film_pin: Mock) -> None:
        t.tidy._film_folder = Mock(spec=['pin_name'], pin_name='Film X')

        ret = t.tidy._folder_pin

        t.assertIs(ret, _film_pin.return_value)
        _film_pin.assert_called_once_with(t.tidy, 'Film X')

    def test__film_pin(t) -> None:
        for is_pinned, flag in ((False, ''), (True, ' --replace')):
            with t.subTest(is_pinned=is_pinned):
                t.cache.is_pinned.return_value = is_pinned

                ret = t.tidy._film_pin('Film X')

                t.assertEqual(
                    ret,
                    f'lookup pin --kind film --name film.x{flag} --id <id>',
                )
        t.cache.is_pinned.assert_called_with('movie', 'Film X')

    def test__candidates_question(t) -> None:
        films = [entry_of('Tale', 2001), entry_of('Tale\t2001', None)]
        for ident, film in zip((1002, 1003), films, strict=True):
            film.id = ident
        t.tidy._film_folder = Mock(spec=['candidates'], candidates=films)
        t.tidy._folder = 'movies/tale.2001'

        ret = t.tidy._candidates_question

        t.assertEqual(
            ret,
            "question: the folder can hold the film 'Tale' of 2001 (id 1002) "
            "or the film 'Tale\\t2001' without a year (id 1003): pin the film "
            "that it holds with 'lookup pin --kind film --name tale.2001 --id "
            "<id>'\tpath=movies/tale.2001",
        )

    @patch(f'{SRC}.FilmTidy._year', 2001)
    def test__year_film(t) -> None:
        old, film, twin = (
            entry_of('Tale', year) for year in (1991, 2001, 2001)
        )
        for label, films, expected in (
            ('finds the first film of the year', [old, film, twin], film),
            ('is None beside other years', [old], None),
        ):
            with t.subTest(label):
                t.tidy._titled_films = films

                ret = t.tidy._year_film

                t.assertIs(ret, expected)

    @patch(f'{SRC}.LibraryName', autospec=True)
    def test__held_name(t, library_name: Mock) -> None:
        ret = t.tidy._held_name

        t.assertIs(ret, library_name.return_value)
        library_name.assert_called_once_with('x', 'movie', t.cache)

    @patch(f'{SRC}.FilmTidy._year', 2001)
    @patch(f'{SRC}.FilmTidy._other_year', ' of 2005')
    @patch(f'{SRC}.FilmTidy._name_way', 'n')
    @patch(f'{SRC}.FilmTidy._year_film', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._entry', entry_of('Tale\tB', 2005))
    def test__year_film_question(t, _year_film: PropertyMock) -> None:
        _year_film.return_value = entry_of('Tale', 2001)
        _year_film.return_value.id = 1002
        t.tidy._folder = 'movies/tale.2001'

        ret = t.tidy._year_film_question

        t.assertEqual(
            ret,
            "question: a pin gives the folder to the film 'Tale\\tB' of 2005, "
            "and the cache holds the film 'Tale' of 2001: when the folder "
            "holds the film of 2001, give the name to it with 'lookup pin "
            "--kind film --name tale.2001 --replace --id 1002'; else n"
            '\tpath=movies/tale.2001',
        )

    @patch(f'{SRC}.FilmTidy._hand_way', 'h')
    @patch(f'{SRC}.FilmTidy._other_year', ' without a year')
    @patch(f'{SRC}.FilmTidy._needs_hand_name', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__name_way(
        t, _entry: PropertyMock, _needs_hand_name: PropertyMock
    ) -> None:
        rename = 'rename the folder by hand to tale.b.2005'
        title = 'rename the folder by hand to tale.b'
        pin = (
            'pin the name to the film without a year with '
            "'lookup pin --kind film --name x --replace --id 1001'"
        )
        take = (
            'look up the film with its year, hand over the answer with '
            "'lookup take', h"
        )
        new = 'tale.b.2005'
        for label, movie, year, needs, expected in (
            ('gives the library name', new, 2005, False, rename),
            ('gives the title alone', new, None, False, title),
            ('asks for a pin of the name', 'x', None, False, pin),
            ('asks for a name by hand', new, 2005, True, 'h'),
            ('asks for the year of a name by hand', new, None, True, take),
        ):
            with t.subTest(label):
                t.tidy._movie = movie
                _entry.return_value = entry_of('Tale B', year)
                _entry.return_value.id = 1001
                _needs_hand_name.return_value = needs

                ret = t.tidy._name_way

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FilmTidy._name_way', 'n')
    def test__year_way(t) -> None:
        for label, movie, expected in (
            (
                'asks for the year of the name of the film',
                'x',
                'correct the year of the folder name',
            ),
            (
                'gives another name',
                'y',
                'when the folder holds the cached film, n',
            ),
        ):
            with t.subTest(label):
                t.tidy._movie = movie

                ret = t.tidy._year_way

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FilmTidy._hand_rule', 'h')
    @patch(f'{SRC}.FilmTidy._needs_hand_name', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__taken_question(
        t, _entry: PropertyMock, _needs_hand_name: PropertyMock
    ) -> None:
        _entry.return_value = entry_of('Tale\t3D', 2001)
        _entry.return_value.id = 1001
        other = entry_of('Tale', 2001)
        other.id = 1002
        t.tidy._folder = 'movies/Tale (2001)'
        question = (
            'question: a pin gives the name tale.2001 to the film '
            "'Tale\\t3D', and it is the name of the film 'Tale' of 2001: when "
            "the folder holds 'Tale', give the name to it with 'lookup pin "
            "--kind film --name tale.2001 --replace --id 1002'; else h, pin "
            "that name with 'lookup pin --kind film --id 1001 --name "
            "<movie>', and then run the first command\tpath=movies/Tale (2001)"
        )
        for label, film, needs, expected in (
            ('asks for another name', other, True, question),
            ('is empty without another film', None, True, ''),
            ('is empty when tidy renames the folder', other, False, ''),
        ):
            with t.subTest(label):
                t.tidy._name_film = film
                _needs_hand_name.return_value = needs

                ret = t.tidy._taken_question

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FilmTidy._label_words', 'l and ')
    def test__hand_rule(t) -> None:
        ret = t.tidy._hand_rule

        t.assertEqual(
            ret,
            'write the rule of the film by hand, with l and another movie '
            'name that holds the year and no 3D part, and that Kodi reads '
            'whole',
        )

    @patch(f'{SRC}.LibraryName', autospec=True)
    def test__library_name(t, library_name: Mock) -> None:
        t.tidy._movie = 'film.x'

        ret = t.tidy._library_name

        t.assertIs(ret, library_name.return_value)
        library_name.assert_called_once_with('film.x', 'movie', t.cache)

    @patch(f'{SRC}.FilmTidy._hand_rule', 'h')
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__hand_way(t, _entry: PropertyMock) -> None:
        _entry.return_value = Mock(spec=['id'], id=1002)

        ret = t.tidy._hand_way

        t.assertEqual(
            ret,
            "h, and pin that name with 'lookup pin --kind film --id 1002 "
            "--name <movie>'",
        )

    def test__name_pin(t) -> None:
        t.tidy._name_film = Mock(spec=['id'], id=1002)

        ret = t.tidy._name_pin

        t.assertEqual(
            ret, 'lookup pin --kind film --name x --replace --id 1002'
        )

    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__hand_pin(t, _entry: PropertyMock) -> None:
        _entry.return_value = Mock(spec=['id'], id=1002)

        ret = t.tidy._hand_pin

        t.assertEqual(ret, 'lookup pin --kind film --id 1002 --name <movie>')

    @patch(f'{SRC}.FilmTidy._entry', sentinel.entry)
    def test__name_film(t) -> None:
        t.tidy._film_folder = Mock(spec=['other_film'])
        other_film = t.tidy._film_folder.other_film

        ret = t.tidy._name_film

        t.assertIs(ret, other_film.return_value)
        other_film.assert_called_once_with(sentinel.entry)

    @patch(f'{SRC}.FilmTidy._label', new_callable=PropertyMock)
    def test__needs_hand_name(t, _label: PropertyMock) -> None:
        for label, movie, name_label, expected in (
            ('a name that Kodi cuts', 'tale.3d.2001', '', True),
            ('a 3D part beside a label', '3d.tab.tale.2001', '3d.tab', True),
            ('a 3D part alone', '3d.tab.tale.2001', '', False),
            ('a label alone', 'tale.2001', '3d.tab', False),
        ):
            with t.subTest(label):
                t.tidy._movie = movie
                _label.return_value = name_label

                ret = t.tidy._needs_hand_name

                t.assertIs(ret, expected)

    @patch(f'{SRC}.FilmTidy._label', new_callable=PropertyMock)
    def test__label_words(t, _label: PropertyMock) -> None:
        for name_label, words in (
            ('', ''),
            ('3d.tab', 'the key label = "3d.tab" and '),
        ):
            with t.subTest(name_label):
                _label.return_value = name_label

                ret = t.tidy._label_words

                t.assertEqual(ret, words)

    @patch(f'{SRC}.FilmTidy._year', 2001)
    @patch(f'{SRC}.FilmTidy._year_film', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__other_year_beside_a_title(
        t, _entry: PropertyMock, _year_film: PropertyMock
    ) -> None:
        t.tidy._cache = Mock(spec=['is_pinned'])
        is_pinned = t.tidy._cache.is_pinned
        t.tidy._film_folder = Mock(spec=['has_year_word'])
        has_year_word = t.tidy._film_folder.has_year_word
        film = sentinel.film
        no_year = ' without a year'
        for label, year, is_word, other, movie, pinned, expected in (
            ('the year of the name', 2001, False, None, 'x', True, ''),
            ('another year', 2011, True, None, 'x', True, ' of 2011'),
            ('no year', None, False, None, 'x', True, no_year),
            ('no year beside a year word', None, True, None, 'x', True, ''),
            ('the name of 2 films', None, False, film, 'x', True, ''),
            ('a pin of the title', None, False, film, 'x', False, no_year),
            (
                'that pin and a year word',
                None,
                True,
                film,
                'x',
                False,
                no_year,
            ),
            ('another name', None, False, film, 'y', True, no_year),
            ('a pin beside a year word', None, True, film, 'y', True, ''),
        ):
            with t.subTest(label):
                is_pinned.return_value = pinned
                _entry.return_value = entry_of('Tale 2001', year)
                has_year_word.return_value = is_word
                _year_film.return_value = other
                t.tidy._movie = movie

                ret = t.tidy._other_year

                t.assertEqual(ret, expected)
        has_year_word.assert_called_with(_entry.return_value)
        is_pinned.assert_called_with('movie', 'x')

    @patch(f'{SRC}.FilmTidy._is_one_film', sentinel.certain)
    @patch(f'{SRC}.FilmTidy._owner_film', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._movie', 'film.x')
    @patch(f'{SRC}.FilmTidy._entry', sentinel.entry)
    @patch(f'{SRC}._shared_way', autospec=True)
    def test__owner_way(
        t, shared_way: Mock, _owner_film: PropertyMock
    ) -> None:
        _owner_film.return_value = Mock(spec=['holds'])
        holds = _owner_film.return_value.holds

        ret = t.tidy._owner_way

        t.assertIs(ret, shared_way.return_value)
        holds.assert_called_once_with(sentinel.entry)
        shared_way.assert_called_once_with(
            'film',
            (
                'lookup pin --kind film --name x --id <id>',
                'lookup pin --kind film --name film.x --id <id>',
            ),
            holds.return_value,
            is_certain=sentinel.certain,
        )

    @patch(f'{SRC}.FilmTidy._name_owner', 'movies/Film X')
    @patch(f'{SRC}.FilmFolder', autospec=True)
    def test__owner_film(t, film_folder: Mock) -> None:
        ret = t.tidy._owner_film

        t.assertIs(ret, film_folder.return_value)
        film_folder.assert_called_once_with('Film X', t.cache)

    @patch(f'{SRC}.FilmTidy._owner_film', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._is_sure', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._movie', 'film.x')
    @patch(f'{SRC}.FilmTidy._entry', entry_of('Film X', 2001))
    def test__is_one_film(
        t, _is_sure: PropertyMock, _owner_film: PropertyMock
    ) -> None:
        t.tidy._cache = Mock(spec=['is_pinned'])
        for label, is_sure, is_pinned, year, expected in (
            ('a pin of the other folder', True, True, None, True),
            ('the year of the other folder', True, False, 2001, True),
            ('neither in the other folder', True, False, None, False),
            ('a target folder in doubt', False, True, 2001, False),
        ):
            with t.subTest(label):
                _is_sure.return_value = is_sure
                t.tidy._cache.is_pinned.return_value = is_pinned
                _owner_film.return_value = Mock(spec=['year'], year=year)

                ret = t.tidy._is_one_film

                t.assertIs(ret, expected)
        t.tidy._cache.is_pinned.assert_called_with('movie', 'film.x')

    @patch(f'{SRC}.FilmTidy._owner_film', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._year', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._read_title', 'Film X')
    @patch(f'{SRC}.FilmTidy._entry', entry_of('Film X', 2001))
    def test__is_sure(
        t, _year: PropertyMock, _owner_film: PropertyMock
    ) -> None:
        t.tidy._cache = Mock(spec=['is_pinned'])
        for label, is_pinned, year, title, whole, expected in (
            ('a pin', True, None, 'film.y', '', True),
            ('the year beside 1 title', False, 2001, 'film.x', '', True),
            (
                'the year beside another title',
                False,
                2001,
                'film.y',
                '',
                False,
            ),
            ('no year', False, None, 'film.x', '', False),
            ('a cut title', False, 2001, 'film.x', 'Film X Pal', False),
        ):
            with t.subTest(label):
                t.tidy._film_folder = Mock(
                    spec=['whole_title'], whole_title=whole
                )
                t.tidy._cache.is_pinned.return_value = is_pinned
                _year.return_value = year
                _owner_film.return_value = Mock(spec=['title'], title=title)

                ret = t.tidy._is_sure

                t.assertIs(ret, expected)
        t.tidy._cache.is_pinned.assert_called_with('movie', 'x')

    @patch(f'{SRC}.FilmTidy._of_year', ' of 2001')
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__cut_question(t, _entry: PropertyMock) -> None:
        _entry.return_value = Mock(
            spec=['id', 'title', 'year'], id=1002, year=2001
        )
        _entry.return_value.title = 'Film\tX'
        t.tidy._film_folder = Mock(spec=['whole_title'])
        for whole, question in (
            (
                'Film X Pal',
                (
                    'question: Kodi cuts words of the name x, and the cache holds '
                    "no film 'film.x.pal' of 2001, but the film 'Film\\tX' of "
                    "2001: when the folder holds that film, pin it with 'lookup pin "
                    "--kind film --name x --id 1002' (for another "
                    'film, its id); else '
                    "look up the film 'film.x.pal' of 2001 and hand over the "
                    "answer with 'lookup take'\tpath=movies/x"
                ),
            ),
            ('', ''),
        ):
            with t.subTest(whole=whole):
                t.tidy._film_folder.whole_title = whole

                ret = t.tidy._cut_question

                t.assertEqual(ret, question)

    @patch(f'{SRC}.FilmTidy._label', '3d.hsbs')
    @patch(f'{SRC}.FilmTidy._movie', 'tale.3d.2001')
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.misread_question', autospec=True)
    def test__misread_question(
        t, misread_question: Mock, _entry: PropertyMock
    ) -> None:
        for label, asked, question in (
            ('adds the path', 'question: m', 'question: m\tpath=movies/x'),
            (
                'escapes a tab character of the title',
                "question: 'Tale\t3D'",
                "question: 'Tale\\t3D'\tpath=movies/x",
            ),
            ('is empty for a name that Kodi reads whole', '', ''),
        ):
            with t.subTest(label):
                misread_question.return_value = asked

                ret = t.tidy._misread_question

                t.assertEqual(ret, question)
        misread_question.assert_called_with(
            _entry.return_value, 'tale.3d.2001', '3d.hsbs'
        )

    @patch(f'{SRC}.FilmTidy._cut_notes', ['note: c'])
    @patch(f'{SRC}.FilmTidy._movie', 'tale.2001')
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test_title_notes(t, _entry: PropertyMock) -> None:
        _entry.return_value = entry_of('Tale\t\\3D', 2001)
        film_folder = Mock(spec=['library_name'])
        t.tidy._film_folder = film_folder
        for label, name, notes in (
            (
                'names the title behind a name by hand',
                'tale.3d.2001',
                [
                    (
                        'note: the film keeps the name tale.2001 by hand, because '
                        'Kodi does not read the name of the database title '
                        "'Tale\\t\\\\3D' whole"
                    )
                ],
            ),
            (
                'the notes of a cut title behind another name',
                '3d.tab.2001',
                ['note: c'],
            ),
        ):
            with t.subTest(label):
                film_folder.library_name.return_value = name

                ret = t.tidy.title_notes

                t.assertEqual(ret, notes)
        film_folder.library_name.assert_called_with(_entry.return_value)

    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__cut_notes(t, _entry: PropertyMock) -> None:
        _entry.return_value = entry_of('Tale\t\\', 2001)
        text = (
            'note: the name x holds more words than the title of the film '
            "'Tale\\t\\\\' of 2001, which tidy takes for the folder: for "
            'another film, look up that film and hand over the answer with '
            "'lookup take', then pin the whole name with 'lookup pin --kind "
            "film --name x --id <id>', then run tidy again"
        )
        for drops, notes in ((True, [text]), (False, [])):
            with t.subTest(drops=drops):
                t.tidy._film_folder = Mock(
                    spec=['drops_undated_words'], drops_undated_words=drops
                )

                ret = t.tidy._cut_notes

                t.assertEqual(ret, notes)

    @patch(f'{SRC}.FilmTidy._movie', 'film.x.2001')
    @patch(f'{SRC}.FilmTidy._copies', ['movies/x/a.mkv'])
    @patch(f'{SRC}.FilmTidy._read_title', 'Tale Tab')
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}._loose_layout', autospec=True)
    def test__loose_layouts(
        t, _loose_layout: Mock, _entry: PropertyMock
    ) -> None:
        _entry.return_value = entry_of('Film X', 2001)
        for word, expected in (('sbs', {'movies/x/a.mkv': 'sbs'}), ('', {})):
            with t.subTest(word=word):
                _loose_layout.return_value = word

                ret = t.tidy._loose_layouts

                t.assertEqual(ret, expected)
                _loose_layout.assert_called_with(
                    'movies/x/a.mkv',
                    ('film.x.2001', 'Tale Tab'),
                    _entry.return_value,
                )

    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._movie', 'tale.2001')
    @patch(f'{SRC}._untitled', autospec=True)
    def test__bare_3d(t, _untitled: Mock, _entry: PropertyMock) -> None:
        _entry.return_value = entry_of('Film X', 2001)
        for label, name_label, words, bare in (
            ('a word 3d without a label', '', 'x.3d.mkv', True),
            ('a 3D copy with a label', '3d.tab', 'x.3d.mkv', False),
            ('no word 3d', '', 'x.3dx.mkv', False),
        ):
            with (
                t.subTest(label),
                patch.object(tidy.FilmTidy, '_copies', ['movies/x/a.mkv']),
                patch.object(tidy.FilmTidy, '_label', name_label),
            ):
                _untitled.return_value = words

                ret = t.tidy._bare_3d

                t.assertEqual(ret, bare)
        _untitled.assert_called_with('movies/x/a.mkv', ('tale.2001', 'Film X'))

    @patch(f'{SRC}.FilmTidy._part_way', 'the way')
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._movie', new_callable=PropertyMock)
    def test__layout_way(
        t, _movie: PropertyMock, _entry: PropertyMock
    ) -> None:
        film_folder = Mock(spec=['hand_name'])
        t.tidy._film_folder = film_folder
        give = 'give the video the name of the film and the layout, such as '
        cut = 'film.extended.2001'
        for label, movie, hand_name, way in (
            (
                'the name of the title',
                'film.x.2001',
                '',
                f"{give}'film.x.2001.3d.hsbs'",
            ),
            ('a name by hand', cut, 'x.2001', f"{give}'x.2001.3d.hsbs'"),
            ('a cut name', cut, '', f"{give}'<folder>.3d.hsbs'"),
            ('a film name with a 3D part', '3d.tab.x.2001', '', 'the way'),
        ):
            with t.subTest(label):
                _movie.return_value = movie
                film_folder.hand_name.return_value = hand_name

                ret = t.tidy._layout_way

                t.assertEqual(ret, way)
        film_folder.hand_name.assert_called_with(
            _entry.return_value, ['x.3d.hsbs.mkv']
        )

    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._movie', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._label', new_callable=PropertyMock)
    def test__label_fault(
        t, _label: PropertyMock, _movie: PropertyMock, _entry: PropertyMock
    ) -> None:
        for label, name_label, movie, year, fault in (
            ('no fault without a label', '', '3d.tab.x', None, ''),
            ('no fault of a 3D copy', '3d.hsbs', 'film.x.2001', 2001, ''),
            ('no fault of a film of 1895', '3d.hsbs', 'x.1895', 1895, ''),
            ('no fault of a year word', '3d.hsbs', 'film.2001', None, ''),
            (
                'a film without a year',
                '3d.hsbs',
                'film.x',
                None,
                (
                    'the cache holds no year of the film; look up the film '
                    "with its year and hand over the answer with 'lookup "
                    "take'"
                ),
            ),
            (
                'a film name with a 3D part',
                '3d.hsbs',
                '3d.tab.x.2001',
                2001,
                (
                    'check refuses its label 3d.hsbs: the name 3d.tab.x.2001 '
                    'holds a 3D part; write the rule of the film by hand, '
                    'with the key label, such as 3d.hsbs, and a movie name '
                    'that holds the year and no 3D part, for the video name '
                    '<folder>.<label>'
                ),
            ),
        ):
            with t.subTest(label):
                _label.return_value = name_label
                _movie.return_value = movie
                _entry.return_value = Mock(spec=['year'], year=year)

                ret = t.tidy._label_fault

                t.assertEqual(ret, fault)

    def test__entry(t) -> None:
        t.tidy._film_folder = Mock(spec=['id'], id=1001)

        ret = t.tidy._entry

        t.assertEqual(ret, t.cache.entry.return_value)
        t.cache.entry.assert_called_once_with('movie', 1001)

    @patch(f'{SRC}.FilmFolder', autospec=True)
    def test__film_folder(t, film_folder: Mock) -> None:
        ret = t.tidy._film_folder

        t.assertIs(ret, film_folder.return_value)
        film_folder.assert_called_once_with('x', t.cache)

    def test__read_title(t) -> None:
        t.tidy._film_folder = Mock(spec=['title'], title='Film X')
        ret = t.tidy._read_title
        t.assertEqual(ret, 'Film X')

    def test__year(t) -> None:
        t.tidy._film_folder = Mock(spec=['year'], year=2001)
        ret = t.tidy._year
        t.assertEqual(ret, 2001)

    @patch(f'{SRC}.FilmTidy._year', new_callable=PropertyMock)
    def test__of_year(t, _year: PropertyMock) -> None:
        for label, year, words in (
            ('names the year', 2001, ' of 2001'),
            ('is empty without a year', None, ''),
        ):
            with t.subTest(label):
                _year.return_value = year

                ret = t.tidy._of_year

                t.assertEqual(ret, words)

    @patch(f'{SRC}.FilmTidy._year', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__other_year(t, _entry: PropertyMock, _year: PropertyMock) -> None:
        t.tidy._titled_films = []
        for label, year, entry_year, other in (
            ('names another year of the film', 2003, 1990, ' of 1990'),
            ('names a film without a year', 2003, None, ' without a year'),
            ('is empty for a film of the year', 2001, 2001, ''),
            ('is empty for a name without a year', None, 1990, ''),
        ):
            with t.subTest(label):
                _entry.return_value = entry_of('Film X', entry_year)
                _year.return_value = year

                ret = t.tidy._other_year

                t.assertEqual(ret, other)

    @patch(f'{SRC}.FilmTidy._titled_films', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._year', new_callable=PropertyMock)
    def test__other_films(
        t, _year: PropertyMock, _titled_films: PropertyMock
    ) -> None:
        for label, year, years, others in (
            (
                'names each film',
                2003,
                [1991, None],
                "'Film \\\\ X' of 1991 and 'Film \\\\ X' without a year",
            ),
            ('is empty beside a film of the year', 2003, [1991, 2003], ''),
            ('is empty without a film', 2003, [], ''),
            ('is empty for a name without a year', None, [1991], ''),
        ):
            with t.subTest(label):
                _year.return_value = year
                _titled_films.return_value = [
                    entry_of('Film \\ X', film_year) for film_year in years
                ]

                ret = t.tidy._other_films

                t.assertEqual(ret, others)

    @patch(f'{SRC}.FilmTidy._read_title', 'Film X')
    def test__titled_films(t) -> None:
        t.tidy._cache = Mock(spec=['named'])

        ret = t.tidy._titled_films

        t.assertEqual(ret, t.tidy._cache.named.return_value)
        t.tidy._cache.named.assert_called_once_with('movie', 'Film X')

    @patch(
        f'{SRC}.FilmTidy._owner',
        autospec=True,
        return_value='movies/Film.X.2001',
    )
    @patch(
        f'{SRC}.FilmTidy._movie',
        new_callable=PropertyMock,
        return_value='film.x.2001',
    )
    def test__name_owner(t, _movie: PropertyMock, _owner: Mock) -> None:
        ret = t.tidy._name_owner
        t.assertEqual(ret, 'movies/Film.X.2001')
        _owner.assert_called_once_with(t.tidy, 'film.x.2001')

    @patch(
        f'{SRC}.FilmTidy._movie',
        new_callable=PropertyMock,
        return_value='film.x',
    )
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._label', new_callable=PropertyMock)
    def test__title_table(
        t, _label: PropertyMock, _entry: PropertyMock, _movie: Mock
    ) -> None:
        _entry.return_value = entry_of('Film X', 2001)
        table = (
            '[[rule]]\nmatch = "^movies/x/"\nmovie = "film.x"\ntmdb = 1001\n'
        )
        for label, name_label, expected in (
            ('a film without a label', '', table),
            ('a 3D film', '3d.tab', f'{table}label = "3d.tab"\n'),
        ):
            with t.subTest(label):
                _label.return_value = name_label

                ret = t.tidy._title_table

                t.assertEqual(ret, expected)

    @patch(
        f'{SRC}.FilmTidy._copies',
        new_callable=PropertyMock,
        return_value=['movies/x/a.mkv'],
    )
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}._label_beside', autospec=True, return_value='3d.hsbs')
    @patch(
        f'{SRC}.FilmTidy._hand_label',
        new_callable=PropertyMock,
        return_value='',
    )
    def test__label(
        t,
        _hand_label: PropertyMock,
        _label_beside: Mock,
        _entry: PropertyMock,
        _copies: PropertyMock,
    ) -> None:
        _entry.return_value = entry_of('Film X', 2001)

        with t.subTest('the label beside the title'):
            ret = t.tidy._label

            t.assertEqual(ret, '3d.hsbs')
            _label_beside.assert_called_once_with(
                'movies/x/a.mkv', ('Film X',)
            )

        with t.subTest('the label of a name by hand'):
            _hand_label.return_value = '3d.tab'

            ret = t.tidy._label

            t.assertEqual(ret, '3d.tab')

    @patch(f'{SRC}.FilmTidy._video_stem', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._name', new_callable=PropertyMock)
    def test__hand_label(
        t, _name: PropertyMock, _video_stem: PropertyMock
    ) -> None:
        for label, folder, stem, expected in (
            ('a name by hand', 'tale.2001', 'tale.2001.3d.hsbs', '3d.hsbs'),
            ('the old order', 'tale.2001', 'tale.2001.ou.3d', '3d.tab'),
            ('signs', 'Tale (2001)', 'tale.2001.3d.sbs', '3d.sbs'),
            ('no label', 'tale.2001', 'tale.2001', ''),
            ('a word after it', 'tale.2001', 'tale.2001.3d.hsbs.grp', ''),
            ('another name', 'tale.2001', 'film.2001.3d.hsbs', ''),
            ('no year', 'tale', 'tale.3d.hsbs', ''),
            ('a 3D part', '3d.tab.2001', '3d.tab.2001.3d.hsbs', ''),
        ):
            with t.subTest(label):
                _name.return_value = folder
                _video_stem.return_value = stem

                ret = t.tidy._hand_label

                t.assertEqual(ret, expected)

    @patch.object(tidy.FilmTidy, '_copies', ['movies/x/Tale (2001).3D.mkv'])
    def test__video_stem(t) -> None:
        ret = t.tidy._video_stem
        t.assertEqual(ret, 'tale.2001.3d')

    @patch(
        f'{SRC}.FilmTidy._movie',
        new_callable=PropertyMock,
        return_value='film.x',
    )
    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__folder_keys(t, _entry: PropertyMock, _movie: Mock) -> None:
        _entry.return_value = entry_of('Film X', 2001)
        ret = t.tidy._folder_keys
        t.assertEqual(ret, 'movie = "film.x"\ntmdb = 1001\n')

    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmTidy._copies', ['movies/x/a.mkv'])
    def test__movie(t, _entry: PropertyMock) -> None:
        film_folder = Mock(spec=['hand_name', 'library_name'])
        film_folder.library_name.return_value = 'film.x.2001'
        t.tidy._film_folder = film_folder
        for label, hand_name, movie in (
            ('the name of the title', '', 'film.x.2001'),
            ('the name by hand', 'tale.2001', 'tale.2001'),
        ):
            with t.subTest(label):
                vars(t.tidy).pop('_movie', None)
                film_folder.hand_name.return_value = hand_name

                ret = t.tidy._movie

                t.assertEqual(ret, movie)
        film_folder.hand_name.assert_called_with(
            _entry.return_value, ['movies/x/a.mkv']
        )
        film_folder.library_name.assert_called_once_with(_entry.return_value)

    @patch(f'{SRC}.Film', autospec=True)
    @patch(
        f'{SRC}.FilmTidy._movie',
        new_callable=PropertyMock,
        return_value='film.x',
    )
    def test__film(t, _movie: PropertyMock, film_class: Mock) -> None:
        ret = t.tidy._film

        t.assertIs(ret, film_class.return_value)
        film_class.assert_called_once_with('film.x')

    @patch.object(
        tidy.FilmTidy, '_in_place', autospec=True, return_value=False
    )
    @patch.object(tidy.FilmTidy, '_orphan', autospec=True, return_value=False)
    @patch.object(tidy.FilmTidy, '_unplanned_step', autospec=True)
    @patch(f'{SRC}.Placement', autospec=True)
    @patch(f'{SRC}.FilmTidy._film_rule', new_callable=PropertyMock)
    def test__step(
        t,
        _film_rule: PropertyMock,
        Placement: Mock,
        _unplanned_step: Mock,
        _orphan: Mock,
        _in_place: Mock,
    ) -> None:
        with t.subTest('reads the placement under the film rule'):
            Placement.return_value = Mock(spec=['kind'], kind='movie')

            ret = t.tidy._step('movies/x/a.mkv')

            t.assertEqual(ret, tidy._Step('movie'))
            Placement.assert_called_once_with(
                'movies/x/a.mkv',
                _film_rule.return_value,
                listed_videos=VIDEOS,
            )

        for label, path, kind, step in (
            (
                'rules a file in a sample folder',
                'movies/x/Sample/s.mkv',
                'movie',
                tidy._Step('ruling', REMOVE, 'sample'),
            ),
            (
                'removes the old INFO.yaml',
                'movies/x/INFO.yaml',
                'unplanned',
                tidy._Step('remove', REMOVE),
            ),
            (
                'keeps a file of extras/ under a ruling',
                'movies/x/extras/e.mkv',
                'extra',
                tidy._Step('ruling', KEEP, 'held-extra'),
            ),
            (
                'rules a file below another folder of extras',
                'movies/x/Extras/e.mkv',
                'extra',
                tidy._Step('ruling', REMOVE, 'extra'),
            ),
        ):
            with t.subTest(label):
                Placement.return_value = Mock(spec=['kind'], kind=kind)

                ret = t.tidy._step(path)

                t.assertEqual(ret, step)

        with t.subTest('gives a file that plan does not place its step'):
            placement = Mock(spec=['kind'], kind='unplanned')
            Placement.return_value = placement

            ret = t.tidy._step('movies/x/poster.jpg')

            t.assertEqual(ret, _unplanned_step.return_value)
            _unplanned_step.assert_called_once_with(
                t.tidy, 'movies/x/poster.jpg', placement
            )

        with t.subTest('keeps a file of the film stem at its own path'):
            _in_place.return_value = True
            Placement.return_value = Mock(spec=['kind'], kind='subtitle')

            ret = t.tidy._step('movies/x/film.x.en.srt')

            t.assertEqual(ret, tidy._Step('keep', KEEP))
            _in_place.assert_called_with(t.tidy, 'movies/x/film.x.en.srt')

        with t.subTest('rules a file of the film without its video'):
            _in_place.return_value = False
            _orphan.return_value = True
            placement = Mock(spec=['kind'], kind='subtitle')
            Placement.return_value = placement

            ret = t.tidy._step('movies/x/b.srt')

            t.assertEqual(ret, tidy._Step('ruling', REMOVE, 'film-orphan'))
            _orphan.assert_called_with(t.tidy, 'movies/x/b.srt', placement)

    @patch(f'{SRC}.Placement', autospec=True)
    @patch(f'{SRC}.FilmTidy._film_rule', new_callable=PropertyMock)
    def test__placement(t, _film_rule: PropertyMock, Placement: Mock) -> None:
        ret = t.tidy._placement('movies/x/a.srt')

        t.assertEqual(ret, Placement.return_value)
        Placement.assert_called_once_with(
            'movies/x/a.srt', _film_rule.return_value, listed_videos=VIDEOS
        )

    @patch(f'{SRC}.Catalog', autospec=True)
    @patch(
        f'{SRC}.FilmTidy._title_table',
        new_callable=PropertyMock,
        return_value='[[rule]]\nmovie\n',
    )
    def test__film_rule(t, _title_table: Mock, Catalog: Mock) -> None:
        ret = t.tidy._film_rule

        t.assertEqual(ret, Catalog.return_value.rule.return_value)
        Catalog.assert_called_once_with('[[rule]]\nmovie\n')
        Catalog.return_value.rule.assert_called_once_with('movies/x/')

    @patch(f'{SRC}.FilmTidy._stays', new_callable=PropertyMock)
    def test__unplanned_step(t, _stays: PropertyMock) -> None:
        for label, path, extension, stays, step in (
            (
                'keeps a folder picture of a folder that stays',
                'movies/x/poster.jpg',
                'jpg',
                True,
                tidy._Step('keep', KEEP),
            ),
            (
                'rules a folder picture of a folder that moves',
                'movies/x/fanart.png',
                'png',
                False,
                tidy._Step('ruling', REMOVE, 'picture'),
            ),
            (
                'rules a picture in a folder below the target',
                'movies/x/a/poster.jpg',
                'jpg',
                True,
                tidy._Step('ruling', REMOVE, 'film-file'),
            ),
            (
                'rules a file of another kind',
                'movies/x/notes.txt',
                'txt',
                True,
                tidy._Step('ruling', REMOVE, 'film-file'),
            ),
        ):
            with t.subTest(label):
                _stays.return_value = stays
                placement = Mock(spec=['extension'], extension=extension)

                ret = t.tidy._unplanned_step(path, placement)

                t.assertEqual(ret, step)

    @patch(f'{SRC}.FilmTidy._movie', new_callable=PropertyMock)
    def test__stays(t, _movie: PropertyMock) -> None:
        for label, movie, stays in (
            ('stays when the film has the folder name', 'x', True),
            ('stays when the names differ only in case', 'X', True),
            ('moves when the film has another name', 'film.x', False),
        ):
            with t.subTest(label):
                _movie.return_value = movie

                ret = t.tidy._stays

                t.assertEqual(ret, stays)

    @patch(f'{SRC}.starts_with_stem', autospec=True)
    @patch(
        f'{SRC}.FilmTidy._videos',
        new_callable=PropertyMock,
        return_value=frozenset({'movies/x/a'}),
    )
    @patch(
        f'{SRC}.FilmTidy._film',
        new_callable=PropertyMock,
        return_value=Mock(spec=['stem'], stem='film.x'),
    )
    @patch(f'{SRC}.FilmTidy._stays', new_callable=PropertyMock)
    def test__in_place(
        t,
        _stays: PropertyMock,
        _film: PropertyMock,
        _videos: PropertyMock,
        starts_with_stem: Mock,
    ) -> None:
        for label, path, stays, follows, in_place in (
            (
                'takes a file of the film stem',
                'movies/x/film.x.en.srt',
                True,
                [True, False],
                True,
            ),
            (
                'passes a file of another stem',
                'movies/x/b.srt',
                True,
                [False],
                False,
            ),
            (
                'passes a folder that moves',
                'movies/x/film.x.en.srt',
                False,
                [],
                False,
            ),
            (
                'passes a file in another folder',
                'movies/x/a/film.x.en.srt',
                True,
                [],
                False,
            ),
            (
                'passes a follower of a video',
                'movies/x/film.x.en.srt',
                True,
                [True, True],
                False,
            ),
        ):
            with t.subTest(label):
                _stays.return_value = stays
                starts_with_stem.reset_mock()
                starts_with_stem.side_effect = follows

                ret = t.tidy._in_place(path)

                t.assertEqual(ret, in_place)
                t.assertEqual(starts_with_stem.call_count, len(follows))

        with t.subTest('compares the film stem without case or artwork word'):
            _stays.return_value = True
            starts_with_stem.reset_mock()
            starts_with_stem.side_effect = [True, False]

            ret = t.tidy._in_place('movies/x/Film.X-poster.jpg')

            t.assertTrue(ret)
            t.assertEqual(
                [made.args for made in starts_with_stem.call_args_list],
                [
                    ('movies/x/film.x', 'movies/x/film.x'),
                    ('movies/x/Film.X', 'movies/x/a'),
                ],
            )

    @patch(f'{SRC}.FilmTidy._unmatched', autospec=True, return_value=False)
    @patch(f'{SRC}.starts_with_stem', autospec=True)
    @patch(
        f'{SRC}.FilmTidy._videos',
        new_callable=PropertyMock,
        return_value=frozenset({'movies/x/a'}),
    )
    def test__orphan(
        t, _videos: PropertyMock, starts_with_stem: Mock, _unmatched: Mock
    ) -> None:
        for label, path, kind, follows, orphan in (
            (
                'passes movie.nfo',
                'movies/x/Movie.NFO',
                'nfo',
                False,
                False,
            ),
            (
                'passes an .nfo file of a video',
                'movies/x/a.nfo',
                'nfo',
                False,
                False,
            ),
            (
                'finds an .nfo file without a video of its stem',
                'movies/x/b/b.nfo',
                'nfo',
                False,
                True,
            ),
            (
                'passes a subtitle that follows the video',
                'movies/x/a.srt',
                'subtitle',
                True,
                False,
            ),
            (
                'passes a subtitle of a language name',
                'movies/x/English.srt',
                'subtitle',
                False,
                False,
            ),
            (
                'finds a subtitle that follows no video',
                'movies/x/ab.srt',
                'subtitle',
                False,
                True,
            ),
            (
                'passes a subtitle in a subtitle folder',
                'movies/x/Subs/b.srt',
                'subtitle',
                False,
                False,
            ),
            (
                'finds a subtitle in another folder that follows no video',
                'movies/x/art/b.srt',
                'subtitle',
                False,
                True,
            ),
            (
                'passes artwork of the video',
                'movies/x/a-poster.jpg',
                'artwork',
                False,
                False,
            ),
            (
                'finds artwork of another stem',
                'movies/x/b-thumb.jpg',
                'artwork',
                False,
                True,
            ),
            (
                'passes artwork of the video in another folder',
                'movies/x/art/a-poster.jpg',
                'artwork',
                False,
                False,
            ),
            (
                'finds artwork of another stem in another folder',
                'movies/x/art/Other-poster.jpg',
                'artwork',
                False,
                True,
            ),
            (
                'passes the video',
                'movies/x/a.mkv',
                'movie',
                False,
                False,
            ),
        ):
            with t.subTest(label):
                starts_with_stem.return_value = follows
                placement = Mock(
                    spec=['kind', 'in_actors'], kind=kind, in_actors=False
                )

                ret = t.tidy._orphan(path, placement)

                t.assertEqual(ret, orphan)

        with t.subTest('passes an image in .actors/'):
            placement = Mock(
                spec=['kind', 'in_actors'], kind='artwork', in_actors=True
            )

            ret = t.tidy._orphan('movies/x/.actors/Some_Actor.jpg', placement)

            t.assertFalse(ret)

        with t.subTest('asks whether a subtitle follows the video by name'):
            starts_with_stem.reset_mock()
            starts_with_stem.return_value = False
            placement = Mock(spec=['kind'], kind='subtitle')

            ret = t.tidy._orphan('movies/x/art/b.srt', placement)

            t.assertTrue(ret)
            starts_with_stem.assert_called_once_with(
                'movies/x/b', 'movies/x/a'
            )

        with t.subTest('asks plan for a file in a subtitle folder'):
            _unmatched.reset_mock()
            _unmatched.return_value = True
            placement = Mock(spec=['kind'], kind='subtitle')

            ret = t.tidy._orphan('movies/x/Subs/b/b.srt', placement)

            t.assertTrue(ret)
            _unmatched.assert_called_once_with(
                t.tidy, 'movies/x/Subs/b/b.srt', placement
            )

    @patch(
        f'{SRC}.FilmTidy._videos',
        new_callable=PropertyMock,
        return_value=frozenset({'movies/x/a'}),
    )
    def test__unmatched(t, _videos: PropertyMock) -> None:
        for label, path, kind, unmatched in (
            (
                'passes a subtitle directly in a subtitle folder',
                'movies/x/Subs/b.srt',
                'subtitle',
                False,
            ),
            (
                'passes a subtitle in a folder of a video stem',
                'movies/x/Subs/a/b.srt',
                'subtitle',
                False,
            ),
            (
                'finds a subtitle in a folder of another name',
                'movies/x/Subs/Other/zz.srt',
                'subtitle',
                True,
            ),
            (
                'passes a subtitle of a folder without a video',
                'movies/x/b/Subs/Other/zz.srt',
                'subtitle',
                False,
            ),
            (
                'passes a file of another kind',
                'movies/x/Subs/Other/zz.jpg',
                'artwork',
                False,
            ),
        ):
            with t.subTest(label):
                placement = Mock(
                    spec=['kind', 'season', 'episode'],
                    kind=kind,
                    season=None,
                    episode=None,
                )

                ret = t.tidy._unmatched(path, placement)

                t.assertEqual(ret, unmatched)

    @patch(f'{SRC}.FilmTidy._in_place', autospec=True)
    @patch(f'{SRC}.FilmTidy._film', new_callable=PropertyMock)
    def test__case_only(t, _film: PropertyMock, _in_place: Mock) -> None:
        for label, movie, path, in_place, case_only in (
            (
                'finds a folder name in another case',
                'X',
                'movies/x/poster.jpg',
                False,
                True,
            ),
            (
                'passes a folder of the film name',
                'x',
                'movies/x/poster.jpg',
                False,
                False,
            ),
            (
                'finds a film stem in another case',
                'x',
                'movies/x/X.en.srt',
                True,
                True,
            ),
            (
                'passes a file of the film stem',
                'x',
                'movies/x/x.en.srt',
                True,
                False,
            ),
        ):
            with t.subTest(label):
                _film.return_value = Mock(
                    spec=['folder', 'stem'],
                    folder=f'movies/{movie}',
                    stem=movie,
                )
                _in_place.return_value = in_place

                ret = t.tidy._case_only(path)

                t.assertEqual(ret, case_only)

    @patch(f'{SRC}._Tidy._recommendation', autospec=True, return_value='first')
    @patch(f'{SRC}.starts_with_stem', autospec=True)
    @patch(
        f'{SRC}.FilmTidy._film',
        new_callable=PropertyMock,
        return_value=Mock(spec=['stem'], stem='film.x'),
    )
    @patch(f'{SRC}.FilmTidy._steps', new_callable=PropertyMock)
    def test__recommendation(
        t,
        _steps: PropertyMock,
        _film: PropertyMock,
        starts_with_stem: Mock,
        _recommendation: Mock,
    ) -> None:
        for label, path, case, starts, recommended in (
            (
                'recommends the hand row for a file of the film stem',
                'movies/x/Film.X.txt',
                'film-file',
                True,
                'place it by a hand row in the folder of the film',
            ),
            (
                'recommends the option of _Tidy for another stem',
                'movies/x/b.txt',
                'film-file',
                False,
                'first',
            ),
            (
                'recommends the option of _Tidy for a case of other options',
                'movies/x/Sample/film.x.mkv',
                'sample',
                True,
                'first',
            ),
        ):
            with t.subTest(label):
                _steps.return_value = {
                    path: tidy._Step('ruling', REMOVE, case)
                }
                starts_with_stem.return_value = starts

                ret = t.tidy._recommendation(path)

                t.assertEqual(ret, recommended)

        with t.subTest('compares the stems without case or artwork word'):
            path = 'movies/x/Film.X-poster.jpg'
            _steps.return_value = {
                path: tidy._Step('ruling', REMOVE, 'film-orphan')
            }
            starts_with_stem.reset_mock()
            starts_with_stem.return_value = True

            ret = t.tidy._recommendation(path)

            t.assertEqual(
                ret, 'place it by a hand row in the folder of the film'
            )
            starts_with_stem.assert_called_once_with('film.x', 'film.x')

    @patch(f'{SRC}._Tidy.long_videos', new_callable=PropertyMock)
    def test_long_name_notes(t, long_videos: PropertyMock) -> None:
        long_videos.return_value = ['movies/x/a.mkv']

        ret = t.tidy.long_name_notes

        t.assertEqual(
            ret,
            [
                (
                    'note: a new name of movies/x/a.mkv or of a file that '
                    'follows it passes 255 bytes, which check refuses: set '
                    'the key movie of the rule of the film folder in '
                    'catalog.toml to a shorter name, then run plan again'
                ),
            ],
        )

    @patch(f'{SRC}.FilmTidy._entry', new_callable=PropertyMock)
    def test__titles(t, _entry: PropertyMock) -> None:
        _entry.return_value = entry_of('<film>', 2001)

        ret = t.tidy._titles

        t.assertEqual(
            ret,
            [
                (
                    '<film>',
                    'movie of the rule of the film folder in catalog.toml',
                )
            ],
        )

    def test_code_notes(t) -> None:
        ret = t.tidy.code_notes
        t.assertEqual(ret, [])

    @patch(f'{SRC}.escaped', autospec=True, side_effect=lambda v: f'<{v}>')
    @patch(f'{SRC}.FilmTidy._actor_images', new_callable=PropertyMock)
    def test_actor_notes(
        t, _actor_images: PropertyMock, escaped: Mock
    ) -> None:
        _actor_images.return_value = {'a': ['A.jpg', 'a.png'], 'b': ['b.jpg']}

        ret = t.tidy.actor_notes

        t.assertEqual(
            ret,
            [
                (
                    "note: the actor images '<A.jpg>' and '<a.png>' have 1 "
                    'name, letter case and extension ignored: to keep 1 of '
                    'them (of paths that differ only in letter case, the '
                    'last), give each other one a rule with action = '
                    '"remove" above each rule that fits it in catalog.toml, '
                    'then run plan'
                )
            ],
        )

    @patch.object(tidy.FilmTidy, '_placement', autospec=True)
    def test__actor_images(t, _placement: Mock) -> None:
        images = [
            'movies/x/.actors/A.jpg',
            'movies/x/.actors/a.png',
            'movies/x/.actors/a.tbn',
            'movies/x/art/.actors/A.jpg',
        ]
        others = [
            'movies/x/a.mkv',
            'movies/x/.actors/a.txt',
            'movies/x/a.jpg',
            'movies/x/extras/.actors/a.jpg',
            'movies/x/Sample/.actors/a.jpg',
        ]
        t.batch.files = [listed(path, 1) for path in (*others, *images[::-1])]
        _placement.side_effect = lambda _, path: Mock(
            spec=['in_actors', 'extension'],
            in_actors='/.actors/' in path,
            extension=path.rpartition('.')[2],
        )

        ret = t.tidy._actor_images

        t.assertEqual(ret, {'a': images})

    @patch.object(tidy._Tidy, '_stem_video', autospec=True)
    @patch.object(
        tidy.FilmTidy, '_subtitle_video', autospec=True, return_value='<name>'
    )
    def test__stem_video(t, _subtitle_video: Mock, _stem_video: Mock) -> None:
        _stem_video.return_value = '<stem>'
        for label, path, video in (
            ('takes the video of a subtitle name', 'x/a.en.NFO', '<name>'),
            ('takes the video of the stem of an image', 'x/a.jpg', '<stem>'),
        ):
            with t.subTest(label):
                ret = t.tidy._stem_video(path)
                t.assertEqual(ret, video)


class SharedWayTests(TestCase):
    """Unit tests for video_library.tidy._shared_way."""

    def test_way(t) -> None:
        merge = 'merge the 2 folders by hand'
        both = (
            f'{merge}, or, when they hold 2 films, pin the film of each '
            "folder with 'a' and 'b'"
        )
        other = (
            'that folder holds another film: run tidy on it, and answer its '
            'question or apply its plan, then run tidy again'
        )
        for label, pins, holds, is_certain, way in (
            ('merges 1 pin name', ('a', 'a'), None, False, merge),
            ('merges 1 title for certain', ('a', 'b'), True, True, merge),
            ('gives both ways in doubt', ('a', 'b'), True, False, both),
            ('gives both ways at 2 entries', ('a', 'b'), None, True, both),
            ('tidies another title first', ('a', 'b'), False, True, other),
        ):
            with t.subTest(label):
                ret = tidy._shared_way(
                    'film', pins, holds, is_certain=is_certain
                )

                t.assertEqual(ret, way)


class IsYearTests(TestCase):
    """Unit tests for video_library.tidy._is_year."""

    def test_year(t) -> None:
        for year, entry_year, expected in (
            (2001, 2001, True),
            (2002, 2001, False),
            (None, None, False),
        ):
            with t.subTest(year=year, entry_year=entry_year):
                ret = tidy._is_year(year, entry_of('Film X', entry_year))

                t.assertIs(ret, expected)


class StepTests(TestCase):
    """Unit tests for video_library.tidy._Step."""

    def test_is_kept(t) -> None:
        for label, step, kept in (
            ('holds for a rule', tidy._Step('keep', KEEP), True),
            ('holds for a ruling', tidy._Step('ruling', KEEP, 'c'), True),
            ('fails for a removed file', tidy._Step('remove', REMOVE), False),
            ('fails without a rule of its own', tidy._Step('keep'), False),
        ):
            with t.subTest(label):
                ret = step.is_kept
                t.assertEqual(ret, kept)


class GivesCodesTests(TestCase):
    """Unit tests for video_library.tidy._gives_codes."""

    def test_codes(t) -> None:
        for name, codes, expected in (
            ('x.s01e01.tale.mkv', [(1, 1)], True),
            ('x.s01e01e02.tale.mkv', [(1, 1), (1, 2)], True),
            ('x.s01e01.tale.mkv', [(1, 2)], False),
            ('x.s01e01.tale.s01e02.mkv', [(1, 1)], False),
            ('x.s01e01.2.mkv', [(1, 1)], False),
        ):
            with t.subTest(name, codes=codes):
                ret = tidy._gives_codes(name, codes)

                t.assertIs(ret, expected)


class LabelBesideTests(TestCase):
    """Unit tests for video_library.tidy._label_beside."""

    def test__label_beside(t) -> None:
        for label, name, titles, expected in (
            ('the label of the name', 'X.S01E01.3D.Tab', ('X',), '3d.tab'),
            ('no label of a plain name', 'X.S01E01', ('X',), ''),
            ('no label from a title', '3D.Tab.S01E01', ('3D Tab',), ''),
            (
                'the label after a title',
                '3D.Tab.S01E01.3D.Tab',
                ('3D Tab',),
                '3d.tab',
            ),
            (
                'the label after 2 titles',
                '3D.Tab.S01E01.A.3D.Sbs.3D.Hsbs',
                ('3D Tab', 'A 3D SBS'),
                '3d.hsbs',
            ),
            (
                'the label of a name without the title',
                'X.S01E01.3D.Hsbs',
                ('X', 'A 3D Tab'),
                '3d.hsbs',
            ),
            (
                'no label from a word of a title that the name lacks',
                'X.S01E01.3D.Tab',
                ('X', 'A 3D Tab'),
                '',
            ),
            (
                'no label from a layout word of a title',
                'The.Tab.3D.1080p',
                ('The Tab',),
                '',
            ),
            (
                'the label in brackets',
                'X.S01E01.[3D][HSBS]',
                ('X',),
                '3d.hsbs',
            ),
        ):
            with t.subTest(label):
                ret = tidy._label_beside(f'shows/3d.ou/{name}.mkv', titles)
                t.assertEqual(ret, expected)


class LooseLayoutTests(TestCase):
    """Unit tests for video_library.tidy._loose_layout."""

    def test__loose_layout(t) -> None:
        for label, name, titles, title, other, expected in (
            ('a word alone', 'X.S01E01.SBS.1080p', ('a',), 'X', 'x', 'sbs'),
            (
                'the first of 2 words',
                'X.S01E01.OU.TAB',
                ('a',),
                'X',
                'x',
                'ou',
            ),
            ('a half word', 'X.S01E01.Half-TAB', ('a',), 'X', 'x', 'half.tab'),
            (
                'a word behind a title',
                'Tab.S01E01.Tab',
                ('a',),
                'Tab',
                'x',
                'tab',
            ),
            ('a word of title 1', 'X.The.Tab', ('the.tab', ''), 'X', 'x', ''),
            ('a word of title 2', 'X.The.Tab', ('a', 'The Tab'), 'X', 'x', ''),
            (
                'a word of a title',
                'The.Tab.S01E01',
                ('a',),
                'The Tab',
                'x',
                '',
            ),
            (
                'a word of another title',
                'Ou.Now.S01E01',
                ('a',),
                'X',
                'ou.now',
                '',
            ),
            ('a word of a 3D label', 'X.S01E01.3D.SBS', ('a',), 'X', 'x', ''),
            (
                'a word that gives a label',
                'X.S01E01.HSBS',
                ('a',),
                'X',
                'x',
                '',
            ),
            ('no layout word', 'X.S01E01.Tabs', ('a',), 'X', 'x', ''),
        ):
            with t.subTest(label):
                entry = Mock(
                    spec=['title', 'names'],
                    title=title,
                    names={title.lower().replace(' ', '.'), other},
                )

                ret = tidy._loose_layout(
                    f'shows/3d.ou/{name}.mkv', titles, entry
                )

                t.assertEqual(ret, expected)


class UntitledTests(TestCase):
    """Unit tests for video_library.tidy._untitled."""

    def test__untitled(t) -> None:
        for label, name, titles, expected in (
            ('no title', 'X.S01E01.H-SBS', ('',), 'x.s01e01.h.sbs.mkv'),
            (
                'a title of whole words',
                'Tabs.Tab.3D',
                ('Tab',),
                'tabs.x.3d.mkv',
            ),
            ('a title once', 'Tab.Tab.3D', ('Tab',), 'x.tab.3d.mkv'),
            ('a title with signs', "The.Tab's.3D", ("The Tab's",), 'x.3d.mkv'),
            ('a title with a hyphen', 'A.B.3D', ('A-B',), 'x.3d.mkv'),
        ):
            with t.subTest(label):
                ret = tidy._untitled(f'shows/y/{name}.mkv', titles)
                t.assertEqual(ret, expected)


class WithoutTitleTests(TestCase):
    """Unit tests for video_library.tidy._without_title."""

    def test__without_title(t) -> None:
        for label, words, title, expected in (
            ('the first copy', 'the.tab.3d.tab', 'the.tab', 'x.3d.tab'),
            ('no part of a word', 'tabs.a', 'tab', 'tabs.a'),
            (
                'each layout word of a title in other words',
                'tale.and.tab.3d.tab',
                'tale.tab',
                'tale.and.x.3d.x',
            ),
            ('a half form', 'htab.tale', 'the.htab.tale', 'x.tale'),
            ('no other word', 'tale.3d.sbs', 'the.3d.tale', 'tale.3d.sbs'),
        ):
            with t.subTest(label):
                ret = tidy._without_title(words, title)
                t.assertEqual(ret, expected)


class LibraryWordsTests(TestCase):
    """Unit tests for video_library.tidy._library_words."""

    def test__library_words(t) -> None:
        for name, expected in (
            ('x.s01e01.pilot.one.3d.tab.mkv', 'pilot.one.3d.tab'),
            ('x.y-z.s01e01-e02.a.mkv', 'a'),
            ('x.s01e01.mkv', ''),
            ('X.S01E01.Pilot.mkv', ''),
            ('x.pilot.mkv', ''),
        ):
            with t.subTest(name):
                ret = tidy._library_words(f'shows/x/{name}')
                t.assertEqual(ret, expected)


class HidesLabelTests(TestCase):
    """Unit tests for video_library.tidy._hides_label."""

    def test__hides_label(t) -> None:
        for label, words, titles, hides in (
            ('a show title', 'pilot.3d.tab', ('3D Tab', 'Pilot'), True),
            ('an episode title', 'hand.3d.tab', ('X', '3D Tab'), True),
            ('the old order', 'hand.tab.3d', ('X', 'Tab 3D'), True),
            ('a title of 1 word', 'hand.3d.tab', ('X', '3D'), True),
            ('a hyphen in the show', 'a.3d.tab', ('3D-Tab', 'A'), True),
            ('a hyphen in the episode', 'a.3d.tab', ('X', '3D-Tab'), True),
            ('a longer one', 'the.3d.tab', ('X', 'The 3D-Tab'), False),
            ('the title alone', '3d.tab', ('X', '3D Tab'), False),
            ('the title in the old order', 'tab.3d', ('X', 'Tab 3D'), False),
            ('a longer title', 'the.3d.tab', ('X', 'The 3D Tab'), False),
            ('no label', 'pilot', ('3D Tab', 'Pilot'), False),
            ('other titles', 'hand.3d.tab', ('X', '', 'Pilot'), False),
        ):
            with t.subTest(label):
                path = f'shows/x/x.s01e01.{words}.mkv'

                ret = tidy._hides_label(path, titles)

                t.assertEqual(ret, hides)


class LabelLeadTests(TestCase):
    """Unit tests for video_library.tidy._label_lead."""

    def test__label_lead(t) -> None:
        for words, title, expected in (
            ('a.b.copy1.3d.tab', 'a.b', 'copy1'),
            ('a.b.x.ja.hsbs.3d', 'a.b', 'x.ja'),
            ('a.b.3d.tab', 'a.b', ''),
            ('a.c.copy1.3d.tab', 'a.b', ''),
            ('a.b.copy1', 'a.b', ''),
            ('a.b.3d.sbs.c.3d.tab', 'a.b', ''),
            ('a.copy1.3d.tab', '', ''),
        ):
            with t.subTest(words):
                ret = tidy._label_lead(words, title)
                t.assertEqual(ret, expected)


class HandKeysTests(TestCase):
    """Unit tests for video_library.tidy._hand_keys."""

    def test__hand_keys(t) -> None:
        for words, expected in (
            ('the.first.3d.tab', ('the.first', '3d.tab')),
            ('the.first.hsbs.3d', ('the.first', '3d.hsbs')),
            ('hsbs.3d', ('', '')),
            ('3d.hsbs', ('', '')),
            ('the.3d.tab.3d.hsbs', ('', '')),
            ('the.first', ('', '')),
            ('3d.tab.the.first', ('', '')),
            ('3d.3d.tab', ('', '')),
            ('3d-tab.3d.tab', ('', '')),
        ):
            with t.subTest(words):
                ret = tidy._hand_keys(words)
                t.assertEqual(ret, expected)


class LabelKeyTests(TestCase):
    """Unit tests for video_library.tidy._label_key."""

    def test__label_key(t) -> None:
        for label, name_label, expected in (
            ('a label', '3d.tab', 'label = "3d.tab"\n'),
            ('no label', '', ''),
        ):
            with t.subTest(label):
                ret = tidy._label_key(name_label)
                t.assertEqual(ret, expected)


class RulingTableTests(TestCase):
    """Unit tests for video_library.tidy._ruling_table."""

    @patch(
        f'{SRC}.toml_value',
        autospec=True,
        side_effect=lambda text: f'<{text}>',
    )
    def test_held_extra(t, toml_value: Mock) -> None:
        ret = tidy._ruling_table('<id>', '<path>', 'held-extra', '<option>')

        t.assertEqual(
            ret,
            '[[ruling]]\nid = <<id>>\n'
            'case = <<path>: '
            'a file of extras/ that the rule of the extras cannot place. '
            'The cause is 1 of these: 2 files take 1 name; its name or the '
            'name of its sub folder holds no Latin letter and no digit, or '
            'holds the word sample; its '
            'extension holds a sign outside a-z and 0-9; it is an INFO.yaml; '
            'it is a subtitle or an .nfo file without its video; it '
            'follows a video that has a ruling. '
            'To place the file, act before you apply the plan: take the word '
            'sample out of its path, give 1 of the '
            'files a name with another start or another extension, or put '
            'the video beside the subtitle or the .nfo file. Then run '
            "'inspect scan' and 'tidy' again. "
            'The option keep leaves the file at its path. '
            'When the old INFO.yaml holds an entry of a video with a ruling, '
            'plan can stop. Then give the video and its key there another '
            'name.>\n'
            'options = [<keep>, <remove>]\n'
            'recommendation = <<option>>\n',
        )

    @patch(
        f'{SRC}.toml_value',
        autospec=True,
        side_effect=lambda text: f'<{text}>',
    )
    def test_own_label(t, toml_value: Mock) -> None:
        for case, option in (
            (
                'label-title',
                (
                    'keep the name until its rule holds the keys of the show '
                    'rule, a title and the label by hand. Each of 2 or more '
                    '3D copies of an episode in 1 layout needs a label of its '
                    'own, such as copy1.3d.hsbs'
                ),
            ),
            (
                'label-part',
                (
                    'keep the name until its rule holds the keys of the show '
                    'rule, a show without a 3D part, a title without the word '
                    '3D that does not start with 1 digit from 1 to 9 (and no '
                    'second digit), and the label by hand. Each of 2 or more '
                    '3D copies of an episode in 1 layout needs a label of its '
                    'own, such as copy1.3d.hsbs'
                ),
            ),
            (
                'label-form',
                (
                    'keep the name until its rule holds the keys of the show '
                    'rule, the title of the cache and the label by hand, such '
                    'as 3d.hsbs. Each of 2 or more 3D copies of an episode in '
                    '1 layout needs a label of its own, such as copy1.3d.hsbs'
                ),
            ),
        ):
            with t.subTest(case):
                ret = tidy._ruling_table('<id>', '<path>', case, '<option>')
                t.assertIn(f'options = [<{option}>, <remove>]\n', ret)

    @patch(
        f'{SRC}.toml_value',
        autospec=True,
        side_effect=lambda text: f'<{text}>',
    )
    def test_held(t, toml_value: Mock) -> None:
        for case in (
            'label-title',
            'label-part',
            'label-twice',
            'label-form',
            'sub-episode',
        ):
            with t.subTest(case):
                ret = tidy._ruling_table('<id>', '<path>', case, '<option>')
                t.assertIn(
                    '. In a folder that gets a new name, the video stays in '
                    'the old folder until its rule holds the keys that the '
                    'first option names. Each file that follows the video ',
                    ret,
                )

    @patch(
        f'{SRC}.toml_value',
        autospec=True,
        side_effect=lambda text: f'<{text}>',
    )
    def test_film_file(t, toml_value: Mock) -> None:
        for case, text in (
            ('picture', 'a folder picture that the film leaves behind'),
            ('extra', 'a file below extras/ that no rule places'),
            ('film-file', 'a file of a kind that plan does not place'),
            (
                'film-orphan',
                'a file of a film without a video of its stem in its folder',
            ),
        ):
            with t.subTest(case):
                ret = tidy._ruling_table('<id>', '<path>', case, '<option>')

                t.assertEqual(
                    ret,
                    '[[ruling]]\nid = <<id>>\n'
                    f'case = <<path>: {text}. Until a rule settles the case, '
                    'the plan rows move this file under _removed/.>\n'
                    'options = [<remove it>, '
                    '<place it by a hand row in the folder of the film>]\n'
                    'recommendation = <<option>>\n',
                )

    @patch(
        f'{SRC}.toml_value',
        autospec=True,
        side_effect=lambda text: f'<{text}>',
    )
    def test_two_codes(t, toml_value: Mock) -> None:
        ret = tidy._ruling_table('<id>', '<path>', 'two-codes', '<option>')

        t.assertEqual(
            ret,
            '[[ruling]]\nid = <<id>>\n'
            'case = <<path>: a video of 2 or more episodes. Until a rule '
            'settles the case, the plan rows hold the title of the first '
            'episode, or the title of the old name when the cache lacks that '
            'episode, and a new name without such a title ends at its '
            'code or codes.>\n'
            'options = [<the title of the first episode>, <another title>]\n'
            'recommendation = <<option>>\n',
        )


class ImageKeyTests(TestCase):
    """Unit tests for video_library.tidy._image_key."""

    def test_path(t) -> None:
        for path, key in (
            ('x/A.b.JPG', 'x/a.b'),
            ('x/A.png', 'x/a'),
            ('x/a.pdf', ''),
        ):
            with t.subTest(path):
                ret = tidy._image_key(path)
                t.assertEqual(ret, key)


class SiblingTests(TestCase):
    """Unit tests for video_library.tidy._sibling."""

    def test__sibling(t) -> None:
        for label, path, sibling in (
            ('takes the folder of the entry', 'shows/X', 'shows/x'),
            ('takes an entry at the top of the scan', 'X', 'x'),
        ):
            with t.subTest(label):
                ret = tidy._sibling(path, 'x')
                t.assertEqual(ret, sibling)


class CasePartTests(TestCase):
    """Unit tests for video_library.tidy._case_part."""

    def test__case_part(t) -> None:
        for label, old, new, part in (
            (
                'takes a video name',
                'shows/x/A.mkv',
                'shows/x/a.mkv',
                ('shows/x/A.mkv', 'a.mkv'),
            ),
            (
                'takes the first folder of another case',
                'shows/x/S01/A.mkv',
                'shows/x/s01/a.mkv',
                ('shows/x/S01', 's01'),
            ),
        ):
            with t.subTest(label):
                ret = tidy._case_part(old, new)

                t.assertEqual(ret, part)
