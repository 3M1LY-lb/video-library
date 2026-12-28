from unittest import TestCase
from unittest.mock import Mock, patch

from video_library.release_name import (
    ReleaseName,
    _bracket_spans,
    _bracket_texts,
    _replace_brackets,
)


class ReleaseNameTests(TestCase):
    """Unit tests for video_library.release_name.ReleaseName."""

    def setUp(t) -> None:
        t.release_name = ReleaseName('Show.S01E01.1080p.WEB-DL.x264-GRP.mkv')

    def test_show_names(t) -> None:
        for name, heads in (
            ('Show X S05', ['Show X']),
            ('Show.X.s05-s06.WEB', ['Show.X.s05', 'Show.X']),
            ('Show X (Season 5)', ['Show X']),
            ('Show.X.Seasons.1-5', ['Show.X']),
            ('Show X - S05E01', ['Show X']),
            ('Show X 5x01', ['Show X']),
            ('Show S5 5x01', ['Show S5', 'Show']),
            ('Show (X) S05', ['Show (X)']),
            ('Show X - 05', []),
            ('Show (X)', []),
            ('Show X', []),
            ('Seasons', []),
            ('Class5', []),
            ('S05', []),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.show_names
                t.assertEqual(ret, [name, *heads])

    def test_season(t) -> None:
        for name, expected in (
            ('Show.Name.S02E05.Title.1080p.WEB-DL.x264-GRP.mkv', 2),
            ('Show Name - S01 E03 - Title (1080p - NF Web-DL).mp4', 1),
            ('Show Name - 2x07 - Title   [Group].mkv', 2),
            ('X.S01E1000.Title.mkv', 1),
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
            ('X.S01E01E02.Title.mkv', 1),
            ('X.S01E10000.Title.mkv', None),
            ('X.S01E1000.Title.mkv', 1000),
            ('x.s01e1000e1001e1002.mkv', 1000),
            ('Film.Title.2001.1080p.BluRay.x264-GRP.mkv', None),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.episode
                t.assertEqual(ret, expected)

    def test_episode_count(t) -> None:
        for name, expected in (
            ('X.s01e01-002.Title.mkv', 2),
            ('X.S01E01E02.Title.mkv', 2),
            ('X.s01E01-e02.Title.mkv', 2),
            ('X.S01E09-010.Title.mkv', 2),
            ('X.S01E01E02v2.Title.mkv', 2),
            ('X.S01E01-02v2.Title.mkv', 2),
            ('X.S01E01-E02v2.mkv', 2),
            ('X.S01E01E02E03.Title.mkv', 3),
            ('x.s01e098e099e100.mkv', 3),
            ('x.s01e1000e1001.mkv', 2),
            ('x.s01e07e08e09e10.mkv', 4),
            ('X.S01E1001-E1002.mkv', 2),
            ('X.S01E1001-1002.mkv', 2),
            ('X.S01E01E02v23.Title.mkv', 1),
            ('X.S01E02-01.Title.mkv', 1),
            ('X.S01E03-03.Title.mkv', 1),
            ('X.S01E01E03.Title.mkv', 1),
            ('X.S01E01-24.Hours.mkv', 1),
            ('X.S01E01.2019.1080p.mkv', 1),
            ('x.s01e01e02e04.mkv', 1),
            ('x.s01e01e02e10000.mkv', 1),
            ('X.S01E05-720.mkv', 1),
            ('X.S01E01-2.Title.mkv', 1),
            ('X.S01E01-1002.Title.mkv', 1),
            ('X.S01E05-720p.WEB-DL.mkv', 1),
            ('X.S01E05-10bit.mkv', 1),
            ('X.S01E09-10bit.mkv', 1),
            ('X - 1x01-02 - Title.mkv', 1),
            ('[G] X - 01-02 [ABCDEF12].mkv', 1),
            ('Film.Title.2001.1080p.mkv', 1),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.episode_count
                t.assertEqual(ret, expected)

    def test__numbers(t) -> None:
        for name, expected in (
            ('X.S01E01E02E03.Title.mkv', [1, 2, 3]),
            ('X.s01e01-002.Title.mkv', [1, 2]),
            ('X.S01E01E03.Title.mkv', [1, 3]),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name._numbers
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
            ('Show Name S01E04 Other Words.m4v', 'other.words'),
            ('Show Name S01E05 Other Words.wmv', 'other.words'),
            ('Show Name S01E06 Other Words.flv', 'other.words'),
            ('Show 2020 S01E02 Mr Name 2160p DSNP WEB-DL DDP5 1 H 265-G.mkv',
             'mr.name'),
            ('[Grp] Show - 06 - Don\'t Stop [ABCDEF12].mkv', 'dont.stop'),
            ('Show - 2x07 - New Words   [Group].mkv', 'new.words'),
            ('X.s01e01-002.Title.mkv', 'title'),
            ('X.S01E01E02.Title.mkv', 'title'),
            ('X.S01E01E02E03.Title.mkv', 'title'),
            ('X.S01E1001-E1002.Title.mkv', 'title'),
            ('X.S01E1001-1002.Title.mkv', 'title'),
            ('X.S01E01-E02.Title.mkv', 'title'),
            ('X.S01E01E02v2.Title.mkv', 'v2.title'),
            ('X.S01E01E02.1080p.WEB-DL.mkv', ''),
            ('X.S01E02-01.Title.mkv', '01.title'),
            ('X.S01E01E03.Title.mkv', 'e03.title'),
            ('X.S01E01-24.Hours.mkv', '24.hours'),
            ('X.S01E05-720.mkv', '720'),
            ('X.S01E05-720p.WEB-DL.mkv', ''),
            ('X.S01E09-10bit.mkv', ''),
            ('X.S01E01.Pilot.NTSC.DVD.x264-GRP.mkv', 'pilot'),
            ('X.S01E01.Pilot.DVDRip.XviD-GRP.avi', 'pilot'),
            ('X.S01E01.Pilot.DVD-Rip.x264-GRP.mkv', 'pilot'),
            ('X.S01E01.Pilot.DVDScr.x264-GRP.mkv', 'pilot'),
            ('X.S01E01.Pilot.XviD-GRP.avi', 'pilot'),
            ('Film.Title.2001.1080p.BluRay.x264-GRP.mkv', ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.title
                t.assertEqual(ret, expected)

    def test_title_after(t) -> None:
        for name, words, expected in (
            ('X.S01E01.Extended.Pilot.mkv', 'extended', 'pilot'),
            ('X S01E01 EXTENDED Two Words.mkv', 'extended', 'two.words'),
            ('X_S01E01_Extended_Pilot.mkv', 'extended', 'pilot'),
            ('X.S01E01.Extended.Cut.Pilot.mkv', 'extended.cut', 'pilot'),
            ('X.S01E01.1080p.WEB-DL.mkv', '1080p', ''),
            ('X.S01E01.Extended.mkv', 'extended', ''),
            ('X.S01E01.Extendedx.Pilot.mkv', 'extended', ''),
            ('X.S01E01.Pilot.Extended.mkv', 'extended', ''),
            ('Film.2001.Extended.Pilot.mkv', 'extended', ''),
        ):
            with t.subTest(name, words=words):
                t.release_name._name = name

                ret = t.release_name.title_after(words)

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

    def test_start_words(t) -> None:
        for name, expected in (
            ('Show.X.S01E01.Tale.mkv', 'Show.X.'),
            ('sample-show x - 1x02 - Tale.mkv', 'sample-show x - '),
            ('S01E01.mkv', ''),
            ('Tale.mkv', ''),
        ):
            with t.subTest(name):
                release_name = ReleaseName(name)
                ret = release_name.start_words
                t.assertEqual(ret, expected)

    def test_other_words(t) -> None:
        for name, words in (
            ('X.S01E03.1080p.WEB.x264-GRP.mkv', []),
            ('X.S01E03.1080p.NF.WEB-DL.DDP5.1.Atmos.H.264-GRP.mkv', []),
            ('X.S01E03.BluRay.DTS-HD.MA.7.1.x265.10bit.HDR10+-GRP.mkv', ['-']),
            ('X.S01E03.Tale.HD-DVD.x264.5.1.GRP.mkv', ['Tale', '-']),
            ('X - S01E03 (1080p) [GRP] [0A1B2C3D].mkv', ['(', ')', '[GRP]']),
            ('X.S01E03.1080p.x264-GRP [0A1B2C3D].mkv', []),
            ('[GRP] X - S01E03 [1080p].mkv', ['[', ']']),
            ('X - S01E03 [GRP] [1080p].mkv', ['[', ']']),
            ('X - S01E03 [GRP][1080p][0A1B2C3D].mkv', ['[', ']']),
            ('X - S01E03 [1080p] [GRP].mkv', ['[', ']', '[GRP]']),
            ('X - S01E03 [A Tale] [1080p].mkv', ['[A', 'Tale]', '[', ']']),
            ('X - S01E03 A [Far] Tale.mkv', ['A', '[Far]', 'Tale']),
            ('X - S01E03 [GRP] Tale [1080p].mkv', ['Tale', '[', ']']),
            ('X - S01E03 [Web Tale].mkv', ['[', 'Tale]']),
            ('X - S01E03 [GRP] (BD 1080p HEVC) [0A1B2C3D].mkv', ['(', ')']),
            ('X - S01E03 [GRP] [0A1B2C3D].mkv', ['[GRP]']),
            ('X [1080p] - S01E03 [Tale].mkv', ['[Tale]']),
            ('[GRP] X.S01E03.1080p.x264-GRP2.mkv', ['-GRP2']),
            ('X - S01E03 Tale [DVD].mkv', ['Tale']),
            ('X - S01E03 [GRP] [DVD].mkv', []),
            ('X - S01E03 [GRP] (DVD).mkv', []),
            ('X - S01E03 [DVD] [GRP].mkv', ['[GRP]']),
            ('X - S01E03 [Remux].mkv', ['[', ']']),
            ('X.S01E03.1080p.BluRay.REMUX.AVC-GRP.mkv', []),
            ('X.S01E03v2.1080p.x264-GRP.mkv', ['v2']),
            ('X.S01E03.Tale.1080p.WEB.x264-GRP.mkv', ['Tale']),
            ('X.S01E03.The.Web.Tale.mkv', ['The', 'Tale']),
            ('X.S01E03.Web.Tale.1080p.x264-GRP.mkv', ['Tale']),
            ('X.S01E03.WEB-DL.Tale.mkv', ['Tale']),
            ('X.S01E03.Some-Tale.mkv', ['Some-Tale']),
            ('X.S01E03.7.1.Tale.WEB.mkv', ['7', '1', 'Tale']),
            ('X.S01E03E04.Tale.mkv', ['Tale']),
            ('X.S01E03.(1).mkv', ['(1)']),
            ('X - S01E03 [Tale].mkv', ['[Tale]']),
            ('X - S01E03 - Tale [0A1B2C3D].mkv', ['-', 'Tale']),
            ('X.1x03.\u3044.mkv', ['\u3044']),
            ('X.S01E03.mkv', []),
            ('X.Tale.mkv', []),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.other_words
                t.assertEqual(ret.replace('.', ' ').split(), words)

    def test_source(t) -> None:
        for name, expected in (
            ('X.S01E01.1080p.AMZN.WEB-DL.DDP5.1.H.264-GRP.mkv', 'AMZN WEB-DL'),
            ('X - S01 E01 - T (1080p - NF Web-DL).mp4', 'NF WEB-DL'),
            ('X - S01 E01 - T (720p - YT WebRip).mp4', 'YT WEBRip'),
            ('X.2001.1080p.BluRay.x264.DTS-HD.MA.5.1-GRP.mkv', 'BluRay'),
            ('X.2001.1080p.BluRay.DTS-MA.x264-GRP.mkv', 'BluRay'),
            ('X.2001.1080p.BluRay.DTS-HD-MA.x264-GRP.mkv', 'BluRay'),
            ('Y.S02E03.720p.HD-AMZN.WEB-DL.x264-GRP.mkv', 'AMZN WEB-DL'),
            ('Y.1999.1080p.DTS-NF.WEB-DL.x264-GRP.mkv', 'NF WEB-DL'),
            ('Y.S02E03.720p.HD.AMZN.WEB-DL.x264-GRP.mkv', 'WEB-DL'),
            ('Y S02E03 720p HD NF WEB-DL x264-GRP.mkv', 'WEB-DL'),
            ('X.2022.1080p.MA.WEBRip.DDP5.1.x264-GRP.mkv', 'MA WEBRip'),
            ('X.S01E01.1080p.PMTP.WEB-DL.DDP5.1.H.264-GRP.mkv', 'PMTP WEB-DL'),
            ('X.S01E01.1080p.iT.WEB-DL.AAC2.0.H.264-GRP.mkv', 'iT WEB-DL'),
            ('X - S01 E01 - T (1080p - iT WEB).mp4', 'iT WEB'),
            ('X.S01E01.1080p.Amazon.WEB-DL.H.264-GRP.mkv', 'AMZN WEB-DL'),
            ('X.2022.1080p.AMAZON.WEBRip.DDP5.1.x264-GRP.mkv', 'AMZN WEBRip'),
            ('X.It.Y.2001.1080p.WEB-DL.x264-GRP.mkv', 'WEB-DL'),
            ('X.it.Y.S01E01.1080p.WEBRip.x264-GRP.mkv', 'WEBRip'),
            ('X.S01E01.1080p.IT.WEB-DL.x264-GRP.mkv', 'WEB-DL'),
            ('X.S01E01.1080p.It.WEB-DL.x264-GRP.mkv', 'WEB-DL'),
            ('X.S01E01.1080p.it.WEBRip.x264-GRP.mkv', 'WEBRip'),
            ('X.Amazon.Y.2001.1080p.WEB-DL.x264-GRP.mkv', 'WEB-DL'),
            ('X.S01E01.1080p.iT.DDP5.1.WEB-DL.x264-GRP.mkv', 'WEB-DL'),
            ('X.S01E01.1080p.XiT.WEB-DL.x264-GRP.mkv', 'WEB-DL'),
            ('[Grp] X - 01 [BD 1080p HEVC x265].mkv', 'BluRay'),
            ('[Grp]X_-_01_(Dual Audio_10bit_BD1080p_x265).mkv', 'BluRay'),
            ('X.S01E01.1080p.WEB.h264-GRP.mkv', 'WEB'),
            ('X.S01E01.1080p.WEB.DL.x264-GRP.mkv', 'WEB-DL'),
            ('X S01E01 1080p WEB DL x264-GRP.mkv', 'WEB-DL'),
            ('X_S01E01_1080p_WEB_DL_x264-GRP.mkv', 'WEB-DL'),
            ('X S01E01 1080p iT WEB DL x264-GRP.mkv', 'iT WEB-DL'),
            ('X S01E01 1080p WEB DLX x264-GRP.mkv', 'WEB'),
            ('X S01E01 1080p WEB  DL x264-GRP.mkv', 'WEB'),
            ('X S01E01 1080p WEB - DL x264-GRP.mkv', 'WEB'),
            ('X The Web Dlan 2001 1080p x264-GRP.mkv', 'WEB'),
            ('X.S01E01.1080p.WEB.Rip.x264-GRP.mkv', 'WEBRip'),
            ('X S01E01 1080p WEB Rip x264-GRP.mkv', 'WEBRip'),
            ('X_S01E01_1080p_WEB_Rip_x264-GRP.mkv', 'WEBRip'),
            ('X S01E01 1080p WEB  Rip x264-GRP.mkv', 'WEB'),
            ('X S01E01 1080p WEB - Rip x264-GRP.mkv', 'WEB'),
            ('X The Web Ripper 2001 1080p x264-GRP.mkv', 'WEB'),
            ('X 2009 1080p BluRay DD5 1 Hi10P x264-Grp.mkv', 'BluRay'),
            ('X.2001.DVDRip.XviD-GRP.avi', 'DVDRip'),
            ('X.2001.dvd-rip.x264-GRP.mkv', 'DVDRip'),
            ('X.S01E01.T.NTSC.DVD.x264-GRP.mkv', 'DVD'),
            ('Y (1999) [DVD].mkv', 'DVD'),
            ('Y (1999) (DVD).mkv', 'DVD'),
            ('A.DVD.1999.1080p.BluRay.x264-GRP.mkv', 'BluRay'),
            ('T.DVD.x264-GRP.mkv', ''),
            ('X.S01E01.T.NTSC.DVD9.x264-GRP.mkv', ''),
            ('X.S01E01.T.NTSC.HD-DVD.x264-GRP.mkv', ''),
            ('X.2001.DVDSCR.XviD-GRP.avi', 'DVDScr'),
            ('X.2001.DvD-Scr.x264-GRP.mkv', 'DVDScr'),
            ('X.S01E01.mkv', ''),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.source
                t.assertEqual(ret, expected)

    def test_edition(t) -> None:
        for name, expected in (
            ('X.1999.PROPER.NEW.REMASTERED.1080p.BluRay-G.mkv', 'Remastered'),
            ('X.2022.IMAX.2160p.WEB-DL-G.mkv', 'IMAX'),
            ('X.2022.1080p.WEB-DL-G.mkv', ''),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.edition
                t.assertEqual(ret, expected)

    def test_group(t) -> None:
        for name, expected in (
            ('X.S01E01.1080p.WEB.h264-GRP.mkv', 'GRP'),
            ('X.S01E01.1080p.WEB.h264-GRP.ts', 'GRP'),
            ('X.S01E01.1080p.WEB.h264-GRP.smi', 'GRP'),
            ('X.S01E01.Pilot.DVDRip.XviD-GRP.avi', 'GRP'),
            ('Y (1999) [DVD].mkv', ''),
            ('[DVD] Y - 01.mkv', ''),
            ('T.DVD.x264-GRP.mkv', 'GRP'),
            ('Film.One.2001.1080p.BluRay.x264.GRP.mp4', 'GRP'),
            ('Film.One.2001.1080p.BluRay.x264.5.1.GRP.mkv', 'GRP'),
            ('X.S01E01.Title.1080p.WEB-DL.x264.GRP.mkv', 'GRP'),
            ('X.S01E01.Title.1080p.WEB.H.264.GRP.mkv', 'GRP'),
            ('X.S01E01.Title.x264.GRP.mkv', 'GRP'),
            ('X.2001.DVDRip.XviD.GRP.avi', 'GRP'),
            ('X.S01E01.Title.WEB-DL.x264.AAC.2.0.GRP.mkv', 'GRP'),
            ('X.S01E01.Pilot.1080p.WEB-DL.x264.ENG.mkv', ''),
            ('X.S01E01.Pilot.1080p.WEB-DL.x264.CD1.mkv', ''),
            ('X.S01E01.Pilot.1080p.WEB-DL.DDP5.1.H.264.en.srt', ''),
            ('X.2001.1080p.WEB-DL.x264.sample.mkv', ''),
            ('X.2001.1080p.WEB-DL.x264.forced.srt', ''),
            ('Film.2001.1080p.x264.sample.mkv', ''),
            ('Film.2001.1080p.x264.forced.srt', ''),
            ('Film.2001.1080p.x264.singalongxsdh.mkv', 'singalongxsdh'),
            ('X.S01E01.1080p.WEB-DL.x264.Pilot.mkv', ''),
            ('Y.1999.1080p.x264.DVD.mkv', ''),
            ('X.S01E01.1080p.x264.HEVC.mkv', ''),
            ('X.2001.1080p.BluRay.Part.1.5.1.Final.mkv', ''),
            ('X.S01E01.1080p.x264.Pilot.mkv', ''),
            ('X.S01E01.Pilot.1080p.x264.ENG.mkv', ''),
            ('X.S01E01.Pilot.1080p.x264.CD1.mkv', ''),
            ('Film One (2001) [3D] [HSBS]', ''),
            ('Film One (2001) [3D]', ''),
            ('Y.1999.1080p.BluRay.x264-HOU.mkv', ''),
            ('Film.2001.1080p.BluRay.x264-HSBS.mkv', ''),
            ('Film.2001.1080p.BluRay.x264-3D.mkv', ''),
            ('Film.2001.1080p.BluRay.x264.HOU.mkv', ''),
            ('Film.One.2001.1080p.3D.HSBS.x264.GRP.mp4', 'GRP'),
            ('[Lead] X - 01 - T [ABCDEF12].mkv', 'Lead'),
            ('X - 2x01 - T   [Name Here].mkv', 'Name Here'),
            ('X.S01E01.1080p.x265-GRP[site.re].mp4', 'GRP'),
            ('X.S01E01.1080p.WEB.x264-GRP2.mkv', 'GRP2'),
            ('X.S01E01.1080p.WEB.x264-GRP[xsite].mkv', 'xsite'),
            ('X.S01.2160p.DDP5.1.H265.MP4-ONE.TWO', 'ONE.TWO'),
            ('X.S01E01.2160p.WEB-DL.DV.HDR10+[Name Here].mp4', 'Name Here'),
            ('X.S01E01.x264-GRP.[0A1B2C3D].mkv', 'GRP'),
            ('x-1080p-web-dl-x264', ''),
            ('X.S01E01.1080p.WEB-DL.AAC2.0.H.265.HEVC', ''),
            ('X.S01E01.1080p.WEB-DL.EAC3.H.264', ''),
            ('X.S01E01.1080p.WEB-DL.AC3.x264', ''),
            ('X.S01E01.1080p.x264-AAC2.0.GRP', 'AAC2.0.GRP'),
            ('X.2023.2160p.AAC5.1-[SITE.RE].mkv', ''),
            ('X Title 2001 1080p BluRay x265 NAME.mkv', ''),
            ('X (2022) [1080p] [BluRay] [5.1] [SITE.RE]', ''),
            ('Collection Part 07 - Hyphen-Word.mp4', ''),
        ):
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.group
                t.assertEqual(ret, expected)

    def test_claims(t) -> None:
        for name, expected in (
            (
                'X.S01E01.T.2160p.DSNP.WEB-DL.DDP5.1.DV.HDR.H.265-G.mkv',
                {
                    'resolution': '2160p',
                    'video': 'HEVC',
                    'hdr': 'Dolby Vision, HDR10',
                    'audio': 'E-AC-3',
                    'channels': '5.1',
                },
            ),
            (
                '[G] X - 01 [BD 1080p HEVC x265 10bit Opus 5.1][Dual Audio]',
                {
                    'resolution': '1080p',
                    'video': 'HEVC',
                    'bit depth': '10-bit',
                    'audio': 'Opus',
                    'channels': '5.1',
                    'languages': 'multi',
                },
            ),
            (
                'X 2009 1080p BluRay DD5 1 Hi10P x264-Grp.mkv',
                {
                    'resolution': '1080p',
                    'video': 'AVC',
                    'bit depth': '10-bit',
                    'audio': 'AC-3',
                    'channels': '5.1',
                },
            ),
            (
                'X.2021.2160p.TrueHD.7.1.Atmos.DTS-HD.MA.HDR10+-G',
                {
                    'resolution': '2160p',
                    'hdr': 'HDR10+',
                    'audio': 'DTS, TrueHD',
                    'channels': '7.1',
                },
            ),
            ('[G] X [BDRip 1920x1080 x264 FLAC]', {
                'resolution': '1080p', 'video': 'AVC', 'audio': 'FLAC',
            }),
            ('X.2021.JAPANESE.1080p', {
                'resolution': '1080p', 'languages': 'ja',
            }),
            ('X.S01E08.Part.2.1080p.WEB-G', {'resolution': '1080p'}),
            ('7.1.X.2001', {}),
            ('X.2.0.Y.2001.1080p.BluRay.x264-GRP.mkv', {
                'resolution': '1080p', 'video': 'AVC',
            }),
            ('X.2.0.Y.2001.1080p.DD5.1.x264-GRP.mkv', {
                'resolution': '1080p', 'video': 'AVC', 'audio': 'AC-3',
                'channels': '5.1',
            }),
            ('X.x264.5.1', {'video': 'AVC', 'channels': '5.1'}),
            ('X.2001.1080p.H.264.5.1-G', {
                'resolution': '1080p', 'video': 'AVC', 'channels': '5.1',
            }),
            ('X 2001 DVDRip AC3 5.1-GRP', {
                'audio': 'AC-3', 'channels': '5.1',
            }),
            ('X 2001 AC3 5.1-GRP', {'audio': 'AC-3', 'channels': '5.1'}),
            ('X 2001 EAC3 5.1-GRP', {'audio': 'E-AC-3', 'channels': '5.1'}),
            ('X 2001 XviD 5.1-GRP', {'channels': '5.1'}),
            ('X 2001 DVDScr 5.1-G', {'channels': '5.1'}),
            ('X 2001 BD 5.1-G', {'channels': '5.1'}),
            ('X 2001 Unrated 5.1-G', {'channels': '5.1'}),
            ('X.x265.2.1.DDP5.1-G', {
                'video': 'HEVC', 'audio': 'E-AC-3', 'channels': '5.1',
            }),
            ('X 2001 1920x1080 5.1-G', {
                'resolution': '1080p', 'channels': '5.1',
            }),
            ('X 2001 Dolby Vision 5.1-G', {
                'hdr': 'Dolby Vision', 'channels': '5.1',
            }),
            ('X 2001 PMTP 5.1-G', {'channels': '5.1'}),
            ('Film.X.2001.REMUX.5.1', {}),
            ('Remux.2.0.2001', {}),
            ('X 2001 HD 5.1-G', {'channels': '5.1'}),
            ('X.2001.1080p.BluRay.DTS-HD.MA.7.1.DD5.1.x264-G', {
                'resolution': '1080p', 'video': 'AVC', 'audio': 'AC-3, DTS',
                'channels': '7.1',
            }),
            ('X.2001.TrueHD.Atmos.7.1.DD5.1-G', {
                'audio': 'AC-3, TrueHD', 'channels': '7.1',
            }),
            ('X.2001.DDP.Atmos.5.1.AAC2.0-G', {
                'audio': 'E-AC-3, AAC', 'channels': '5.1',
            }),
            ('X.2001.PMTP2.0-G', {'channels': '2.0'}),
            ('X.2001.YT2.0-G', {'channels': '2.0'}),
            ('X.1080p.x264.1.5.1-G', {'resolution': '1080p', 'video': 'AVC'}),
            ('X.S01E01.mkv', {}),
            ('[' * 4096, {}),
        ):  # fmt: skip
            with t.subTest(name):
                t.release_name._name = name
                ret = t.release_name.claims
                t.assertEqual(ret, expected)


class BracketSpansTests(TestCase):
    """Unit tests for video_library.release_name._bracket_spans."""

    def test_reads_each_group(t) -> None:
        for text, expected in (
            ('x[a]y(b)z', [(1, 4), (5, 8)]),
            ('x[a(b]c)', [(1, 6)]),
            ('x(a[b)c]', [(1, 6)]),
            ('x]a[b(c)', [(5, 8)]),
        ):
            with t.subTest(text):
                ret = list(_bracket_spans(text, {'[': ']', '(': ')'}))
                t.assertEqual(ret, expected)

    def test_ends_a_group_at_its_first_closer(t) -> None:
        ret = list(_bracket_spans('x[a[b]c]', {'[': ']', '(': ')'}))
        t.assertEqual(ret, [(1, 6)])

    def test_keeps_a_bracket_outside_a_group(t) -> None:
        for text in ('x[a', 'x(a', 'x]a)', '[' * 4096):
            with t.subTest(text[:8]):
                ret = list(_bracket_spans(text, {'[': ']', '(': ')'}))
                t.assertEqual(ret, [])

    def test_reads_the_given_kinds(t) -> None:
        ret = list(_bracket_spans('x(a[b)c]', {'[': ']'}))
        t.assertEqual(ret, [(3, 8)])


class ReplaceBracketsTests(TestCase):
    """Unit tests for video_library.release_name._replace_brackets."""

    @patch('video_library.release_name._bracket_spans', autospec=True)
    def test_replaces_each_group(t, bracket_spans: Mock) -> None:
        bracket_spans.return_value = iter([(1, 4), (5, 8)])

        ret = _replace_brackets('x[a]y(b)z', '#')

        t.assertEqual(ret, 'x#y#z')
        bracket_spans.assert_called_once_with(
            'x[a]y(b)z', {'[': ']', '(': ')'}
        )


class BracketTextsTests(TestCase):
    """Unit tests for video_library.release_name._bracket_texts."""

    @patch('video_library.release_name._bracket_spans', autospec=True)
    def test_reads_each_square_group(t, bracket_spans: Mock) -> None:
        bracket_spans.return_value = iter([(1, 4), (5, 9)])

        ret = _bracket_texts('x[a]y[bc]')

        t.assertEqual(ret, ['a', 'bc'])
        bracket_spans.assert_called_once_with('x[a]y[bc]', {'[': ']'})
