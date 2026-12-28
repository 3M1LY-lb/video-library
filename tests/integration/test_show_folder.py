"""Integration tests for video_library.show_folder, with a TMDb cache on
disk and the replay of the title that Kodi reads."""

from datetime import UTC, datetime
from unittest import TestCase

from tests.integration.test_show_title import scratch, show
from tests.integration.test_tidy import store
from video_library.show_folder import ShowFolder
from video_library.tmdb import Cache


class ShowFolderTests(TestCase):
    """Integration tests for video_library.show_folder.ShowFolder."""

    def setUp(t) -> None:
        folder = scratch(t) / 'cache'
        for document in (
            show(1001, 'Tale Sample', 2001),
            show(1002, 'Show 3D', 2001),
            show(1003, 'Show X', 2001),
            show(1004, 'Tale Taken', 2011),
            show(1005, 'Tale 2011', None),
            show(1006, 'Show 2049 Nights', 2001),
        ):
            store(folder, document)
        t.cache = Cache(folder, datetime.now(UTC))

    def test_hand_name(t) -> None:
        for label, ident, name, others, expected in (
            ('the word sample', 1001, 'tale.specimen', [], 'tale.specimen'),
            (
                'a name with the year',
                1001,
                'tale.specimen.2001',
                [],
                'tale.specimen.2001',
            ),
            ('another year', 1001, 'tale.specimen.1999', [], ''),
            ('the year word of the title', 1006, 'show.nights.2049', [], ''),
            ('no year word', 1006, 'show.nights', [], 'show.nights'),
            ('a cut title', 1002, 'show', [], 'show'),
            ('a title that Kodi reads whole', 1003, 'show.y', [], ''),
            ('a cut name by hand', 1002, 'show.1080p', [], ''),
            ('a name by hand with sample', 1002, 'show.sample', [], ''),
            ('the name of another show', 1001, 'tale.taken', [], ''),
            (
                'the name of another show with its year',
                1001,
                'tale.taken.2011',
                [],
                '',
            ),
            ('a title with a year word', 1001, 'tale.2011', [], ''),
            ('a title without its year', 1005, 'tale.story', [], 'tale.story'),
            ('the library name without its year', 1005, 'tale.2011', [], ''),
            (
                'such a title with a year by hand',
                1005,
                'tale.2011.2001',
                [],
                'tale.2011.2001',
            ),
            (
                'another show that takes its year',
                1001,
                'tale.taken',
                ['tale.taken.2011'],
                'tale.taken',
            ),
        ):
            with t.subTest(label):
                folder = ShowFolder(name, t.cache)
                entry = t.cache.entry('tv', ident)

                ret = folder.hand_name(
                    entry, others, [f'shows/{name}/{name}.s01e01.mkv']
                )

                t.assertEqual(ret, expected)
