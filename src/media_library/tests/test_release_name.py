from unittest import TestCase

from media_library.release_name import ReleaseName


class ReleaseNameTests(TestCase):
    """Unit tests for media_library.release_name.ReleaseName."""

    def setUp(t) -> None:
        t.release_name = ReleaseName('Show.S01E01.1080p.WEB-DL.x264-GRP.mkv')

    def test_season(t) -> None:
        for name, expected in (
            ('Show.Name.S02E05.Title.1080p.WEB-DL.x264-GRP.mkv', 2),
            ('Show Name - S01 E03 - Title (1080p - NF Web-DL).mp4', 1),
            ('Show Name - 2x07 - Title   [Group].mkv', 2),
            ('[Grp] Show Name - 12 - Title [ABCDEF12].mkv', None),
            ('Film.Title.2001.1080p.BluRay.x264-GRP.mkv', None),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.season
                t.assertEqual(ret, expected)

    def test_episode(t) -> None:
        for name, expected in (
            ('Show.Name.S02E05.Title.1080p.WEB-DL.x264-GRP.mkv', 5),
            ('Show Name - S01 E03 - Title (1080p - NF Web-DL).mp4', 3),
            ('Show Name - 2x07 - Title   [Group].mkv', 7),
            ('[Grp] Show Name - 12 - Title [ABCDEF12].mkv', 12),
            ('[Grp]Show Name_-_04_(Dual Audio_10bit_BD1080p_x265).mkv', 4),
            ('Show Name Extra - 3 [ABCDEF12].mkv', 3),
            ('Film.Title.2001.1080p.BluRay.x264-GRP.mkv', None),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.episode
                t.assertEqual(ret, expected)

    def test_title(t) -> None:
        for name, expected in (
            ('Show.Name.S02E05.Some.Title.1080p.WEB-DL.x264-GRP.mkv',
             'some.title'),
            ('Show.Name.S02E05.1080p.WEB-DL.x264-GRP.mkv', ''),
            ('Show.Name.S02E05.iNTERNAL.1080p.WEB.h264-GRP.mkv', ''),
            ('Show - S01 E03 - Title, Parts 1-3 (1080p - NF Web-DL).mp4',
             'title.parts.1-3'),
            ('Show Name_ Sub_S01E05__A&B_- Show Name_ Sub.mp4', 'a.b'),
            ('Show Name S01E03- Two Words [ABCDEF12].mkv', 'two.words'),
            ('Show 2020 S01E02 Mr Name 2160p DSNP WEB-DL DDP5 1 H 265-G.mkv',
             'mr.name'),
            ('[Grp] Show - 06 - Don\'t Stop [ABCDEF12].mkv', 'dont.stop'),
            ('Show - 2x07 - New Words   [Group].mkv', 'new.words'),
            ('Film.Title.2001.1080p.BluRay.x264-GRP.mkv', ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.title
                t.assertEqual(ret, expected)

    def test_crc32(t) -> None:
        for name, expected in (
            ('[Grp] Show - 01 - Title [abcdef12].mkv', 'ABCDEF12'),
            ('Show.S01E01.x264-GRP.[0A1B2C3D].mkv', '0A1B2C3D'),
            ('Show.S01E01.x264-GRP.mkv', ''),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.crc32
                t.assertEqual(ret, expected)
