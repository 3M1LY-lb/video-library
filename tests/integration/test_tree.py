from collections import Counter
from pathlib import Path
from unittest import TestCase

from video_library.check import PlanCheck
from video_library.files import TextCopies
from video_library.listing import Listing
from video_library.records import page
from video_library.tree import Holdings, LibraryTree

CASES = Path(__file__).parents[1] / 'oracle' / 'cases'
# The cases whose text copy of an INFO.yaml does not read.
UNREADABLE = {
    'film-keys-rule-over-long-old',
    'stop-film-keys-long-show',
    'stop-held-titles-other-value',
    'stop-held-titles-two-lines',
    'stop-replaced-info-bad-line',
    'stop-replaced-info-long-line',
}
# The kind of each node of selected cases, which together hold each kind.
KINDS = {
    'film-collection-extras-flip': {
        'movies/c': 'unknown',
        'movies/c/extras': 'unknown',
    },
    'film-collection-extras-new': {
        'movies/c': 'collection',
        'movies/c/f.2001': 'collection-film',
        'movies/c/f.2001/extras': 'film-extras',
    },
    'film-kept-extras-new-extra': {
        'movies/c': 'collection',
        'movies/c/extras': 'collection-extras',
    },
    'film-kept-extras-new-film': {
        'movies/c': 'collection',
        'movies/c/extras': 'collection-extras',
    },
    'film-kept-extras-new-film-and-extra': {
        'movies/c': 'collection',
        'movies/c/extras': 'collection-extras',
    },
    'film-kept-extras-non-video': {
        'movies/c': 'collection',
        'movies/c/extras': 'collection-extras',
    },
    'hand-collection-extras': {
        'movies/extras': 'unknown',
        'movies/extras/g.2002': 'unknown',
    },
    'hand-collection-moved-extra': {
        'movies/c': 'collection',
        'movies/c/1.a.2001': 'collection-film',
    },
    'hand-film-subfolder-video': {
        'movies/f.2001': 'film',
        'movies/f.2001/sub': 'film-sub',
    },
    'hand-removed-folder-listed': {
        'shows/x': 'show',
        'shows/x/extras': 'show-extras',
    },
    'hand-row-removed-bare': {
        'shows/x': 'show',
        'shows/x/s01': 'season',
    },
    'hand-show-extras': {
        'shows/x': 'show',
        'shows/x/extras': 'show-extras',
    },
    'hand-show-extras-two-widths': {
        'shows/x': 'show',
        'shows/x/extras': 'show-extras',
    },
    'hand-single-film-extras': {
        'movies/f.2001': 'film',
        'movies/f.2001/extras': 'film-extras',
    },
    'show-kept-extra-with-code': {
        'shows/x': 'show',
        'shows/x/extras': 'show-extras',
        'shows/x/s01': 'season',
    },
}


def listing_of(case: str) -> Listing:
    """Return the listing of an oracle case."""
    return Listing((CASES / case / 'listing.tsv').read_text().splitlines())


def below_side(folder: str) -> bool:
    """Return whether a folder lies below `shows/` or `movies/`."""
    return folder.split('/')[0] in ('shows', 'movies') and '/' in folder


def side_paths(listing: Listing) -> Counter[str]:
    """Return the listed paths that a folder below a side folder holds."""
    return Counter([
        *(path for path in listing.folders if below_side(path)),
        *(
            listed.path
            for listed in listing.files
                if below_side(listed.path.rpartition('/')[0])
        ),
    ])  # fmt: skip


def held_paths(library_tree: LibraryTree) -> Counter[str]:
    """Return the paths that the nodes of a tree hold: each node, each video
    of a copy, each follower of a copy, and each other file."""
    held = Counter(list(library_tree.folders))
    for folder in library_tree.folders.values():
        for copy in folder.copies:
            held.update([copy.video.path, *(f.path for f in copy.followers)])
        held.update(listed.path for listed in folder.files)
    return held


