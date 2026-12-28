from unittest import TestCase
from unittest.mock import Mock

from video_library import video_scope
from video_library.video_scope import VideoScope


def listed(path: str) -> video_scope.ListedFile:
    """Return a listed file."""
    return video_scope.ListedFile(path, 5)


class VideoScopeTests(TestCase):
    """Unit tests for video_library.video_scope.VideoScope."""

    def setUp(t) -> None:
        t.listing = Mock(spec=['files', 'folders'])
        t.video_scope = VideoScope(t.listing, 'word', [])

    def test_videos(t) -> None:
        t.video_scope._listed = [
            listed('shows/x/a.mkv'), listed('movies/b.ts'),
        ]  # fmt: skip
        for label, starts, paths in (
            ('each listed video', (), ['shows/x/a.mkv', 'movies/b.ts']),
            ('the videos below a folder', ('shows/x/',), ['shows/x/a.mkv']),
        ):
            with t.subTest(label):
                t.video_scope.__dict__.pop('videos', None)
                t.video_scope._starts = starts

                ret = t.video_scope.videos

                t.assertEqual([video.path for video in ret], paths)
        with t.subTest('stops at an unlisted folder without a listed video'):
            for name in ('videos', '_starts'):
                del t.video_scope.__dict__[name]
            t.video_scope._listed = []
            t.video_scope._folders = ['shows/y']
            t.listing.folders = []

            with t.assertRaisesRegex(ValueError, '^no listed folder '):
                _ = t.video_scope.videos

    def test__starts(t) -> None:
        t.listing.folders = ['shows', 'shows/x']
        with t.subTest('gives the start of a path below each folder'):
            t.video_scope._folders = ['shows/x/', 'shows']
            ret = t.video_scope._starts
            t.assertEqual(ret, ('shows/x/', 'shows/'))
        for folder in ('shows/y', '/'):
            with t.subTest('raises ValueError', folder=folder):
                t.video_scope.__dict__.pop('_starts', None)
                t.video_scope._folders = [folder]
                shown = folder.rstrip('/') or "''"

                with t.assertRaises(ValueError) as caught:
                    _ = t.video_scope._starts

                t.assertEqual(
                    str(caught.exception),
                    f'no listed folder {shown}; give --path as the word lists '
                    'it, such as shows/show.x',
                )

    def test__listed(t) -> None:
        video = listed('movies/a.MKV')
        t.listing.files = [
            listed('movies/a.nfo'), video, listed('_removed/b.mkv'),
        ]  # fmt: skip

        ret = t.video_scope._listed

        t.assertEqual(ret, [video])

    def test_listed_cells(t) -> None:
        t.video_scope._listed = [listed('a.mkv'), listed('b.mkv')]
        ret = t.video_scope.listed_cells
        t.assertEqual(ret, {('a.mkv', '5'), ('b.mkv', '5')})
