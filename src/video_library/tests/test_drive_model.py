from unittest import TestCase
from unittest.mock import create_autospec

from video_library import drive_model
from video_library.drive_model import Row

KEEP = Row('keep', 'shows/x/k.mkv', 'shows/x/k.mkv', '')
MOVE = Row('move', 'old/moved.mkv', 'new/moved.mkv', '')
MADE = Row('mkdir', '', 'new', '')
CREATED = Row('create', '', 'new/INFO.yaml', '')
MADE_AGAIN = Row('rmdir', 'old', '', '')
FILE = drive_model.DriveEntry(
    is_file=True, is_folder=False, size=4, other_device=False
)
FOLDER = drive_model.DriveEntry(
    is_file=False, is_folder=True, size=0, other_device=False
)


class DriveModelTests(TestCase):
    """Unit tests for video_library.drive_model.DriveModel."""

    def setUp(t) -> None:
        t.drive = create_autospec(drive_model.Drive, instance=True)
        t.drive_model = drive_model.DriveModel(t.drive)

    def test_scratch_refusal(t) -> None:
        t.drive.scratch_refusal.return_value = 'scratch refusal'
        t.drive_model._freed = {'new/freed'}
        for name, path, expected in (
            ('passes a path that the model frees', 'new/freed', ''),
            ('takes the refusal of the drive', 'new/scratch',
             'scratch refusal'),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.drive_model.scratch_refusal(path)
                t.assertEqual(ret, expected)

    def test_entry(t) -> None:
        t.drive.entry.side_effect = {'new/moved.mkv': FILE}.get
        for name, path, freed, filled, made, expected in (
            ('reads an untouched path on the drive', 'new/moved.mkv', set(),
             {}, {}, FILE),
            ('reads a freed path as missing', 'new/moved.mkv',
             {'new/moved.mkv'}, {}, {}, None),
            ('reads a filled path at the drive path of its file',
             'old/moved.mkv', set(), {'old/moved.mkv': 'new/moved.mkv'}, {},
             FILE),
            ('reads a made folder in the model', 'new', set(), {},
             {'new': FOLDER}, FOLDER),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled
                t.drive_model._made = made

                ret = t.drive_model.entry(path)

                t.assertEqual(ret, expected)

    def test_names(t) -> None:
        t.drive.names.side_effect = {'new': ['kept.txt', 'moved.mkv']}.get
        for name, freed, expected in (
            ('names an entry that no step moves out', {'new/moved.mkv'},
             ['kept.txt']),
            ('names nothing once each entry is freed',
             {'new/kept.txt', 'new/moved.mkv'}, []),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed

                ret = t.drive_model.names('new')

                t.assertEqual(ret, expected)

    def test_content(t) -> None:
        t.drive_model._filled = {'shows/x/a.mkv': 'New/a.mkv'}
        t.drive.content.side_effect = lambda path, most: (path, most)

        ret = t.drive_model.content('shows/x/a.mkv', 5)

        t.assertEqual(ret, ('New/a.mkv', 5))

    def test_take(t) -> None:
        new_file = FILE._replace(size=0)
        for name, row, freed, filled, expected in (
            ('a move fills its new path and frees its old path', MOVE, set(),
             {},
             ({'old/moved.mkv'}, {'new/moved.mkv': 'old/moved.mkv'},
              {'new': FOLDER})),
            ('a move fills a freed new path again', MOVE, {'new/moved.mkv'},
             {},
             ({'old/moved.mkv'}, {'new/moved.mkv': 'old/moved.mkv'},
              {'new': FOLDER})),
            ('a second move takes the file of the first', MOVE, set(),
             {'old/moved.mkv': 'first.mkv'},
             ({'old/moved.mkv'},
              {'old/moved.mkv': 'first.mkv', 'new/moved.mkv': 'first.mkv'},
              {'new': FOLDER})),
            ('a new file fills a freed new path', CREATED,
             {'new/INFO.yaml'}, {},
             (set(), {}, {'new': FOLDER, 'new/INFO.yaml': new_file})),
            ('a removed folder frees its path', MADE_AGAIN, set(), {},
             ({'old'}, {}, {})),
            ('a keep row changes nothing', KEEP, set(), {}, (set(), {}, {})),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled
                t.drive_model._made = {}

                t.drive_model.take(row)

                ret = (
                    t.drive_model._freed,
                    t.drive_model._filled,
                    t.drive_model._made,
                )
                t.assertEqual(ret, expected)
                t.assertEqual(t.drive.mock_calls, [])

    def test_reverse(t) -> None:
        for name, row, freed, filled, expected in (
            ('a move back fills the old path with the file of the new path',
             MOVE, set(), {},
             ({'new/moved.mkv'}, {'old/moved.mkv': 'new/moved.mkv'})),
            ('a move back fills a freed old path again', MOVE,
             {'old/moved.mkv'}, {},
             ({'new/moved.mkv'}, {'old/moved.mkv': 'new/moved.mkv'})),
            ('a second move back takes the file of the first', MOVE, set(),
             {'new/moved.mkv': 'first.mkv'},
             ({'new/moved.mkv'},
              {'new/moved.mkv': 'first.mkv',
               'old/moved.mkv': 'first.mkv'})),
            ('a removed folder frees its path', MADE, set(), {},
             ({'new'}, {})),
            ('a removed file frees its path', CREATED, set(), {},
             ({'new/INFO.yaml'}, {})),
            ('a folder made again changes nothing', MADE_AGAIN, set(), {},
             (set(), {})),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled

                t.drive_model.reverse(row)

                ret = (t.drive_model._freed, t.drive_model._filled)
                t.assertEqual(ret, expected)
                t.assertEqual(t.drive.mock_calls, [])