def walked(library_tree: LibraryTree) -> list[str]:
    """Return the path of each node that a walk from the nodes directly
    below `shows/` and `movies/` reaches."""
    folders = [*library_tree.tops('shows'), *library_tree.tops('movies')]
    paths: list[str] = []
    while folders:
        folder = folders.pop()
        paths.append(folder.path)
        folders.extend(folder.folders)
    return paths


class LibraryTreeTests(TestCase):
    """Integration tests for video_library.tree.LibraryTree over the
    listings of the oracle cases."""

    def test_folders(t) -> None:
        for case in sorted(CASES.iterdir()):
            with t.subTest(case.name):
                listing = listing_of(case.name)
                expected = side_paths(listing)

                library_tree = LibraryTree(listing)

                ret = held_paths(library_tree)

                t.assertEqual({p: ret[p] for p in expected}, dict(expected))
                t.assertCountEqual(walked(library_tree), library_tree.folders)

    def test_outside(t) -> None:
        for case in sorted(CASES.iterdir()):
            with t.subTest(case.name):
                listing = listing_of(case.name)
                others = Counter(
                    [
                        *listing.folders,
                        *(listed.path for listed in listing.files),
                    ]
                ) - side_paths(listing)

                ret = LibraryTree(listing).outside

                t.assertEqual(Counter(ret), others)

    def test_collections(t) -> None:
        for case in sorted(CASES.iterdir()):
            with t.subTest(case.name):
                listing = listing_of(case.name)
                checked = PlanCheck(listing, [], case)._listed_collections

                ret = LibraryTree(listing).collections

                t.assertEqual(
                    checked - {f'movies/{name}' for name in ret}, set()
                )


class FolderTests(TestCase):
    """Integration tests for video_library.tree.Folder over the listings
    of the oracle cases."""

    def test_records(t) -> None:
        listing = Listing(
            [f'f\t1\tmovies/f/f.{number:04}.mkv' for number in range(5000)]
        )
        records = LibraryTree(listing).node('movies/f').records
        joined: list[list[str]] = []
        part = page(records, 0)
        while part[-1][0] == 'more':
            joined.extend(part[:-1])
            part = page(records, int(part[-1][2].removeprefix('skip=')))

        joined.extend(part)

        t.assertEqual(len(records), 5002)
        t.assertEqual(joined, records)

    def test__info(t) -> None:
        for case in sorted(CASES.iterdir()):
            with t.subTest(case.name):
                listing = listing_of(case.name)
                texts = case / 'texts'
                state = 'unreadable' if case.name in UNREADABLE else 'read'
                expected = {
                    listed.path: (
                        state if (texts / listed.path).is_file() else 'absent'
                    )
                    for listed in listing.files
                        if listed.path.endswith('/INFO.yaml')
                        and below_side(listed.path.rpartition('/')[0])
                }  # fmt: skip
                library_tree = LibraryTree(listing, TextCopies(texts).read)

                ret = {
                    folder._info._path: folder._info._state
                    for folder in library_tree.folders.values()
                        if folder._info
                }  # fmt: skip

                t.assertEqual(ret, expected)

    def test_kind(t) -> None:
        for case, kinds in KINDS.items():
            with t.subTest(case):
                library_tree = LibraryTree(listing_of(case))

                ret = {p: f.kind for p, f in library_tree.folders.items()}

                t.assertEqual(ret, kinds)


class HoldingsTests(TestCase):
    """Integration tests for video_library.tree.Holdings."""

    def test_records(t) -> None:
        for label, folder, expected in (
            (
                'a film of a collection in another form',
                'movies/c/010.0 Title X (2001)',
                ('match', 'side=movies'),
            ),
            (
                'a folder below a show in another form',
                'shows/x/s00.Title X (2001)',
                ('candidate', 'side=shows'),
            ),
        ):
            with t.subTest(label):
                library_tree = LibraryTree(Listing([f'f\t1\t{folder}/x.mkv']))
                holdings = Holdings(
                    library_tree, 'movies', 'Title X', 2001, 'listing.tsv'
                )

                ret = [tuple(record[:3]) for record in holdings.records]

                t.assertEqual(ret, [(*expected, f'path={folder}')])
