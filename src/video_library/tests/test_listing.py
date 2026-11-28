from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.listing import ListedFile, Listing, path_problem

SRC = 'video_library.listing'
ROWS = [
    ('d', 4096, ''),
    ('d', 4096, 'folder'),
    ('f', 12, 'folder/file one.mkv'),
    ('d', 4096, 'folder/inner'),
    ('f', 0, 'root file.txt'),
]


class ListingTests(TestCase):
    """Unit tests for video_library.listing.Listing."""

    def setUp(t) -> None:
        t.listing = Listing('d\t4096\t\nf\t12\tfolder/file one.mkv\n')

    def test_files(t) -> None:
        t.listing._rows = ROWS

        ret = t.listing.files

        t.assertEqual(
            ret,
            [
                ListedFile('folder/file one.mkv', 12),
                ListedFile('root file.txt', 0),
            ],
        )

    def test_folders(t) -> None:
        t.listing._rows = ROWS
        ret = t.listing.folders
        t.assertEqual(ret, ['folder', 'folder/inner'])

    @patch(f'{SRC}.path_problem', autospec=True, return_value='')
    def test__rows(t, path_problem: Mock) -> None:
        with t.subTest('splits each line at its tabs'):
            ret = t.listing._rows
            t.assertEqual(
                ret, [('d', 4096, ''), ('f', 12, 'folder/file one.mkv')]
            )

        with t.subTest('raises ValueError on a line of another kind'):
            path_problem.reset_mock()
            t.listing._text = 'x\t1\tname\n'
            t.listing.__dict__.pop('_rows', None)
            with t.assertRaises(ValueError) as caught:
                t.listing._rows
            t.assertEqual(str(caught.exception), "bad listing line: 'x'")

        with t.subTest('raises ValueError on a path that the tool refuses'):
            path_problem.reset_mock()
            path_problem.return_value = '<problem>'
            t.listing._text = 'f\t1\trefused\n'
            t.listing.__dict__.pop('_rows', None)

            with t.assertRaises(ValueError) as caught:
                t.listing._rows

            t.assertEqual(str(caught.exception), 'listing <problem>')
            path_problem.assert_called_once_with('refused')

    def test__lines(t) -> None:
        with t.subTest('splits the text at each line feed only'):
            t.listing._text = 'f\t1\ta\x85b\x0bc\x1cd\u2028e\r\nd\t0\t\n'
            ret = t.listing._lines
            t.assertEqual(ret, ['f\t1\ta\x85b\x0bc\x1cd\u2028e\r', 'd\t0\t'])

        with t.subTest('reads a last line without a line feed'):
            t.listing._text = 'd\t0\t\nf\t1\ta'
            ret = t.listing._lines
            t.assertEqual(ret, ['d\t0\t', 'f\t1\ta'])


class PathProblemTests(TestCase):
    """Unit tests for video_library.listing.path_problem."""

    @patch(
        f'{SRC}.escaped', autospec=True, side_effect=lambda path: f'<{path}>'
    )
    def test_path_problem(t, escaped: Mock) -> None:
        for name, path, expected in (
            ('accepts the root', '', ''),
            ('accepts a plain path', 'a b/c.mkv', ''),
            ('accepts a name that starts with dots', '.actors/..x.jpg', ''),
            ('accepts dots inside a name', 'a..b/c.', ''),
            ('refuses an absolute path', '/a', 'path is absolute: </a>'),
            ('refuses a . part', 'a/./b',
             'path has a . or .. part: <a/./b>'),
            ('refuses a lone .', '.', 'path has a . or .. part: <.>'),
            ('refuses a .. part', '../a', 'path has a . or .. part: <../a>'),
            ('refuses an empty part', 'a//b',
             'path has an empty part: <a//b>'),
            ('refuses a trailing slash', 'a/b/',
             'path has an empty part: <a/b/>'),
            ('refuses a control character', 'a\x1bb\u202ec',
             'path holds a control character: <a\x1bb\u202ec>'),
            ('refuses a line separator', 'a\u2028b',
             'path holds a control character: <a\u2028b>'),
        ):  # fmt: skip
            with t.subTest(name):
                escaped.reset_mock()
                ret = path_problem(path)
                t.assertEqual(ret, expected)
