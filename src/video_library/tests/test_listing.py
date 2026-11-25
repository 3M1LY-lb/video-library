from unittest import TestCase

from video_library.listing import ListedFile, Listing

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

    def test__rows(t) -> None:
        with t.subTest('splits each line at its tabs'):
            ret = t.listing._rows
            t.assertEqual(
                ret, [('d', 4096, ''), ('f', 12, 'folder/file one.mkv')]
            )

        with t.subTest('raises ValueError on a line of another kind'):
            t.listing._text = 'x\t1\tname\n'
            t.listing.__dict__.pop('_rows', None)
            with t.assertRaises(ValueError) as caught:
                t.listing._rows
            t.assertEqual(str(caught.exception), "bad listing line: 'x'")
