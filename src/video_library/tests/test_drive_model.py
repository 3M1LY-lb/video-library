from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, create_autospec, sentinel

from video_library import drive_model

STEP = drive_model.MoveFile('old/moved.mkv', 'new/moved.mkv', 4)
BACK = drive_model.MoveFile(
    'new/moved.mkv', 'old/moved.mkv', 4, undoes=sentinel.row
)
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
        t.drive.entry.side_effect = {'new': FOLDER}.get
        back_below = {'gone/back.mkv': 'old/back.mkv'}
        made = {'gone': FOLDER, 'gone/below': FOLDER}
        for name, folder, freed, filled, model_made, expected in (
            ('names an entry that no step moves out', 'new',
             {'new/moved.mkv'}, {}, {}, ['kept.txt']),
            ('names nothing once each entry is freed', 'new',
             {'new/kept.txt', 'new/moved.mkv'}, {}, {}, []),
            ('names the entries of a folder that only the model holds',
             'gone', set(), back_below, made, ['back.mkv', 'below']),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled
                t.drive_model._made = model_made

                ret = t.drive_model.names(folder)

                t.assertEqual(ret, expected)

    def test_content(t) -> None:
        t.drive_model._filled = {'shows/x/a.mkv': 'New/a.mkv'}
        t.drive.content.side_effect = lambda path, most: (path, most)

        ret = t.drive_model.content('shows/x/a.mkv', 5)

        t.assertEqual(ret, ('New/a.mkv', 5))

    def test_take(t) -> None:
        t.drive.entry.side_effect = {'old': FOLDER}.get
        new_file = FILE._replace(size=0)
        made_folder = {'new': FOLDER}
        moved = {'new/moved.mkv': 'old/moved.mkv'}
        moved_back = {'old/moved.mkv': 'new/moved.mkv'}
        create = drive_model.CreateFile('new/INFO.yaml', Path('preview'))
        make = drive_model.MakeFolder('new/below')
        make_again = drive_model.MakeFolder('old/below', undoes=sentinel.row)
        there = drive_model.MakeFolder('old', undoes=sentinel.row)
        below_gone = drive_model.MakeFolder('gone/below', undoes=sentinel.row)
        back_to_gone = drive_model.MoveFile(
            'new/moved.mkv', 'gone/moved.mkv', 4, undoes=sentinel.row
        )
        removal = Mock(spec=['path'], path='old/below')
        for name, step, freed, filled, expected in (
            ('a move fills its new path and frees its old path', STEP, set(),
             {}, ({'old/moved.mkv'}, moved, made_folder)),
            ('a move fills a freed new path again', STEP, {'new/moved.mkv'},
             {}, ({'old/moved.mkv'}, moved, made_folder)),
            ('a second move takes the file of the first', STEP, set(),
             {'old/moved.mkv': 'first.mkv'},
             ({'old/moved.mkv'},
              {'old/moved.mkv': 'first.mkv', 'new/moved.mkv': 'first.mkv'},
              made_folder)),
            ('a move back fills a freed old path again, without a folder',
             BACK, {'old/moved.mkv'}, {},
             ({'new/moved.mkv'}, moved_back, {})),
            ('a new file fills a freed new path', create, {'new/INFO.yaml'},
             {}, (set(), {}, {**made_folder, 'new/INFO.yaml': new_file})),
            ('a new folder', make, set(), {},
             (set(), {}, {'new/below': FOLDER})),
            ('a move back makes the missing folder of its old path',
             back_to_gone, set(), {},
             ({'new/moved.mkv'}, {'gone/moved.mkv': 'new/moved.mkv'},
              {'gone': FOLDER})),
            ('a removed folder that comes back', make_again, {'old/below'},
             {}, (set(), {}, {'old/below': FOLDER})),
            ('a removed folder that comes back below a missing folder',
             below_gone, set(), {},
             (set(), {}, {'gone': FOLDER, 'gone/below': FOLDER})),
            ('a removed folder that is there changes nothing', there, set(),
             {}, (set(), {}, {})),
            ('a removal frees its path', removal, set(), {},
             ({'old/below'}, {}, {})),
        ):  # fmt: skip
            with t.subTest(name):
                t.drive_model._freed = freed
                t.drive_model._filled = filled
                t.drive_model._made = {}

                t.drive_model.take(step)

                ret = (
                    t.drive_model._freed,
                    t.drive_model._filled,
                    t.drive_model._made,
                )
                t.assertEqual(ret, expected)
