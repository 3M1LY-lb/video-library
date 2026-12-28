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
        t.listing = Listing(['d\t4096\t', 'f\t12\tfolder/file one.mkv'])

    def test_files(t) -> None:
        t.listing.rows = ROWS

        ret = t.listing.files

        t.assertEqual(
            ret,
            [
                ListedFile('folder/file one.mkv', 12),
                ListedFile('root file.txt', 0),
            ],
        )

    def test_folders(t) -> None:
        t.listing.rows = ROWS
        ret = t.listing.folders
        t.assertEqual(ret, ['folder', 'folder/inner'])

    @patch(f'{SRC}.path_problem', autospec=True, return_value='')
    def test_rows(t, path_problem: Mock) -> None:
        with t.subTest('splits each line at its tabs'):
            ret = t.listing.rows
            t.assertEqual(
                ret, [('d', 4096, ''), ('f', 12, 'folder/file one.mkv')]
            )

        for name, line, message in (
            ('an empty line', '',
             ('bad --listing line 2: 1 of 3 fields; '
              'kind, size and path, separated by tabs')),
            ('a line without a tab', 'f 1 name',
             ('bad --listing line 2: 1 of 3 fields; '
              'kind, size and path, separated by tabs')),
            ('a line with one tab', 'f\t1 name',
             ('bad --listing line 2: 2 of 3 fields; '
              'kind, size and path, separated by tabs')),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on a line of fewer than 3 fields',
                line=name,
            ):
                path_problem.reset_mock()
                t.listing._lines = ['d\t4096\t', line]
                t.listing.__dict__.pop('rows', None)

                with t.assertRaises(ValueError) as caught:
                    t.listing.rows

                t.assertEqual(str(caught.exception), message)

        with t.subTest('raises ValueError on a line of another kind'):
            path_problem.reset_mock()
            t.listing._lines = ["x'\t1\tname"]
            t.listing.__dict__.pop('rows', None)
            with t.assertRaises(ValueError) as caught:
                t.listing.rows
            t.assertEqual(str(caught.exception), "bad listing line: 'x\\''")

        with t.subTest('raises ValueError on a path that the tool refuses'):
            path_problem.reset_mock()
            path_problem.return_value = '<problem>'
            t.listing._lines = ['f\t1\trefused']
            t.listing.__dict__.pop('rows', None)

            with t.assertRaises(ValueError) as caught:
                t.listing.rows

            t.assertEqual(str(caught.exception), 'listing <problem>')
            path_problem.assert_called_once_with('refused')

        for name, size, message in (
            ('a size with a letter', '1k',
             "bad --listing line 2: size '1k'; a whole number of bytes"),
            ('a size with a dot', '1.5',
             "bad --listing line 2: size '1.5'; a whole number of bytes"),
            ('an empty size', '',
             "bad --listing line 2: size ''; a whole number of bytes"),
            ('a size with a backslash', '1\\k',
             "bad --listing line 2: size '1\\\\k'; a whole number of bytes"),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on a size that is not a number', size=name
            ):
                path_problem.reset_mock()
                path_problem.return_value = ''
                t.listing._lines = ['d\t4096\t', f'f\t{size}\tname']
                t.listing.__dict__.pop('rows', None)

                with t.assertRaises(ValueError) as caught:
                    t.listing.rows

                t.assertEqual(str(caught.exception), message)

        with t.subTest('raises ValueError on a size below 0'):
            t.listing._lines = ['d\t4096\t', 'f\t-1\tname']
            t.listing.__dict__.pop('rows', None)

            with t.assertRaises(ValueError) as caught:
                t.listing.rows

            t.assertEqual(
                str(caught.exception),
                "bad --listing line 2: size '-1'; a whole number of bytes, 0 "
                'or more',
            )


class PathProblemTests(TestCase):
    """Unit tests for video_library.listing.path_problem."""

    @patch(
        f'{SRC}.quoted_if_needed',
        autospec=True,
        side_effect=lambda path, cut: f'<{path}>',
    )
    def test_path_problem(t, quoted_if_needed: Mock) -> None:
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
            ('refuses U+FFFE', 'a\ufffeb',
             ('path holds U+FFFE or U+FFFF; give the file or the folder '
              'another name: <a\ufffeb>')),
            ('refuses U+FFFF', 'a\uffffb/c',
             ('path holds U+FFFE or U+FFFF; give the file or the folder '
              'another name: <a\uffffb/c>')),
        ):  # fmt: skip
            with t.subTest(name):
                quoted_if_needed.reset_mock()
                ret = path_problem(path)
                t.assertEqual(ret, expected)

        with t.subTest('cuts the path'):
            quoted_if_needed.reset_mock()

            ret = path_problem('/ab', 2)

            t.assertEqual(ret, 'path is absolute: </ab>')
            quoted_if_needed.assert_called_once_with('/ab', 2)
