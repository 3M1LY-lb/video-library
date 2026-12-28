import os
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tests.integration.text_copies import write_plan
from video_library.apply import RunStopped
from video_library.journal import Journal
from video_library.lib import (
    check_plan,
    drive_run,
    import_listing,
    plan_addition,
)

STREAM_HEADER = (
    'path\tsize\tcontainer\tduration_s\ttruncated\tvideo_format\t'
    'video_profile\twidth\theight\tbit_depth\thdr_format\ttransfer\t'
    'audio\tsubtitles\terror'
)
NEW = 'New/Show.X.S01E01.1080p.WEB-DL.x264-GRP.mkv'
DRIVE = {
    'shows/x/x.s01e01.mkv': b'old!',
    'shows/x/INFO.yaml': b'files:\n',
    NEW: b'newer',
}
CATALOG = """
[[rule]]
match = '^shows/x/'
action = 'remove'

[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
"""
DELETE_CATALOG = f"""
[[rule]]
match = '^shows/x/x\\.s01e01\\.mkv$'
action = 'delete'
{CATALOG}"""
KEPT_CATALOG = f"""
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['x.s01e02.mkv']
{CATALOG}"""
KEPT_FOLDER_CATALOG = f"""
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['extras']

[[rule]]
match = '^New/Clip\\.mkv$'
show = 'x'
regular_seasons = 1
extra = true
{CATALOG}"""
CHAIN = {
    'shows/x/x.s01e01.mkv': b'1',
    'shows/x/x.s01e02.mkv': b'22',
    'shows/x/x.s01e03.mkv': b'333',
}
CHAIN_CATALOG = """
[[rule]]
match = '^shows/x/'
show = 'x'
regular_seasons = 1
episode_offset = 1
"""
BESIDE_VIDEO = 'Beside.Video.2001.1080p.WEB-DL.x264-GRP'
IN_SUBTITLES = 'In.Subtitles.2002.720p.WEB-DL.x264-GRP'
SUBTITLE_FILES = (
    f'{BESIDE_VIDEO}/{BESIDE_VIDEO}.mkv',
    f'{BESIDE_VIDEO}/English.srt',
    f'{BESIDE_VIDEO}/English-SDH.srt',
    f'{BESIDE_VIDEO}/{BESIDE_VIDEO}.en.forced.srt',
    f'{BESIDE_VIDEO}/{BESIDE_VIDEO}.es.latam.idx',
    f'{BESIDE_VIDEO}/{BESIDE_VIDEO}.es.latam.srt',
    f'{BESIDE_VIDEO}/{BESIDE_VIDEO}.fr.2.srt',
    f'{BESIDE_VIDEO}/{BESIDE_VIDEO}.fr.srt',
    f'{IN_SUBTITLES}/in.subtitles.mp4',
    f'{IN_SUBTITLES}/Subtitles/9_English.srt',
    f'{IN_SUBTITLES}/Subtitles/10_English.srt',
    f'{IN_SUBTITLES}/Subtitles/11_English.srt',
    f'{IN_SUBTITLES}/Subtitles/3_Spanish.srt',
    f'{IN_SUBTITLES}/Subtitles/4_Spanish.srt',
    f'{IN_SUBTITLES}/Subtitles/English SDH.srt',
)
SUBTITLE_CATALOG = """
[[rule]]
match = '\\.idx$'
tagless = true

[[rule]]
match = '/11_English\\.srt$'
role = 'forced'

[[rule]]
match = '/3_Spanish\\.srt$'
region = 'latam'

[[rule]]
match = '/4_Spanish\\.srt$'
region = 'spain'

[[rule]]
match = '^Beside\\.Video\\.'
movie = 'one.2001'

[[rule]]
match = '^In\\.Subtitles\\.'
movie = 'two.2002'
"""
SPACED = 'Spaced.Role.2004'
SPACED_FILES = (
    f'{SPACED}/{SPACED}.mkv',
    f'{SPACED}/Subs/English Forced.srt',
)
SPACED_CATALOG = """
[[rule]]
match = '^Spaced\\.Role\\.'
movie = 'four.2004'
"""
JOINED = 'Joined.Tags.2003.1080p.WEB-DL.x264-GRP'
JOINED_FILES = (
    f'{JOINED}/{JOINED}.mkv',
    f'{JOINED}/{JOINED}-SDH.srt',
    f'{JOINED}/{JOINED}.Spanish-FORCED.srt',
    f'{JOINED}/{JOINED}_FRE.srt',
    f'{JOINED}/German-FORCED.srt',
)
JOINED_CATALOG = """
[[rule]]
match = '-SDH\\.srt$'
movie = 'three.2003'
language = 'en'

[[rule]]
match = '^Joined\\.Tags\\.'
movie = 'three.2003'
"""
LYRICS = 'Lyrics.Only.2005.1080p.WEB-DL.x264-GRP'
LYRICS_FILES = (
    f'{LYRICS}/{LYRICS}.mkv',
    f'{LYRICS}/{LYRICS}.en.srt',
    f'{LYRICS}/Subs/2_English.srt',
    f'{LYRICS}/Subs/3_English.srt',
)
LYRICS_CATALOG = """
[[rule]]
match = '/Subs/'
movie = 'five.2005'
role = 'singalong'

[[rule]]
match = '^Lyrics\\.Only\\.'
movie = 'five.2005'
"""
PACK = 'Pack/Show.X.S01.SUBPACK'
PACK_EPISODE = 'Show.X.S01E01.1080p.WEB-DL.x264-GRP'
PACK_FILES = (
    f'Pack/{PACK_EPISODE}.mkv',
    'Pack/Show.X.S01E02.1080p.WEB-DL.x264-GRP.mkv',
    f'{PACK}/{PACK_EPISODE}.srt',
    f'{PACK}/Show.X.S01E02.English.srt',
)
PACK_RULE = """
[[rule]]
match = '^Pack/Show\\.X\\.S01\\.SUBPACK/'
show = 'x'
regular_seasons = 1
language = 'en'
subtitle_folder = true
"""
PACK_CATALOG = f"""{PACK_RULE}
[[rule]]
match = '^Pack/'
show = 'x'
regular_seasons = 1
"""
ALPHA_EPISODE = 'Pack/Alpha.S01E02.1080p.WEB-DL.x264-GRP.mkv'
ALPHA_CATALOG = f"""{PACK_RULE}
[[rule]]
match = '^Pack/'
show = 'alpha'
regular_seasons = 1
"""
UNTITLED_PACK_CATALOG = """
[[rule]]
match = '^Pack/Show\\.X\\.S01\\.SUBPACK/'
language = 'en'
subtitle_folder = true

[[rule]]
match = '^Pack/'
other = 'other/kit'
"""
FILM_PACK = 'Film/Film.SUBS'
FILM_PACK_CATALOG = """
[[rule]]
match = '^Film/Film\\.SUBS/'
movie = 'film.2001'
subtitle_folder = true

[[rule]]
match = '^Film/'
movie = 'film.2001'
"""
SOURCE_CATALOG = f"""{CATALOG}source = 'Rule Source'
"""
TITLE_CATALOG = f"""{CATALOG}title = 'Rule Title'
"""
NAME_CATALOG = f"""
[[rule]]
match = '^New/Clip\\.mkv$'
show = 'x'
regular_seasons = 1
extra = true
name = 'Rule Name'
{CATALOG}"""
TWO_EPISODES = 'New/Show.X.S01E02E03.1080p.WEB-DL.x264-GRP.mkv'
NEW_SUBTITLE = 'New/Show.X.S01E01.1080p.WEB-DL.x264-GRP.en.srt'
COUNT_CATALOG = f"""
[[rule]]
match = '^New/Show\\.X\\.S01E02E03\\.'
show = 'x'
regular_seasons = 1
episode_count = 1
{CATALOG}"""
UNKNOWN_ACTION_CATALOG = f"""
[[rule]]
match = '^New/'
action = 'kepe'
{CATALOG}"""
SLASH_MOVIE_CATALOG = f"""
[[rule]]
match = '[.]S01E01[.]'
movie = 'a/b.2001'
collection = 'x'
order = '010.0'
{CATALOG}"""
MOVIE_FOLDER_FILES = (
    'movies/film.2001/INFO.yaml',
    'movies/film.2001/film.2001-poster.jpg',
    'movies/film.2001/film.2001.en.srt',
    'movies/film.2001/film.2001.mkv',
    'movies/film.2001/film.2001.nfo',
)
KEEP_CATALOG = f"""
[[rule]]
match = '^movies/film\\.2001/film\\.2001\\.nfo$'
action = 'remove'

[[rule]]
match = '^movies/'
action = 'keep'
ruling = 'folder-case'
{CATALOG}
[[ruling]]
id = 'folder-case'
"""
STAGED = 'staging/Film.2001.1080p.WEB-DL.x264-GRP'
STAGED_SUBTITLES = (
    f'{STAGED}/Subs/6_Spanish.srt',
    f'{STAGED}/film.2001.en.forced.srt',
)
KEPT_VIDEO_CATALOG = """
[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '/Subs/'
movie = 'film.2001'
region = 'latam'
role = 'forced'

[[rule]]
match = '^staging/'
movie = 'film.2001'
"""
SHOW_FOLDER_FILES = (
    'shows/x/INFO.yaml',
    'shows/x/s01/x.s01e01.mkv',
    'shows/x/s02/x.s02e01.mkv',
    'shows/x/s02/x.s02e02.mkv',
)
STAGED_EPISODE = 'staging/Show.X.S02E01.1080p.WEB-DL.x264-GRP.en.srt'
KEPT_EPISODE_CATALOG = """
[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
"""
HELD_FOLDER_FILES = (
    'movies/film.2001/INFO.yaml',
    'movies/film.2001/film.2001.ar.srt',
    'movies/film.2001/film.2001.es.2.srt',
    'movies/film.2001/film.2001.es.forced.srt',
    'movies/film.2001/film.2001.es.srt',
    'movies/film.2001/film.2001.mkv',
    'movies/film.2001/film.2001.pt.2.srt',
)
HELD_SUBTITLES = (
    f'{STAGED}/Subs/6_Spanish.srt',
    f'{STAGED}/Subs/7_Spanish.srt',
    f'{STAGED}/Subs/8_Arabic.srt',
    f'{STAGED}/Subs/9_Portuguese.srt',
)
HELD_CATALOG = """
[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '/Subs/6_'
movie = 'film.2001'
region = 'latam'
role = 'forced'

[[rule]]
match = '/Subs/8_'
movie = 'film.2001'
language = 'ar'

[[rule]]
match = '/Subs/9_'
movie = 'film.2001'
language = 'pt'

[[rule]]
match = '^staging/'
movie = 'film.2001'
"""
RULED_HELD_CATALOG = f"""{HELD_CATALOG}
[[ruling]]
id = 'subtitles-film.2001'
outcome = 'a'
"""
STAGED_VIDEO = f'{STAGED}/Film.2001.1080p.WEB-DL.x264-GRP.mkv'
REPLACED_VIDEO_CATALOG = """
[[rule]]
match = '^movies/film\\.2001/film\\.2001\\.mkv$'
action = 'remove'

[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '^staging/'
movie = 'film.2001'
"""
NEXT_EPISODE = 'New/Show.X.S01E02.1080p.WEB-DL.x264-GRP.mkv'
KEPT_SHOW_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['x.s01e01.mkv']

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
"""
THIRD_EPISODE = 'New/Show.X.S01E03.1080p.WEB-DL.x264-GRP.mkv'
REPLACED_INFO_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
"""
KEPT_LATER_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['x.s01e04.mkv']

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
"""
KEPT_FIRST_FOUR_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['s01e01-s01e04']

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
"""
MOVED_UNDER_RANGE_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['s01e01-s01e02']

[[rule]]
match = '^shows/x/(Show|old/|x\\.s01e02)'
show = 'x'
regular_seasons = {seasons}

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^New/'
show = 'x'
regular_seasons = {seasons}
"""
SHARED_NAME_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = {kept}
{rule}
[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
"""
REMOVE_PILOT_RULE = """
[[rule]]
match = '^shows/x/x\\.s01e01\\.'
action = 'remove'
"""
EXTRA_RULE = """
[[rule]]
match = '^staging/extra/'
show = 'x'
regular_seasons = 1
extra = true
"""
KEPT_RANGE_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['s01e01-s01e02']

[[rule]]
match = '^shows/x/x\\.s01e01\\.'
show = 'x'
regular_seasons = 1
label = 'en'

[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
label = 'ja'

[[ruling]]
id = 'copies-x.s01e01'
outcome = 'b: keep all files.'
"""
TWO_COPIES = (
    'copies/en/film-poster.jpg',
    'copies/en/film.mp4',
    'copies/ja/film-poster.jpg',
    'copies/ja/film.mkv',
)
TWO_COPIES_CATALOG = """
[[rule]]
match = '^copies/en/'
movie = 'film.2001'
label = 'en'

[[rule]]
match = '^copies/ja/'
movie = 'film.2001'
label = 'ja'
"""
PLAIN_AND_3D_FILM_NFOS = (
    'staging/Film.2001/Film.2001.3D.HSBS.nfo',
    'staging/Film.2001/Film.2001.nfo',
)
PLAIN_AND_3D_FILM = (
    'staging/Film.2001/Film.2001-poster.jpg',
    'staging/Film.2001/Film.2001.3D.HSBS-poster.jpg',
    'staging/Film.2001/Film.2001.3D.HSBS.en.srt',
    'staging/Film.2001/Film.2001.3D.HSBS.mkv',
    'staging/Film.2001/Film.2001.en.srt',
    'staging/Film.2001/Film.2001.mkv',
    *PLAIN_AND_3D_FILM_NFOS,
)
PLAIN_AND_3D_FILM_CATALOG = """
[[rule]]
match = '^staging/Film\\.2001/Film\\.2001\\.3D\\.HSBS'
movie = 'film.2001'
label = '3d.hsbs'

[[rule]]
match = '^staging/'
movie = 'film.2001'
"""
LABELLED_EPISODE = (
    'copies/ja/Show.X.S01E01.Pilot.en.srt',
    'copies/ja/Show.X.S01E01.Pilot.mkv',
)
LABELLED_EPISODE_CATALOG = """
[[rule]]
match = '^copies/ja/'
show = 'x'
regular_seasons = 1
label = 'ja'
"""
RENAMED_COPY = (
    'movies/film.2001/INFO.yaml',
    'movies/film.2001/film.2001.de.forced.srt',
    'movies/film.2001/film.2001.en.2.srt',
    'movies/film.2001/film.2001.en.srt',
    'movies/film.2001/film.2001.es.2.srt',
    'movies/film.2001/film.2001.it.srt',
    'movies/film.2001/film.2001.mp4',
    'movies/film.2001/film.2001.pt.2.srt',
    STAGED_VIDEO,
    f'{STAGED}/Subs/2_English.srt',
    f'{STAGED}/Subs/3_Japanese.srt',
)
RENAMED_COPY_CATALOG = """
[[rule]]
match = '^movies/film\\.2001/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.2001.mp4']

[[rule]]
match = '^movies/film\\.2001/'
movie = 'film.2001'
label = 'en'

[[rule]]
match = '^staging/'
movie = 'film.2001'
label = 'ja'
"""
PAST_FOLLOWERS = (
    'movies/film.2001/film.2001.English.srt',
    'movies/film.2001/film.2001.en.srt',
    'movies/film.2001/film.2001.mp4',
)
LATE_COPY = (
    'movies/film.2001/INFO.yaml',
    'movies/film.2001/film.2001.en.es.srt',
    'movies/film.2001/film.2001.en.mp4',
    'movies/film.2001/film.2001.ja.mkv',
    f'{STAGED}/Subs/4_Spanish.srt',
)
LATE_COPY_CATALOG = """
[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '^staging/'
movie = 'film.2001'
label = 'ja'
"""
CARRIED_INFO = (
    'files:\n'
    '  film.2001.mp4:\n'
    '    source: AMZN WEB-DL\n'
    '    group: OLD\n'
    'crc32:\n'
    "  film.2001.mp4: 'AABBCCDD'\n"
    'crc32_verified: 2000-01-01\n'
)
STAGED_MP4 = f'{STAGED}/Film.2001.1080p.WEB-DL.x264-GRP.mp4'
STAGED_CRC32 = f'{STAGED}/Film.2001.1080p.WEB-DL.x264-GRP.[11223344].mkv'
CARRIED_NAME_CATALOG = """
[[rule]]
match = '^movies/film\\.2001/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.2001.mp4']

[[rule]]
match = '^movies/film\\.2001/'
movie = 'film.2001'
label = 'en'

[[rule]]
match = '^staging/'
movie = 'film.2001'
"""
KEPT_EXTRAS = (
    'shows/x/extras/.nomedia',
    'shows/x/extras/x.one.mkv',
    'shows/x/extras/x.two.mkv',
)
NEW_EXTRAS = ('New/Clip.Four.mkv', 'New/Clip.Three.mkv')
NEW_EXTRAS_RULE = """
[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
extra = true
"""
KEPT_EXTRAS_CATALOG = f"""
[[rule]]
match = '^shows/x/'
action = 'keep'
{NEW_EXTRAS_RULE}"""
KEPT_VIDEOS_CATALOG = f"""
[[rule]]
match = '^shows/x/extras/.*\\.mkv$'
action = 'keep'
{NEW_EXTRAS_RULE}"""
IN_PLACE_FILES = [
    'shows/x/INFO.yaml',
    'shows/x/x.s01e01.pilot.mkv',
    'shows/x/x.s01e02.mkv',
    'shows/x/extras/.nomedia',
    'shows/x/extras/x.clip.mkv',
]
IN_PLACE_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['x.s01e02.mkv']

[[rule]]
match = '^shows/x/extras/x\\.clip\\.mkv$'
show = 'x'
regular_seasons = 1
extra = true

[[rule]]
match = '^shows/x/x\\.s01e01\\.pilot\\.mkv$'
show = 'x'
regular_seasons = 1

[[rule]]
match = '^shows/'
action = 'keep'
"""
IN_PLACE_STREAMS = f'{STREAM_HEADER}\n' + ''.join(
    f'{path}\t1\tMatroska\t60\t\tAVC\t\t1920\t1080\t8\t\t\ten:AAC:2:\t\t\n'
    for path in ('shows/x/extras/x.clip.mkv', 'shows/x/x.s01e01.pilot.mkv')
)
KEEP_SHOWS_CATALOG = "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n"
NEW_SHOW_RULE = "[[rule]]\nmatch = '^New/'\nshow = 'x'\nregular_seasons = 1\n"
OLD_INFO_RULE = (
    "[[rule]]\nmatch = '^shows/x/INFO\\.yaml$'\naction = 'remove'\n"
)
KEPT_SHOW_FILES = ['shows/x/x.s01e02.mkv', 'shows/x/x.s01e02.en.srt']
FILM_IN_PLACE = 'movies/film.2001/film.2001.mkv'
FILM_IN_PLACE_CATALOG = (
    "[[rule]]\nmatch = '^movies/film\\.2001/film\\.2001\\.mkv$'\n"
    "movie = 'film.2001'\n"
)
FILM_IN_PLACE_STREAMS = (
    f'{STREAM_HEADER}\n{FILM_IN_PLACE}'
    '\t1\tMatroska\t60\t\tAVC\t\t1920\t1080\t8\t\t\ten:AAC:2:\t\t\n'
)
STAGED_LANGUAGE_CATALOG = """
[[rule]]
match = '^staging/.*[.]srt$'
movie = 'film.2001'
source = 'WEB-DL'
language = 'de'

[[rule]]
match = '^staging/'
movie = 'film.2001'
source = 'WEB-DL'
"""
FOLLOWER_LANGUAGE_CATALOG = """
[[rule]]
match = '^movies/film[.]2001/.*[.]srt$'
movie = 'film.2001'
label = 'x'
language = 'de'

[[rule]]
match = '^movies/film[.]2001/'
movie = 'film.2001'
label = 'x'
"""
EPISODE_COPIES = (
    'copies/one/Show.X.S01E01.Pilot.en.srt',
    'copies/one/Show.X.S01E01.Pilot.mkv',
    'copies/two/Show.X.S01E01.Pilot.mkv',
    'films/Film.2002.mkv',
)
FILM_RULE = """
[[rule]]
match = '^films/'
movie = 'film.2002'
"""
OPEN_COPIES_CATALOG = f"""
[[rule]]
match = '^copies/'
show = 'x'
regular_seasons = 1
{FILM_RULE}"""
RULED_COPIES_CATALOG = f"""
[[rule]]
match = '^copies/one/'
show = 'x'
regular_seasons = 1
label = 'one'

[[rule]]
match = '^copies/two/'
show = 'x'
regular_seasons = 1
label = 'two'
{FILM_RULE}
[[ruling]]
id = 'copies-x.s01e01'
outcome = 'b: keep all files.'
"""
OPEN_COPIES_RULING = (
    'id: copies-x.s01e01\n'
    'case: This episode has more than one video file. Files\n'
    '  that the show folder already holds count too. Kodi lists\n'
    '  each file as a row of its own with the same episode\n'
    '  number. Until a rule settles the case, the plan rows\n'
    '  keep all files, and a copy without a label can take a\n'
    '  provisional label, such as copy1.\n'
    'option a: keep one file, and move the others to _removed\n'
    '  by a remove rule.\n'
    'option b: keep all files. Give the rule of each file a\n'
    '  label, apart from 1 file that may stand plain beside the\n'
    '  others, and rule this case in the catalog. tidy writes\n'
    '  the 3D label of an old name by itself. The words of a\n'
    '  label stand after the title, and the 3D part of the\n'
    '  label ends the file name. If the files are the parts of\n'
    '  1 episode, give each rule the key part in place of a\n'
    '  label, and no case opens.\n'
    'recommendation: b, because it keeps every file.\n'
    'files: 3\n'
    '  copies/one/Show.X.S01E01.Pilot.en.srt\n'
    '  copies/one/Show.X.S01E01.Pilot.mkv\n'
    '  copies/two/Show.X.S01E01.Pilot.mkv\n'
)
COPIES_RULING = """
[[ruling]]
id = 'copies-x.s01e01'
outcome = 'b: keep all files.'
"""
UNLABELLED_COPIES_CATALOG = f'{OPEN_COPIES_CATALOG}{COPIES_RULING}'
# The keys of a film of a collection.
IN_SAGA = "collection = 'saga'\norder = '010.0'"
# The rules of copies of a film, by their old names.
FILM_COPIES_CATALOG = '\n'.join(
    f"[[rule]]\nmatch = '{match}'\n{keys}\n"
    for match, keys in (
        ('^movies/.*ruled.2001.mkv', "movie = 'ruled.2001'"),
        ('^movies/.*ruled.2001.ja', "movie = 'ruled.2001'\nlabel = 'ja'"),
        ('^movies/', "action = 'keep'"),
        ('^in/plain', "movie = 'film.2001'"),
        ('^in/first', f"movie = 'film.2001'\n{IN_SAGA}"),
        ('^in/second', f"movie = 'film.2001'\nlabel = 'ja'\n{IN_SAGA}"),
        *(
            (f'^in/{label}[.]', f"movie = 'film.2001'\nlabel = '{label}'")
            for label in ('b', 'cut', 'en', 'ja', 'japanese')
        ),
    )
)
# The rules of copies of episode 1 of a show, by their old names.
PREFIX_COPIES_CATALOG = '\n'.join(
    f"[[rule]]\nmatch = '{match}'\n{keys}\n"
    for match, keys in (
        *(
            (
                f'^{name}[.]mkv',
                "show = 'x'\nregular_seasons = 1\nseason = 1\nepisode = 1\n"
                + keys,
            )
            for name, keys in (
                ('in/one', ''),
                ('in/flat', "label = 'flat'"),
                ('in/plain', "episode_count = 2\ntitle = 'pilot'"),
                ('in/the', "title = 'the pilot'\nlabel = 'long'"),
                (
                    'in/two',
                    "episode_count = 2\ntitle = 'pilot'\nlabel = '3d.hsbs'",
                ),
                ('shows/.*long', "title = 'pilot'\nlabel = 'long'"),
                ('shows/.*long[.]ja', "title = 'pilot'\nlabel = 'long.ja'"),
            )
        ),
        ('^shows/.*3d', "action = 'keep'\nlabel = '3d.hsbs'"),
        ('^shows/', "action = 'keep'"),
    )
)
KEPT_COPY = ('shows/x/x.s01e01.pilot.mkv', 'staging/Show.X.S01E01.Pilot.mkv')
KEPT_COPY_CATALOG = f"""
[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
label = 'new'
{COPIES_RULING}"""
PLAIN_AND_3D_EPISODE = (
    'staging/2d/Show.X.S01E01.Pilot.en.srt',
    'staging/2d/Show.X.S01E01.Pilot.mkv',
    'staging/3d/Show.X.S01E01.Pilot.en.srt',
    'staging/3d/Show.X.S01E01.Pilot.mkv',
)
PLAIN_AND_3D_HSBS_EPISODE_CATALOG = f"""
[[rule]]
match = '^staging/3d/'
show = 'x'
regular_seasons = 1
label = '3d.hsbs'

[[rule]]
match = '^staging/2d/'
show = 'x'
regular_seasons = 1
{COPIES_RULING}"""
PLAIN_AND_3D_SBS_EPISODE_CATALOG = f"""
[[rule]]
match = '^staging/3d/'
show = 'x'
regular_seasons = 1
label = '3d.sbs'

[[rule]]
match = '^staging/2d/'
show = 'x'
regular_seasons = 1
{COPIES_RULING}"""
OLD_ORDER_3D_FILM = (
    'movies/film.2001/film.2001.hsbs.3d.en.srt',
    'movies/film.2001/film.2001.hsbs.3d.mkv',
)
OLD_ORDER_3D_FILM_CATALOG = """
[[rule]]
match = '^movies/'
movie = 'film.2001'
label = '3d.hsbs'
"""
OLD_ORDER_3D_EPISODE = ('shows/x/x.s01e01.hsbs.3d.pilot.mkv',)
OLD_ORDER_3D_EPISODE_CATALOG = """
[[rule]]
match = '^shows/x/'
show = 'x'
regular_seasons = 1
label = '3d.hsbs'
title = 'pilot'
"""
KEPT_PLAIN_COPY_CATALOG = f"""
[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
label = '3d.hsbs'
{COPIES_RULING}"""
PLAIN_AND_EDITION_EPISODE = (
    'staging/edition/Show.X.S01E01.Pilot.mkv',
    'staging/plain/Show.X.S01E01.Pilot.mkv',
)
PLAIN_AND_EDITION_EPISODE_CATALOG = f"""
[[rule]]
match = '^staging/edition/'
show = 'x'
regular_seasons = 1
label = 'extended'

[[rule]]
match = '^staging/plain/'
show = 'x'
regular_seasons = 1
{COPIES_RULING}"""
KEPT_PLAIN_EDITION_CATALOG = f"""
[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
label = 'extended'
{COPIES_RULING}"""
KEPT_PLAIN_FILM = (
    'movies/film.2001/INFO.yaml',
    'movies/film.2001/film.2001.mp4',
    'staging/Film.2001.Extended.mkv',
)
KEPT_PLAIN_FILM_CATALOG = """
[[rule]]
match = '^movies/film\\.2001/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.2001.mp4']

[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '^staging/'
movie = 'film.2001'
label = 'extended'
"""
PAIR_COPIES = (
    'copies/a/Show.X.S01E01E02.Pilot.mkv',
    'copies/b/Show.X.S01E01.Pilot.mkv',
    'copies/c/Show.X.S01E02.Second.mkv',
)
PAIR_COPIES_CATALOG = f"""
[[rule]]
match = '^copies/a/'
show = 'x'
regular_seasons = 1
episode_count = 2
label = 'a'

[[rule]]
match = '^copies/b/'
show = 'x'
regular_seasons = 1
label = 'b'

[[rule]]
match = '^copies/c/'
show = 'x'
regular_seasons = 1
{COPIES_RULING}"""
FALSE_LABEL_CATALOG = f"""
[[rule]]
match = '^shows/'
action = 'keep'
label = 'en'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
label = 'new'
{FILM_RULE}{COPIES_RULING}"""
LABELLED_COPIES = (
    'shows/x/INFO.yaml',
    'shows/x/x.s01e01.en.pilot.en.srt',
    'shows/x/x.s01e01.en.pilot.mkv',
    'shows/x/x.s01e01.ja.pilot.mkv',
)
LABELLED_COPIES_INFO = (
    'files:\n  x.s01e01.en.pilot.mkv:\n  x.s01e01.ja.pilot.mkv:\n'
)
KEPT_LABELS_CATALOG = f"""{COPIES_RULING}
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['x.s01e01.en.pilot.mkv', 'x.s01e01.ja.pilot.mkv']

[[rule]]
match = '^shows/x/x\\.s01e01\\.en\\.'
action = 'keep'
label = 'en'

[[rule]]
match = '^shows/x/x\\.s01e01\\.ja\\.'
action = 'keep'
label = 'ja'

[[rule]]
match = '^staging/'
show = 'x'
regular_seasons = 1
"""
ONE_MORE_COPY_CATALOG = f"{KEPT_LABELS_CATALOG}label = 'fr'\n"
KEPT_LABEL_COPY_CATALOG = f"{KEPT_LABELS_CATALOG}label = 'en'\n"
COLLECTION_FILM = (
    f'{STAGED}/Film.2001.1080p.WEB-DL.x264-GRP-poster.jpg',
    STAGED_VIDEO,
    f'{STAGED}/Subs/2_English.srt',
    f'{STAGED}/movie.nfo',
)
COLLECTION_CATALOG = """
[[rule]]
match = '^staging/'
movie = 'film.2001'
collection = 'saga'
order = '020.0'
"""
COLLECTION_COPIES_CATALOG = """
[[rule]]
match = '^copies/en/'
movie = 'film.2001'
collection = 'saga'
order = '020.0'
label = 'en'

[[rule]]
match = '^copies/ja/'
movie = 'film.2001'
collection = 'saga'
order = '020.0'
label = 'ja'
"""
# Two films of the collection saga in its old place at the top of the
# drive, each with a video, a subtitle, a Kodi .nfo file and an INFO.yaml.
TOP_COLLECTION = (
    'saga/010.0.film.one.2001/film.one.2001.mkv',
    'saga/010.0.film.one.2001/film.one.2001.en.srt',
    'saga/010.0.film.one.2001/film.one.2001.nfo',
    'saga/010.0.film.one.2001/INFO.yaml',
    'saga/020.0.film.two.2002/film.two.2002.mkv',
    'saga/020.0.film.two.2002/film.two.2002.en.srt',
    'saga/020.0.film.two.2002/film.two.2002.nfo',
    'saga/020.0.film.two.2002/INFO.yaml',
)
TOP_COLLECTION_CATALOG = """
[[rule]]
match = '^saga/[^/]+/INFO[.]yaml$'
action = 'remove'

[[rule]]
match = '^saga/010[.]0[.]film[.]one[.]2001/'
movie = 'film.one.2001'
collection = 'saga'
order = '010.0'

[[rule]]
match = '^saga/020[.]0[.]film[.]two[.]2002/'
movie = 'film.two.2002'
collection = 'saga'
order = '020.0'
"""
UNORDERED_COLLECTION_CATALOG = """
[[rule]]
match = '^staging/'
movie = 'film.2001'
collection = 'saga'
"""
SAGA_MOVIE_CATALOG = (
    COLLECTION_CATALOG
    + """
[[rule]]
match = '^other/'
movie = 'saga'
"""
)
SAGA_SERIES_CATALOG = (
    COLLECTION_CATALOG
    + """
[[rule]]
match = '^other/'
movie = 'film.one'
series = 'saga'
"""
)
KEPT_MOVIES_COLLECTION_CATALOG = (
    """
[[rule]]
match = '^movies/'
action = 'keep'
"""
    + COLLECTION_CATALOG
)
EXTRAS_COLLECTION_CATALOG = """
[[rule]]
match = '^staging/'
movie = 'film.2001'
collection = 'extras'
order = '020.0'
"""
KEPT_FILM = 'movies/x/010.0.film.one/film.one.mkv'
KODI_MOVIE_NFO = '<movie><title>Film</title></movie>\n'
KEPT_FILM_INFO = 'movies/x/010.0.film.one/INFO.yaml'
LATE_SUBTITLE = 'staging/Film.One.2001.1080p.WEB-DL.x264-GRP.en.srt'
LATE_SUBTITLE_CATALOG = """
[[rule]]
match = '^movies/x/010\\.0\\.film\\.one/'
action = 'keep'

[[rule]]
match = '^staging/'
movie = 'film.one'
collection = 'x'
order = '010.0'
"""
DROPPED_ENTRY_CATALOG = """
[[rule]]
match = '^movies/x/010\\.0\\.film\\.one/INFO\\.yaml$'
action = 'remove'

[[rule]]
match = '^movies/x/010\\.0\\.film\\.one/'
action = 'keep'

[[rule]]
match = '^staging/'
movie = 'film.one'
collection = 'x'
order = '010.0'
label = 'ja'
"""
FIRST_COPY = 'movies/x/010.0.film.one.2001/film.one.2001.mkv'
FIRST_COPY_INFO = 'movies/x/010.0.film.one.2001/INFO.yaml'
SECOND_COPY = 'staging/Film.One.2001.2160p.WEB-DL.x265-GRP.mkv'
FILM_INFO_TEXT = (
    "collection: x\norder: '010.0'\nfiles:\n  film.one.2001.mkv:\n"
)
SECOND_COPY_CATALOG = """
[[rule]]
match = '^movies/x/010\\.0\\.film\\.one\\.2001/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.one.2001.mkv']

[[rule]]
match = '^movies/x/010\\.0\\.film\\.one\\.2001/'
movie = 'film.one.2001'
collection = 'x'
order = '010.0'
label = 'hd'

[[rule]]
match = '^staging/'
movie = 'film.one.2001'
collection = 'x'
order = '010.0'
label = 'uhd'
"""
REMOVED_COPY_CATALOG = f"""
[[rule]]
match = '^copies/two/'
action = 'remove'
{OPEN_COPIES_CATALOG}"""


STAGED_FILM_CATALOG = """
[[rule]]
match = '^staging/'
movie = 'film.one.2001'
collection = 'x'
order = '010.0'
"""
FILM_NFO = 'staging/film.one/film.one.nfo'
RELEASE_NFO = 'staging/film.one/release.nfo'
LATE_NFO = 'staging/film.one.nfo'
KODI_NFO_TEXT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n'
    '<movie>\n'
    '  <title>Film One</title>\n'
    '  <sorttitle>010.0 Film One</sorttitle>\n'
    '  <set>set one</set>\n'
    '</movie>\n'
)
RELEASE_NFO_TEXT = ' GRP presents\n Film.One.2001.1080p.WEB-DL.x264-GRP\n'
DOCTYPE_NFO_TEXT = (
    '<!DOCTYPE movie [<!ENTITY a "aaaa">]>\n'
    '<movie><title>&a;</title></movie>\n'
)
MOVIE_NFO = 'staging/film.one/movie.nfo'
RULED_NFO = 'staging/film.one/extra.nfo'
NFO_COPIES_CATALOG = """
[[rule]]
match = '^staging/film\\.one/film\\.one\\.a\\.mkv$'
movie = 'film.one'
label = 'a'
collection = 'x'
order = '010.0'

[[rule]]
match = '^staging/'
movie = 'film.one'
label = 'b'
collection = 'x'
order = '010.0'
"""
ROOTLESS_NFO_CATALOG = r"""
[[rule]]
match = '^staging/film\.one/ruled\.nfo$'
action = 'remove'

[[rule]]
match = '^staging/film\.one/'
movie = 'film.one.2001'
source = 'WEB-DL'

[[rule]]
match = '^staging/film\.two/'
movie = 'film.two.2002'
source = 'WEB-DL'
"""
VALUELESS_CATALOG = """
[[rule]]
match = '^shows/'
action = 'keep'

[[rule]]
match = '^New/show/'
show = 'x'
regular_seasons = 1

[[rule]]
match = '^New/film/'
movie = 'film.one.2001'
"""
RULED_NFO_CATALOG = f"""
[[rule]]
match = '^staging/film\\.one/extra\\.nfo$'
action = 'remove'
movie = 'film.one'
collection = 'x'
order = '010.0'
{LATE_SUBTITLE_CATALOG}"""
OUT_COPY = 'staging/film.one/film.one.a.mkv'
OUT_COPY_NFO = 'staging/film.one/film.one.a.nfo'
STAY_COPY = 'staging/film.one/film.one.b.mkv'
STAY_COPY_NFO = 'staging/film.one/film.one.b.nfo'
OUT_COPY_CATALOG = f"""
[[rule]]
match = '^staging/film\\.one/film\\.one\\.a\\.nfo$'
movie = 'film.one.2001'
collection = 'x'
order = '010.0'

[[rule]]
match = '^staging/film\\.one/film\\.one\\.a\\.'
action = 'remove'
{STAGED_FILM_CATALOG}"""
OTHER_FILM_CATALOG = f"""
[[rule]]
match = '^staging/film\\.one/film\\.one\\.mkv$'
movie = 'film.two.2002'
collection = 'x'
order = '020.0'
{OUT_COPY_CATALOG}"""
UNREADABLE_FILM = 'staging/film.one/film.one.mkv\t1' + '\t' * 13

LABELLED_3D_COPY = 'copies/a/film.mkv'
SEVERAL_WORDS_CATALOG = """
[[rule]]
match = '^copies/a/'
movie = 'film.one.2001'
label = '3d.hsbs'
"""
PREFIX_LABEL_CATALOG = """
[[rule]]
match = '^copies/a/'
movie = 'film.one.2001'
label = 'ja.extended'

[[rule]]
match = '^copies/b/'
movie = 'film.one.2001'
label = 'ja'
"""
SEVERAL_WORDS_FILM_CATALOG = f"""{SEVERAL_WORDS_CATALOG}collection = 'x'
order = '010.0'
"""


SAME_ACTOR_FILES = [
    'staging/one/Film.One.2001.mkv',
    'staging/one/.actors/Same_Name.jpg',
    'staging/two/Film.Two.mkv',
    'staging/two/.actors/Same_Name.jpg',
]
SAME_ACTOR_CATALOG = """
[[rule]]
match = '^staging/one/'
movie = 'film.one.2001'
label = '4k'

[[rule]]
match = '^staging/two/'
movie = 'film.one.2001'
label = 'cut'
"""
SUBTITLE_FOLDER_COLLECTION_CATALOG = """
[[rule]]
match = '^staging/pack/(Film[.]One|one/)'
movie = 'film.one.2001'
collection = 'saga'
subtitle_folder = true

[[rule]]
match = '^staging/pack/Film[.]Two'
movie = 'film.two'
collection = 'saga'
"""
FILM_NFO_TEXT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n'
    '<movie>\n'
    '  <title>Film</title>\n'
    '</movie>\n'
)
FILM_ONE = 'movies/film.one.2001'
FILM_ONE_MOVES = {
    '.actors/Actor_One.jpg': '.actors/Actor_One.jpg',
    'film.one.2001-poster.jpg': 'film.one-poster.jpg',
    'film.one.2001.en.srt': 'film.one.en.srt',
    'film.one.2001.mkv': 'film.one.mkv',
    'film.one.2001.nfo': 'film.one.nfo',
}
FILM_ONE_INFO = (
    'files:\n'
    '  film.one.2001.mkv:\n'
    '    source: WEB-DL\n'
    '    group: ONE\n'
    'crc32:\n'
    "  film.one.2001.mkv: 'AABBCCDD'\n"
    'crc32_verified: 2000-01-01\n'
)
FILM_TWO_INFO = (
    'files:\n'
    '  film.two.2002.mkv:\n'
    '    source: WEB-DL\n'
    '    group: TWO\n'
    'crc32:\n'
    "  film.two.2002.mkv: '11223344'\n"
    'crc32_verified: 2000-02-02\n'
)
FILM_ONE_INFO_RULE = """
[[rule]]
match = '^movies/film\\.one\\.2001/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.one.2001.mkv']
"""
FILM_ONE_RULE = """
[[rule]]
match = '^movies/film\\.one\\.2001/'
movie = 'film.one'
"""
RENAMED_FOLDER = FILM_ONE_INFO_RULE + FILM_ONE_RULE
SAGA_TEXTS = {
    f'{FILM_ONE}/INFO.yaml': FILM_ONE_INFO,
    'movies/film.two.2002/INFO.yaml': FILM_TWO_INFO,
}
SAGA_FILES = [
    *SAGA_TEXTS,
    f'{FILM_ONE}/film.one.2001.mkv',
    'movies/film.two.2002/film.two.2002.mkv',
    'staging/Film.Three.2003.1080p.WEB-DL.x264-GRP.mkv',
]
COPIES_CATALOG = f"""{FILM_ONE_INFO_RULE}
[[rule]]
match = '^movies/film\\.two\\.2002/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.two.2002.mkv']

[[rule]]
match = '^movies/film\\.one\\.2001/'
movie = 'film.three.2003'
label = '4k'

[[rule]]
match = '^movies/film\\.two\\.2002/'
movie = 'film.three.2003'
label = 'cut'

[[rule]]
match = '^staging/'
movie = 'film.three.2003'
label = 'extended'
"""
STAY_INFO = (
    'files:\n'
    '  film.one.2001.mkv:\n'
    '    source: WEB-DL\n'
    '    group: ONE\n'
    '  bonus.mkv:\n'
    '    source: WEB-DL\n'
    '    group: TWO\n'
)
STAY_CATALOG = """
[[rule]]
match = '^movies/film\\.one\\.2001/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.one.2001.mkv', 'bonus.mkv']

[[rule]]
match = '^movies/film\\.one\\.2001/film\\.one\\.2001\\.mkv$'
movie = 'film.one'

[[rule]]
match = '^movies/film\\.one\\.2001/'
action = 'keep'
"""
GONE_INFO = 'files:\n  film.one.2001.mkv:\n  gone.mkv:\n'
GONE_CATALOG = f"""
[[rule]]
match = '^movies/film\\.one\\.2001/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.one.2001.mkv', 'gone.mkv']
{FILM_ONE_RULE}"""
KEPT_NAME_INFO = (
    'files:\n'
    '  film.one.mkv:\n'
    '    source: WEB-DL\n'
    '    group: HELD\n'
    'crc32:\n'
    "  film.one.mkv: 'AAAA00EE'\n"
    'crc32_verified: 2000-03-03\n'
)
KEPT_NAME_CATALOG = f"""{RENAMED_FOLDER}
[[rule]]
match = '^movies/film\\.one/INFO\\.yaml$'
action = 'remove'
kept_entries = ['film.one.mkv']
"""
CODE_KEY_INFO = 'files:\n  s01e01:\n    source: WEB-DL\n    group: GRP\n'
CODE_KEY_CATALOG = """
[[rule]]
match = '^shows/y[.]old/INFO[.]yaml$'
action = 'remove'
kept_entries = ['s01e01']

[[rule]]
match = '^shows/y[.]old/'
show = 'y'
regular_seasons = 1
"""
STAGED_SHOW = 'staging/shows/a.show'
STAGED_SHOW_FILES = [
    f'{STAGED_SHOW}/a.show.s01e01.first.mkv',
    f'{STAGED_SHOW}/INFO.yaml',
]
STAGED_SHOW_INFO = 'files:\n  s01e01:\n    source: WEB-DL\n    group: GRP\n'
STAGED_SHOW_CATALOG = """
[[rule]]
match = '^staging/shows/a[.]show/INFO[.]yaml$'
action = 'remove'
{kept}
[[rule]]
match = '^staging/shows/a[.]show/'
show = 'a.show'
regular_seasons = 1
"""


SAGA_TWO = 'movies/saga.two.2002'
SAGA_TWO_INFO = 'files:\n  saga.two.2002.mkv:\n'
SAGA_LATE_NFO = 'staging/late/saga.two.nfo'
SAGA_RENAME_RULES = """
[[rule]]
match = '^movies/saga\\.two\\.2002/INFO\\.yaml$'
action = 'remove'
kept_entries = ['saga.two.2002.mkv']

[[rule]]
match = '^movies/saga\\.two\\.2002/'
movie = 'saga.two'

[[rule]]
match = '^staging/'
movie = 'saga.two'
"""
SAGA_KEPT_RULES = """
[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '^staging/'
movie = 'saga.two'
"""
SAGA_COPIES_RULES = """
[[rule]]
match = '^movies/'
action = 'keep'

[[rule]]
match = '^staging/new/'
movie = 'saga.two'
label = 'cut'

[[rule]]
match = '^staging/'
movie = 'saga.two'
"""


def replacement_inputs(base: Path) -> dict[str, Path]:
    """Write the plan inputs of a drive that replaces one library file
    with a new copy, and return their paths."""
    paths = {
        name: base / f'{name}.tsv'
        for name in ('listing', 'streams', 'damage', 'crc32')
    }
    paths['catalog'] = base / 'catalog.toml'
    paths['texts'] = base / 'texts'
    folders = ['', 'New', 'shows', 'shows/x']
    paths['listing'].write_text(
        ''.join(f'd\t0\t{folder}\n' for folder in folders)
        + ''.join(f'f\t{len(data)}\t{path}\n' for path, data in DRIVE.items())
    )
    paths['streams'].write_text(
        f'{STREAM_HEADER}\n'
        f'{NEW}\t5\tMatroska\t60\t\tAVC\t\t1920\t1080\t8\t\t\ten:AAC:2:\t\t\n'
    )
    paths['streams'].chmod(0o600)
    paths['damage'].write_text('')
    paths['crc32'].write_text('path\tsize\texpected\tactual\tresult\n')
    paths['crc32'].chmod(0o600)
    paths['catalog'].write_text(CATALOG)
    paths['texts'].mkdir()
    return paths


class TrustedTableTests(TestCase):
    """Integration tests for the owner and the mode of the streams file and
    of the CRC32 file of video_library.lib.write_plan."""

    @patch('video_library.streams.os.geteuid', autospec=True)
    def test_takes_a_file_of_the_account_alone(t, geteuid: Mock) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        inputs = replacement_inputs(Path(folder.name))
        old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
        account = os.getuid()
        for name, label, mode, owners in (
            ('streams', 'the group can write', 0o620, [account]),
            ('streams', 'others can write', 0o602, [account]),
            ('streams', 'another account owns', 0o600, [account + 1]),
            # The test of the streams file comes first.
            ('crc32', 'the group can write', 0o620, [account]),
            ('crc32', 'others can write', 0o602, [account]),
            ('crc32', 'another account owns', 0o600, [account, account + 1]),
        ):
            with t.subTest('stops', file=name, mode=label):
                out = Path(folder.name) / f'{name} {label}'
                inputs['streams'].chmod(0o600)
                inputs[name].chmod(mode)
                geteuid.side_effect = owners

                with t.assertRaisesRegex(
                    ValueError,
                    f'^the owner or the mode of the {name} file lets .* '
                    f'chmod go-w, else .* inspect {name}; the file is: '
                    f'{inputs[name]}$',
                ):
                    write_plan(**inputs, verified_on='2001-02-03', out=out)

                t.assertFalse(out.exists())
        with t.subTest('takes files that others can read'):
            out = Path(folder.name) / 'plan'
            inputs['streams'].chmod(0o644)
            inputs['crc32'].chmod(0o644)
            geteuid.side_effect = [account, account]

            write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertTrue((out / 'plan.tsv').exists())


def old_info_copy(texts: Path, path: str) -> None:
    """Write a text copy without an id of the old INFO.yaml at `path`,
    which a new file replaces: `plan` reads that copy."""
    copy = texts / path
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text('files:\n')


def carried_inputs(base: Path, staged: str, catalog: str) -> dict[str, Path]:
    """Write the plan inputs of a library copy with a kept INFO.yaml entry
    and of a staged copy, and return their paths."""
    paths = replacement_inputs(base)
    folders = ['', 'movies', 'movies/film.2001', 'staging', STAGED]
    files = [
        'movies/film.2001/INFO.yaml',
        'movies/film.2001/film.2001.mp4',
        staged,
    ]
    paths['listing'].write_text(
        ''.join(f'd\t0\t{name}\n' for name in folders)
        + ''.join(f'f\t1\t{path}\n' for path in files)
    )
    paths['catalog'].write_text(catalog)
    old_info = paths['texts'] / 'movies/film.2001/INFO.yaml'
    old_info.parent.mkdir(parents=True)
    old_info.write_text(CARRIED_INFO)
    return paths


NAMESAKE_INFO = (
    'files:\n'
    '  x.s01e01.mkv:\n'
    '    group: ONE\n'
    '  x.s01e02.mkv:\n'
    '    group: OLD\n'
    'crc32:\n'
    "  x.s01e01.mkv: '11111111'\n"
    "  x.s01e02.mkv: 'AABBCCDD'\n"
    'crc32_verified: 2000-01-01\n'
)

NAMESAKE_CATALOG = """
[[rule]]
match = '^shows/x/INFO\\.yaml$'
action = 'remove'
kept_entries = ['x.s01e01.mkv', 'x.s01e02.mkv']
{movers}
[[rule]]
match = '^shows/'
action = 'keep'
"""

NAMESAKE_MOVER = """
[[rule]]
match = '^shows/x/{folder}'
show = '{show}'
regular_seasons = 1
"""


def listed_inputs(
    base: Path, texts: dict[str, str], files: list[str], catalog: str
) -> dict[str, Path]:
    """Write the plan inputs of the listed files, with the text copies of
    `texts` by path, and return their paths."""
    paths = replacement_inputs(base)
    paths['listing'].write_text(listing_of(files))
    paths['catalog'].write_text(catalog)
    for path, text in texts.items():
        copy = paths['texts'] / path
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(text)
    return paths


# A show whose folder gets another name, and new release notes for it.
README_CATALOG = """
[[rule]]
match = '^shows/x/'
show = 'y'
regular_seasons = 1

[[rule]]
match = '^New/'
show = 'y'
regular_seasons = 1
readme = true
"""
# Two films of the collection folder `film.x.old`, which gets another name,
# and of the collection folder `film.x.collection`, which keeps its name.
COLLECTION_README_CATALOG = """
[[rule]]
match = '^movies/film.x.[a-z]*/film.2001/'
movie = 'film.2001'
collection = 'film.x.collection'

[[rule]]
match = '^movies/film.x.[a-z]*/film.2002/'
movie = 'film.2002'
collection = 'film.x.collection'

[[rule]]
match = '^movies/film.x.[a-z]*/'
collection = 'film.x.collection'
extra = true
"""
# A show whose folder gets another name, with a kept file below `extras/`.
SHOW_FOLDERS = ['', 'shows', 'shows/x', 'shows/x/extras']
NOMEDIA_CATALOG = r"""
[[rule]]
match = '^shows/x/extras/a\.avi\Z'
action = 'keep'

[[rule]]
match = '^shows/x/x\.s01e01\.mkv\Z'
show = 'y'
regular_seasons = 1
"""
# A video that leaves the folder of the show `x`, and new release notes
# for that folder.
NEW_README_CATALOG = """
[[rule]]
match = '^New/'
show = 'x'
regular_seasons = 1
readme = true

[[rule]]
match = '^shows/x/x'
show = 'y'
regular_seasons = 1
"""


# The files whose new path has the name of a kept video.
PLACED_NAMESAKES = (
    'a video that the plan replaces',
    'a file that the plan places in a subfolder',
)


def namesake_stop(video: str) -> list[str]:
    """Return the line of the stop on the kept video `video` of the show
    `x`, whose key also covers a video that the plan places."""
    return [
        (
            f'kept videos without kept entries: {video}; kept_entries leaves '
            'out an entry of each; in the rule of "shows/x/INFO.yaml", leave '
            f'out "{video.rpartition("/")[2]}", which also covers a video '
            'that the plan places, and give each kept video of such a key a '
            'rule that places it at its own path or under another name'
        )
    ]


def stop_lines(stop: Exception) -> list[str]:
    """Return the text of the stop of a plan, then each line that `plan`
    prints after it."""
    return [str(stop), *getattr(stop, '__notes__', [])]


def entries_stop(
    videos: str, info: str, keys: list[str], left_out: str = ''
) -> list[str]:
    """Return the lines of the stop on the kept videos `videos` without
    kept entries: the stop, with the keys `left_out` of the videos that
    keep another entry, and the lines of the rule that keeps the keys
    `keys` of the old file `info`."""
    escaped_path = info.replace('.', r'\\.')
    listed = ', '.join(f'"{key}"' for key in keys)
    return [
        (
            f'kept videos without kept entries: {videos}; kept_entries leaves '
            f'out an entry of each{left_out}; give "{info}" the rule below, '
            'above each rule that fits it'
        ),
        '[[rule]]',
        rf'match = "^{escaped_path}\\Z"',
        'action = "remove"',
        f'kept_entries = [{listed}]',
    ]


def kept_extras_inputs(base: Path, catalog: str) -> dict[str, Path]:
    """Write the plan inputs of a show folder with kept extras and of two
    new extras, and return their paths."""
    paths = replacement_inputs(base)
    folders = ['', 'New', 'shows', 'shows/x', 'shows/x/extras']
    paths['listing'].write_text(
        ''.join(f'd\t0\t{name}\n' for name in folders)
        + ''.join(f'f\t1\t{path}\n' for path in (*KEPT_EXTRAS, *NEW_EXTRAS))
    )
    paths['catalog'].write_text(catalog)
    return paths


def episode_copies_inputs(base: Path, catalog: str) -> dict[str, Path]:
    """Write the plan inputs and the drive of two copies of one episode
    and of a film, and return the input paths."""
    paths = replacement_inputs(base)
    folders = ['', 'copies', 'copies/one', 'copies/two', 'films']
    paths['listing'].write_text(
        ''.join(f'd\t0\t{name}\n' for name in folders)
        + ''.join(f'f\t1\t{path}\n' for path in EPISODE_COPIES)
    )
    paths['catalog'].write_text(catalog)
    for path in EPISODE_COPIES:
        (base / 'drive' / path).parent.mkdir(parents=True, exist_ok=True)
        (base / 'drive' / path).write_bytes(b'k')
    return paths


def labelled_copies_inputs(
    base: Path, staged: str, catalog: str
) -> dict[str, Path]:
    """Write the plan inputs of a show folder with two labelled copies of
    one episode and of one staged copy, and return their paths."""
    paths = replacement_inputs(base)
    folders = ['', 'shows', 'shows/x', 'staging']
    paths['listing'].write_text(
        ''.join(f'd\t0\t{name}\n' for name in folders)
        + ''.join(f'f\t1\t{path}\n' for path in (*LABELLED_COPIES, staged))
    )
    paths['catalog'].write_text(catalog)
    old_info = paths['texts'] / 'shows/x/INFO.yaml'
    old_info.parent.mkdir(parents=True)
    old_info.write_text(LABELLED_COPIES_INFO)
    return paths


def drive_files(root: Path) -> dict[str, tuple[bytes, int]]:
    """Return the bytes and the modification time in nanoseconds of each
    file under `root`, by relative path."""
    return {
        str(path.relative_to(root)): (
            path.read_bytes(), path.stat().st_mtime_ns
        )
        for path in root.rglob('*')
            if path.is_file()
    }  # fmt: skip


def film_rules(films: dict[str, tuple[str, str]]) -> str:
    """Return a catalog with a rule for each old path of `films`, which gives
    the key movie and the key label of the rule. A film without a rule in
    `movies/` keeps its path."""
    rules = [
        f"[[rule]]\nmatch = '^{path}$'\nmovie = '{movie}'\n"
        + (f"label = '{label}'\n" if label else '')
        for path, (movie, label) in films.items()
    ]
    keep = "[[rule]]\nmatch = '^movies/'\naction = 'keep'\n"
    return '\n'.join([*rules, keep])


def listing_of(files: list[str]) -> str:
    """Return the listing of the files and of each folder above them."""
    parts = [path.split('/') for path in files]
    folders = {
        '/'.join(names[:depth])
        for names in parts
        for depth in range(len(names))
    }  # fmt: skip
    rows = [f'd\t0\t{folder}\n' for folder in sorted(folders)]
    rows += [f'f\t1\t{path}\n' for path in files]
    return ''.join(rows)


def write_created_files(plan: Path) -> None:
    """Write the file of each create row of the table `plan` into the
    preview folder beside it: an INFO.yaml text with one entry for each file
    that a move row places in the same folder."""
    rows = [line.split('\t') for line in plan.read_text().splitlines()]
    moved = [Path(new) for action, _, new, _ in rows if action == 'move']
    for action, _, new, _ in rows:
        if action == 'create':
            names = [
                path.name for path in moved if path.parent == Path(new).parent
            ]
            file = plan.with_name('preview') / new
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text('files:\n' + ''.join(f'  {n}:\n' for n in names))


class WritePlanTests(TestCase):
    """Integration tests for video_library.lib.write_plan."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        base = Path(folder.name)
        t.inputs = replacement_inputs(base)
        t.out = base / 'plan'
        t.root = base / 'drive'
        for path, data in DRIVE.items():
            (t.root / path).parent.mkdir(parents=True, exist_ok=True)
            (t.root / path).write_bytes(data)
        t.journal = base / 'journal.tsv'

    def test_write_plan(t) -> None:
        # The second sub-test extends the listing and the drive of the
        # first one.
        # The third sub-test writes its own drive, listing and catalog.
        # The fourth sub-test writes its own inputs.
        # The fifth sub-test writes its own inputs.
        # The sixth sub-test writes its own inputs.
        # The seventh sub-test writes its own inputs.
        # The eighth sub-test writes its own inputs.
        # The ninth sub-test writes its own inputs.
        # The tenth sub-test writes its own inputs.
        # The eleventh sub-test writes its own inputs.
        # The twelfth sub-test writes its own inputs.
        # The thirteenth sub-test writes its own inputs.
        # The fourteenth sub-test writes its own inputs.
        # The fifteenth sub-test writes its own inputs.
        # The sixteenth sub-test writes the drive of the plan of the
        # fifteenth one, and each later sub-test runs the next command on
        # that drive.
        plan = t.out / 'plan.tsv'
        old_info_copy(t.inputs['texts'], 'shows/x/INFO.yaml')

        with t.subTest('a replacement passes the check and the preflight'):
            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(t.inputs['listing'], plan).problems
            run = t.enterContext(
                drive_run(t.inputs['listing'], plan, t.root, t.journal)
            )
            failures = run.failures

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tshows/x/x.s01e01.mkv\t'
                        '_removed/shows/x/x.s01e01.mkv\t'
                    ),
                    f'move\t{NEW}\tshows/x/x.s01e01.mkv\t',
                    'remove\tshows/x/INFO.yaml\t_removed/shows/x/INFO.yaml\t',
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tNew\t\t',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(failures, [])

        with t.subTest('a second replacement numbers the moved-out file'):
            earlier = t.root / '_removed/shows/x/INFO.yaml'
            other = t.root / '_removed/shows/y/old.nfo'
            for path in (earlier, other):
                path.parent.mkdir(parents=True)
                path.write_bytes(b'first\n')
            with t.inputs['listing'].open('a') as listing:
                listing.write(
                    'd\t0\t_removed\n'
                    'd\t0\t_removed/shows\n'
                    'd\t0\t_removed/shows/x\n'
                    'd\t0\t_removed/shows/y\n'
                    'f\t6\t_removed/shows/x/INFO.yaml\n'
                    'f\t6\t_removed/shows/y/old.nfo\n'
                )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(t.inputs['listing'], plan).problems
            run = t.enterContext(
                drive_run(t.inputs['listing'], plan, t.root, t.journal)
            )
            failures = run.failures

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tshows/x/x.s01e01.mkv\t'
                        '_removed/shows/x/x.s01e01.mkv\t'
                    ),
                    f'move\t{NEW}\tshows/x/x.s01e01.mkv\t',
                    (
                        'remove\tshows/x/INFO.yaml\t'
                        '_removed/shows/x/INFO.2.yaml\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tNew\t\t',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(failures, [])

        with t.subTest('a rename chain passes the check and the preflight'):
            root = t.root.parent / 'chain'
            listing = ['d\t0\t\n', 'd\t0\tshows\n', 'd\t0\tshows/x\n']
            for path, data in CHAIN.items():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(data)
                listing.append(f'f\t{len(data)}\t{path}\n')
            t.inputs['listing'].write_text(''.join(listing))
            t.inputs['catalog'].write_text(CHAIN_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(t.inputs['listing'], plan).problems
            run = t.enterContext(
                drive_run(t.inputs['listing'], plan, root, t.journal)
            )
            failures = run.failures

            t.assertEqual(
                rows,
                [
                    'move\tshows/x/x.s01e03.mkv\tshows/x/x.s01e04.mkv\t',
                    'move\tshows/x/x.s01e02.mkv\tshows/x/x.s01e03.mkv\t',
                    'move\tshows/x/x.s01e01.mkv\tshows/x/x.s01e02.mkv\t',
                    'create\t\tshows/x/INFO.yaml\t',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(failures, [])

        with t.subTest('a delete of a replaced file fails the check'):
            folder = t.root.parent / 'delete'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            inputs['catalog'].write_text(DELETE_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            problems = check_plan(inputs['listing'], plan).problems

            t.assertEqual(
                rows[:2],
                [
                    'delete\tshows/x/x.s01e01.mkv\t\t',
                    f'move\t{NEW}\tshows/x/x.s01e01.mkv\t',
                ],
            )
            t.assertEqual(
                problems,
                [
                    (
                        'new path shows/x/x.s01e01.mkv meets the old path of '
                        'a delete row: shows/x/x.s01e01.mkv'
                    ),
                ],
            )

        with t.subTest('a control character in an old INFO.yaml stops it'):
            folder = t.root.parent / 'kept'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            inputs['catalog'].write_text(KEPT_CATALOG)
            old_info = inputs['texts'] / 'shows/x/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text(
                "files:\n  x.s01e02.mkv:\n    group: 'G\x1b'\n"
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                'cannot read line 3 of shows/x/INFO.yaml: '
                '"    group: \'G\\x1b\'"'
                '; remove the raw control character from the file '
                'and each copy of it, '
                'then scan the drive again',
            )

        with t.subTest('subtitles group by region and role, in track order'):
            folder = t.root.parent / 'subtitles'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            folders = [
                '', BESIDE_VIDEO, IN_SUBTITLES, f'{IN_SUBTITLES}/Subtitles',
            ]  # fmt: skip
            inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in SUBTITLE_FILES)
            )
            inputs['catalog'].write_text(SUBTITLE_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()

            t.assertEqual(
                rows,
                [
                    (
                        f'move\t{BESIDE_VIDEO}/{BESIDE_VIDEO}.en.forced.srt\t'
                        'movies/one.2001/one.2001.en.forced.srt\t'
                    ),
                    (
                        f'move\t{BESIDE_VIDEO}/{BESIDE_VIDEO}.es.latam.idx\t'
                        'movies/one.2001/one.2001.idx\t'
                    ),
                    (
                        f'move\t{BESIDE_VIDEO}/{BESIDE_VIDEO}.es.latam.srt\t'
                        'movies/one.2001/one.2001.es.latam.srt\t'
                    ),
                    (
                        f'move\t{BESIDE_VIDEO}/{BESIDE_VIDEO}.fr.2.srt\t'
                        'movies/one.2001/one.2001.fr.2.srt\tsubtitles-one.2001'
                    ),
                    (
                        f'move\t{BESIDE_VIDEO}/{BESIDE_VIDEO}.fr.srt\t'
                        'movies/one.2001/one.2001.fr.srt\tsubtitles-one.2001'
                    ),
                    (
                        f'move\t{BESIDE_VIDEO}/{BESIDE_VIDEO}.mkv\t'
                        'movies/one.2001/one.2001.mkv\t'
                    ),
                    (
                        f'move\t{BESIDE_VIDEO}/English-SDH.srt\t'
                        'movies/one.2001/one.2001.en.sdh.srt\t'
                    ),
                    (
                        f'move\t{BESIDE_VIDEO}/English.srt\t'
                        'movies/one.2001/one.2001.en.srt\t'
                    ),
                    (
                        f'move\t{IN_SUBTITLES}/Subtitles/10_English.srt\t'
                        'movies/two.2002/two.2002.en.2.srt\tsubtitles-two.2002'
                    ),
                    (
                        f'move\t{IN_SUBTITLES}/Subtitles/11_English.srt\t'
                        'movies/two.2002/two.2002.en.forced.srt\t'
                    ),
                    (
                        f'move\t{IN_SUBTITLES}/Subtitles/3_Spanish.srt\t'
                        'movies/two.2002/two.2002.es.latam.srt\t'
                    ),
                    (
                        f'move\t{IN_SUBTITLES}/Subtitles/4_Spanish.srt\t'
                        'movies/two.2002/two.2002.es.spain.srt\t'
                    ),
                    (
                        f'move\t{IN_SUBTITLES}/Subtitles/9_English.srt\t'
                        'movies/two.2002/two.2002.en.srt\tsubtitles-two.2002'
                    ),
                    (
                        f'move\t{IN_SUBTITLES}/Subtitles/English SDH.srt\t'
                        'movies/two.2002/two.2002.en.sdh.srt\t'
                    ),
                    (
                        f'move\t{IN_SUBTITLES}/in.subtitles.mp4\t'
                        'movies/two.2002/two.2002.mp4\t'
                    ),
                    'create\t\tmovies/one.2001/INFO.yaml\t',
                    'create\t\tmovies/two.2002/INFO.yaml\t',
                    f'rmdir\t{IN_SUBTITLES}/Subtitles\t\t',
                    f'rmdir\t{BESIDE_VIDEO}\t\t',
                    f'rmdir\t{IN_SUBTITLES}\t\t',
                ],
            )

        with t.subTest('a rule source replaces the source line of INFO.yaml'):
            folder = t.root.parent / 'source'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            inputs['catalog'].write_text(SOURCE_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            info = t.out / 'preview/shows/x/INFO.yaml'
            lines = info.read_text().splitlines()

            t.assertIn('    source: Rule Source', lines)

        with t.subTest('a new extra takes its own key beside a kept folder'):
            folder = t.root.parent / 'kept-folder'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            inputs['catalog'].write_text(KEPT_FOLDER_CATALOG)
            with inputs['listing'].open('a') as listing:
                listing.write('f\t1\tNew/Clip.mkv\n')
            with inputs['streams'].open('a') as streams:
                streams.write(
                    'New/Clip.mkv\t1\tMatroska\t60\t\tAVC\t\t1280\t720\t'
                    '8\t\t\ten:AAC:2:\t\t\n'
                )
            old_info = inputs['texts'] / 'shows/x/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text('files:\n  extras:\n    group: OLD\n')

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            info = t.out / 'preview/shows/x/INFO.yaml'
            lines = info.read_text().splitlines()

            t.assertEqual(
                lines,
                [
                    'files:',
                    '  x.clip.mkv:',
                    '    resolution: 720p',
                    '    video: AVC',
                    '    audio: AAC 2.0',
                    '    languages: en',
                    '  x.s01e01.mkv:',
                    '    resolution: 1080p',
                    '    source: WEB-DL',
                    '    video: AVC',
                    '    audio: AAC 2.0',
                    '    languages: en',
                    '    group: GRP',
                    '  extras:',
                    '    group: OLD',
                ],
            )

        with t.subTest('a rule title sets the file name of an episode'):
            folder = t.root.parent / 'title'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            inputs['catalog'].write_text(TITLE_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()

            t.assertIn(f'move\t{NEW}\tshows/x/x.s01e01.rule.title.mkv\t', rows)

        with t.subTest('a rule name sets the file name of an extra'):
            folder = t.root.parent / 'name'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            inputs['catalog'].write_text(NAME_CATALOG)
            with inputs['listing'].open('a') as listing:
                listing.write('f\t1\tNew/Clip.mkv\n')

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()

            t.assertIn(
                'move\tNew/Clip.mkv\tshows/x/extras/x.rule.name.mkv\t', rows
            )

        with t.subTest('a two-episode file passes the check with both codes'):
            folder = t.root.parent / 'two-episodes'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            count = COUNT_CATALOG.replace('count = 1', 'count = 2')
            inputs['catalog'].write_text(count)
            with inputs['listing'].open('a') as listing:
                listing.write(f'f\t1\t{TWO_EPISODES}\n')
            with inputs['streams'].open('a') as streams:
                streams.write(
                    f'{TWO_EPISODES}\t1\tMatroska\t60\t\tAVC\t\t1920\t1080\t'
                    '8\t\t\ten:AAC:2:\t\t\n'
                )

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            info = t.out / 'preview/shows/x/INFO.yaml'
            lines = info.read_text().splitlines()
            problems = check_plan(inputs['listing'], plan).problems

            t.assertIn(
                f'move\t{TWO_EPISODES}\tshows/x/x.s01e02e03.mkv\t', rows
            )
            t.assertIn('  s01e01-s01e03:', lines)
            t.assertEqual(problems, [])

        with t.subTest('episode_digits sets the width of codes and keys'):
            folder = t.root.parent / 'episode-digits'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            seasons = 'regular_seasons = 1\n'
            catalog = COUNT_CATALOG.replace('count = 1', 'count = 2')
            inputs['catalog'].write_text(
                catalog.replace(seasons, f'{seasons}episode_digits = 3\n')
            )
            with inputs['listing'].open('a') as listing:
                listing.write(f'f\t1\t{TWO_EPISODES}\n')
            with inputs['streams'].open('a') as streams:
                streams.write(
                    f'{TWO_EPISODES}\t1\tMatroska\t60\t\tAVC\t\t1920\t1080\t'
                    '8\t\t\ten:AAC:2:\t\t\n'
                )

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            info = t.out / 'preview/shows/x/INFO.yaml'
            lines = info.read_text().splitlines()

            t.assertIn(
                f'move\t{TWO_EPISODES}\tshows/x/x.s01e002e003.mkv\t', rows
            )
            t.assertIn('  s01e001-s01e003:', lines)

        with t.subTest('a two-episode file takes its first code'):
            folder = t.root.parent / 'count'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            with inputs['listing'].open('a') as listing:
                listing.write(f'f\t1\t{TWO_EPISODES}\n')

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()

            t.assertIn(f'move\t{TWO_EPISODES}\tshows/x/x.s01e02.mkv\t', rows)

        with t.subTest('a subtitle name off the convention fails the check'):
            folder = t.root.parent / 'subtitle-name'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            with inputs['listing'].open('a') as listing:
                listing.write(f'f\t1\t{NEW_SUBTITLE}\n')

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            table = plan.read_text()
            plan.write_text(
                table.replace('x.s01e01.en.srt', 'x.s01e01.sdh.srt')
            )
            problems = check_plan(inputs['listing'], plan).problems

            t.assertEqual(
                problems, ['not a subtitle name: shows/x/x.s01e01.sdh.srt']
            )

        with t.subTest('an unknown rule action stops the plan'):
            folder = t.root.parent / 'unknown-action'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            inputs['catalog'].write_text(UNKNOWN_ACTION_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                "unknown action: 'kepe'; rule '^New/'; one of delete, keep, "
                'or remove',
            )

        with t.subTest('a movie of another form than a name stops the plan'):
            folder = t.root.parent / 'slash-movie'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            inputs['catalog'].write_text(SLASH_MOVIE_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )

            t.assertEqual(
                str(caught.exception),
                (
                    "bad movie in the rule '[.]S01E01[.]': 'a/b.2001'; a "
                    'text of words of a-z and 0-9, with one dot or hyphen '
                    'between words'
                ),
            )

        with t.subTest('a kept library folder stays where it is'):
            folder = t.root.parent / 'keep'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            old_info_copy(inputs['texts'], 'shows/x/INFO.yaml')
            inputs['catalog'].write_text(KEEP_CATALOG)
            with inputs['listing'].open('a') as listing:
                listing.write(
                    'd\t0\tmovies\nd\t0\tmovies/film.2001\n'
                    + ''.join(f'f\t1\t{path}\n' for path in MOVIE_FOLDER_FILES)
                )

            write_plan(**inputs, verified_on='2001-02-03', out=t.out)
            rows = plan.read_text().splitlines()
            text = (t.out / 'PLAN.txt').read_text()
            problems = check_plan(inputs['listing'], plan).problems

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tshows/x/x.s01e01.mkv\t'
                        '_removed/shows/x/x.s01e01.mkv\t'
                    ),
                    f'move\t{NEW}\tshows/x/x.s01e01.mkv\t',
                    (
                        'keep\tmovies/film.2001/INFO.yaml\t'
                        'movies/film.2001/INFO.yaml\t'
                    ),
                    (
                        'keep\tmovies/film.2001/film.2001-poster.jpg\t'
                        'movies/film.2001/film.2001-poster.jpg\t'
                    ),
                    (
                        'keep\tmovies/film.2001/film.2001.en.srt\t'
                        'movies/film.2001/film.2001.en.srt\t'
                    ),
                    (
                        'keep\tmovies/film.2001/film.2001.mkv\t'
                        'movies/film.2001/film.2001.mkv\t'
                    ),
                    (
                        'remove\tmovies/film.2001/film.2001.nfo\t'
                        '_removed/movies/film.2001/film.2001.nfo\t'
                    ),
                    'remove\tshows/x/INFO.yaml\t_removed/shows/x/INFO.yaml\t',
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tNew\t\t',
                ],
            )
            t.assertIn(
                'folder: movies/film.2001\n'
                '\n'
                'INFO.yaml\n'
                'was: here, this file stays\n'
                '\n'
                'film.2001-poster.jpg\n'
                'was: here, this file stays\n'
                '\n'
                'film.2001.en.srt\n'
                'was: here, this file stays\n'
                '\n'
                'film.2001.mkv\n'
                'was: here, this file stays\n'
                '\n'
                'folder: _removed/movies/film.2001\n',
                text,
            )
            t.assertEqual(problems, [])

        with t.subTest('a kept library folder passes the preflight'):
            root = folder / 'drive'
            files = {**DRIVE, **dict.fromkeys(MOVIE_FOLDER_FILES, b'k')}
            for path, data in files.items():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(data)
                os.utime(root / path, ns=(0, 0))
            before = drive_files(root)
            journal = folder / 'journal.tsv'
            run = t.enterContext(
                drive_run(inputs['listing'], plan, root, journal)
            )

            failures = run.failures

            t.assertEqual(failures, [])

        with t.subTest('a real run leaves each kept file in place'):
            applied = list(run.apply(real=True))
            problems = run.verify_problems
            count = run.done_count
            kept = drive_files(root / 'movies/film.2001')
            named = {
                path
                for entry in Journal(journal).entries
                for path in (entry.row.old, entry.row.new)
            }  # fmt: skip

            t.assertEqual(
                applied,
                [
                    'make folder: _removed',
                    'make folder: _removed/shows',
                    'make folder: _removed/shows/x',
                    (
                        'remove: shows/x/x.s01e01.mkv -> '
                        '_removed/shows/x/x.s01e01.mkv'
                    ),
                    f'move: {NEW} -> shows/x/x.s01e01.mkv',
                    'make folder: _removed/movies',
                    'make folder: _removed/movies/film.2001',
                    (
                        'remove: movies/film.2001/film.2001.nfo -> '
                        '_removed/movies/film.2001/film.2001.nfo'
                    ),
                    'remove: shows/x/INFO.yaml -> _removed/shows/x/INFO.yaml',
                    'create: shows/x/INFO.yaml',
                    'removed folder: New',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(count, 6)
            t.assertEqual(
                kept,
                dict.fromkeys(
                    [
                        'INFO.yaml',
                        'film.2001-poster.jpg',
                        'film.2001.en.srt',
                        'film.2001.mkv',
                    ],
                    (b'k', 0),
                ),
            )
            t.assertEqual(
                named & set(MOVIE_FOLDER_FILES),
                {'movies/film.2001/film.2001.nfo'},
            )

        with t.subTest('undo moves the files back and leaves each kept file'):
            undone = list(run.undo(real=True))

            after = drive_files(root)

            t.assertEqual(
                undone,
                [
                    'make folder: New',
                    'remove new file: shows/x/INFO.yaml',
                    (
                        'move back: _removed/shows/x/INFO.yaml -> '
                        'shows/x/INFO.yaml'
                    ),
                    (
                        'move back: _removed/movies/film.2001/film.2001.nfo '
                        '-> movies/film.2001/film.2001.nfo'
                    ),
                    'remove new folder: _removed/movies/film.2001',
                    'remove new folder: _removed/movies',
                    f'move back: shows/x/x.s01e01.mkv -> {NEW}',
                    (
                        'move back: _removed/shows/x/x.s01e01.mkv -> '
                        'shows/x/x.s01e01.mkv'
                    ),
                    'remove new folder: _removed/shows/x',
                    'remove new folder: _removed/shows',
                    'remove new folder: _removed',
                ],
            )
            t.assertEqual(after, before)

        with t.subTest('preflight refuses a missing kept file'):
            (root / 'movies/film.2001/film.2001.mkv').unlink()

            failures = run.failures

            t.assertEqual(
                failures, ['old path missing: movies/film.2001/film.2001.mkv']
            )

    def test_show_rules_with_different_regular_seasons(t) -> None:
        t.inputs['listing'].write_text(
            listing_of(['new/Show.Y.S01E01.mkv', 'new/Show.Y.S01E02.mkv'])
        )
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^new/Show\\.Y\\.S01E01'\nshow = 'y'\n"
            'regular_seasons = 2\n\n'
            "[[rule]]\nmatch = '^new/'\nshow = 'y'\nregular_seasons = 1\n"
        )

        with t.assertRaises(ValueError) as caught:
            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

        t.assertEqual(
            str(caught.exception),
            'show rules with different regular_seasons: y; '
            "rules '^new/' and '^new/Show\\.Y\\.S01E01'",
        )

    def test_thumb_without_a_video(t) -> None:
        thumb = 'new/Show.Y.S01E01-thumb.jpg'
        show = "[[rule]]\nmatch = '^new/'\nshow = 'y'\nregular_seasons = 1\n"
        t.inputs['listing'].write_text(listing_of([thumb]))

        for name, catalog in (
            ('stops at a thumb that no video joins', show),
            (
                'stops with an action rule after the rule that fits it',
                f"{show}\n[[rule]]\nmatch = 'thumb'\naction = 'delete'\n",
            ),
        ):
            with t.subTest(name):
                t.inputs['catalog'].write_text(catalog)

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'thumb without a video: {thumb}; give it an action rule '
                    'above each rule that fits it',
                )

    def test_late_thumb(t) -> None:
        kept = ['shows/x/INFO.yaml', 'shows/x/x.s01e01.mkv']
        late = 'late/Show.X.S01E01.WEB-GRP-thumb.jpg'
        thumb = 'shows/x/x.s01e01-thumb.jpg'
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^late/'\nshow = 'x'\nregular_seasons = 1\n"
        )

        with t.subTest('joins the kept video of its episode'):
            t.inputs['listing'].write_text(listing_of([*kept, late]))

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(f'move\t{late}\t{thumb}\t', rows)

        with t.subTest('plan stops at a kept thumb at its new path'):
            t.inputs['listing'].write_text(listing_of([*kept, thumb, late]))

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'new path used 2 times: {thumb}; {late} by its video '
                f"shows/x/x.s01e01.mkv and {thumb} kept by rule '^shows/'; "
                "give each of these files but 1 a rule with action = 'remove' "
                'above each rule that fits it',
            )

    def test_rare_image_forms(t) -> None:
        show = "show = 'x'\nregular_seasons = 1\n"
        film = "movie = 'f.2001'\n"
        episode, movie = 'in/X.S01E01.mkv', 'in/f.mkv'
        for name, keys, video, old, new in (
            ('a thumb in another case', show, episode,
             'in/X.S01E01-Thumb.jpg', 'shows/x/x.s01e01-thumb.jpg'),
            ('an image of an episode named -Thumb', show,
             'in/X.S01E01.Green-Thumb.mkv', 'in/X.S01E01.Green-Thumb.jpg',
             'shows/x/x.s01e01.green-thumb.jpg'),
            ('an image of a film named -Thumb', film, 'in/Tom-Thumb.mkv',
             'in/Tom-Thumb.jpg', 'movies/f.2001/f.2001.jpg'),
            ('an actor image of a show', show, episode, 'in/.actors/A_B.tbn',
             'shows/x/.actors/A_B.tbn'),
            ('an actor image of a film', film, movie, 'in/.actors/A_B.tbn',
             'movies/f.2001/.actors/A_B.tbn'),
            ('a further fanart image of a show', show, episode,
             'in/Fanart1.jpg', 'shows/x/fanart1.jpg'),
            ('a further fanart image of a season', show, episode,
             'in/season1-fanart2.jpg', 'shows/x/season01-fanart2.jpg'),
            ('a further fanart image of a film', film, movie,
             'in/f-fanart1.jpg', 'movies/f.2001/f.2001-fanart1.jpg'),
            ('a further fanart image in another folder', film, movie,
             'in/art/f-fanart1.jpg', 'movies/f.2001/f.2001-fanart1.jpg'),
            ('a further fanart image with a web address', film,
             'in/f-www.x.example.mkv', 'in/f-www.x.example-fanart1.jpg',
             'movies/f.2001/f.2001-fanart1.jpg'),
        ):  # fmt: skip
            with t.subTest(name):
                t.inputs['listing'].write_text(listing_of([video, old]))
                t.inputs['catalog'].write_text(
                    f"[[rule]]\nmatch = '^in/'\n{keys}"
                )

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()
                problems = check_plan(
                    t.inputs['listing'], t.out / 'plan.tsv'
                ).problems

                t.assertIn(f'move\t{old}\t{new}\t', rows)
                t.assertEqual(problems, [])

    def test_rare_image_forms_in_place(t) -> None:
        keep = "[[rule]]\nmatch = 'Thumb'\naction = 'keep'\n\n"
        show, film = 'shows/x', 'movies/film.one.2001'
        for name, folder, video, image, first in (
            ('a thumb in another case', show, 'x.s01e01.mkv',
             'x.s01e01-Thumb.jpg', ''),
            ('a kept thumb of a video that gets a new name', show,
             'X.S01E01.mkv', 'X.S01E01-Thumb.jpg', keep),
            ('a further fanart image in another case', show, 'x.s01e01.mkv',
             'Fanart1.jpg', ''),
            ('a further fanart image of an episode', show, 'x.s01e01.mkv',
             'x.s01e01-fanart1.jpg', ''),
            ('an actor image', show, 'x.s01e01.mkv', '.actors/A_B.tbn', ''),
            ('a further fanart image of a film in another case', film,
             'film.one.2001.mkv', 'Film.One.2001-fanart1.jpg', ''),
        ):  # fmt: skip
            with t.subTest(name):
                path = f'{folder}/{image}'
                t.inputs['listing'].write_text(
                    listing_of([f'{folder}/{video}', path])
                )
                t.inputs['catalog'].write_text(
                    f"{first}[[rule]]\nmatch = '^shows/'\nshow = 'x'\n"
                    "regular_seasons = 1\nrest = 'remove'\n\n"
                    "[[rule]]\nmatch = '^movies/'\nmovie = 'film.one.2001'\n"
                )

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                t.assertIn(f'keep\t{path}\t{path}\t', rows)

    def test_rare_image_forms_under_rest(t) -> None:
        thumb = 'in/X.S01E09-Thumb.jpg'
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^in/'\nshow = 'x'\nregular_seasons = 1\n"
            "rest = 'remove'\n"
        )
        for name, images, stop in (
            ('2 further fanart images of one new path',
             ['in/Season 1/fanart1.jpg', 'in/fanart1.jpg'],
             ('new path used 2 times: shows/x/fanart1.jpg; '
              "in/Season 1/fanart1.jpg by rule '^in/' and in/fanart1.jpg by "
              "rule '^in/'; give each of these files but 1 a rule with "
              "action = 'remove' above each rule that fits it")),
            ('a thumb in another case without a video', [thumb],
             (f'thumb without a video: {thumb}; give it an action rule above '
              'each rule that fits it')),
        ):  # fmt: skip
            with t.subTest(name):
                t.inputs['listing'].write_text(
                    listing_of(['in/X.S01E01.mkv', *images])
                )

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(str(caught.exception), stop)

    def test_late_episode_nfo(t) -> None:
        kept = ['shows/x/INFO.yaml', 'shows/x/x.s01e01.mkv']
        late = 'late/Show.X.S01E01.WEB-GRP.nfo'
        nfo = 'shows/x/x.s01e01.nfo'
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^late/'\nshow = 'x'\nregular_seasons = 1\n"
        )
        (t.inputs['texts'] / 'late').mkdir()
        (t.inputs['texts'] / late).write_text(
            '<episodedetails><title>One</title></episodedetails>'
        )

        with t.subTest('joins the kept video of its episode'):
            t.inputs['listing'].write_text(listing_of([*kept, late]))

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(f'move\t{late}\t{nfo}\t', rows)

        with t.subTest('plan stops at a kept .nfo file at its new path'):
            t.inputs['listing'].write_text(listing_of([*kept, nfo, late]))

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'new path used 2 times: {nfo}; {late} by its video '
                f"shows/x/x.s01e01.mkv and {nfo} kept by rule '^shows/'",
            )

    def test_late_files_of_a_placed_episode(t) -> None:
        one = 'staging/Show.X.S01E01.WEB-GRP.mkv'
        special = 'staging/Show.X.S00E01.WEB-GRP.mkv'
        both = 'staging/Show.X.S01E01E02.WEB-GRP.mkv'
        labelled = 'staging/Show.X.S01E01.Extended.mkv'
        t.write_late_rules()

        for name, video, late, new in (
            ('a subtitle', one, 'S01E01.en.srt', 'x.s01e01.en.srt'),
            ('a .nfo file', one, 'S01E01.nfo', 'x.s01e01.nfo'),
            ('a subtitle of a special', special, 'S00E01.en.srt',
             'x.s00e01.en.srt'),
            ('a .nfo file of a special', special, 'S00E01.nfo',
             'x.s00e01.nfo'),
            ('a subtitle with each code', both, 'S01E01E02.en.srt',
             'x.s01e01.en.srt'),
            ('a subtitle with the first code', both, 'S01E01.en.srt',
             'x.s01e01.en.srt'),
            ('a .nfo file with each code', both, 'S01E01E02.nfo',
             'x.s01e01.nfo'),
            ('a .nfo file with the first code', both, 'S01E01.nfo',
             'x.s01e01.nfo'),
            ('a labelled subtitle of a labelled video', labelled,
             'S01E01.Extended.en.srt', 'x.s01e01.extended.en.srt'),
            ('a labelled .nfo file of a labelled video', labelled,
             'S01E01.Extended.nfo', 'x.s01e01.extended.nfo'),
            ('a plain subtitle of a labelled video', labelled,
             'S01E01.en.srt', 'x.s01e01.extended.en.srt'),
            ('a thumb', one, 'S01E01-thumb.jpg', 'x.s01e01-thumb.jpg'),
            ('a thumb in another case', one, 'S01E01-Thumb.jpg',
             'x.s01e01-thumb.jpg'),
            ('a thumb with each code', both, 'S01E01E02-thumb.jpg',
             'x.s01e01-thumb.jpg'),
            ('a labelled thumb of a labelled video', labelled,
             'S01E01.Extended-thumb.jpg', 'x.s01e01.extended-thumb.jpg'),
        ):  # fmt: skip
            with t.subTest(name):
                late = f'late/Show.X.{late}'
                t.write_late(late, [video])

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()
                problems = check_plan(
                    t.inputs['listing'], t.out / 'plan.tsv'
                ).problems

                t.assertIn(f'move\t{late}\tshows/x/{new}\t', rows)
                t.assertEqual(problems, [])

    def test_late_files_without_one_placed_episode(t) -> None:
        one = 'staging/Show.X.S01E01.WEB-GRP.mkv'
        copy = 'staging/Show.X.S01E01.Extended.mkv'
        both = 'staging/Show.X.S01E01E02.WEB-GRP.mkv'
        subtitle_stop = 'subtitle without a video: {}; no video matches it'
        nfo_stop = (
            ".nfo file without a video: {}; give it a rule with action = 'keep' "
            "(it stays at its path) or 'remove' (it moves under _removed/) "
            'above each rule that fits it'
        )
        thumb_stop = (
            'thumb without a video: {}; give it an action rule above each '
            'rule that fits it'
        )
        t.write_late_rules()

        for name, videos, late, stop in (
            ('a subtitle beside 2 videos', [one, copy], 'late/Show.X.S01E01.srt',
             subtitle_stop),
            ('a .nfo file beside 2 videos', [one, copy],
             'late/Show.X.S01E01.nfo', nfo_stop),
            ('a subtitle of the second code', [both], 'late/Show.X.S01E02.srt',
             subtitle_stop),
            ('a .nfo file of the second code', [both],
             'late/Show.X.S01E02.nfo', nfo_stop),
            ('a .nfo file in the folder of the video', [one],
             'staging/Other.S01E01.nfo', nfo_stop),
            ('a labelled subtitle beside a plain video', [one],
             'late/Show.X.S01E01.Extended.en.srt', subtitle_stop),
            ('a labelled .nfo file beside a plain video', [one],
             'late/Show.X.S01E01.Extended.nfo', nfo_stop),
            ('a thumb beside 2 videos', [one, copy],
             'late/Show.X.S01E01-thumb.jpg', thumb_stop),
            ('a thumb of the second code', [both],
             'late/Show.X.S01E02-thumb.jpg', thumb_stop),
            ('a thumb in the folder of the video', [one],
             'staging/Other.S01E01-thumb.jpg', thumb_stop),
            ('a labelled thumb beside a plain video', [one],
             'late/Show.X.S01E01.Extended-thumb.jpg', thumb_stop),
        ):  # fmt: skip
            with t.subTest(name):
                t.write_late(late, videos)

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(str(caught.exception), stop.format(late))

    def test_note_of_the_late_files_of_kept_videos(t) -> None:
        kept = ['shows/x/x.s01e01.mkv', 'shows/x/x.s01e02.mkv']
        thumb = 'late/A\u2800/Show.X.S01E01-thumb.jpg'
        subtitle = 'late/Show.X.S01E01.srt'
        end = (
            ' with the video shows/x/x.s01e01.mkv; plan.tsv holds the full '
            'list'
        )
        one = f'note: 1 late file joins a kept video, such as {subtitle}{end}'
        three = (
            'note: 3 late files join kept videos, such as '
            f'late/A\\u2800/Show.X.S01E01-thumb.jpg{end}'
        )
        t.write_late_rules()

        for name, files, late, expected in (
            ('0 late files', ['staging/Show.X.S01E03.mkv'],
             'late/Show.X.S01E03.srt', []),
            ('1 late file', [], subtitle, [one]),
            ('3 late files', [thumb, subtitle], 'late/Show.X.S01E02.nfo',
             [three]),
        ):  # fmt: skip
            with t.subTest(name):
                t.write_late(late, [*kept, *files])

                ret = write_plan(
                    **t.inputs, verified_on='2001-02-03', out=t.out
                )
                notes = [note for note in ret.notes if ' late file' in note]

                t.assertEqual(notes, expected)

    def write_late_rules(t) -> None:
        """Write a catalog that keeps `shows/` and places each other video
        and late file in the show `x`."""
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = 'Extended'\nshow = 'x'\nregular_seasons = 1\n"
            "label = 'extended'\n\n"
            "[[rule]]\nmatch = '^(staging|late)/'\nshow = 'x'\n"
            'regular_seasons = 1\n'
        )

    def write_late(t, late: str, videos: list[str]) -> None:
        """Write the listing of `videos` and of the file `late`, and the text
        copy of a `.nfo` file."""
        t.inputs['listing'].write_text(listing_of([*videos, late]))
        if late.endswith('.nfo'):
            text = t.inputs['texts'] / late
            text.parent.mkdir(exist_ok=True)
            text.write_text(
                '<episodedetails><title>One</title></episodedetails>'
            )

    def test_film_folder(t) -> None:
        film = 'staging/X.The.Film.2001'
        stem = 'shows/x/s01.the.film.2001/x.s00e900.the.film'
        t.inputs['listing'].write_text(
            listing_of(
                [
                    f'{film}.mkv',
                    f'{film}.en.srt',
                    f'{film}-thumb.jpg',
                    f'{film}.nfo',
                ]
            )
        )
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\nregular_seasons = 2\n"
            "season = 0\nepisode = 900\ntitle = 'the.film'\n"
            "film_folder = 's01.the.film.2001'\n"
        )
        (t.inputs['texts'] / 'staging').mkdir()
        (t.inputs['texts'] / f'{film}.nfo').write_text(
            '<episodedetails><title>The Film</title></episodedetails>'
        )

        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        info = (t.out / 'preview/shows/x/INFO.yaml').read_text()
        problems = check_plan(t.inputs['listing'], t.out / 'plan.tsv').problems

        t.assertEqual(
            rows,
            [
                f'move\t{film}-thumb.jpg\t{stem}-thumb.jpg\t',
                f'move\t{film}.en.srt\t{stem}.en.srt\t',
                f'move\t{film}.mkv\t{stem}.mkv\t',
                f'move\t{film}.nfo\t{stem}.nfo\t',
                'create\t\tshows/x/INFO.yaml\t',
                'rmdir\tstaging\t\t',
            ],
        )
        t.assertIn('  x.s00e900.the.film.mkv:', info.splitlines())
        t.assertEqual(problems, [])

    def test_films_in_two_film_folders(t) -> None:
        t.inputs['listing'].write_text(
            listing_of(['staging/Film.One.mkv', 'staging/Film.Two.mkv'])
        )
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/Film.One'\nshow = 'x'\n"
            'regular_seasons = 2\nseason = 0\nepisode = 900\n'
            "title = 'film.one'\nfilm_folder = 's01.1.film.one'\n\n"
            "[[rule]]\nmatch = '^staging/Film.Two'\nshow = 'x'\n"
            'regular_seasons = 2\nseason = 0\nepisode = 901\n'
            "title = 'film.two'\nfilm_folder = 's01.2.film.two'\n"
        )

        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        lines = (t.out / 'preview/shows/x/INFO.yaml').read_text().splitlines()

        t.assertIn('  x.s00e900.film.one.mkv:', lines)
        t.assertIn('  x.s00e901.film.two.mkv:', lines)

    def test_new_info_file_at_a_kept_info_file(t) -> None:
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^late/'\nshow = 'x'\nregular_seasons = 1\n"
        )
        t.inputs['listing'].write_text(
            listing_of(['shows/x/INFO.yaml', 'late/Show.X.S01E02.WEB-GRP.mkv'])
        )

        with t.assertRaises(ValueError) as caught:
            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

        t.assertEqual(
            str(caught.exception),
            'new path used 2 times: shows/x/INFO.yaml; shows/x/INFO.yaml '
            "kept by rule '^shows/' and the new file that plan creates",
        )

    def test_late_film_files(t) -> None:
        film = f'{SAGA_TWO}/saga.two.2002.mkv'
        library = [film, f'{SAGA_TWO}/INFO.yaml']
        staged = 'staging/new/saga.two.mkv'
        texts = t.inputs['texts']
        (texts / SAGA_TWO).mkdir(parents=True)
        (texts / SAGA_TWO / 'INFO.yaml').write_text(SAGA_TWO_INFO)
        (texts / 'staging/late').mkdir(parents=True)
        (texts / SAGA_LATE_NFO).write_text(KODI_NFO_TEXT)
        cases = [
            (
                'a .nfo file joins a film whose folder takes a new name',
                SAGA_RENAME_RULES,
                [*library, SAGA_LATE_NFO],
                [
                    f'move\t{film}\tmovies/saga.two/saga.two.mkv\t',
                    f'move\t{SAGA_LATE_NFO}\tmovies/saga.two/saga.two.nfo\t',
                ],
            ),
            (
                'a subtitle joins a film whose folder takes a new name',
                SAGA_RENAME_RULES,
                [*library, 'staging/late/saga.two.en.srt'],
                [
                    f'move\t{film}\tmovies/saga.two/saga.two.mkv\t',
                    (
                        'move\tstaging/late/saga.two.en.srt\t'
                        'movies/saga.two/saga.two.en.srt\t'
                    ),
                ],
            ),
            (
                'a .nfo file joins a film from another staging folder',
                SAGA_KEPT_RULES,
                [staged, SAGA_LATE_NFO],
                [
                    f'move\t{staged}\tmovies/saga.two/saga.two.mkv\t',
                    f'move\t{SAGA_LATE_NFO}\tmovies/saga.two/saga.two.nfo\t',
                ],
            ),
        ]

        for name, rules, files, expected in cases:
            with t.subTest(name):
                t.inputs['catalog'].write_text(rules)
                t.inputs['listing'].write_text(listing_of(files))

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()
                problems = check_plan(
                    t.inputs['listing'], t.out / 'plan.tsv'
                ).problems
                moves = [
                    row
                    for row in rows
                        if row.startswith('move\t')
                ]  # fmt: skip

                t.assertCountEqual(moves, expected)
                t.assertEqual(problems, [])

        with t.subTest('stops when a placed and a kept video fit'):
            kept = 'movies/saga.two/saga.two.mkv'
            t.inputs['catalog'].write_text(SAGA_COPIES_RULES)
            t.inputs['listing'].write_text(
                listing_of([kept, staged, SAGA_LATE_NFO])
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'.nfo file without a video: {SAGA_LATE_NFO}'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

    def test_video_of_a_rule_without_show(t) -> None:
        path = 'New/Show.X.S01E01.mkv'
        t.inputs['listing'].write_text(listing_of([path]))

        for name, fields in (
            ('stops at an episode', ''),
            (
                'stops with an action rule after the rule that fits it',
                "\n[[rule]]\nmatch = '^New/'\naction = 'delete'\n",
            ),
        ):
            with t.subTest(name):
                t.inputs['catalog'].write_text(
                    f"[[rule]]\nmatch = '^New/'\n{fields}"
                )

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'unplanned files: {path}; give each an action rule '
                    'above each rule that fits it',
                )

    def test_episode_files_of_two_videos_of_one_stem(t) -> None:
        stem = 'staging/Show.X.S01E01'
        videos = [f'{stem}.mkv', f'{stem}.mp4']
        thumb = f'{stem}-thumb.jpg'
        nfo = f'{stem}.nfo'
        show = (
            "[[rule]]\nmatch = '^staging/'\nshow = 'x'\nregular_seasons = 1\n"
        )
        t.inputs['catalog'].write_text(show)
        (t.inputs['texts'] / 'staging').mkdir()
        (t.inputs['texts'] / nfo).write_text(
            '<episodedetails><title>One</title></episodedetails>'
        )

        for name, path, word, way in (
            ('stops on a thumb', thumb, 'thumb',
             '; give it an action rule above each rule that fits it'),
            ('stops on a .nfo file', nfo, '.nfo file', ''),
        ):  # fmt: skip
            with t.subTest(name):
                t.inputs['listing'].write_text(listing_of([*videos, path]))

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'cannot choose a copy for the {word}: {path}; '
                    f'{stem}.mkv, {stem}.mp4{way}',
                )

        with t.subTest('follows the video that stays'):
            t.inputs['catalog'].write_text(
                f"[[rule]]\nmatch = '^{stem}[.]mp4$'\naction = 'remove'\n\n"
                + show
            )
            t.inputs['listing'].write_text(listing_of([*videos, thumb, nfo]))

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(f'move\t{thumb}\tshows/x/x.s01e01-thumb.jpg\t', rows)
            t.assertIn(f'move\t{nfo}\tshows/x/x.s01e01.nfo\t', rows)

    def test_tvshow_nfo_of_two_files(t) -> None:
        texts = t.inputs['texts']
        files = [
            'shows/x/INFO.yaml',
            'shows/x/x.s01e01.mkv',
            'late/tvshow.nfo',
        ]
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n\n"
            "[[rule]]\nmatch = '^late/'\nshow = 'x'\nregular_seasons = 1\n"
        )
        (texts / 'late/Season 1').mkdir(parents=True)
        for path in ('late/tvshow.nfo', 'late/Season 1/TVSHOW.nfo'):
            (texts / path).write_text('<tvshow><title>X</title></tvshow>')

        for label, other, sources in (
            (
                'two-files',
                'late/Season 1/TVSHOW.nfo',
                (
                    "late/Season 1/TVSHOW.nfo by rule '^late/' and "
                    "late/tvshow.nfo by rule '^late/'"
                ),
            ),
            (
                'a-file-and-a-kept-file',
                'shows/x/tvshow.nfo',
                (
                    "late/tvshow.nfo by rule '^late/' and "
                    "shows/x/tvshow.nfo kept by rule '^shows/'"
                ),
            ),
        ):
            with t.subTest(label):
                t.inputs['listing'].write_text(listing_of([*files, other]))

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'new path used 2 times: shows/x/tvshow.nfo; {sources}',
                )

    def test_artwork_with_a_web_address(t) -> None:
        video = 'x/film.one.2001.1080p.bluray-www.x.example'
        files = [
            f'{video}.mkv',
            f'{video}-poster.jpg',
            f'{video}-sample.jpg',
            'x/www.x.example-poster.jpg',
        ]
        t.inputs['listing'].write_text(listing_of(files))

        with t.subTest('places the artwork of a video beside its film'):
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '^x/'\nmovie = 'film.one.2001'\n"
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(
                f'move\t{video}-poster.jpg\t'
                'movies/film.one.2001/film.one.2001-poster.jpg\t',
                rows,
            )
            t.assertIn(
                f'remove\t{video}-sample.jpg\t_removed/{video}-sample.jpg\t',
                rows,
            )
            t.assertIn(
                'remove\tx/www.x.example-poster.jpg\t'
                '_removed/x/www.x.example-poster.jpg\t',
                rows,
            )

        with t.subTest('a rule with an action decides first'):
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '^x/'\naction = 'remove'\n"
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(
                f'remove\t{video}-poster.jpg\t_removed/{video}-poster.jpg\t',
                rows,
            )

        with t.subTest('the thumb of an episode with a web address'):
            episode = 's/Show.X.S01E01.WEB-www.x.example'
            t.inputs['listing'].write_text(
                listing_of([f'{episode}.mkv', f'{episode}-thumb.jpg'])
            )
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '^s/'\nshow = 'x'\nregular_seasons = 1\n"
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(
                f'move\t{episode}-thumb.jpg\tshows/x/x.s01e01-thumb.jpg\t',
                rows,
            )

    def test_note_of_release_notes_that_do_not_decode(t) -> None:
        for name, keys, data, count in (
            ('no key', '', b'Caf\xe9\n', 1),
            ('an undefined byte', "encoding = 'cp1252'\n", b'a\x81\n', 1),
            ('a code page', "encoding = 'cp1252'\n", b'Caf\xe9\n', 0),
            ('U+FFFD in the source', '', b'\xef\xbf\xbd\n', 0),
        ):
            with t.subTest(name):
                folder = t.root.parent / name.replace(' ', '-')
                folder.mkdir()
                inputs = listed_inputs(
                    folder,
                    {'New/notes.nfo': ''},
                    ['New/notes.nfo', 'New/Film.One.2001.1080p.WEB-DL.mkv'],
                    "[[rule]]\nmatch = 'notes'\nreadme = true\n"
                    f"movie = 'film.one.2001'\n{keys}"
                    "[[rule]]\nmatch = '^New/'\nmovie = 'film.one.2001'\n",
                )
                (inputs['texts'] / 'New/notes.nfo').write_bytes(data)

                library = write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )
                notes = library.notes

                t.assertEqual(
                    notes,
                    [
                        (
                            'note: the source of 1 README.md file holds bytes '
                            'that do not decode, such as New/notes.nfo: set '
                            "encoding = 'cp437' or 'cp1252' in the readme "
                            'rule of the source'
                        )
                    ]
                    * count,
                )

    def test_note_of_release_notes_after_a_byte_order_mark(t) -> None:
        for name, data in (
            ('UTF-8', b'\xef\xbb\xbfCaf\xe9\n'),
            ('UTF-16', b'\xff\xfea\x00\n'),
        ):
            with t.subTest(name):
                folder = t.root.parent / name
                folder.mkdir()
                inputs = listed_inputs(
                    folder,
                    {'New/notes.nfo': ''},
                    ['New/notes.nfo', 'New/Film.One.2001.1080p.WEB-DL.mkv'],
                    "[[rule]]\nmatch = 'notes'\nreadme = true\n"
                    "movie = 'film.one.2001'\nencoding = 'cp437'\n"
                    "[[rule]]\nmatch = '^New/'\nmovie = 'film.one.2001'\n",
                )
                (inputs['texts'] / 'New/notes.nfo').write_bytes(data)

                library = write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )
                notes = library.notes

                t.assertEqual(
                    notes,
                    [
                        (
                            'note: the source of 1 README.md file holds text '
                            'after its byte order mark that does not decode, '
                            'such as New/notes.nfo'
                        )
                    ],
                )

    def test_release_notes_in_a_code_page(t) -> None:
        note, video = 'New/notes.nfo', 'New/Film.One.2001.mkv'
        readme = 'movies/film.one.2001/README.md'
        copy = t.inputs['texts'] / note
        copy.parent.mkdir(exist_ok=True)
        for name, encoding, data, expected in (
            ('cp437', 'cp437', b'\xdb\xb2 One\r\n', '\u2588\u2593 One\n'),
            (
                'cp437 control bytes',
                'cp437',
                b'a\x01\x1f\x7f\tb\n',
                'a\\x01\\x1f\\x7f\\tb\n',
            ),
            (
                'cp1252',
                'cp1252',
                b'Caf\xe9 \x93a\x94\n',
                'Caf\xe9 \u201ca\u201d\n',
            ),
            ('a mark', 'cp437', b'\xef\xbb\xbfCaf\xc3\xa9\n', 'Caf\xe9\n'),
        ):
            with t.subTest(name):
                copy.write_bytes(data)
                t.inputs['listing'].write_text(
                    'd\t0\t\nd\t0\tNew\n'
                    f'f\t{len(data)}\t{note}\nf\t5\t{video}\n'
                )
                t.inputs['catalog'].write_text(
                    f"[[rule]]\nmatch = '^{note}$'\nreadme = true\n"
                    f"movie = 'film.one.2001'\nencoding = '{encoding}'\n"
                    "[[rule]]\nmatch = '^New/'\nmovie = 'film.one.2001'\n"
                )
                root = t.root.parent / name.replace(' ', '-')
                (root / 'New').mkdir(parents=True)
                (root / note).write_bytes(data)
                (root / video).write_bytes(b'video')
                plan = t.out / 'plan.tsv'

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                text = (t.out / 'preview' / readme).read_bytes()
                problems = check_plan(
                    t.inputs['listing'], plan, catalog=t.inputs['catalog']
                ).problems
                run = t.enterContext(
                    drive_run(
                        t.inputs['listing'],
                        plan,
                        root,
                        root.with_suffix('.tsv'),
                    )
                )
                list(run.apply(real=True))
                verify_problems = run.verify_problems

                t.assertEqual(text.decode(), expected)
                t.assertEqual((root / readme).read_bytes(), text)
                t.assertEqual(problems, [])
                t.assertEqual(verify_problems, [])

    def test_subtitle_of_a_key_folder_beside_two_shows(t) -> None:
        videos = [
            'in/Alpha.Show.S01E02.1080p.mkv',
            'in/Show.X.S01E02.1080p.mkv',
        ]
        subtitle = 'in/Subs/Show.X.S01E02/2_English.srt'
        shows = (
            "[[rule]]\nmatch = '^in/Alpha'\nshow = 'alpha.show'\n"
            'regular_seasons = 1\n'
            "[[rule]]\nmatch = '^in/Show'\nshow = 'show.x'\n"
            'regular_seasons = 1\n'
        )
        t.inputs['listing'].write_text(listing_of([*videos, subtitle]))

        for name, keys in (
            ('no rule', ''),
            (
                'a rule without show',
                "[[rule]]\nmatch = '/Subs/'\nlanguage = 'en'\n",
            ),
        ):
            with t.subTest('stops at the subtitle', name=name):
                t.inputs['catalog'].write_text(keys + shows)

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'cannot choose a show for the subtitle: {subtitle}; '
                    f'{", ".join(videos)}; give it a rule with the show or '
                    'the movie of its video above each rule that fits it',
                )

        second = 'in/Beta.S01E02.a.mkv'
        for name, other, key, new in (
            (
                'the video of a show',
                videos[0],
                'Show.X.S01E02',
                'shows/show.x/show.x.s01e02.en.srt',
            ),
            (
                'the video without a show',
                videos[0],
                'Alpha.Show.S01E02',
                'other/pack/alpha.show.s01e02.1080p.en.srt',
            ),
            (
                'the video without a show, with a hyphen after the key',
                'in/Alpha.Show.S01E02-GRP.mkv',
                'Alpha.Show.S01E02',
                'other/pack/alpha.show.s01e02-grp.en.srt',
            ),
            (
                'the second video without a show, in another case',
                videos[0],
                'beta.s01e02',
                'other/pack/beta.s01e02.a.en.srt',
            ),
        ):
            with t.subTest('takes the video that the key names', name=name):
                path = f'in/Subs/{key}/2_English.srt'
                paths = [other, second, videos[1], path]
                t.inputs['listing'].write_text(listing_of(paths))
                t.inputs['catalog'].write_text(
                    "[[rule]]\nmatch = '/Subs/'\nlanguage = 'en'\n"
                    "[[rule]]\nmatch = '^in/Show'\nshow = 'show.x'\n"
                    'regular_seasons = 1\n'
                    "[[rule]]\nmatch = '^in/'\nother = 'other/pack'\n"
                )

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                t.assertIn(f'move\t{path}\t{new}\t', rows)

        with t.subTest('stops at the key of a video of another episode'):
            path = 'in/Subs/Alpha 1x02/2_English.srt'
            paths = ['in/Alpha 1x02 S01E05.mkv', videos[1], path]
            t.inputs['listing'].write_text(listing_of(paths))
            t.inputs['catalog'].write_text(shows)

            with t.assertRaisesRegex(
                ValueError, f'^subtitle without a video: {path}; '
            ):
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

        with t.subTest('a rule with the show ends the stop'):
            t.inputs['listing'].write_text(listing_of([*videos, subtitle]))
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '/Subs/'\nshow = 'show.x'\n"
                f'regular_seasons = 1\n{shows}'
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(
                f'move\t{subtitle}\tshows/show.x/show.x.s01e02.en.srt\t', rows
            )

    def test_subtitle_of_a_key_folder_that_names_no_video(t) -> None:
        videos = ['in/Alpha.S01E02.mkv', 'in/Show.X.S01E02.mkv']
        subtitle = 'in/Subs/Alpha.S01E02.GRP/2_English.srt'
        show = "show = 'show.x'\nregular_seasons = 1\n"
        catalog = (
            "[[rule]]\nmatch = '/Subs/'\nlanguage = 'en'\n"
            f"[[rule]]\nmatch = '^in/Show'\n{show}"
            "[[rule]]\nmatch = '^in/'\nother = 'other/pack'\n"
        )
        joined = f'move\t{subtitle}\tshows/show.x/show.x.s01e02.en.srt\t'
        t.inputs['catalog'].write_text(catalog)

        for key in ('Alpha.S01E02.GRP', 'Alpha S01E02', 'English'):
            with t.subTest('stops beside a video without a show', key=key):
                path = f'in/Subs/{key}/2_English.srt'
                t.inputs['listing'].write_text(listing_of([*videos, path]))

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'cannot choose a video for the subtitle: {path}; '
                    f'{", ".join(videos)}; give it a rule with the show or '
                    'the movie of its video, if its folder names an episode, '
                    "or with action = 'keep' or 'remove', above each rule "
                    'that fits it',
                )

        t.inputs['listing'].write_text(listing_of([*videos, subtitle]))
        for case, keys, row in (
            ('the show', show, joined),
            ('keep', "action = 'keep'\n",
             f'keep\t{subtitle}\t{subtitle}\t'),
            ('remove', "action = 'remove'\n",
             f'remove\t{subtitle}\t_removed/{subtitle}\t'),
        ):  # fmt: skip
            with t.subTest('the way out', case=case):
                alone = f"[[rule]]\nmatch = '^{subtitle}$'\n{keys}"
                t.inputs['catalog'].write_text(alone + catalog)
                plan = t.out / 'plan.tsv'

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = plan.read_text().splitlines()
                problems = check_plan(
                    t.inputs['listing'], plan, catalog=t.inputs['catalog']
                ).problems

                t.assertIn(row, rows)
                t.assertEqual(problems, [])

        with t.subTest('joins the one show of a folder without other videos'):
            t.inputs['listing'].write_text(listing_of([videos[1], subtitle]))
            t.inputs['catalog'].write_text(catalog)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(joined, rows)

    def test_subtitle_of_a_key_folder_beside_an_extra(t) -> None:
        show = "show = 'show.x'\nregular_seasons = 1\n"
        episode = 'shows/show.x/show.x.s01e02.en.srt'
        extra = 'shows/show.x/extras/show.x.s01e02.bonus.x.en.srt'
        for name, others, own, tail, key, new in (
            ('the episode', [], '', 'WEB.x264', 'Show.X.S01E02.WEB', episode),
            ('the episode, beside a video without a show',
             ['in/Alpha.S01E02.mkv'], '', 'WEB.x264', 'Show.X.S01E02.WEB',
             episode),
            ('the episode, with the show in the rule of the subtitle',
             [], show, 'WEB.x264', 'Show.X.S01E02.WEB', episode),
            ('the extra', [], '', 'A', 'Show.X.S01E02.Bonus', extra),
        ):  # fmt: skip
            with t.subTest('takes the video that the key names', name=name):
                path = f'in/Subs/{key}/2_English.srt'
                videos = [
                    f'in/Show.X.S01E02.{tail}.mkv',
                    'in/Show.X.S01E02.Bonus.x.mkv',
                ]
                t.inputs['listing'].write_text(
                    listing_of([*others, *videos, path])
                )
                t.inputs['catalog'].write_text(
                    f"[[rule]]\nmatch = '/Subs/'\nlanguage = 'en'\n{own}"
                    "[[rule]]\nmatch = '^in/(?=[^/]*Bonus)'\nextra = true\n"
                    f"{show}[[rule]]\nmatch = '^in/Show'\n{show}"
                    "[[rule]]\nmatch = '^in/'\nother = 'other/pack'\n"
                )

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                t.assertIn(f'move\t{path}\t{new}\t', rows)

    def test_subtitle_of_a_key_folder_beside_two_copies(t) -> None:
        show = "show = 'show.x'\nregular_seasons = 1\n"
        film = "movie = 'film.one.2001'\n"
        ruling = (
            "[[ruling]]\nid = 'copies-show.x.s01e02'\n"
            "question = 'q'\noutcome = 'both'\n"
        )
        for title, name, folder, keys, episode in (
            ('episode', 'Show.X.S01E02', 'shows/show.x/show.x.s01e02.pilot',
             f"{show}title = 'pilot'\n", ruling),
            ('film', 'Film.One.2001', 'movies/film.one.2001/film.one.2001',
             film, ''),
            ('film with an episode code', 'Show.X.S01E02',
             'movies/film.one.2001/film.one.2001', film, ''),
        ):  # fmt: skip
            videos = [f'in/{name}.one.mkv', f'in/{name}.two.mkv']
            subtitle = f'in/Subs/{name}/2_English.srt'
            rest = show if title == 'episode' else film
            rules = (
                f"[[rule]]\nmatch = '^in/{name}[.]one'\nlabel = 'one'\n{keys}"
                f"[[rule]]\nmatch = '^in/{name}[.]two'\nlabel = 'two'\n{keys}"
                f"[[rule]]\nmatch = '^in/'\n{rest}{episode}"
            )
            alone = f"[[rule]]\nmatch = '^{subtitle}$'\n"
            stop = (
                f'cannot choose a copy for the subtitle: {subtitle}; '
                f'{", ".join(videos)}; give the subtitle alone a rule with '
                'the label or the part of its copy, or with action = '
                "'keep' or 'remove', "
                'above each rule that fits it, or give the case of the '
                'copies an outcome'
            )

            with t.subTest('takes the copy that the key names', title=title):
                named = f'in/Subs/{name}.two/2_English.srt'
                t.inputs['listing'].write_text(listing_of([*videos, named]))
                t.inputs['catalog'].write_text(rules)

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                t.assertIn(f'move\t{named}\t{folder}.two.en.srt\t', rows)

            pair = [f'in/{name}.Extended.1080p.mkv', f'in/{name}.WEB.mkv']
            group = [f'in/{name}.Extended-GRP.mkv', f'in/{name}-GRP.mkv']
            plain = (
                f"[[rule]]\nmatch = '^in/{name}([.]WEB|-GRP)'\n{keys}"
                f"[[rule]]\nmatch = '^in/{name}[.]Extended'\n{keys}"
                "label = 'extended'\n"
            )
            for copies, key, new in (
                (pair, name, f'{folder}.en.srt'),
                (pair, f'{name}.Extended', f'{folder}.extended.en.srt'),
                (group, name, f'{folder}.en.srt'),
                (group, f'{name}.Extended', f'{folder}.extended.en.srt'),
            ):
                with t.subTest('a plain copy', copies=copies, key=key):
                    path = f'in/Subs/{key}/2_English.srt'
                    t.inputs['listing'].write_text(listing_of([*copies, path]))
                    t.inputs['catalog'].write_text(plain + rules)

                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                    rows = (t.out / 'plan.tsv').read_text().splitlines()

                    t.assertIn(f'move\t{path}\t{new}\t', rows)

            for other, key, new in (
                ('Alpha.S01E02-GRP', 'Alpha.S01E02',
                 'other/pack/alpha.s01e02-grp.en.srt'),
                (f'{name}.Extended.Bonus', f'{name}.Extended',
                 f'{folder}.extended.en.srt'),
            ):  # fmt: skip
                with t.subTest('beside another video', title=title, key=key):
                    path = f'in/Subs/{key}/2_English.srt'
                    paths = [f'in/{other}.mkv', *group, path]
                    t.inputs['listing'].write_text(listing_of(paths))
                    t.inputs['catalog'].write_text(
                        "[[rule]]\nmatch = '/Subs/'\nlanguage = 'en'\n"
                        "[[rule]]\nmatch = '^in/(?=Alpha|[^/]*Bonus)'\n"
                        f"other = 'other/pack'\n{plain}{rules}"
                    )

                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                    rows = (t.out / 'plan.tsv').read_text().splitlines()

                    t.assertIn(f'move\t{path}\t{new}\t', rows)

            t.inputs['listing'].write_text(listing_of([*videos, subtitle]))
            for case, own in (
                ('no label', ''),
                ('the label of no copy', f"{alone}label = 'three'\n{rest}"),
            ):
                with t.subTest('stops', title=title, case=case):
                    t.inputs['catalog'].write_text(own + rules)

                    with t.assertRaises(ValueError) as caught:
                        write_plan(
                            **t.inputs, verified_on='2001-02-03', out=t.out
                        )

                    t.assertEqual(str(caught.exception), stop)

            for case, own, row in (
                ('the label', f"{alone}label = 'two'\n{rest}",
                 f'move\t{subtitle}\t{folder}.two.en.srt\t'),
                ('keep', f"{alone}action = 'keep'\n",
                 f'keep\t{subtitle}\t{subtitle}\t'),
                ('remove', f"{alone}action = 'remove'\n",
                 f'remove\t{subtitle}\t_removed/{subtitle}\t'),
            ):  # fmt: skip
                with t.subTest('the way out', title=title, case=case):
                    t.inputs['catalog'].write_text(own + rules)
                    plan = t.out / 'plan.tsv'

                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                    rows = plan.read_text().splitlines()
                    problems = check_plan(
                        t.inputs['listing'], plan, catalog=t.inputs['catalog']
                    ).problems

                    t.assertIn(row, rows)
                    t.assertEqual(problems, [])

    def test_other_files_of_a_key_folder_beside_two_copies(t) -> None:
        videos = ['in/film.one.mkv', 'in/film.two.mkv']
        picture, nfo = 'in/Subs/film/x-poster.jpg', 'in/Subs/film/x.nfo'
        texts = {nfo: '<movie><title>Film One</title></movie>'}
        catalog = ''.join(
            f"[[rule]]\nmatch = '^in/film[.]{label}'\nlabel = '{label}'\n"
            "movie = 'film.one.2001'\n"
            for label in ('one', 'two')
        )
        catalog += "[[rule]]\nmatch = '^in/'\nmovie = 'film.one.2001'\n"

        with t.subTest('a picture takes the name of its rule'):
            t.inputs['listing'].write_text(listing_of([*videos, picture]))
            t.inputs['catalog'].write_text(catalog)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(
                f'move\t{picture}\t'
                'movies/film.one.2001/film.one.2001-poster.jpg\t',
                rows,
            )

        with t.subTest('a .nfo file has no video'):
            inputs = listed_inputs(t.root, texts, [*videos, nfo], catalog)

            with t.assertRaisesRegex(
                ValueError, f'^[.]nfo file without a video: {nfo}; '
            ):
                write_plan(**inputs, verified_on='2001-02-03', out=t.out)

    def test_artwork_beside_the_nfo_file_of_its_video(t) -> None:
        picture, nfo = 'in/film.ext-poster.jpg', 'in/film.ext.nfo'
        texts = {nfo: '<movie><title>Film One</title></movie>'}
        film = "movie = 'film.one.2001'\n"
        extended = (
            "[[rule]]\nmatch = '^in/film[.]ext[.]mkv$'\n"
            f"label = 'extended'\n{film}"
        )
        rest = f"[[rule]]\nmatch = '^in/'\n{film}"
        new = 'movies/film.one.2001/film.one.2001'

        with t.subTest('each waits for the open case of the video'):
            folder = t.root.parent / 'open-case'
            folder.mkdir()
            inputs = listed_inputs(
                folder,
                texts,
                ['in/film.ext.mkv', picture, nfo],
                f"{extended}ruling = 'hold'\n{rest}"
                "[[ruling]]\nid = 'hold'\nquestion = 'q'\noutcome = ''\n",
            )

            write_plan(**inputs, verified_on='2001-02-03', out=folder / 'plan')
            rows = (folder / 'plan/plan.tsv').read_text().splitlines()

            t.assertIn(
                f'move\t{picture}\t{new}.extended-poster.jpg\thold', rows
            )
            t.assertIn(f'move\t{nfo}\t{new}.extended.nfo\thold', rows)

        with t.subTest('the stop at 2 files of 1 name states the video'):
            folder = t.root.parent / 'one-name'
            folder.mkdir()
            twin = 'in/film.ext-poster.JPG'
            inputs = listed_inputs(
                folder, {}, ['in/film.ext.mkv', picture, twin], extended + rest
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )

            t.assertEqual(
                str(caught.exception),
                f'new path used 2 times: {new}.extended-poster.jpg; '
                f'{twin} by its video in/film.ext.mkv and '
                f'{picture} by its video in/film.ext.mkv; give each of these '
                "files but 1 a rule with action = 'remove' above each rule "
                'that fits it',
            )

        with t.subTest('a late picture stays plain beside a kept copy'):
            folder = t.root.parent / 'late'
            folder.mkdir()
            inputs = listed_inputs(
                folder,
                texts,
                [f'{new}.extended.mkv', picture, nfo],
                f"[[rule]]\nmatch = '^movies/'\naction = 'keep'\n{rest}",
            )

            write_plan(**inputs, verified_on='2001-02-03', out=folder / 'plan')
            rows = (folder / 'plan/plan.tsv').read_text().splitlines()

            t.assertIn(f'move\t{picture}\t{new}-poster.jpg\t', rows)
            t.assertIn(f'move\t{nfo}\t{new}.extended.nfo\t', rows)

    def test_artwork_of_a_labelled_copy(t) -> None:
        words = (
            'poster', 'fanart', 'banner', 'clearlogo', 'landscape', 'thumb'
        )  # fmt: skip
        pictures = [f'in/film.ext-{word}.jpg' for word in words]
        t.inputs['listing'].write_text(
            listing_of(['in/film.mkv', 'in/film.ext.mkv', *pictures])
        )

        for name, keys, folder in (
            ('a film folder', '', 'movies/film.one.2001'),
            (
                'a film folder of a collection',
                "collection = 'saga'\norder = '010.0'\n",
                'movies/saga/010.0.film.one.2001',
            ),
        ):
            film = f"movie = 'film.one.2001'\n{keys}\n"
            rules = (
                "[[rule]]\nmatch = '^in/film[.]ext[.]mkv$'\n"
                f"label = 'extended'\n{film}"
                f"[[rule]]\nmatch = '^in/'\n{film}"
            )
            with t.subTest('each picture follows its video', name=name):
                t.inputs['catalog'].write_text(rules)

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                for word in words:
                    t.assertIn(
                        f'move\tin/film.ext-{word}.jpg\t'
                        f'{folder}/film.one.2001.extended-{word}.jpg\t',
                        rows,
                    )

            with t.subTest('a rule for the image alone decides', name=name):
                t.inputs['catalog'].write_text(
                    f"[[rule]]\nmatch = '-poster[.]jpg$'\n{film}{rules}"
                )

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                t.assertIn(
                    'move\tin/film.ext-poster.jpg\t'
                    f'{folder}/film.one.2001-poster.jpg\t',
                    rows,
                )

    def test_title_of_an_episode_with_a_release_word(t) -> None:
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^s/'\nshow = 'x'\nregular_seasons = 1\n"
        )

        with t.subTest('a DVD release word ends the title'):
            moves = {
                's/X.S01E01.Pilot.NTSC.DVD.x264-G.mkv': 'x.s01e01.pilot.mkv',
                's/X.S01E02.Pilot.DVDRip.XviD-G.avi': 'x.s01e02.pilot.avi',
            }
            t.inputs['listing'].write_text(listing_of(list(moves)))

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            for old, new in moves.items():
                t.assertIn(f'move\t{old}\tshows/x/{new}\t', rows)

    def test_subtitle_name_forms(t) -> None:
        plan = t.out / 'plan.tsv'

        with t.subTest('a space leads only the sdh role'):
            t.inputs['listing'].write_text(
                ''.join(
                    f'd\t0\t{name}\n'
                    for name in ('', SPACED, f'{SPACED}/Subs')
                )
                + ''.join(f'f\t1\t{path}\n' for path in SPACED_FILES)
            )
            t.inputs['catalog'].write_text(SPACED_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_moves = [
                row.rsplit('\t', 1)[0]
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip

            t.assertEqual(
                subtitle_moves,
                [
                    (
                        f'move\t{SPACED}/Subs/English Forced.srt\t'
                        'movies/four.2004/four.2004.und.srt'
                    ),
                ],
            )

        with t.subTest('a space before forced joins no video'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', SPACED))
                + f'f\t1\t{SPACED}/{SPACED}.mkv\n'
                + f'f\t1\t{SPACED}/English Forced.srt\n'
            )
            t.inputs['catalog'].write_text(SPACED_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'subtitle without a video: {SPACED}/English Forced.srt; '
                'no video matches it',
            )

        with t.subTest('a hyphen or an underscore joins tags to the stem'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', JOINED))
                + ''.join(f'f\t1\t{path}\n' for path in JOINED_FILES)
            )
            t.inputs['catalog'].write_text(JOINED_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_moves = [
                row.rsplit('\t', 1)[0]
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip

            t.assertEqual(
                subtitle_moves,
                [
                    (
                        f'move\t{JOINED}/German-FORCED.srt\t'
                        'movies/three.2003/three.2003.de.forced.srt'
                    ),
                    (
                        f'move\t{JOINED}/{JOINED}-SDH.srt\t'
                        'movies/three.2003/three.2003.en.sdh.srt'
                    ),
                    (
                        f'move\t{JOINED}/{JOINED}.Spanish-FORCED.srt\t'
                        'movies/three.2003/three.2003.es.forced.srt'
                    ),
                    (
                        f'move\t{JOINED}/{JOINED}_FRE.srt\t'
                        'movies/three.2003/three.2003.fr.srt'
                    ),
                ],
            )

        with t.subTest('a rule sets the singalong role'):
            t.inputs['listing'].write_text(
                ''.join(
                    f'd\t0\t{name}\n'
                    for name in ('', LYRICS, f'{LYRICS}/Subs')
                )
                + ''.join(f'f\t1\t{path}\n' for path in LYRICS_FILES)
            )
            t.inputs['catalog'].write_text(LYRICS_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_moves = [
                row.rsplit('\t', 1)[0]
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip
            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                subtitle_moves,
                [
                    (
                        f'move\t{LYRICS}/{LYRICS}.en.srt\t'
                        'movies/five.2005/five.2005.en.srt'
                    ),
                    (
                        f'move\t{LYRICS}/Subs/2_English.srt\t'
                        'movies/five.2005/five.2005.en.singalong.srt'
                    ),
                    (
                        f'move\t{LYRICS}/Subs/3_English.srt\t'
                        'movies/five.2005/five.2005.en.2.singalong.srt'
                    ),
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('a rule sets the commentary role'):
            release = 'Commentary.Track.2006.1080p.WEB-DL.x264-GRP'
            t.inputs['listing'].write_text(
                ''.join(
                    f'd\t0\t{name}\n'
                    for name in ('', release, f'{release}/Subs')
                )
                + f'f\t1\t{release}/{release}.mkv\n'
                + f'f\t1\t{release}/{release}.en.srt\n'
                + f'f\t1\t{release}/Subs/2_English.srt\n'
            )
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '/Subs/'\nmovie = 'six.2006'\n"
                "role = 'commentary'\n\n"
                "[[rule]]\nmatch = '^Commentary'\nmovie = 'six.2006'\n"
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_rows = [
                row
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip
            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                subtitle_rows,
                [
                    (
                        f'move\t{release}/{release}.en.srt\t'
                        'movies/six.2006/six.2006.en.srt\t'
                    ),
                    (
                        f'move\t{release}/Subs/2_English.srt\t'
                        'movies/six.2006/six.2006.en.commentary.srt\t'
                    ),
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('a rule sets the singalong.sdh role'):
            release = 'Lyrics.Pair.2007.1080p.WEB-DL.x264-GRP'
            t.inputs['listing'].write_text(
                ''.join(
                    f'd\t0\t{name}\n'
                    for name in ('', release, f'{release}/Subs')
                )
                + f'f\t1\t{release}/{release}.mkv\n'
                + f'f\t1\t{release}/Subs/2_English.srt\n'
                + f'f\t1\t{release}/Subs/3_English.srt\n'
            )
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '/Subs/2_'\nmovie = 'seven.2007'\n"
                "role = 'singalong'\n\n"
                "[[rule]]\nmatch = '/Subs/3_'\nmovie = 'seven.2007'\n"
                "role = 'singalong.sdh'\n\n"
                "[[rule]]\nmatch = '^Lyrics'\nmovie = 'seven.2007'\n"
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_rows = [
                row
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip
            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                subtitle_rows,
                [
                    (
                        f'move\t{release}/Subs/2_English.srt\t'
                        'movies/seven.2007/seven.2007.en.singalong.srt\t'
                    ),
                    (
                        f'move\t{release}/Subs/3_English.srt\t'
                        'movies/seven.2007/seven.2007.en.singalong.sdh.srt\t'
                    ),
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('a hyphen before singalong joins no video'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', JOINED))
                + f'f\t1\t{JOINED}/{JOINED}.mkv\n'
                + f'f\t1\t{JOINED}/{JOINED}-singalong.srt\n'
            )
            t.inputs['catalog'].write_text(JOINED_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'subtitle without a video: {JOINED}/{JOINED}-singalong.srt; '
                'no video matches it',
            )

        with t.subTest('a dot before singalong sets the role'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', JOINED))
                + f'f\t1\t{JOINED}/{JOINED}.mkv\n'
                + f'f\t1\t{JOINED}/{JOINED}.en.singalong.srt\n'
            )
            t.inputs['catalog'].write_text(JOINED_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_rows = [
                row
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip

            t.assertEqual(
                subtitle_rows,
                [
                    (
                        f'move\t{JOINED}/{JOINED}.en.singalong.srt\t'
                        'movies/three.2003/three.2003.en.singalong.srt\t'
                    ),
                ],
            )

        with t.subTest('a follower keeps the singalong tag'):
            t.inputs['listing'].write_text(
                ''.join(
                    f'd\t0\t{name}\n'
                    for name in ('', 'movies', 'movies/five.2005')
                )
                + 'f\t1\tmovies/five.2005/five.2005.mkv\n'
                + 'f\t1\tmovies/five.2005/five.2005.en.singalong.srt\n'
            )
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '^movies/'\nmovie = 'six.2006'\n"
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_moves = [
                row.rsplit('\t', 1)[0]
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip

            t.assertEqual(
                subtitle_moves,
                [
                    (
                        'move\tmovies/five.2005/five.2005.en.singalong.srt\t'
                        'movies/six.2006/six.2006.en.singalong.srt'
                    ),
                ],
            )

        with t.subTest('a follower takes its label in place of its number'):
            t.inputs['listing'].write_text(
                ''.join(
                    f'd\t0\t{name}\n'
                    for name in ('', 'movies', 'movies/five.2005')
                )
                + 'f\t1\tmovies/five.2005/five.2005.mkv\n'
                + 'f\t1\tmovies/five.2005/five.2005.en.2.sdh.srt\n'
                + 'f\t1\tmovies/five.2005/five.2005.en.2.singalong.srt\n'
            )
            t.inputs['catalog'].write_text(
                "[[rule]]\nmatch = '^movies/'\nmovie = 'six.2006'\n"
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_rows = [
                row
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip
            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                subtitle_rows,
                [
                    (
                        'move\tmovies/five.2005/five.2005.en.2.sdh.srt\t'
                        'movies/six.2006/six.2006.en.sdh.srt\t'
                    ),
                    (
                        'move\tmovies/five.2005/five.2005.en.2.singalong.srt\t'
                        'movies/six.2006/six.2006.en.singalong.srt\t'
                    ),
                ],
            )
            t.assertEqual(problems, [])

        movie = "[[rule]]\nmatch = '^Joined\\.Tags\\.'\nmovie = 'three.2003'\n"
        ruled = (
            "[[rule]]\nmatch = '^Joined\\.Tags\\..*\\.mkv$'\n"
            "movie = 'three.2003'\nruling = 'own-case'\n\n"
            f'{movie}\n'
            "[[ruling]]\nid = 'own-case'\n"
            "case = 'The rule of this video holds a case.'\n"
            "options = ['a: place it.', 'b: hold it.']\n"
            "recommendation = 'a'\n"
        )
        header = f'{STREAM_HEADER}\n'
        unreadable = f'{header}{JOINED}/{JOINED}.mkv\t1' + '\t' * 13
        labels = {
            '.en.sdh.srt': 'labels-three.2003',
            '.en.2.sdh.srt': 'labels-three.2003',
        }
        stem = 'movies/three.2003/three.2003'
        for name, sources, catalog, streams, expected in (
            ('labelled subtitles show their case beside a ruled video',
             ('.en.sdh.srt', '.en.2.sdh.srt'), ruled, header,
             {'.mkv': 'own-case', **labels}),
            ('labelled subtitles show their case beside an unreadable video',
             ('.en.sdh.srt', '.en.2.sdh.srt'), movie,
             f'{unreadable}no container\n',
             {'.mkv': 'stream-unreadable', **labels}),
            ('plain subtitles show their own cases beside a ruled video',
             ('.en.srt', '.en.2.srt', '.srt'), ruled, header,
             {'.mkv': 'own-case',
              '.en.srt': 'subtitles-three.2003',
              '.en.2.srt': 'subtitles-three.2003',
              '.und.srt': 'subtitle-language'}),
        ):  # fmt: skip
            with t.subTest(name):
                folder = t.root.parent / name.replace(' ', '-')
                folder.mkdir()
                files = [
                    f'{JOINED}/{JOINED}{suffix}'
                    for suffix in ('.mkv', *sources)
                ]
                inputs = listed_inputs(folder, {}, files, catalog)
                inputs['streams'].write_text(streams)
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)
                rows = (out / 'plan.tsv').read_text().splitlines()
                cases = {
                    new.removeprefix(stem): case
                    for action, _, new, case in (
                        row.split('\t') for row in rows
                    )
                        if action == 'move'
                }  # fmt: skip
                problems = check_plan(
                    inputs['listing'], out / 'plan.tsv'
                ).problems

                t.assertEqual(cases, expected)
                t.assertEqual(problems, [])

        with t.subTest('two files with one label open the labels case'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', JOINED))
                + f'f\t1\t{JOINED}/{JOINED}.mkv\n'
                + ''.join(
                    f'f\t1\t{JOINED}/{JOINED}.{tags}.srt\n'
                    for tags in (
                        'en',
                        'en.2',
                        'en.sdh',
                        'en.2.sdh',
                        'es.latam',
                        'es.latam.2',
                        'en.singalong',
                        'en.2.singalong',
                        'en.commentary',
                        'en.2.commentary',
                    )
                )
            )
            t.inputs['catalog'].write_text(JOINED_CATALOG)
            stem = 'movies/three.2003/three.2003'

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            cases = dict(
                row.split('\t')[2:]
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            )  # fmt: skip
            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                cases,
                {
                    f'{stem}.en.srt': 'subtitles-three.2003',
                    f'{stem}.en.2.srt': 'subtitles-three.2003',
                    f'{stem}.en.sdh.srt': 'labels-three.2003',
                    f'{stem}.en.2.sdh.srt': 'labels-three.2003',
                    f'{stem}.es.latam.srt': 'labels-three.2003',
                    f'{stem}.es.latam.2.srt': 'labels-three.2003',
                    f'{stem}.en.singalong.srt': 'labels-three.2003',
                    f'{stem}.en.2.singalong.srt': 'labels-three.2003',
                    f'{stem}.en.commentary.srt': 'labels-three.2003',
                    f'{stem}.en.2.commentary.srt': 'labels-three.2003',
                },
            )
            t.assertEqual(problems, [])

        with t.subTest('a subtitle folder of a rule pairs by stem or episode'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', 'Pack', PACK))
                + ''.join(f'f\t1\t{path}\n' for path in PACK_FILES)
            )
            t.inputs['catalog'].write_text(PACK_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            subtitle_moves = [
                row.rsplit('\t', 1)[0]
                for row in plan.read_text().splitlines()
                    if '.srt\t' in row
            ]  # fmt: skip

            t.assertEqual(
                subtitle_moves,
                [
                    (
                        f'move\t{PACK}/{PACK_EPISODE}.srt\t'
                        'shows/x/x.s01e01.en.srt'
                    ),
                    (
                        f'move\t{PACK}/Show.X.S01E02.English.srt\t'
                        'shows/x/x.s01e02.en.srt'
                    ),
                ],
            )

        with t.subTest('a subtitle folder of a rule pairs no other show'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', 'Pack', PACK))
                + f'f\t1\t{ALPHA_EPISODE}\n'
                + f'f\t1\t{PACK}/Show.X.S01E02.English.srt\n'
            )
            t.inputs['catalog'].write_text(ALPHA_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'subtitle without a video: {PACK}/Show.X.S01E02.English.srt; '
                'no video matches it',
            )

        with t.subTest('a subtitle folder of an untitled rule pairs no video'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', 'Pack', PACK))
                + f'f\t1\t{PACK_FILES[1]}\n'
                + f'f\t1\t{PACK}/Show.X.S01E02.English.srt\n'
            )
            t.inputs['catalog'].write_text(UNTITLED_PACK_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'subtitle without a video: {PACK}/Show.X.S01E02.English.srt; '
                'no video matches it',
            )

        with t.subTest('a late .nfo file in a subtitle folder joins its film'):
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in ('', 'Film', FILM_PACK))
                + 'f\t1\tFilm/Film.1080p.mkv\n'
                + f'f\t1\t{FILM_PACK}/Film.1080p.nfo\n'
            )
            t.inputs['catalog'].write_text(FILM_PACK_CATALOG)
            (t.inputs['texts'] / FILM_PACK).mkdir(parents=True)
            (t.inputs['texts'] / f'{FILM_PACK}/Film.1080p.nfo').write_text(
                '<movie><title>Film</title></movie>\n'
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(
                f'move\t{FILM_PACK}/Film.1080p.nfo\t'
                'movies/film.2001/film.2001.nfo\t',
                rows,
            )

    def test_subtitle_for_a_kept_video(t) -> None:
        # The second, third and fourth sub-tests run the next command on
        # the drive of the plan of the first one.
        # The fifth sub-test writes its own inputs.
        with t.subTest('a subtitle joins the kept video that its rule names'):
            folder = t.root.parent / 'kept-video'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            plan = out / 'plan.tsv'
            folders = [
                '', 'movies', 'movies/film.2001', 'staging', STAGED,
                f'{STAGED}/Subs',
            ]  # fmt: skip
            files = [*MOVIE_FOLDER_FILES, *STAGED_SUBTITLES]
            inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            inputs['catalog'].write_text(KEPT_VIDEO_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            rows = plan.read_text().splitlines()
            problems = check_plan(inputs['listing'], plan).problems

            t.assertEqual(
                rows,
                [
                    *(
                        f'keep\t{path}\t{path}\t'
                        for path in MOVIE_FOLDER_FILES
                    ),
                    (
                        f'move\t{STAGED}/Subs/6_Spanish.srt\t'
                        'movies/film.2001/film.2001.es.latam.forced.srt\t'
                    ),
                    (
                        f'move\t{STAGED}/film.2001.en.forced.srt\t'
                        'movies/film.2001/film.2001.en.forced.srt\t'
                    ),
                    f'rmdir\t{STAGED}/Subs\t\t',
                    f'rmdir\t{STAGED}\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('the plan passes the preflight'):
            root = folder / 'drive'
            for path in files:
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(b'k')
                os.utime(root / path, ns=(0, 0))
            before = drive_files(root)
            journal = folder / 'journal.tsv'
            run = t.enterContext(
                drive_run(inputs['listing'], plan, root, journal)
            )

            failures = run.failures

            t.assertEqual(failures, [])

        with t.subTest('a real run moves the subtitles beside the kept video'):
            applied = list(run.apply(real=True))
            problems = run.verify_problems
            kept = drive_files(root / 'movies/film.2001')

            t.assertEqual(
                applied,
                [
                    (
                        f'move: {STAGED}/Subs/6_Spanish.srt -> '
                        'movies/film.2001/film.2001.es.latam.forced.srt'
                    ),
                    (
                        f'move: {STAGED}/film.2001.en.forced.srt -> '
                        'movies/film.2001/film.2001.en.forced.srt'
                    ),
                    f'removed folder: {STAGED}/Subs',
                    f'removed folder: {STAGED}',
                    'removed folder: staging',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(
                kept,
                dict.fromkeys(
                    [
                        'INFO.yaml',
                        'film.2001-poster.jpg',
                        'film.2001.en.forced.srt',
                        'film.2001.en.srt',
                        'film.2001.es.latam.forced.srt',
                        'film.2001.mkv',
                        'film.2001.nfo',
                    ],
                    (b'k', 0),
                ),
            )

        with t.subTest('undo moves the subtitles back and leaves the folder'):
            undone = list(run.undo(real=True))

            after = drive_files(root)

            t.assertEqual(
                undone,
                [
                    'make folder: staging',
                    f'make folder: {STAGED}',
                    f'make folder: {STAGED}/Subs',
                    (
                        'move back: movies/film.2001/film.2001.en.forced.srt '
                        f'-> {STAGED}/film.2001.en.forced.srt'
                    ),
                    (
                        'move back: '
                        'movies/film.2001/film.2001.es.latam.forced.srt '
                        f'-> {STAGED}/Subs/6_Spanish.srt'
                    ),
                ],
            )
            t.assertEqual(after, before)

        with t.subTest('a subtitle joins the kept video of its episode'):
            folder = t.root.parent / 'kept-episode'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            plan = out / 'plan.tsv'
            folders = [
                '', 'shows', 'shows/x', 'shows/x/s01', 'shows/x/s02',
                'staging',
            ]  # fmt: skip
            files = [*SHOW_FOLDER_FILES, STAGED_EPISODE]
            inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            inputs['catalog'].write_text(KEPT_EPISODE_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            rows = plan.read_text().splitlines()
            problems = check_plan(inputs['listing'], plan).problems

            t.assertEqual(
                rows,
                [
                    *(f'keep\t{path}\t{path}\t' for path in SHOW_FOLDER_FILES),
                    f'move\t{STAGED_EPISODE}\tshows/x/s02/x.s02e01.en.srt\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

    def test_subtitle_beside_kept_subtitles(t) -> None:
        # The second sub-test plans again with the ruling, and the third
        # and fourth sub-tests run the next command on its drive.
        # The fifth sub-test writes its own inputs.
        with t.subTest('a new subtitle takes the next number of its group'):
            folder = t.root.parent / 'held-names'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            plan = out / 'plan.tsv'
            folders = [
                '', 'movies', 'movies/film.2001', 'staging', STAGED,
                f'{STAGED}/Subs',
            ]  # fmt: skip
            files = [*HELD_FOLDER_FILES, *HELD_SUBTITLES]
            inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t{len(path)}\t{path}\n' for path in files)
            )
            inputs['catalog'].write_text(HELD_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            rows = plan.read_text().splitlines()
            problems = check_plan(inputs['listing'], plan).problems

            t.assertEqual(
                rows,
                [
                    *(f'keep\t{path}\t{path}\t' for path in HELD_FOLDER_FILES),
                    (
                        f'move\t{STAGED}/Subs/6_Spanish.srt\t'
                        'movies/film.2001/film.2001.es.latam.forced.srt\t'
                    ),
                    (
                        f'move\t{STAGED}/Subs/7_Spanish.srt\t'
                        'movies/film.2001/film.2001.es.3.srt\t'
                        'subtitles-film.2001'
                    ),
                    (
                        f'move\t{STAGED}/Subs/8_Arabic.srt\t'
                        'movies/film.2001/film.2001.ar.2.srt\t'
                        'subtitles-film.2001'
                    ),
                    (
                        f'move\t{STAGED}/Subs/9_Portuguese.srt\t'
                        'movies/film.2001/film.2001.pt.3.srt\t'
                        'subtitles-film.2001'
                    ),
                    f'rmdir\t{STAGED}/Subs\t\t',
                    f'rmdir\t{STAGED}\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('the ruled plan passes the preflight'):
            inputs['catalog'].write_text(RULED_HELD_CATALOG)
            write_plan(**inputs, verified_on='2001-02-03', out=out)
            root = folder / 'drive'
            for path in files:
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(path)
                os.utime(root / path, ns=(0, 0))
            before = drive_files(root)
            journal = folder / 'journal.tsv'
            run = t.enterContext(
                drive_run(inputs['listing'], plan, root, journal)
            )

            failures = run.failures

            t.assertEqual(failures, [])

        with t.subTest('a real run leaves each kept file as it is'):
            applied = list(run.apply(real=True))
            problems = run.verify_problems
            after = drive_files(root)

            t.assertEqual(
                applied,
                [
                    (
                        f'move: {STAGED}/Subs/6_Spanish.srt -> '
                        'movies/film.2001/film.2001.es.latam.forced.srt'
                    ),
                    (
                        f'move: {STAGED}/Subs/7_Spanish.srt -> '
                        'movies/film.2001/film.2001.es.3.srt'
                    ),
                    (
                        f'move: {STAGED}/Subs/8_Arabic.srt -> '
                        'movies/film.2001/film.2001.ar.2.srt'
                    ),
                    (
                        f'move: {STAGED}/Subs/9_Portuguese.srt -> '
                        'movies/film.2001/film.2001.pt.3.srt'
                    ),
                    f'removed folder: {STAGED}/Subs',
                    f'removed folder: {STAGED}',
                    'removed folder: staging',
                ],
            )
            t.assertEqual(problems, [])
            t.assertEqual(
                {path: after.get(path) for path in HELD_FOLDER_FILES},
                {path: before[path] for path in HELD_FOLDER_FILES},
            )

        with t.subTest('undo moves the subtitles back and leaves the folder'):
            undone = list(run.undo(real=True))
            after = drive_files(root)

            t.assertEqual(
                undone,
                [
                    'make folder: staging',
                    f'make folder: {STAGED}',
                    f'make folder: {STAGED}/Subs',
                    (
                        'move back: movies/film.2001/film.2001.pt.3.srt '
                        f'-> {STAGED}/Subs/9_Portuguese.srt'
                    ),
                    (
                        'move back: movies/film.2001/film.2001.ar.2.srt '
                        f'-> {STAGED}/Subs/8_Arabic.srt'
                    ),
                    (
                        'move back: movies/film.2001/film.2001.es.3.srt '
                        f'-> {STAGED}/Subs/7_Spanish.srt'
                    ),
                    (
                        'move back: '
                        'movies/film.2001/film.2001.es.latam.forced.srt '
                        f'-> {STAGED}/Subs/6_Spanish.srt'
                    ),
                ],
            )
            t.assertEqual(after, before)

        with t.subTest('a new video numbers its subtitle after a kept one'):
            folder = t.root.parent / 'replaced-video'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            plan = out / 'plan.tsv'
            folders = ['', 'movies', 'movies/film.2001', 'staging', STAGED]
            files = [
                'movies/film.2001/film.2001.en.srt',
                'movies/film.2001/film.2001.mkv',
                STAGED_VIDEO,
                f'{STAGED}/English.srt',
            ]
            inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            inputs['catalog'].write_text(REPLACED_VIDEO_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            rows = plan.read_text().splitlines()
            problems = check_plan(inputs['listing'], plan).problems

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tmovies/film.2001/film.2001.mkv\t'
                        '_removed/movies/film.2001/film.2001.mkv\t'
                    ),
                    (
                        'keep\tmovies/film.2001/film.2001.en.srt\t'
                        'movies/film.2001/film.2001.en.srt\t'
                    ),
                    (
                        f'move\t{STAGED}/English.srt\t'
                        'movies/film.2001/film.2001.en.2.srt\t'
                        'subtitles-film.2001'
                    ),
                    f'move\t{STAGED_VIDEO}\tmovies/film.2001/film.2001.mkv\t',
                    'create\t\tmovies/film.2001/INFO.yaml\t',
                    f'rmdir\t{STAGED}\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

    def test_rule_language_replaces_the_language_of_the_old_name(t) -> None:
        for name, files, catalog, expected in (
            (
                'staged subtitle',
                ['staging/Film/Film.mkv', 'staging/Film/Film.en.forced.srt'],
                STAGED_LANGUAGE_CATALOG,
                (
                    'move\tstaging/Film/Film.en.forced.srt\t'
                    'movies/film.2001/film.2001.de.forced.srt\t'
                ),
            ),
            (
                'library subtitle',
                [
                    'movies/film.2001/film.2001.mkv',
                    'movies/film.2001/film.2001.en.forced.srt',
                ],
                FOLLOWER_LANGUAGE_CATALOG,
                (
                    'move\tmovies/film.2001/film.2001.en.forced.srt\t'
                    'movies/film.2001/film.2001.x.de.forced.srt\t'
                ),
            ),
        ):
            with t.subTest(name):
                folder = t.root.parent / name.replace(' ', '-')
                folder.mkdir()
                inputs = listed_inputs(folder, {}, files, catalog)
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)
                rows = (out / 'plan.tsv').read_text().splitlines()

                t.assertIn(expected, rows)

    def test_note_of_a_rule_language(t) -> None:
        t.inputs['listing'].write_text(
            listing_of(
                [
                    'staging/Film/Film.mkv',
                    'staging/Film/Film.de.srt',
                    'staging/Film/Film.en.forced.srt',
                ]
            )
        )
        t.inputs['catalog'].write_text(STAGED_LANGUAGE_CATALOG)

        library = write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        notes = library.notes

        t.assertEqual(
            notes,
            [
                (
                    'rule language de replaces en of the old name: '
                    'staging/Film/Film.en.forced.srt'
                ),
            ],
        )

    def test_note_of_nfo_files_without_a_root(t) -> None:
        for name, texts, expected in (
            ('no file', {}, []),
            ('a Kodi file', {'film.one/film.one.nfo': '<movie/>'}, []),
            (
                'a root element that fits no rule',
                {'film.one/info.nfo': '<tvshow/>'},
                [],
            ),
            (
                'a file of plain text',
                {'film.one/info.nfo': RELEASE_NFO_TEXT},
                [('1 .nfo file', 0)],
            ),
            (
                'a file of white space',
                {'film.one/info.nfo': ' \n\t\n'},
                [('1 .nfo file', 1)],
            ),
            (
                'empty files, files of NUL bytes and of plain text',
                {
                    'film.one/film.one.nfo': '',
                    'film.one/info.nfo': RELEASE_NFO_TEXT,
                    'film.two/film.two.nfo': '\0' * 8,
                    'film.two/fits.no.rule.nfo': '<tvshow/>',
                },
                [('3 .nfo files', 2)],
            ),
        ):
            with t.subTest(name):
                folder = t.root.parent / name.replace(' ', '-')
                folder.mkdir()
                inputs = listed_inputs(
                    folder,
                    {f'staging/{path}': text for path, text in texts.items()},
                    [
                        'staging/film.one/film.one.mkv',
                        # The plan reads no text of this file: it has no
                        # text copy.
                        'staging/film.one/ruled.nfo',
                        'staging/film.two/film.two.mkv',
                        *(f'staging/{path}' for path in texts),
                    ],
                    ROOTLESS_NFO_CATALOG,
                )

                library = write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )
                notes = library.notes

                t.assertEqual(
                    notes,
                    [
                        f'note: plan removes {files} without an XML root '
                        f'element ({empty} empty): a damaged file looks the '
                        'same; see the remove rows'
                        for files, empty in expected
                    ],
                )

    def test_note_of_entries_without_a_value(t) -> None:
        for name, files, expected in (
            (
                'a value in each file name',
                ['New/show/Show.X.S01E01.WEB-DL.mkv'],
                [],
            ),
            ('a kept video', ['shows/y/y.s01e01.mkv'], []),
            (
                'one video of two',
                [
                    'New/show/Show.X.S01E01.WEB-DL.mkv',
                    'New/show/Show.X.S01E02.mkv',
                ],
                ['1 video'],
            ),
            (
                'videos of two library folders',
                [
                    'New/show/Show.X.S01E01.mkv',
                    'New/show/Show.X.S01E02.mkv',
                    'New/film/Film.One.2001.mkv',
                ],
                ['3 videos'],
            ),
        ):
            with t.subTest(name):
                folder = t.root.parent / name.replace(' ', '-')
                folder.mkdir()
                inputs = listed_inputs(folder, {}, files, VALUELESS_CATALOG)

                library = write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )
                notes = library.notes

                t.assertEqual(
                    notes,
                    [
                        'note: plan writes an INFO.yaml entry without a '
                        f'value for {videos}'
                        for videos in expected
                    ],
                )

    def test_kept_movie_folder(t) -> None:
        # The second sub-test extends the listing of the first one.
        with t.subTest('a suspect kept video stays out of DISAGREEMENTS.txt'):
            folder = t.root.parent / 'kept-movie'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            inputs['listing'].write_text(
                'd\t0\t\nd\t0\tmovies\nd\t0\tmovies/film.2001\n'
                'f\t1\tmovies/film.2001/film.2001.mkv\n'
            )
            inputs['damage'].write_text(
                'movies/film.2001/film.2001.mkv\t1\tname\tsuspect\n'
            )
            inputs['crc32'].write_text(
                'path\tsize\texpected\tactual\tresult\n'
                'movies/film.2001/film.2001.mkv\t1\t0000000A\t0000000A\tok\n'
            )
            inputs['catalog'].write_text(KEPT_VIDEO_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            text = (out / 'DISAGREEMENTS.txt').read_text()

            t.assertEqual(
                text,
                'DISAGREEMENTS\n'
                '\n'
                'The old name and the stream data disagree on these facts.\n'
                'INFO.yaml takes the stream data.\n',
            )

        with t.subTest('kept paths that differ only in case pass the check'):
            with inputs['listing'].open('a') as listing:
                listing.write(
                    'f\t1\tmovies/film.2001/film.2001.EN.srt\n'
                    'f\t1\tmovies/film.2001/film.2001.en.srt\n'
                )

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            rows = (out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems

            t.assertEqual(
                rows,
                [
                    f'keep\t{path}\t{path}\t'
                    for path in (
                        'movies/film.2001/film.2001.EN.srt',
                        'movies/film.2001/film.2001.en.srt',
                        'movies/film.2001/film.2001.mkv',
                    )
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('a new copy beside a kept copy fails the check'):
            folder = t.root.parent / 'second-copy'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            folders = ['', 'movies', 'movies/film.2001', 'staging', STAGED]
            files = ['movies/film.2001/film.2001.mp4', STAGED_VIDEO]
            inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            inputs['catalog'].write_text(KEPT_VIDEO_CATALOG)

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            rows = (out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems

            t.assertEqual(
                rows,
                [
                    (
                        'keep\tmovies/film.2001/film.2001.mp4\t'
                        'movies/film.2001/film.2001.mp4\t'
                    ),
                    f'move\t{STAGED_VIDEO}\tmovies/film.2001/film.2001.mkv\t',
                    'create\t\tmovies/film.2001/INFO.yaml\t',
                    f'rmdir\t{STAGED}\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(
                problems,
                [
                    (
                        'stem film.2001 names 2 videos in movies/film.2001: '
                        'film.2001.mkv, film.2001.mp4'
                    )
                ],
            )

    def test_two_copies_of_a_movie(t) -> None:
        with t.subTest('two labelled copies pass the check'):
            folders = ['', 'copies', 'copies/en', 'copies/ja']
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in TWO_COPIES)
            )
            t.inputs['catalog'].write_text(TWO_COPIES_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tcopies/en/film-poster.jpg\t'
                        'movies/film.2001/film.2001.en-poster.jpg\t'
                    ),
                    (
                        'move\tcopies/en/film.mp4\t'
                        'movies/film.2001/film.2001.en.mp4\t'
                    ),
                    (
                        'move\tcopies/ja/film-poster.jpg\t'
                        'movies/film.2001/film.2001.ja-poster.jpg\t'
                    ),
                    (
                        'move\tcopies/ja/film.mkv\t'
                        'movies/film.2001/film.2001.ja.mkv\t'
                    ),
                    'create\t\tmovies/film.2001/INFO.yaml\t',
                    'rmdir\tcopies/en\t\t',
                    'rmdir\tcopies/ja\t\t',
                    'rmdir\tcopies\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('a renamed copy keeps the tags of its subtitles'):
            folders = [
                '',
                'movies',
                'movies/film.2001',
                'staging',
                STAGED,
                f'{STAGED}/Subs',
            ]
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in RENAMED_COPY)
            )
            t.inputs['catalog'].write_text(RENAMED_COPY_CATALOG)
            old_info = t.inputs['texts'] / 'movies/film.2001/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text('files:\n  film.2001.mp4:\n    group: OLD\n')

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tmovies/film.2001/INFO.yaml\t'
                        '_removed/movies/film.2001/INFO.yaml\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.de.forced.srt\t'
                        'movies/film.2001/film.2001.en.de.forced.srt\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.en.2.srt\t'
                        'movies/film.2001/film.2001.en.en.2.srt\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.en.srt\t'
                        'movies/film.2001/film.2001.en.en.srt\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.es.2.srt\t'
                        'movies/film.2001/film.2001.en.es.2.srt\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.it.srt\t'
                        'movies/film.2001/film.2001.en.it.srt\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.mp4\t'
                        'movies/film.2001/film.2001.en.mp4\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.pt.2.srt\t'
                        'movies/film.2001/film.2001.en.pt.2.srt\t'
                    ),
                    (
                        f'move\t{STAGED_VIDEO}\t'
                        'movies/film.2001/film.2001.ja.mkv\t'
                    ),
                    (
                        f'move\t{STAGED}/Subs/2_English.srt\t'
                        'movies/film.2001/film.2001.ja.en.srt\t'
                    ),
                    (
                        f'move\t{STAGED}/Subs/3_Japanese.srt\t'
                        'movies/film.2001/film.2001.ja.ja.srt\t'
                    ),
                    'create\t\tmovies/film.2001/INFO.yaml\t',
                    f'rmdir\t{STAGED}/Subs\t\t',
                    f'rmdir\t{STAGED}\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('a new subtitle numbers past the followers'):
            folders = ['', 'movies', 'movies/film.2001']
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in PAST_FOLLOWERS)
            )
            t.inputs['catalog'].write_text(RENAMED_COPY_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tmovies/film.2001/film.2001.English.srt\t'
                        'movies/film.2001/film.2001.en.en.2.srt\t'
                        'subtitles-film.2001'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.en.srt\t'
                        'movies/film.2001/film.2001.en.en.srt\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.mp4\t'
                        'movies/film.2001/film.2001.en.mp4\t'
                    ),
                    'create\t\tmovies/film.2001/INFO.yaml\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('a late subtitle joins the kept copy of its label'):
            folders = [
                '', 'movies', 'movies/film.2001', 'staging', STAGED,
                f'{STAGED}/Subs',
            ]  # fmt: skip
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in LATE_COPY)
            )
            t.inputs['catalog'].write_text(LATE_COPY_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertIn(
                (
                    f'move\t{STAGED}/Subs/4_Spanish.srt\t'
                    'movies/film.2001/film.2001.ja.es.srt\t'
                ),
                rows,
            )
            t.assertEqual(problems, [])

        with t.subTest('a renamed copy carries its INFO.yaml entry'):
            folder = t.root.parent / 'carried'
            folder.mkdir()
            inputs = carried_inputs(folder, STAGED_VIDEO, RENAMED_COPY_CATALOG)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            info = out / 'preview/movies/film.2001/INFO.yaml'
            entries = info.read_text().partition('crc32:')[0]
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems

            t.assertEqual(
                entries,
                'files:\n'
                '  film.2001.ja.mkv:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  film.2001.en.mp4:\n'
                '    source: AMZN WEB-DL\n'
                '    group: OLD\n',
            )
            t.assertEqual(problems, [])

        with t.subTest('a renamed copy carries its entry with one extension'):
            folder = t.root.parent / 'carried-extension'
            folder.mkdir()
            inputs = carried_inputs(folder, STAGED_MP4, RENAMED_COPY_CATALOG)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            info = out / 'preview/movies/film.2001/INFO.yaml'
            entries = info.read_text().partition('crc32:')[0]
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems

            t.assertEqual(
                entries,
                'files:\n'
                '  film.2001.ja.mp4:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  film.2001.en.mp4:\n'
                '    source: AMZN WEB-DL\n'
                '    group: OLD\n',
            )
            t.assertEqual(problems, [])

        with t.subTest('a new copy under the old name stops the plan'):
            folder = t.root.parent / 'carried-name'
            folder.mkdir()
            inputs = carried_inputs(folder, STAGED_MP4, CARRIED_NAME_CATALOG)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: film.2001.mp4'
                '; folder movies/film.2001: key film.2001.mp4',
            )

        with t.subTest('a renamed copy carries its CRC32 value'):
            folder = t.root.parent / 'carried-crc32'
            folder.mkdir()
            inputs = carried_inputs(folder, STAGED_VIDEO, RENAMED_COPY_CATALOG)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            text = (out / 'preview/movies/film.2001/INFO.yaml').read_text()

            t.assertEqual(
                text,
                'files:\n'
                '  film.2001.ja.mkv:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  film.2001.en.mp4:\n'
                '    source: AMZN WEB-DL\n'
                '    group: OLD\n'
                'crc32:\n'
                "  film.2001.en.mp4: 'AABBCCDD'\n"
                'crc32_verified: 2000-01-01\n',
            )

        with t.subTest('a carried CRC32 value and a new one share no date'):
            folder = t.root.parent / 'carried-date'
            folder.mkdir()
            inputs = carried_inputs(folder, STAGED_CRC32, RENAMED_COPY_CATALOG)
            out = folder / 'plan'
            inputs['crc32'].write_text(
                'path\tsize\texpected\tactual\tresult\n'
                f'{STAGED_CRC32}\t1\t11223344\t11223344\tok\n'
            )

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            text = (out / 'preview/movies/film.2001/INFO.yaml').read_text()

            t.assertEqual(
                text,
                'files:\n'
                '  film.2001.ja.mkv:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  film.2001.en.mp4:\n'
                '    source: AMZN WEB-DL\n'
                '    group: OLD\n'
                'crc32:\n'
                "  film.2001.ja.mkv: '11223344'\n"
                "  film.2001.en.mp4: 'AABBCCDD'\n",
            )

    def test_plain_copy_beside_a_3d_copy(t) -> None:
        with t.subTest('a film with a .nfo file and a subtitle each'):
            t.inputs['listing'].write_text(listing_of(PLAIN_AND_3D_FILM))
            t.inputs['catalog'].write_text(PLAIN_AND_3D_FILM_CATALOG)
            for path in PLAIN_AND_3D_FILM_NFOS:
                nfo = t.inputs['texts'] / path
                nfo.parent.mkdir(parents=True, exist_ok=True)
                nfo.write_text('<movie><title>Film</title></movie>\n')

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            info = t.out / 'preview/movies/film.2001/INFO.yaml'
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tstaging/Film.2001/Film.2001-poster.jpg\t'
                        'movies/film.2001/film.2001-poster.jpg\t'
                    ),
                    (
                        'move\tstaging/Film.2001/'
                        'Film.2001.3D.HSBS-poster.jpg\t'
                        'movies/film.2001/film.2001.3d.hsbs-poster.jpg\t'
                    ),
                    (
                        'move\tstaging/Film.2001/Film.2001.3D.HSBS.en.srt\t'
                        'movies/film.2001/film.2001.3d.hsbs.en.srt\t'
                    ),
                    (
                        'move\tstaging/Film.2001/Film.2001.3D.HSBS.mkv\t'
                        'movies/film.2001/film.2001.3d.hsbs.mkv\t'
                    ),
                    (
                        'move\tstaging/Film.2001/Film.2001.3D.HSBS.nfo\t'
                        'movies/film.2001/film.2001.3d.hsbs.nfo\t'
                    ),
                    (
                        'move\tstaging/Film.2001/Film.2001.en.srt\t'
                        'movies/film.2001/film.2001.en.srt\t'
                    ),
                    (
                        'move\tstaging/Film.2001/Film.2001.mkv\t'
                        'movies/film.2001/film.2001.mkv\t'
                    ),
                    (
                        'move\tstaging/Film.2001/Film.2001.nfo\t'
                        'movies/film.2001/film.2001.nfo\t'
                    ),
                    'create\t\tmovies/film.2001/INFO.yaml\t',
                    'rmdir\tstaging/Film.2001\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(
                info.read_text(),
                'files:\n  film.2001.3d.hsbs.mkv:\n  film.2001.mkv:\n',
            )
            t.assertEqual(problems, [])

        for name, files, catalog, expected in (
            (
                'an episode with the label 3d.hsbs',
                PLAIN_AND_3D_EPISODE,
                PLAIN_AND_3D_HSBS_EPISODE_CATALOG,
                [
                    (
                        'move\tstaging/2d/Show.X.S01E01.Pilot.en.srt\t'
                        'shows/x/x.s01e01.pilot.en.srt\t'
                    ),
                    (
                        'move\tstaging/2d/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.mkv\t'
                    ),
                    (
                        'move\tstaging/3d/Show.X.S01E01.Pilot.en.srt\t'
                        'shows/x/x.s01e01.pilot.3d.hsbs.en.srt\t'
                    ),
                    (
                        'move\tstaging/3d/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.3d.hsbs.mkv\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tstaging/2d\t\t',
                    'rmdir\tstaging/3d\t\t',
                    'rmdir\tstaging\t\t',
                ],
            ),
            (
                'an episode with the label 3d.sbs',
                PLAIN_AND_3D_EPISODE,
                PLAIN_AND_3D_SBS_EPISODE_CATALOG,
                [
                    (
                        'move\tstaging/2d/Show.X.S01E01.Pilot.en.srt\t'
                        'shows/x/x.s01e01.pilot.en.srt\t'
                    ),
                    (
                        'move\tstaging/2d/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.mkv\t'
                    ),
                    (
                        'move\tstaging/3d/Show.X.S01E01.Pilot.en.srt\t'
                        'shows/x/x.s01e01.pilot.3d.sbs.en.srt\t'
                    ),
                    (
                        'move\tstaging/3d/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.3d.sbs.mkv\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tstaging/2d\t\t',
                    'rmdir\tstaging/3d\t\t',
                    'rmdir\tstaging\t\t',
                ],
            ),
            (
                'a kept episode beside a staged 3D copy',
                KEPT_COPY,
                KEPT_PLAIN_COPY_CATALOG,
                [
                    (
                        'keep\tshows/x/x.s01e01.pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.mkv\t'
                    ),
                    (
                        'move\tstaging/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.3d.hsbs.mkv\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tstaging\t\t',
                ],
            ),
            (
                'an episode with a title and an edition copy',
                PLAIN_AND_EDITION_EPISODE,
                PLAIN_AND_EDITION_EPISODE_CATALOG,
                [
                    (
                        'move\tstaging/edition/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.extended.mkv\t'
                    ),
                    (
                        'move\tstaging/plain/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.mkv\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tstaging/edition\t\t',
                    'rmdir\tstaging/plain\t\t',
                    'rmdir\tstaging\t\t',
                ],
            ),
            (
                'a kept episode beside a staged edition copy',
                KEPT_COPY,
                KEPT_PLAIN_EDITION_CATALOG,
                [
                    (
                        'keep\tshows/x/x.s01e01.pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.mkv\t'
                    ),
                    (
                        'move\tstaging/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.extended.mkv\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tstaging\t\t',
                ],
            ),
        ):
            with t.subTest(name):
                out = t.out.with_name(f'plan of {name}')
                t.inputs['listing'].write_text(listing_of(files))
                t.inputs['catalog'].write_text(catalog)

                write_plan(**t.inputs, verified_on='2001-02-03', out=out)
                rows = (out / 'plan.tsv').read_text().splitlines()
                problems = check_plan(
                    t.inputs['listing'], out / 'plan.tsv'
                ).problems

                t.assertEqual(rows, expected)
                t.assertEqual(problems, [])

    def test_plain_copy_beside_an_edition_copy(t) -> None:
        t.inputs['listing'].write_text(listing_of(KEPT_PLAIN_FILM))
        t.inputs['catalog'].write_text(KEPT_PLAIN_FILM_CATALOG)
        old_info = t.inputs['texts'] / 'movies/film.2001/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text('files:\n  film.2001.mp4:\n    group: GRP\n')

        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        info = t.out / 'preview/movies/film.2001/INFO.yaml'
        problems = check_plan(t.inputs['listing'], t.out / 'plan.tsv').problems

        t.assertEqual(
            rows,
            [
                (
                    'remove\tmovies/film.2001/INFO.yaml\t'
                    '_removed/movies/film.2001/INFO.yaml\t'
                ),
                (
                    'keep\tmovies/film.2001/film.2001.mp4\t'
                    'movies/film.2001/film.2001.mp4\t'
                ),
                (
                    'move\tstaging/Film.2001.Extended.mkv\t'
                    'movies/film.2001/film.2001.extended.mkv\t'
                ),
                'create\t\tmovies/film.2001/INFO.yaml\t',
                'rmdir\tstaging\t\t',
            ],
        )
        t.assertEqual(
            info.read_text(),
            'files:\n'
            '  film.2001.extended.mkv:\n'
            '    edition: Extended\n'
            '  film.2001.mp4:\n'
            '    group: GRP\n',
        )
        t.assertEqual(problems, [])

    def test_library_names_in_the_old_3d_order(t) -> None:
        with t.subTest('a film with a subtitle'):
            t.inputs['listing'].write_text(listing_of(OLD_ORDER_3D_FILM))
            t.inputs['catalog'].write_text(OLD_ORDER_3D_FILM_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tmovies/film.2001/film.2001.hsbs.3d.en.srt\t'
                        'movies/film.2001/film.2001.3d.hsbs.en.srt\t'
                    ),
                    (
                        'move\tmovies/film.2001/film.2001.hsbs.3d.mkv\t'
                        'movies/film.2001/film.2001.3d.hsbs.mkv\t'
                    ),
                    'create\t\tmovies/film.2001/INFO.yaml\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('an episode with a title'):
            t.inputs['listing'].write_text(listing_of(OLD_ORDER_3D_EPISODE))
            t.inputs['catalog'].write_text(OLD_ORDER_3D_EPISODE_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertEqual(
                rows,
                [
                    (
                        'move\tshows/x/x.s01e01.hsbs.3d.pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.3d.hsbs.mkv\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                ],
            )

    def test_label_of_several_words(t) -> None:
        with t.subTest('names a copy by each word of its label'):
            t.inputs['listing'].write_text(listing_of([LABELLED_3D_COPY]))
            t.inputs['catalog'].write_text(SEVERAL_WORDS_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        f'move\t{LABELLED_3D_COPY}\t'
                        'movies/film.one.2001/film.one.2001.3d.hsbs.mkv\t'
                    ),
                    'create\t\tmovies/film.one.2001/INFO.yaml\t',
                    'rmdir\tcopies/a\t\t',
                    'rmdir\tcopies\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('passes a label that starts another label'):
            files = [LABELLED_3D_COPY, 'copies/b/film.mkv']
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(PREFIX_LABEL_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(problems, [])

        with t.subTest('checks a film in a collection with one such copy'):
            t.inputs['listing'].write_text(listing_of([LABELLED_3D_COPY]))
            t.inputs['catalog'].write_text(SEVERAL_WORDS_FILM_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        f'move\t{LABELLED_3D_COPY}\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.3d.hsbs.mkv\t'
                    ),
                    'create\t\tmovies/x/010.0.film.one.2001/INFO.yaml\t',
                    'rmdir\tcopies/a\t\t',
                    'rmdir\tcopies\t\t',
                ],
            )
            t.assertEqual(problems, [])

    def test_labelled_episode(t) -> None:
        with t.subTest('a labelled episode and its subtitle pass the check'):
            folders = ['', 'copies', 'copies/ja']
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in LABELLED_EPISODE)
            )
            t.inputs['catalog'].write_text(LABELLED_EPISODE_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tcopies/ja/Show.X.S01E01.Pilot.en.srt\t'
                        'shows/x/x.s01e01.pilot.ja.en.srt\t'
                    ),
                    (
                        'move\tcopies/ja/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.ja.mkv\t'
                    ),
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tcopies/ja\t\t',
                    'rmdir\tcopies\t\t',
                ],
            )
            t.assertEqual(problems, [])

    def test_label_after_the_title_of_an_episode(t) -> None:
        for staged, label, new in (
            ('Show.X.S01E01.Pilot.mkv', 'ja', 'x.s01e01.pilot.ja.mkv'),
            ('Show.X.S01E01.Pilot.mkv', 'extended',
             'x.s01e01.pilot.extended.mkv'),
            ('Show.X.S01E01.Pilot.mkv', 'ja.3d.hsbs',
             'x.s01e01.pilot.ja.3d.hsbs.mkv'),
            ('Show.X.S01E01.Pilot.mkv', 'extended.ja.3d.hsbs',
             'x.s01e01.pilot.extended.ja.3d.hsbs.mkv'),
            ('Show.X.S01E01.mkv', 'ja', 'x.s01e01.ja.mkv'),
        ):  # fmt: skip
            with t.subTest(new):
                t.inputs['listing'].write_text(
                    listing_of([f'staging/{staged}'])
                )
                t.inputs['catalog'].write_text(
                    "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
                    f"regular_seasons = 1\nlabel = '{label}'\n"
                )

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                t.assertIn(f'move\tstaging/{staged}\tshows/x/{new}\t', rows)

    def test_rule_label_on_the_title_of_an_old_name(t) -> None:
        for staged, label, key, new in (
            ('Show.X.S01E01.En.Pilot.mkv', 'en', '', None),
            ('Show X S01E01 En Pilot.mkv', 'en', '', None),
            ('Show_X_S01E01_En_Pilot.mkv', 'en', '', None),
            ('x.s01e01.en.pilot.mkv', 'en', '', None),
            ('x.s01e01.pilot.en.mkv', 'en', '', None),
            ('Show.X.S01E01.En.mkv', 'en', '', None),
            ('Show.X.S01E01.One.Last.Time.mkv', 'one', '', None),
            ('Show.X.S01E01.Pilot.En.mkv', 'en.3d.hsbs', '', None),
            ('Show.X.S01E01.Pilot.En.mkv', 'en.3d.hsbs', "title = 'Pilot'",
             'x.s01e01.pilot.en.3d.hsbs.mkv'),
            ('Show.X.S01E01.Pilot.En.mkv', '3d.hsbs', '',
             'x.s01e01.pilot.en.3d.hsbs.mkv'),
            ('x.s01e01.extended.pilot.mkv', 'extended', '', None),
            ('Show X S01E01 Extended Pilot.mkv', 'extended', '', None),
            ('Show_X_S01E01_EXTENDED_Pilot.mkv', 'extended', '', None),
            ('Show.X.S01E01.Pilot.1080p.mkv', '1080p', '',
             'x.s01e01.pilot.1080p.mkv'),
            ('Show_X_S01E01_Pilot_1080p.mkv', '1080p', '',
             'x.s01e01.pilot.1080p.mkv'),
            ('Show.X.S01E01.Pilot.Extended.mkv', 'extended', '',
             'x.s01e01.pilot.extended.mkv'),
            ('Show X S01E01 Pilot Extended.mkv', 'extended', '',
             'x.s01e01.pilot.extended.mkv'),
            ('Show.X.S01E01.Pilot.Remastered.Extended.mkv', 'extended', '',
             'x.s01e01.pilot.extended.mkv'),
            ('extended/Show.X.S01E01.Pilot.mkv', 'extended', '',
             'x.s01e01.pilot.extended.mkv'),
            ('Show.X.S01E01.English.Pilot.mkv', 'en', '',
             'x.s01e01.english.pilot.en.mkv'),
            ('Show.X.S01E01.Pilot.mkv', 'ja', '', 'x.s01e01.pilot.ja.mkv'),
            ('Show.X.S01E01.1080p.mkv', '1080p', '', 'x.s01e01.1080p.mkv'),
            ('Show.X.S01E01.1080p.WEB-DL.mkv', '1080p', '',
             'x.s01e01.1080p.mkv'),
            ('Show.X.S01E01.1080p.mkv', '1080p', "title = ''",
             'x.s01e01.1080p.mkv'),
            ('x.s01e01.en.pilot.mkv', 'en', "title = ''", 'x.s01e01.en.mkv'),
            ('Show.X.S01E01.En.Pilot.mkv', 'en', "title = 'Pilot'",
             'x.s01e01.pilot.en.mkv'),
        ):  # fmt: skip
            with t.subTest(staged, label=label, key=key):
                t.inputs['listing'].write_text(
                    listing_of([f'staging/{staged}'])
                )
                t.inputs['catalog'].write_text(
                    "[[rule]]\nmatch = '^staging/'\nshow = 'x'\n"
                    f"regular_seasons = 1\nlabel = '{label}'\n{key}\n"
                )

                if new is None:
                    with t.assertRaises(ValueError) as caught:
                        write_plan(
                            **t.inputs, verified_on='2001-02-03', out=t.out
                        )

                    t.assertEqual(
                        str(caught.exception),
                        'episode name that holds the label of its rule: '
                        f'staging/{staged}: set the key title in the rule',
                    )
                    continue

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = (t.out / 'plan.tsv').read_text().splitlines()

                t.assertIn(f'move\tstaging/{staged}\tshows/x/{new}\t', rows)

    def test_two_copies_of_an_episode(t) -> None:
        # Each sub-test reads the plan and the drive of the first one, and
        # the last one writes its own.
        folder = t.root.parent / 'episode-copies'
        folder.mkdir()
        inputs = episode_copies_inputs(folder, OPEN_COPIES_CATALOG)
        out = folder / 'plan'
        plan = out / 'plan.tsv'
        root = folder / 'drive'
        journal = folder / 'journal.tsv'

        with t.subTest('the plan opens one case for the copies'):
            write_plan(**inputs, verified_on='2001-02-03', out=out)
            blocks = (out / 'RULINGS.txt').read_text().split('\n\n')
            t.assertEqual(blocks[2:], ['entries: 1', OPEN_COPIES_RULING])

        with t.subTest('a full preflight reports each held row'):
            run = t.enterContext(
                drive_run(inputs['listing'], plan, root, journal)
            )

            failures = run.failures

            t.assertEqual(
                failures,
                [
                    (
                        'row has an open ruling: '
                        'copies/one/Show.X.S01E01.Pilot.en.srt'
                        "; ruling 'copies-x.s01e01' is open in the plan"
                    ),
                    (
                        'row has an open ruling: '
                        'copies/one/Show.X.S01E01.Pilot.mkv'
                        "; ruling 'copies-x.s01e01' is open in the plan"
                    ),
                    (
                        'row has an open ruling: '
                        'copies/two/Show.X.S01E01.Pilot.mkv'
                        "; ruling 'copies-x.s01e01' is open in the plan"
                    ),
                    (
                        'row has an open ruling: shows/x/INFO.yaml; '
                        "ruling 'copies-x.s01e01' is open in the plan"
                    ),
                ],
            )

        with t.subTest('a full real run stops at the first held row'):
            before = drive_files(root)

            with t.assertRaises(RunStopped) as caught:
                list(run.apply(real=True))
            after = drive_files(root)

            t.assertEqual(
                str(caught.exception),
                'row has an open ruling: '
                'copies/one/Show.X.S01E01.Pilot.en.srt'
                "; ruling 'copies-x.s01e01' is open in the plan",
            )
            t.assertEqual(after, before)

        with t.subTest('the copies take provisional names on held rows'):
            rows = plan.read_text().splitlines()
            t.assertEqual(
                rows,
                [
                    (
                        'move\tcopies/one/Show.X.S01E01.Pilot.en.srt\t'
                        'shows/x/x.s01e01.pilot.copy1.en.srt\t'
                        'copies-x.s01e01'
                    ),
                    (
                        'move\tcopies/one/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.copy1.mkv\tcopies-x.s01e01'
                    ),
                    (
                        'move\tcopies/two/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.copy2.mkv\tcopies-x.s01e01'
                    ),
                    (
                        'move\tfilms/Film.2002.mkv\t'
                        'movies/film.2002/film.2002.mkv\t'
                    ),
                    'create\t\tmovies/film.2002/INFO.yaml\t',
                    'create\t\tshows/x/INFO.yaml\tcopies-x.s01e01',
                    'rmdir\tcopies/one\t\t',
                    'rmdir\tcopies/two\t\t',
                    'rmdir\tcopies\t\t',
                    'rmdir\tfilms\t\t',
                ],
            )

        with t.subTest('each copy has an INFO.yaml entry of its own'):
            info = (out / 'preview/shows/x/INFO.yaml').read_text()
            t.assertEqual(
                info,
                'files:\n'
                '  x.s01e01.pilot.copy1.mkv:\n'
                '  x.s01e01.pilot.copy2.mkv:\n',
            )

        with t.subTest('a scoped real run after the check moves the film'):
            scoped = t.enterContext(
                drive_run(
                    inputs['listing'], plan, root, journal, 'movies/film.2002'
                )
            )

            problems = check_plan(inputs['listing'], plan).problems
            failures = scoped.failures
            applied = list(scoped.apply(real=True))
            verified = scoped.verify_problems

            t.assertEqual(problems, [])
            t.assertEqual(failures, [])
            t.assertEqual(
                applied,
                [
                    'make folder: movies',
                    'make folder: movies/film.2002',
                    (
                        'move: films/Film.2002.mkv -> '
                        'movies/film.2002/film.2002.mkv'
                    ),
                    'create: movies/film.2002/INFO.yaml',
                ],
            )
            t.assertEqual(verified, [])

        with t.subTest('a ruled case with labels holds no row'):
            ruled = t.root.parent / 'ruled-copies'
            ruled.mkdir()
            ruled_inputs = episode_copies_inputs(ruled, RULED_COPIES_CATALOG)
            ruled_out = ruled / 'plan'

            write_plan(**ruled_inputs, verified_on='2001-02-03', out=ruled_out)
            ruled_plan = ruled_out / 'plan.tsv'
            rows = ruled_plan.read_text().splitlines()
            problems = check_plan(ruled_inputs['listing'], ruled_plan).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tcopies/one/Show.X.S01E01.Pilot.en.srt\t'
                        'shows/x/x.s01e01.pilot.one.en.srt\t'
                    ),
                    (
                        'move\tcopies/one/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.one.mkv\t'
                    ),
                    (
                        'move\tcopies/two/Show.X.S01E01.Pilot.mkv\t'
                        'shows/x/x.s01e01.pilot.two.mkv\t'
                    ),
                    (
                        'move\tfilms/Film.2002.mkv\t'
                        'movies/film.2002/film.2002.mkv\t'
                    ),
                    'create\t\tmovies/film.2002/INFO.yaml\t',
                    'create\t\tshows/x/INFO.yaml\t',
                    'rmdir\tcopies/one\t\t',
                    'rmdir\tcopies/two\t\t',
                    'rmdir\tcopies\t\t',
                    'rmdir\tfilms\t\t',
                ],
            )
            t.assertEqual(problems, [])

    def test_numbers_of_copies(t) -> None:
        stem = 'shows/x/x.s01e01.pilot'
        place = (
            "[[rule]]\nmatch = '^in/'\nshow = 'x'\ntitle = 'pilot'\n"
            'regular_seasons = 1\n'
        )
        keep = "[[rule]]\nmatch = '^shows/'\naction = 'keep'\n"
        ten = [
            f'in/X.S01E01.Pilot.copy{number}.mkv' for number in range(1, 11)
        ]
        for name, files, rules, targets in (
            (
                'the order of the numbers', ten, place,
                [f'{stem}.copy{number}.mkv' for number in range(1, 11)],
            ),
            (
                'the number of a kept copy',
                ['in/X.S01E01.mkv', f'{stem}.copy1.mkv'], place + keep,
                [f'{stem}.copy2.mkv', f'{stem}.copy1.mkv'],
            ),
        ):  # fmt: skip
            with t.subTest(name):
                t.inputs['listing'].write_text(listing_of(files))
                t.inputs['catalog'].write_text(rules)

                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
                rows = [
                    line.split('\t')
                    for line in (t.out / 'plan.tsv').read_text().splitlines()
                ]
                problems = check_plan(
                    t.inputs['listing'],
                    t.out / 'plan.tsv',
                    catalog=t.inputs['catalog'],
                ).problems

                found = {row[1]: row[2] for row in rows}
                t.assertEqual([found[path] for path in files], targets)
                t.assertEqual(problems, [])

    def test_copy_without_a_label(t) -> None:
        with t.subTest('a ruled case stops at a copy without a label'):
            folder = t.root.parent / 'unlabelled-copies'
            folder.mkdir()
            inputs = episode_copies_inputs(folder, UNLABELLED_COPIES_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                'copy without a label: copies/one/Show.X.S01E01.Pilot.mkv '
                'beside copies/two/Show.X.S01E01.Pilot.mkv, whose rule holds '
                'no label',
            )

        with t.subTest('a ruled case stops at a kept copy'):
            folders = ['', 'shows', 'shows/x', 'staging']
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in KEPT_COPY)
            )
            t.inputs['catalog'].write_text(KEPT_COPY_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                'copy without a label: shows/x/x.s01e01.pilot.mkv beside '
                "staging/Show.X.S01E01.Pilot.mkv with the label 'new', which "
                'reads as a subtitle tag or starts one',
            )

        with t.subTest('an open case beside a ruled case holds its copy'):
            folders = ['', 'copies', 'copies/a', 'copies/b', 'copies/c']
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in PAIR_COPIES)
            )
            t.inputs['catalog'].write_text(PAIR_COPIES_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertIn(
                'move\tcopies/c/Show.X.S01E02.Second.mkv\t'
                'shows/x/x.s01e02.second.copy1.mkv\tcopies-x.s01e02',
                rows,
            )

    def test_copy_whose_name_starts_another_name(t) -> None:
        stop = (
            'copy whose new name starts the new name of another copy of its '
            'episode: {} beside {}; give the first file of each pair a rule '
            'that sets the keys show and label'
        )
        for case, first, second, ruled, message in (
            ('a plain copy beside a 3D copy of two episodes', 'in/one.mkv',
             'in/two.mkv', True, stop.format('in/one.mkv', 'in/two.mkv')),
            ('a kept plain copy', 'shows/x/x.s01e01.mkv', 'in/two.mkv', True,
             stop.format('shows/x/x.s01e01.mkv', 'in/two.mkv')),
            ('a kept 3D copy', 'in/one.mkv',
             'shows/x/x.s01e01e02.pilot.3d.hsbs.mkv', True,
             stop.format('in/one.mkv',
                         'shows/x/x.s01e01e02.pilot.3d.hsbs.mkv')),
            ('a title that starts with a tag', 'in/one.mkv', 'in/the.mkv',
             True, stop.format('in/one.mkv', 'in/the.mkv')),
            ('an open case', 'in/one.mkv', 'in/two.mkv', False, ''),
            ('a label on the plain copy', 'in/flat.mkv', 'in/two.mkv', True,
             ''),
            ('two copies of two episodes', 'in/plain.mkv', 'in/two.mkv',
             True, ''),
            ('two rules that keep the names',
             'shows/x/x.s01e01.pilot.long.mkv',
             'shows/x/x.s01e01.pilot.long.ja.mkv', True, ''),
            ('a rule that keeps the name beside a kept copy',
             'shows/x/x.s01e01.pilot.long.mkv',
             'shows/x/x.s01e01.pilot.long.cut.mkv', True, ''),
        ):  # fmt: skip
            with t.subTest(case):
                t.inputs['listing'].write_text(listing_of([first, second]))
                t.inputs['catalog'].write_text(
                    PREFIX_COPIES_CATALOG + (COPIES_RULING if ruled else '')
                )
                out = t.root.parent / case.replace(' ', '-')

                try:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=out)
                    ret = ''
                except ValueError as error:
                    ret = str(error)
                problems = (
                    []
                    if ret
                    else check_plan(
                        t.inputs['listing'], out / 'plan.tsv'
                    ).problems
                )

                t.assertEqual(ret, message)
                t.assertEqual(problems, [])

    def test_film_label_that_reads_as_a_subtitle_tag(t) -> None:
        film = 'movies/film.2001/film.2001'
        ruled = 'movies/ruled.2001/ruled.2001'
        stop = (
            'film copy whose label reads as a subtitle tag: {} with the label '
            "'{}' beside {}; give the first file of each pair a rule that "
            'sets the key movie and a key label that starts with a word of 4 '
            'letters or more'
        )
        for case, files, message in (
            ('a language', ['in/plain.mkv', 'in/ja.mkv'],
             stop.format('in/ja.mkv', 'ja', 'in/plain.mkv')),
            ('one letter', ['in/plain.mkv', 'in/b.mkv'],
             stop.format('in/b.mkv', 'b', 'in/plain.mkv')),
            ('an edition', ['in/plain.mkv', 'in/cut.mkv'],
             stop.format('in/cut.mkv', 'cut', 'in/plain.mkv')),
            ('a kept plain copy', [f'{film}.mkv', 'in/ja.mkv'],
             stop.format('in/ja.mkv', 'ja', f'{film}.mkv')),
            ('a kept labelled copy', ['in/plain.mkv', f'{film}.ja.mkv'],
             stop.format(f'{film}.ja.mkv', 'ja', 'in/plain.mkv')),
            ('a film of a collection', ['in/first.mkv', 'in/second.mkv'],
             stop.format('in/second.mkv', 'ja', 'in/first.mkv')),
            ('a longer word', ['in/plain.mkv', 'in/japanese.mkv'], ''),
            ('two labels', ['in/ja.mkv', 'in/en.mkv'], ''),
            ('one copy', ['in/ja.mkv'], ''),
            ('two kept copies', [f'{film}.mkv', f'{film}.ja.mkv'], ''),
            ('two rules that keep the names',
             [f'{ruled}.mkv', f'{ruled}.ja.mkv'], ''),
            ('a rule that keeps the name beside a kept copy',
             [f'{ruled}.mkv', f'{ruled}.cut.mkv'], ''),
        ):  # fmt: skip
            with t.subTest(case):
                t.inputs['listing'].write_text(listing_of(files))
                t.inputs['catalog'].write_text(FILM_COPIES_CATALOG)
                out = t.root.parent / case.replace(' ', '-')

                try:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=out)
                    ret = ''
                except ValueError as error:
                    ret = str(error)
                problems = (
                    []
                    if ret
                    else check_plan(
                        t.inputs['listing'], out / 'plan.tsv'
                    ).problems
                )

                t.assertEqual(ret, message)
                t.assertEqual(problems, [])

    def test_film_labels_that_check_refuses(t) -> None:
        name = (
            'film copy whose new name starts the new name of another copy: {} '
            'beside {}; give each file of a pair a rule whose key movie ends '
            'in the year, and the first file of each pair a key label whose '
            'first word has 4 letters or more; that label must not start '
            'another label of the film, and no other label may start it'
        )
        read = (
            'film copy whose label changes the title or the year that Kodi '
            "reads: {} with the label '{}' beside {}; give each file of a "
            'pair a rule whose key movie ends in the year, and the first file '
            'of each pair a key label without a year'
        )
        film = 'film.2001'
        kept = f'movies/{film}/{film}'
        plain, one, two = 'in/plain.mkv', 'in/one.mkv', 'in/two.mkv'
        for case, kept_files, films, message, way_out in (
            ('a language and two languages', [],
             {one: (film, 'ja'), two: (film, 'ja.en')},
             name.format(one, two), {one: (film, 'restored')}),
            ('a language and a word that it starts', [],
             {one: (film, 'ja'), two: (film, 'japanese')},
             name.format(one, two), {one: (film, 'restored')}),
            ('two labels of a film without a year', [],
             {one: ('film', 'ja'), two: ('film', 'ja.en')},
             name.format(one, two),
             {one: (film, 'restored'), two: (film, 'ja.en')}),
            ('two labels and the plain copy', [],
             {plain: (film, ''), one: (film, 'extended'),
              two: (film, 'extended.ja')},
             name.format(one, two), {one: (film, 'restored')}),
            ('a kept label', [f'{kept}.extended.mkv'],
             {two: (film, 'extended.ja')},
             name.format(f'{kept}.extended.mkv', two),
             {f'{kept}.extended.mkv': (film, 'restored')}),
            ('a year', [],
             {plain: (film, ''), two: (film, 'extended.1999')},
             read.format(two, 'extended.1999', plain),
             {two: (film, 'extended')}),
            ('a year beside a kept plain copy', [f'{kept}.mkv'],
             {two: (film, '1999')}, read.format(two, '1999', f'{kept}.mkv'),
             {two: (film, 'extended')}),
            ('a year beside a label', [],
             {one: (film, 'extended'), two: (film, 'extended.1999')},
             read.format(two, 'extended.1999', one),
             {two: (film, 'restored')}),
            ('a film without a year', [],
             {plain: ('film', ''), two: ('film', 'japanese')},
             read.format(two, 'japanese', plain),
             {plain: (film, ''), two: (film, 'japanese')}),
            ('two labels that stand together', [],
             {one: (film, 'extended'), two: (film, 'extended.restored')}, '',
             {}),
            ('two kept labels', [f'{kept}.ja.mkv', f'{kept}.ja.en.mkv'], {},
             '', {}),
        ):  # fmt: skip
            files = [*kept_files, *films]
            t.inputs['listing'].write_text(listing_of(files))
            for step, rules, expected in (
                ('as planned', films, message),
                ('with the way out', films | way_out, ''),
            ):
                with t.subTest(case, step=step):
                    t.inputs['catalog'].write_text(film_rules(rules))
                    out = t.root.parent / f'{case} {step}'.replace(' ', '-')

                    try:
                        write_plan(
                            **t.inputs, verified_on='2001-02-03', out=out
                        )
                        ret = ''
                    except ValueError as error:
                        ret = str(error)
                    problems = (
                        []
                        if ret
                        else check_plan(
                            t.inputs['listing'], out / 'plan.tsv'
                        ).problems
                    )

                    t.assertEqual(ret, expected)
                    t.assertEqual(problems, [])

    def test_kept_copy_without_its_label(t) -> None:
        t.inputs['catalog'].write_text(FALSE_LABEL_CATALOG)
        for name, other in (
            ('beside a copy of a ruled case',
             'staging/Show.X.S01E01.Pilot.mkv'),
            ('beside another episode', 'staging/Show.X.S01E02.Second.mkv'),
            ('in a show without a new file', 'films/Film.2002.mkv'),
        ):  # fmt: skip
            with t.subTest(f'the plan stops at a kept copy {name}'):
                folders = ['', 'shows', 'shows/x', other.split('/')[0]]
                files = (KEPT_COPY[0], other)
                t.inputs['listing'].write_text(
                    ''.join(f'd\t0\t{folder}\n' for folder in folders)
                    + ''.join(f'f\t1\t{path}\n' for path in files)
                )

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    'kept copy without its label: shows/x/x.s01e01.pilot.mkv; '
                    "keep rule label 'en'",
                )

    def test_late_file_beside_a_kept_label_after_the_title(t) -> None:
        late = 'late/Show.X.S01E01.Pilot.en.srt'
        kept = [
            'shows/x/x.s01e01.pilot.mkv',
            'shows/x/x.s01e01.pilot.extended.mkv',
        ]
        t.inputs['listing'].write_text(listing_of([*kept, late]))
        t.inputs['catalog'].write_text(
            '[[rule]]\n'
            "match = '^shows/x/x[.]s01e01[.]pilot[.]extended[.]'\n"
            "action = 'keep'\n"
            "label = 'extended'\n"
            '[[rule]]\n'
            "match = '^shows/'\n"
            "action = 'keep'\n"
            '[[rule]]\n'
            "match = '^late/'\n"
            "show = 'x'\n"
            'regular_seasons = 1\n'
        )

        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        problems = check_plan(t.inputs['listing'], t.out / 'plan.tsv').problems

        t.assertIn(f'move\t{late}\tshows/x/x.s01e01.pilot.en.srt\t', rows)
        t.assertEqual(problems, [])

    def test_late_thumb_beside_a_kept_label_after_the_title(t) -> None:
        late = 'late/Show.X.S01E01.Pilot-thumb.jpg'
        kept = [
            'shows/x/x.s01e01.pilot.mkv',
            'shows/x/x.s01e01.pilot.extended.mkv',
        ]
        t.inputs['listing'].write_text(listing_of([*kept, late]))
        t.inputs['catalog'].write_text(
            '[[rule]]\n'
            "match = '^shows/x/x[.]s01e01[.]pilot[.]extended[.]'\n"
            "action = 'keep'\n"
            "label = 'extended'\n"
            '[[rule]]\n'
            "match = '^shows/'\n"
            "action = 'keep'\n"
            '[[rule]]\n'
            "match = '^late/'\n"
            "show = 'x'\n"
            'regular_seasons = 1\n'
        )

        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        problems = check_plan(t.inputs['listing'], t.out / 'plan.tsv').problems

        t.assertIn(f'move\t{late}\tshows/x/x.s01e01.pilot-thumb.jpg\t', rows)
        t.assertEqual(problems, [])

    def test_late_nfo_beside_a_kept_label_after_the_title(t) -> None:
        late = 'late/Show.X.S01E01.Pilot.nfo'
        kept = [
            'shows/x/x.s01e01.pilot.mkv',
            'shows/x/x.s01e01.pilot.extended.mkv',
        ]
        t.inputs['listing'].write_text(listing_of([*kept, late]))
        t.inputs['catalog'].write_text(
            '[[rule]]\n'
            "match = '^shows/x/x[.]s01e01[.]pilot[.]extended[.]'\n"
            "action = 'keep'\n"
            "label = 'extended'\n"
            '[[rule]]\n'
            "match = '^shows/'\n"
            "action = 'keep'\n"
            '[[rule]]\n'
            "match = '^late/'\n"
            "show = 'x'\n"
            'regular_seasons = 1\n'
        )
        (t.inputs['texts'] / 'late').mkdir()
        (t.inputs['texts'] / late).write_text(
            '<episodedetails><title>Pilot</title></episodedetails>'
        )

        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        problems = check_plan(t.inputs['listing'], t.out / 'plan.tsv').problems

        t.assertIn(f'move\t{late}\tshows/x/x.s01e01.pilot.nfo\t', rows)
        t.assertEqual(problems, [])

    def test_one_more_copy_beside_labelled_copies(t) -> None:
        folder = t.root.parent / 'one-more-copy'
        folder.mkdir()
        inputs = labelled_copies_inputs(
            folder, 'staging/Show.X.S01E01.Pilot.mkv', ONE_MORE_COPY_CATALOG
        )
        out = folder / 'plan'

        write_plan(**inputs, verified_on='2001-02-03', out=out)
        rows = (out / 'plan.tsv').read_text().splitlines()
        problems = check_plan(inputs['listing'], out / 'plan.tsv').problems
        info = (out / 'preview/shows/x/INFO.yaml').read_text()

        t.assertEqual(
            rows,
            [
                'remove\tshows/x/INFO.yaml\t_removed/shows/x/INFO.yaml\t',
                (
                    'keep\tshows/x/x.s01e01.en.pilot.en.srt\t'
                    'shows/x/x.s01e01.en.pilot.en.srt\t'
                ),
                (
                    'keep\tshows/x/x.s01e01.en.pilot.mkv\t'
                    'shows/x/x.s01e01.en.pilot.mkv\t'
                ),
                (
                    'keep\tshows/x/x.s01e01.ja.pilot.mkv\t'
                    'shows/x/x.s01e01.ja.pilot.mkv\t'
                ),
                (
                    'move\tstaging/Show.X.S01E01.Pilot.mkv\t'
                    'shows/x/x.s01e01.pilot.fr.mkv\t'
                ),
                'create\t\tshows/x/INFO.yaml\t',
                'rmdir\tstaging\t\t',
            ],
        )
        t.assertEqual(problems, [])
        t.assertEqual(
            info,
            'files:\n'
            '  x.s01e01.pilot.fr.mkv:\n'
            '  x.s01e01.en.pilot.mkv:\n'
            '  x.s01e01.ja.pilot.mkv:\n',
        )

    def test_copy_with_the_label_of_a_kept_copy(t) -> None:
        for name, staged in (
            ('the same title', 'staging/Show.X.S01E01.Pilot.mkv'),
            ('another title', 'staging/Show.X.S01E01.First.mkv'),
        ):
            with t.subTest(f'the plan stops at a new copy with {name}'):
                folder = t.root.parent / name.replace(' ', '-')
                folder.mkdir()
                inputs = labelled_copies_inputs(
                    folder, staged, KEPT_LABEL_COPY_CATALOG
                )

                with t.assertRaises(ValueError) as caught:
                    write_plan(**inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'copy with the label of a kept copy: {staged}; '
                    'kept copy shows/x/x.s01e01.en.pilot.mkv',
                )

    def test_outcomes_of_two_copies_of_an_episode(t) -> None:
        # The sub-tests of one outcome run the steps of one drive in turn.
        film_steps = [
            'make folder: movies',
            'make folder: movies/film.2002',
            'move: films/Film.2002.mkv -> movies/film.2002/film.2002.mkv',
            'create: movies/film.2002/INFO.yaml',
            'create: shows/x/INFO.yaml',
            'removed folder: copies/one',
            'removed folder: copies/two',
            'removed folder: copies',
            'removed folder: films',
        ]
        film_back = (
            'move back: movies/film.2002/film.2002.mkv -> films/Film.2002.mkv'
        )
        for name, catalog, copy_steps, copies_back, info in (
            (
                'keep one',
                REMOVED_COPY_CATALOG,
                [
                    (
                        'move: copies/one/Show.X.S01E01.Pilot.en.srt -> '
                        'shows/x/x.s01e01.pilot.en.srt'
                    ),
                    (
                        'move: copies/one/Show.X.S01E01.Pilot.mkv -> '
                        'shows/x/x.s01e01.pilot.mkv'
                    ),
                    'make folder: _removed',
                    'make folder: _removed/copies',
                    'make folder: _removed/copies/two',
                    (
                        'remove: copies/two/Show.X.S01E01.Pilot.mkv -> '
                        '_removed/copies/two/Show.X.S01E01.Pilot.mkv'
                    ),
                ],
                [
                    (
                        'move back: '
                        '_removed/copies/two/Show.X.S01E01.Pilot.mkv -> '
                        'copies/two/Show.X.S01E01.Pilot.mkv'
                    ),
                    (
                        'move back: shows/x/x.s01e01.pilot.mkv -> '
                        'copies/one/Show.X.S01E01.Pilot.mkv'
                    ),
                    (
                        'move back: shows/x/x.s01e01.pilot.en.srt -> '
                        'copies/one/Show.X.S01E01.Pilot.en.srt'
                    ),
                ],
                'files:\n  x.s01e01.pilot.mkv:\n',
            ),
            (
                'keep both',
                RULED_COPIES_CATALOG,
                [
                    (
                        'move: copies/one/Show.X.S01E01.Pilot.en.srt -> '
                        'shows/x/x.s01e01.pilot.one.en.srt'
                    ),
                    (
                        'move: copies/one/Show.X.S01E01.Pilot.mkv -> '
                        'shows/x/x.s01e01.pilot.one.mkv'
                    ),
                    (
                        'move: copies/two/Show.X.S01E01.Pilot.mkv -> '
                        'shows/x/x.s01e01.pilot.two.mkv'
                    ),
                ],
                [
                    (
                        'move back: shows/x/x.s01e01.pilot.two.mkv -> '
                        'copies/two/Show.X.S01E01.Pilot.mkv'
                    ),
                    (
                        'move back: shows/x/x.s01e01.pilot.one.mkv -> '
                        'copies/one/Show.X.S01E01.Pilot.mkv'
                    ),
                    (
                        'move back: shows/x/x.s01e01.pilot.one.en.srt -> '
                        'copies/one/Show.X.S01E01.Pilot.en.srt'
                    ),
                ],
                (
                    'files:\n'
                    '  x.s01e01.pilot.one.mkv:\n'
                    '  x.s01e01.pilot.two.mkv:\n'
                ),
            ),
        ):
            folder = t.root.parent / name.replace(' ', '-')
            folder.mkdir()
            inputs = episode_copies_inputs(folder, catalog)
            out = folder / 'plan'
            plan = out / 'plan.tsv'
            root = folder / 'drive'

            with t.subTest(f'{name}: the plan passes the check and preflight'):
                write_plan(**inputs, verified_on='2001-02-03', out=out)
                journal = folder / 'journal.tsv'
                run = t.enterContext(
                    drive_run(inputs['listing'], plan, root, journal)
                )

                problems = check_plan(inputs['listing'], plan).problems
                failures = run.failures

                t.assertEqual(problems, [])
                t.assertEqual(failures, [])

            with t.subTest(f'{name}: a real run places the copies'):
                before = drive_files(root)

                applied = list(run.apply(real=True))
                problems = run.verify_problems
                text = (root / 'shows/x/INFO.yaml').read_text()

                show_folders = ['make folder: shows', 'make folder: shows/x']
                t.assertEqual(
                    applied, [*show_folders, *copy_steps, *film_steps]
                )
                t.assertEqual(problems, [])
                t.assertEqual(text, info)

            with t.subTest(f'{name}: undo restores the drive'):
                undone = list(run.undo(real=True))
                after = drive_files(root)
                moved_back = [
                    line
                    for line in undone
                        if line.startswith('move back: ')
                ]  # fmt: skip

                t.assertEqual(moved_back, [film_back, *copies_back])
                t.assertEqual(after, before)

    def test_new_episode_beside_a_kept_episode(t) -> None:
        with t.subTest('the new INFO.yaml keeps the CRC32 of a kept episode'):
            folder = t.root.parent / 'kept-show'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            folders = ['', 'New', 'shows', 'shows/x']
            files = ['shows/x/INFO.yaml', 'shows/x/x.s01e01.mkv', NEXT_EPISODE]
            inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            inputs['catalog'].write_text(KEPT_SHOW_CATALOG)
            old_info = inputs['texts'] / 'shows/x/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text(
                'files:\n'
                '  x.s01e01.mkv:\n'
                '    group: OLD\n'
                'crc32:\n'
                "  x.s01e01.mkv: 'AABBCCDD'\n"
                'crc32_verified: 2000-01-01\n'
            )

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            text = (out / 'preview/shows/x/INFO.yaml').read_text()

            t.assertEqual(
                text,
                'files:\n'
                '  x.s01e02.mkv:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  x.s01e01.mkv:\n'
                '    group: OLD\n'
                'crc32:\n'
                "  x.s01e01.mkv: 'AABBCCDD'\n"
                'crc32_verified: 2000-01-01\n',
            )

    def test_copy_under_a_kept_range(t) -> None:
        with t.subTest('the renamed copy stays under the kept range key'):
            folders = ['', 'shows', 'shows/x', 'staging']
            files = [
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.pilot.mkv',
                'shows/x/x.s01e02.second.mkv',
                'staging/Show.X.S01E01.Pilot.mkv',
            ]
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            t.inputs['catalog'].write_text(KEPT_RANGE_CATALOG)
            old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text('files:\n  s01e01-s01e02:\n    group: OLD\n')

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            text = (t.out / 'preview/shows/x/INFO.yaml').read_text()

            t.assertEqual(
                text,
                'files:\n'
                '  x.s01e01.pilot.ja.mkv:\n'
                '  s01e01-s01e02:\n'
                '    group: OLD\n',
            )

    def test_moved_video_under_a_kept_range(t) -> None:
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        for move, folder, name, seasons in (
            ('a rename', 'shows/x', 'Show.X.S01E02.WEB-DL.mkv', 1),
            ('a move to the top', 'shows/x/old', 'x.s01e02.mkv', 1),
            ('a move into a season folder', 'shows/x', 'x.s01e02.mkv', 2),
        ):
            folders = sorted({'', 'New', 'shows', 'shows/x', folder})
            files = [
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.mkv',
                f'{folder}/{name}',
                THIRD_EPISODE,
            ]
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{path}\n' for path in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            catalog = MOVED_UNDER_RANGE_CATALOG.format(seasons=seasons)
            t.inputs['catalog'].write_text(catalog)
            for entries, own in (
                ('a range entry', ''),
                ('an own entry and a range entry',
                 f'  {name}:\n    group: OWN\n'),
            ):  # fmt: skip
                with t.subTest(f'{entries} of the old file stops {move}'):
                    old_info.write_text(
                        f'files:\n{own}  s01e01-s01e02:\n    group: OLD\n'
                    )

                    with t.assertRaises(ValueError) as caught:
                        write_plan(
                            **t.inputs, verified_on='2001-02-03', out=t.out
                        )

                    t.assertEqual(
                        str(caught.exception),
                        'kept entries cover new files: x.s01e02.mkv'
                        '; folder shows/x: key s01e01-s01e02',
                    )
                    t.assertFalse(t.out.exists())

    def test_new_episodes_under_a_kept_range(t) -> None:
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text('files:\n  s01e01-s01e04:\n    group: OLD\n')
        t.inputs['streams'].write_text(f'{STREAM_HEADER}\n')
        t.inputs['catalog'].write_text(KEPT_FIRST_FOUR_CATALOG)
        for name, new, expected in (
            (
                'a new episode takes its own key',
                [THIRD_EPISODE],
                (
                    'files:\n'
                    '  x.s01e03.mkv:\n'
                    '    source: WEB-DL\n'
                    '    group: GRP\n'
                    '  s01e01-s01e04:\n'
                    '    group: OLD\n'
                ),
            ),
            (
                'two adjacent new episodes take no range key',
                [NEXT_EPISODE, THIRD_EPISODE],
                (
                    'files:\n'
                    '  x.s01e02.mkv:\n'
                    '    source: WEB-DL\n'
                    '    group: GRP\n'
                    '  x.s01e03.mkv:\n'
                    '    source: WEB-DL\n'
                    '    group: GRP\n'
                    '  s01e01-s01e04:\n'
                    '    group: OLD\n'
                ),
            ),
        ):
            with t.subTest(name):
                folders = ['', 'New', 'shows', 'shows/x']
                files = [
                    'shows/x/INFO.yaml',
                    'shows/x/x.s01e01.mkv',
                    'shows/x/x.s01e04.mkv',
                    *new,
                ]
                t.inputs['listing'].write_text(
                    ''.join(f'd\t0\t{folder}\n' for folder in folders)
                    + ''.join(f'f\t1\t{path}\n' for path in files)
                )
                out = t.out.with_name(f'plan-{len(new)}')

                write_plan(**t.inputs, verified_on='2001-02-03', out=out)
                text = (out / 'preview/shows/x/INFO.yaml').read_text()

                t.assertEqual(text, expected)

    def test_kept_video_with_an_old_entry(t) -> None:
        folders = ['', 'New', 'shows', 'shows/x']
        files = [
            'shows/x/INFO.yaml',
            'shows/x/x.s01e02.mkv',
            'shows/x/x.s01e04.mkv',
            NEW,
            THIRD_EPISODE,
        ]
        t.inputs['listing'].write_text(
            ''.join(f'd\t0\t{name}\n' for name in folders)
            + ''.join(f'f\t1\t{path}\n' for path in files)
        )
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text(
            'files:\n'
            '  x.s01e02.mkv:\n'
            '    group: OLD\n'
            '  x.s01e04.mkv:\n'
            '    group: OLD\n'
        )
        for name, catalog, videos, keys in (
            ('a kept entry of another video', KEPT_LATER_CATALOG,
             'shows/x/x.s01e02.mkv',
             ['x.s01e04.mkv', 'x.s01e02.mkv']),
            ('a rule without kept entries', REPLACED_INFO_CATALOG,
             'shows/x/x.s01e02.mkv, shows/x/x.s01e04.mkv',
             ['x.s01e02.mkv', 'x.s01e04.mkv']),
        ):  # fmt: skip
            with t.subTest(f'{name} stops the plan'):
                t.inputs['catalog'].write_text(catalog)

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    stop_lines(caught.exception),
                    entries_stop(videos, 'shows/x/INFO.yaml', keys),
                )
                t.assertFalse(t.out.exists())

    def test_kept_video_with_an_own_key_under_a_kept_range(t) -> None:
        with t.subTest('a kept range key does not stand for an own key'):
            folders = ['', 'New', 'shows', 'shows/x']
            files = [
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.mkv',
                'shows/x/x.s01e04.mkv',
                THIRD_EPISODE,
            ]
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            t.inputs['catalog'].write_text(KEPT_FIRST_FOUR_CATALOG)
            old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text(
                'files:\n'
                '  x.s01e01.mkv:\n'
                '    group: OWN\n'
                '  s01e01-s01e04:\n'
                '    group: OLD\n'
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                stop_lines(caught.exception),
                entries_stop(
                    'shows/x/x.s01e01.mkv',
                    'shows/x/INFO.yaml',
                    ['s01e01-s01e04', 'x.s01e01.mkv'],
                    ': x.s01e01.mkv',
                ),
            )
            t.assertFalse(t.out.exists())

    def test_kept_video_under_an_episode_code_key(t) -> None:
        folders = ['', 'shows', 'shows/x', 'shows/x/s01']
        files = [
            'shows/x/INFO.yaml',
            'shows/x/Show.X.S01E01-GRP.mkv',
            'shows/x/s01/Show.X.S01E02.Second.mkv',
        ]
        t.inputs['listing'].write_text(
            ''.join(f'd\t0\t{name}\n' for name in folders)
            + ''.join(f'f\t1\t{path}\n' for path in files)
        )
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text(
            'files:\n'
            '  Show.X.S01E01-GRP.mkv:\n'
            '    group: GRP\n'
            '  s01e02:\n'
            '    group: OLD\n'
            'crc32:\n'
            "  s01e02: '0A0B0C0D'\n"
            'crc32_verified: 2001-01-02\n'
        )
        catalog = (
            '[[rule]]\n'
            "match = '^shows/x/INFO\\.yaml$'\n"
            "action = 'remove'\n"
            '{kept}\n'
            '[[rule]]\n'
            "match = '^shows/x/Show\\.X\\.S01E01'\n"
            "show = 'x'\n"
            'regular_seasons = 1\n'
            '[[rule]]\n'
            "match = '^shows/'\n"
            "action = 'keep'\n"
        )

        with t.subTest('a rule without the key stops the plan'):
            t.inputs['catalog'].write_text(catalog.format(kept=''))

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                stop_lines(caught.exception),
                entries_stop(
                    'shows/x/s01/Show.X.S01E02.Second.mkv',
                    'shows/x/INFO.yaml',
                    ['s01e02'],
                ),
            )
            t.assertFalse(t.out.exists())

        with t.subTest('a kept key carries the entry and its CRC32 value'):
            t.inputs['catalog'].write_text(
                catalog.format(kept="kept_entries = ['s01e02']")
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            text = (t.out / 'preview/shows/x/INFO.yaml').read_text()

            t.assertEqual(
                text,
                'files:\n'
                '  x.s01e01.grp.mkv:\n'
                '    group: GRP\n'
                '  s01e02:\n'
                '    group: OLD\n'
                'crc32:\n'
                "  s01e02: '0A0B0C0D'\n"
                'crc32_verified: 2001-01-02\n',
            )

    def test_kept_entry_of_a_file_that_leaves(t) -> None:
        old = 'shows/x/x.s01e02.mkv'
        files = ['shows/x/INFO.yaml', old, NEW]
        kept = (
            "[[rule]]\nmatch = '^shows/x/INFO\\.yaml$'\naction = 'remove'\n"
            "kept_entries = ['x.s01e02.mkv']\n\n"
        )
        rest = "[[rule]]\nmatch = '^New/'\nshow = 'x'\nregular_seasons = 1\n"
        info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        info.parent.mkdir(parents=True)
        info.write_text('files:\n  x.s01e02.mkv:\n    source: WEB-DL\n')
        t.inputs['streams'].write_text(f'{STREAM_HEADER}\n')
        t.inputs['listing'].write_text(listing_of(files))
        for name, match, body in (
            ('a remove row', 'x\\.s01e02\\.mkv$', "action = 'remove'"),
            ('a delete row', 'x\\.s01e02\\.mkv$', "action = 'delete'"),
            ('a move out', '(?=x\\.s01e02\\.mkv$)', "other = 'other/kit'"),
        ):
            with t.subTest(f'stops at {name}'):
                t.inputs['catalog'].write_text(
                    f"{kept}[[rule]]\nmatch = '^shows/x/{match}'\n{body}\n\n"
                    + rest
                )

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    str(caught.exception),
                    f'kept entries of files that leave their folder: {old}',
                )

        with t.subTest('stops at an owner that leaves while a namesake stays'):
            t.inputs['listing'].write_text(
                listing_of([*files, 'shows/x/extras/x.s01e02.mkv'])
            )
            t.inputs['catalog'].write_text(
                f"{kept}[[rule]]\nmatch = '^shows/x/x\\.s01e02\\.mkv$'\n"
                "action = 'remove'\n\n[[rule]]\nmatch = '^shows/'\n"
                f"action = 'keep'\n\n{rest}"
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'kept entries of files that leave their folder: {old}',
            )

        with t.subTest('plans when the owner of the key stays'):
            t.inputs['listing'].write_text(
                listing_of([*files, 'shows/x/extras/x.s01e02.mkv'])
            )
            t.inputs['catalog'].write_text(
                f"{kept}[[rule]]\nmatch = '^shows/x/extras/'\n"
                "action = 'remove'\n\n[[rule]]\nmatch = '^shows/'\n"
                f"action = 'keep'\n\n{rest}"
            )
            out = t.out.parent / 'owner-stays'

            write_plan(**t.inputs, verified_on='2001-02-03', out=out)

            t.assertTrue((out / 'plan.tsv').exists())

    def test_new_videos_of_one_name(t) -> None:
        show = "show = 'x'\nregular_seasons = 1\n"
        in_place = (
            f"[[rule]]\nmatch = '^shows/x/extras/'\n{show}extra = true\n\n"
            f"[[rule]]\nmatch = '^shows/x/x\\.s01e01\\.mkv$'\n{show}"
        )
        placed = (
            f"[[rule]]\nmatch = '^staging/extra/'\n{show}extra = true\n\n"
            f"[[rule]]\nmatch = '^New/'\n{show}"
        )
        extras = [
            'staging/extra/b/x.s01e01.mkv',
            'staging/extra/x.s01e01.mkv',
        ]
        t.inputs['streams'].write_text(f'{STREAM_HEADER}\n')
        for name, files, catalog, expected in (
            (
                'an episode and an extra in place',
                ['shows/x/x.s01e01.mkv', 'shows/x/extras/x.s01e01.mkv'],
                in_place,
                (
                    'files of one name in shows/x/INFO.yaml: '
                    'shows/x/extras/x.s01e01.mkv, shows/x/x.s01e01.mkv'
                ),
            ),
            (
                'an episode and an extra',
                [NEW, extras[1]],
                placed,
                (
                    'files of one name in shows/x/INFO.yaml: '
                    'New/Show.X.S01E01.1080p.WEB-DL.x264-GRP.mkv, '
                    'staging/extra/x.s01e01.mkv'
                ),
            ),
            (
                'an episode and two extras',
                [NEW, *extras],
                placed,
                (
                    'files of one name in shows/x/INFO.yaml: '
                    'New/Show.X.S01E01.1080p.WEB-DL.x264-GRP.mkv, '
                    'staging/extra/b/x.s01e01.mkv, staging/extra/x.s01e01.mkv'
                ),
            ),
        ):
            with t.subTest(f'stops at {name} of one name'):
                t.inputs['listing'].write_text(listing_of(files))
                t.inputs['catalog'].write_text(catalog)

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(str(caught.exception), expected)

    def test_kept_video_of_the_name_of_a_new_video(t) -> None:
        keep = "[[rule]]\nmatch = '^(shows|movies)/'\naction = 'keep'\n"
        extra = (
            "[[rule]]\nmatch = '^shows/x/extras/'\nshow = 'x'\n"
            'regular_seasons = 1\nextra = true\n'
        )
        film = "[[rule]]\nmatch = '^New/'\nmovie = 'f.2001'\n"
        t.inputs['streams'].write_text(f'{STREAM_HEADER}\n')
        for name, files, shown, rule, info, way in (
            (
                'an extra',
                [
                    'shows/x/extras/Pilot S01E01.mkv',
                    'shows/x/Pilot S01E01.mkv',
                ],
                (
                    "'shows/x/extras/Pilot S01E01.mkv', "
                    "'shows/x/Pilot S01E01.mkv'"
                ),
                extra,
                'shows/x/INFO.yaml',
                ('name', 'pilot.clip'),
            ),
            (
                'a film',
                ['New/F.mkv', 'movies/f.2001/extras/f.2001.mkv'],
                'New/F.mkv, movies/f.2001/extras/f.2001.mkv',
                film,
                'movies/f.2001/INFO.yaml',
                ('label', 'extended'),
            ),
        ):
            with t.subTest(f'stops at {name}, and plans after the way out'):
                key, value = way
                out = t.out.parent / key
                t.inputs['listing'].write_text(listing_of(files))
                t.inputs['catalog'].write_text(f'{rule}\n{keep}')

                # Two cycles, because the way out changes the catalog.
                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=out)

                t.assertEqual(
                    str(caught.exception),
                    f'files of one name in {info}: {shown}; '
                    'the plan keeps the second file; give the first a rule '
                    f'with the key {key}',
                )

                t.inputs['catalog'].write_text(
                    f"{rule}{key} = '{value}'\n\n{keep}"
                )

                write_plan(**t.inputs, verified_on='2001-02-03', out=out)
                ret = check_plan(t.inputs['listing'], out / 'plan.tsv')

                t.assertEqual(ret.problems, [])

        with t.subTest('plans extras under the one key of their folder'):
            out = t.out.parent / 'folder-key'
            files = [
                'shows/x/Pilot S01E01.mkv',
                'shows/x/extras/Clip.mkv',
                'shows/x/extras/Pilot S01E01.mkv',
            ]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(f'{extra}\n{keep}')

            write_plan(**t.inputs, verified_on='2001-02-03', out=out)

            ret = (out / 'preview/shows/x/INFO.yaml').read_text()
            t.assertEqual(ret, 'files:\n  extras:\n')

    def test_kept_video_with_the_name_of_another_file(t) -> None:
        pilot = 'Show.X.S01E01.Pilot.1080p.WEB-DL.x264-GRP'
        third = 'Show.X.S01E03.Third.1080p.WEB-DL.x264-GRP'
        replaced = [
            'shows/x/INFO.yaml',
            'shows/x/x.s01e01.pilot.mkv',
            'shows/x/extras/x.s01e01.pilot.mkv',
            'shows/x/x.s01e02.second.mkv',
        ]
        others = [
            'shows/x/INFO.yaml',
            'shows/x/x.s01e01.pilot.mkv',
            'shows/x/x.s01e02.second.mkv',
            f'staging/{third}/{third}.mkv',
        ]
        t.inputs['streams'].write_text(f'{STREAM_HEADER}\n')
        old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
        old_info.parent.mkdir(parents=True)
        old_info.write_text(
            'files:\n'
            '  x.s01e01.pilot.mkv:\n'
            '    group: OLD\n'
            '  x.s01e02.second.mkv:\n'
            '    group: OLD\n'
        )
        # No other file of the same name exempts the old key of a kept video.
        stops = [
            (
                'a video that the plan replaces',
                [*replaced, f'staging/{pilot}/{pilot}.mkv'],
                ['x.s01e02.second.mkv'],
                REMOVE_PILOT_RULE,
                'shows/x/extras/x.s01e01.pilot.mkv',
            ),
            (
                'a file that the plan removes',
                [*replaced, f'staging/{third}/{third}.mkv'],
                ['x.s01e02.second.mkv'],
                REMOVE_PILOT_RULE,
                'shows/x/extras/x.s01e01.pilot.mkv',
            ),
            (
                'a file that the plan places in a subfolder',
                [*others, 'staging/extra/x.s01e02.second.mkv'],
                ['x.s01e01.pilot.mkv'],
                EXTRA_RULE,
                'shows/x/x.s01e02.second.mkv',
            ),
            (
                'another kept video',
                [*others, 'shows/x/extras/x.s01e02.second.mkv'],
                ['x.s01e01.pilot.mkv'],
                '',
                (
                    'shows/x/extras/x.s01e02.second.mkv, '
                    'shows/x/x.s01e02.second.mkv'
                ),
            ),
        ]
        for other, files, kept, rule, dropped in stops:
            with t.subTest(f'a kept video with the name of {other} stops'):
                t.inputs['listing'].write_text(listing_of(files))
                t.inputs['catalog'].write_text(
                    SHARED_NAME_CATALOG.format(kept=kept, rule=rule)
                )

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(
                    stop_lines(caught.exception),
                    namesake_stop(dropped)
                    if other in PLACED_NAMESAKES
                    else entries_stop(
                        dropped,
                        'shows/x/INFO.yaml',
                        [*kept, dropped.rpartition('/')[2]],
                    ),
                )
                t.assertFalse(t.out.exists())

        with t.subTest('a removed owner of a key in kept_entries stops'):
            files = [*replaced, f'staging/{third}/{third}.mkv']
            kept = ['x.s01e01.pilot.mkv', 'x.s01e02.second.mkv']
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(
                SHARED_NAME_CATALOG.format(kept=kept, rule=REMOVE_PILOT_RULE)
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                'kept entries of files that leave their folder: '
                'shows/x/x.s01e01.pilot.mkv',
            )

    def test_kept_video_between_new_episodes(t) -> None:
        with t.subTest('no new range key covers a kept video'):
            folders = ['', 'New', 'shows', 'shows/x']
            files = [
                'shows/x/INFO.yaml',
                'shows/x/x.s01e02.mkv',
                'shows/x/x.s01e04.mkv',
                NEW,
                THIRD_EPISODE,
            ]
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in files)
            )
            t.inputs['streams'].write_text(f'{STREAM_HEADER}\n')
            t.inputs['catalog'].write_text(KEPT_LATER_CATALOG)
            old_info = t.inputs['texts'] / 'shows/x/INFO.yaml'
            old_info.parent.mkdir(parents=True)
            old_info.write_text('files:\n  x.s01e04.mkv:\n    group: OLD\n')

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            text = (t.out / 'preview/shows/x/INFO.yaml').read_text()

            t.assertEqual(
                text,
                'files:\n'
                '  x.s01e01.mkv:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  x.s01e03.mkv:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  x.s01e04.mkv:\n'
                '    group: OLD\n',
            )

    def test_nomedia_of_a_folder(t) -> None:
        marks = ['shows/x/.nomedia', 'shows/x/extras/.nomedia']
        deleting = NOMEDIA_CATALOG.replace("'keep'", "'delete'")
        for label, extra, catalog, action in (
            (
                'removes the file of each folder that empties',
                [],
                NOMEDIA_CATALOG,
                'remove',
            ),
            (
                'keeps the file of a folder that holds a kept file',
                ['shows/x/extras/a.avi'],
                NOMEDIA_CATALOG,
                'keep',
            ),
            (
                'keeps the file beside a file with a delete row',
                ['shows/x/extras/a.avi'],
                deleting,
                'keep',
            ),
        ):
            with t.subTest(label):
                folder = t.root.parent / label.replace(' ', '-')
                folder.mkdir()
                files = ['shows/x/x.s01e01.mkv', *marks, *extra]
                inputs = kept_extras_inputs(folder, catalog)
                inputs['listing'].write_text(
                    ''.join(f'd\t0\t{path}\n' for path in SHOW_FOLDERS)
                    + ''.join(f'f\t1\t{path}\n' for path in files)
                )
                out = folder / 'plan'
                left = '_removed/' if action == 'remove' else ''

                write_plan(**inputs, verified_on='2001-02-03', out=out)
                rows = (out / 'plan.tsv').read_text().splitlines()
                problems = check_plan(inputs['listing'], out / 'plan.tsv')

                for path in marks:
                    t.assertIn(f'{action}\t{path}\t{left}{path}\t', rows)
                t.assertEqual(
                    [row for row in rows if row.startswith('rmdir')],
                    ['rmdir\tshows/x/extras\t\t', 'rmdir\tshows/x\t\t']
                    if action == 'remove'
                    else [],
                )
                t.assertEqual(problems.problems, [])

    def test_nomedia_beside_a_new_readme(t) -> None:
        folder = t.root.parent / 'notes'
        folder.mkdir()
        inputs = kept_extras_inputs(folder, NEW_README_CATALOG)
        files = ['shows/x/x.s01e01.mkv', 'shows/x/.nomedia', 'New/notes.txt']
        inputs['listing'].write_text(
            ''.join(f'd\t0\t{path}\n' for path in (*SHOW_FOLDERS[:3], 'New'))
            + ''.join(f'f\t1\t{path}\n' for path in files)
        )
        notes = inputs['texts'] / 'New/notes.txt'
        notes.parent.mkdir(parents=True)
        notes.write_text('Notes\n')
        out = folder / 'plan'

        write_plan(**inputs, verified_on='2001-02-03', out=out)
        rows = (out / 'plan.tsv').read_text().splitlines()

        t.assertIn('keep\tshows/x/.nomedia\tshows/x/.nomedia\t', rows)
        t.assertIn('create\t\tshows/x/README.md\t', rows)

    def test_readme_beside_new_release_notes(t) -> None:
        folder = t.root.parent / 'notes'
        folder.mkdir()
        inputs = kept_extras_inputs(folder, README_CATALOG)
        files = ['shows/x/x.s01e01.mkv', 'shows/x/README.md', 'New/notes.txt']
        inputs['listing'].write_text(
            ''.join(f'd\t0\t{path}\n' for path in (*SHOW_FOLDERS[:3], 'New'))
            + ''.join(f'f\t1\t{path}\n' for path in files)
        )
        notes = inputs['texts'] / 'New/notes.txt'
        notes.parent.mkdir(parents=True)
        notes.write_text('Notes\n')

        with t.assertRaises(ValueError) as caught:
            write_plan(**inputs, verified_on='2001-02-03', out=folder / 'plan')

        t.assertEqual(
            str(caught.exception),
            'new path used 2 times: shows/y/README.md; shows/x/README.md by '
            "rule '^shows/x/' and the new file that plan creates; give "
            "shows/x/README.md a rule with action = 'remove', or a copy of "
            'the rule of the new file with readme = true, which joins both '
            'texts, above each rule that fits it',
        )

    def test_word_before_a_subtitle_role(t) -> None:
        film = "[[rule]]\nmatch = '^New/'\nmovie = 'film.2001'\n"
        answer = (
            "[[rule]]\nmatch = 'it[.]sdh[.]srt$'\nmovie = 'film.2001'\n"
            "language = 'it'\n\n"
        )
        for name, tags, catalog, new, case in (
            ('dot', 'WEB.SDH', film, 'und.sdh', 'subtitle-language'),
            ('hyphen', 'WEB-SDH', film, 'und.sdh', 'subtitle-language'),
            ('unlisted-code', 'it.sdh', film, 'und.sdh', 'subtitle-language'),
            ('answered-case', 'it.sdh', answer + film, 'it.sdh', ''),
            ('known-code', 'EN.SDH', film, 'en.sdh', ''),
            ('region', 'pt.brazil.sdh', film, 'pt.brazil.sdh', ''),
        ):
            with t.subTest(name):
                folder = t.root.parent / name
                folder.mkdir()
                old = f'New/Film.2001.{tags}.srt'
                files = ['New/Film.2001.mkv', old]
                inputs = listed_inputs(folder, {}, files, catalog)
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)

                rows = (out / 'plan.tsv').read_text().splitlines()
                path = f'movies/film.2001/film.2001.{new}.srt'
                t.assertIn(f'move\t{old}\t{path}\t{case}', rows)

    def test_role_after_a_dot(t) -> None:
        case = 'subtitle-language'
        for name, video, old, new, ruling in (
            ('dot', 'Tale.2001', 'Tale.2001.SDH', 'und.sdh', case),
            ('hyphen', 'Tale.2001', 'Tale.2001-SDH', 'und.sdh', case),
            ('forced', 'Tale.2001', 'Tale.2001.forced', 'und.forced', case),
            ('singalong', 'Tale.2001', 'Tale.2001.singalong',
             'und.singalong', case),
            ('two-words', 'Tale.2001', 'Tale.2001.singalong.sdh',
             'und.singalong.sdh', case),
            ('commentary', 'Tale.2001', 'Tale.2001.commentary',
             'und.commentary', case),
            ('language-first', 'Tale.2001', 'Tale.2001.en.sdh', 'en.sdh', ''),
            ('role-first', 'Tale.2001', 'Tale.2001.sdh.en', 'en.sdh', ''),
            ('role-first-hyphen', 'Tale.2001', 'Tale.2001-sdh.en', 'en.sdh',
             ''),
            ('subs', 'Tale.2001', 'Subs/English.sdh', 'en.sdh', ''),
            ('subs-track', 'Tale.2001', 'Subs/2_English.singalong',
             'en.singalong', ''),
            ('subs-hyphen', 'Tale.2001', 'Subs/English-SDH', 'en.sdh', ''),
            ('subs-stem', 'Tale.2001', 'Subs/Tale.2001.sdh', 'und.sdh', case),
            ('title', 'Tale.Forced.2001', 'Tale.Forced.2001', 'und', case),
            ('title-last', 'Tale.Forced', 'Tale.Forced', 'und', case),
            ('title-subs', 'Tale.Forced', 'Subs/Tale.Forced', 'und', case),
            ('title-role', 'Tale.Forced', 'Tale.Forced.forced', 'und.forced',
             case),
        ):  # fmt: skip
            with t.subTest(name):
                folder = t.root.parent / name
                folder.mkdir()
                files = [f'New/{video}.mkv', f'New/{old}.srt']
                film = 'tale.forced.2001' if 'Forced' in video else 'tale.2001'
                catalog = f"[[rule]]\nmatch = '^New/'\nmovie = '{film}'\n"
                inputs = listed_inputs(folder, {}, files, catalog)
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)

                rows = (out / 'plan.tsv').read_text().splitlines()
                path = f'movies/{film}/{film}.{new}.srt'
                t.assertIn(f'move\t{files[1]}\t{path}\t{ruling}', rows)

    def test_tags_of_a_late_subtitle(t) -> None:
        new_show = (
            "[[rule]]\nmatch = '^(New|late)/'\nshow = 'show.x'\n"
            'regular_seasons = 1\n'
        )
        keep = "[[rule]]\nmatch = '^(shows|movies)/'\naction = 'keep'\n\n"
        film = "[[rule]]\nmatch = '^late/'\nmovie = 'tale.2001'\n"
        new_video = 'New/Show.X.S01E01.WEB-GRP.mkv'
        kept_video = 'shows/show.x/show.x.s01e01.mkv'
        kept_film = 'movies/tale.2001/tale.2001.mkv'
        episode = 'shows/show.x/show.x.s01e01'
        for name, video, old, catalog, new in (
            ('new-video', new_video, 'Show.X.S01E01.en.forced', new_show,
             f'{episode}.en.forced'),
            ('kept-video', kept_video, 'Show.X.S01E01.sdh.en',
             keep + new_show, f'{episode}.en.sdh'),
            ('film', kept_film, 'a.es.latam', keep + film,
             'movies/tale.2001/tale.2001.es.latam'),
            ('title-word', 'movies/no.forced.2001/no.forced.2001.mkv',
             'No.Forced.en', keep + film.replace('tale', 'no.forced'),
             'movies/no.forced.2001/no.forced.2001.en'),
            ('two-roles', new_video, 'Show.X.S01E01.forced.sdh.en', new_show,
             f'{episode}.en'),
            ('new-title-word', 'New/old.stem.mkv', 'No.Forced.German',
             film.replace('late', '(New|late)').replace('tale', 'no.forced'),
             'movies/no.forced.2001/no.forced.2001.de'),
        ):  # fmt: skip
            with t.subTest(name):
                folder = t.root.parent / name
                folder.mkdir()
                files = [video, f'late/{old}.srt']
                inputs = listed_inputs(folder, {}, files, catalog)
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)

                rows = (out / 'plan.tsv').read_text().splitlines()
                t.assertIn(f'move\t{files[1]}\t{new}.srt\t', rows)

    def test_readme_of_a_collection(t) -> None:
        one_film = """
[[rule]]
match = '^movies/film.x.[a-z]*/'
movie = 'film.2001'
collection = 'film.x.collection'
"""
        films = ['film.2001/film.2001.mkv', 'film.2002/film.2002.mkv']
        new = 'movies/film.x.collection/README.md'
        for name, collection, videos, catalog, action in (
            ('keep', 'film.x.collection', films, COLLECTION_README_CATALOG,
             'keep'),
            ('move', 'film.x.old', films, COLLECTION_README_CATALOG, 'move'),
            ('keep-one-film', 'film.x.collection', films[:1], one_film,
             'keep'),
            ('move-one-film', 'film.x.old', films[:1], one_film, 'move'),
        ):  # fmt: skip
            with t.subTest(name):
                folder = t.root.parent / name
                folder.mkdir()
                old = f'movies/{collection}/README.md'
                files = [f'movies/{collection}/{video}' for video in videos]
                inputs = listed_inputs(folder, {}, [*files, old], catalog)
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)

                rows = (out / 'plan.tsv').read_text().splitlines()
                t.assertIn(f'{action}\t{old}\t{new}\t', rows)

    def test_readme_of_a_collection_film(t) -> None:
        old = 'movies/tale/010.0.film.one.2001'
        files = [f'{old}/film.one.2001.mkv', f'{old}/README.md']
        film = "[[rule]]\nmatch = '^movies/'\nmovie = 'film.one.2001'\n"
        collection = "collection = 'tale'\norder = '{}'\n"
        for name, action, keys, new in (
            ('keep', 'keep', collection.format('010.0'), old),
            ('move', 'move', collection.format('020.0'),
             'movies/tale/020.0.film.one.2001'),
            ('rest', 'keep',
             f"{collection.format('010.0')}rest = 'remove'\n", old),
            ('move-out-rest', 'remove', "rest = 'remove'\n",
             f'_removed/{old}'),
        ):  # fmt: skip
            with t.subTest(name):
                folder = t.root.parent / name
                folder.mkdir()
                inputs = listed_inputs(folder, {}, files, f'{film}{keys}')
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)

                rows = (out / 'plan.tsv').read_text().splitlines()
                problems = check_plan(inputs['listing'], out / 'plan.tsv')
                t.assertIn(
                    f'{action}\t{old}/README.md\t{new}/README.md\t', rows
                )
                t.assertEqual(problems.problems, [])

        with t.subTest('move-out'):
            folder = t.root.parent / 'move-out'
            folder.mkdir()
            inputs = listed_inputs(folder, {}, files, film)

            with t.assertRaises(ValueError) as caught:
                write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )

            t.assertEqual(
                str(caught.exception),
                'README.md that does not follow its film, because its rule '
                'has no collection, or because its folder is a sub folder of '
                f'a single film: {old}/README.md; give each a rule with '
                "action = 'remove', or a rule with the movie of its film and "
                'readme = true, above each rule that fits it',
            )

    def test_readme_in_a_sub_folder_of_a_film(t) -> None:
        film = 'movies/film.one.2001'
        catalog = (
            "[[rule]]\nmatch = '^movies/film.one.2001/{}/'\n"
            "movie = 'film.one.2001'\nrest = 'remove'\n{}\n"
        )
        for name, videos, folders, rules in (
            ('editions', ['extended/one.mkv', 'remastered/two.mkv'],
             ['extended', 'remastered'],
             [('extended', "label = 'extended'"),
              ('remastered', "label = 'remastered'")]),
            ('bonus', ['rip.x/one.mkv', 'bonus/clip.mkv'], ['bonus'],
             [('rip.x', ''), ('bonus', 'extra = true')]),
        ):  # fmt: skip
            with t.subTest(name):
                folder = t.root.parent / name
                folder.mkdir()
                readmes = [f'{film}/{sub}/README.md' for sub in folders]
                files = [f'{film}/{video}' for video in videos]
                rule_texts = [catalog.format(*rule) for rule in rules]
                inputs = listed_inputs(
                    folder, {}, [*files, *readmes], ''.join(rule_texts)
                )
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)

                rows = (out / 'plan.tsv').read_text().splitlines()
                for readme in readmes:
                    t.assertIn(f'remove\t{readme}\t_removed/{readme}\t', rows)

    def test_new_extras_beside_a_kept_nomedia(t) -> None:
        # The sub-tests of one catalog run the steps of one drive in turn.
        for name, catalog in (
            ('folder rule', KEPT_EXTRAS_CATALOG),
            ('video rule', KEPT_VIDEOS_CATALOG),
        ):
            folder = t.root.parent / name.replace(' ', '-')
            folder.mkdir()
            inputs = kept_extras_inputs(folder, catalog)
            out = folder / 'plan'
            plan = out / 'plan.tsv'
            root = folder / 'drive'

            with t.subTest(f'{name}: the plan keeps the .nomedia'):
                write_plan(**inputs, verified_on='2001-02-03', out=out)
                rows = plan.read_text().splitlines()
                problems = check_plan(inputs['listing'], plan).problems

                t.assertEqual(
                    rows,
                    [
                        (
                            'move\tNew/Clip.Four.mkv\t'
                            'shows/x/extras/x.clip.four.mkv\t'
                        ),
                        (
                            'move\tNew/Clip.Three.mkv\t'
                            'shows/x/extras/x.clip.three.mkv\t'
                        ),
                        *(f'keep\t{path}\t{path}\t' for path in KEPT_EXTRAS),
                        'create\t\tshows/x/INFO.yaml\t',
                        'rmdir\tNew\t\t',
                    ],
                )
                t.assertEqual(problems, [])

            with t.subTest(f'{name}: the plan passes the preflight'):
                for path in (*KEPT_EXTRAS, *NEW_EXTRAS):
                    (root / path).parent.mkdir(parents=True, exist_ok=True)
                    (root / path).write_bytes(b'k')
                    os.utime(root / path, ns=(0, 0))
                before = drive_files(root)
                journal = folder / 'journal.tsv'
                run = t.enterContext(
                    drive_run(inputs['listing'], plan, root, journal)
                )

                failures = run.failures

                t.assertEqual(failures, [])

            with t.subTest(f'{name}: a real run leaves the .nomedia'):
                applied = list(run.apply(real=True))
                problems = run.verify_problems
                kept = drive_files(root)['shows/x/extras/.nomedia']

                t.assertEqual(
                    applied,
                    [
                        (
                            'move: New/Clip.Four.mkv -> '
                            'shows/x/extras/x.clip.four.mkv'
                        ),
                        (
                            'move: New/Clip.Three.mkv -> '
                            'shows/x/extras/x.clip.three.mkv'
                        ),
                        'create: shows/x/INFO.yaml',
                        'removed folder: New',
                    ],
                )
                t.assertEqual(problems, [])
                t.assertEqual(kept, (b'k', 0))

            with t.subTest(f'{name}: undo leaves the .nomedia'):
                undone = list(run.undo(real=True))
                after = drive_files(root)

                t.assertEqual(
                    undone,
                    [
                        'make folder: New',
                        'remove new file: shows/x/INFO.yaml',
                        (
                            'move back: shows/x/extras/x.clip.three.mkv -> '
                            'New/Clip.Three.mkv'
                        ),
                        (
                            'move back: shows/x/extras/x.clip.four.mkv -> '
                            'New/Clip.Four.mkv'
                        ),
                    ],
                )
                t.assertEqual(after, before)

    def test_entry_of_a_video_in_its_place(t) -> None:
        folder = t.root.parent / 'in-place'
        folder.mkdir()
        inputs = listed_inputs(
            folder,
            {'shows/x/INFO.yaml': 'files:\n  x.s01e02.mkv:\n'},
            IN_PLACE_FILES,
            IN_PLACE_CATALOG,
        )
        inputs['streams'].write_text(IN_PLACE_STREAMS)
        out = folder / 'plan'

        write_plan(**inputs, verified_on='2001-02-03', out=out)
        rows = (out / 'plan.tsv').read_text().splitlines()
        info = (out / 'preview/shows/x/INFO.yaml').read_text()
        problems = check_plan(inputs['listing'], out / 'plan.tsv').problems

        t.assertEqual(
            rows,
            [
                (
                    'keep\tshows/x/extras/x.clip.mkv\t'
                    'shows/x/extras/x.clip.mkv\t'
                ),
                (
                    'keep\tshows/x/x.s01e01.pilot.mkv\t'
                    'shows/x/x.s01e01.pilot.mkv\t'
                ),
                'remove\tshows/x/INFO.yaml\t_removed/shows/x/INFO.yaml\t',
                'keep\tshows/x/extras/.nomedia\tshows/x/extras/.nomedia\t',
                'keep\tshows/x/x.s01e02.mkv\tshows/x/x.s01e02.mkv\t',
                'create\t\tshows/x/INFO.yaml\t',
            ],
        )
        t.assertEqual(
            info,
            'files:\n'
            '  x.clip.mkv:\n'
            '    resolution: 1080p\n'
            '    video: AVC\n'
            '    audio: AAC 2.0\n'
            '    languages: en\n'
            '  x.s01e01.pilot.mkv:\n'
            '    resolution: 1080p\n'
            '    video: AVC\n'
            '    audio: AAC 2.0\n'
            '    languages: en\n'
            '  x.s01e02.mkv:\n',
        )
        t.assertEqual(problems, [])

    def test_entry_of_a_kept_video_with_the_catalog(t) -> None:
        old_info = {'shows/x/INFO.yaml': 'files:\n  x.s01e02.mkv:\n'}
        in_place = (
            IN_PLACE_FILES,
            old_info,
            IN_PLACE_CATALOG,
            IN_PLACE_STREAMS,
        )
        kept = ['shows/x/INFO.yaml', *KEPT_SHOW_FILES, NEW]
        keep_rules = KEEP_SHOWS_CATALOG + '\n' + NEW_SHOW_RULE
        carried = OLD_INFO_RULE + "kept_entries = ['x.s01e02.mkv']\n\n"
        kept_line = 'planned INFO.yaml without a kept entry: '
        missing_line = (
            'create row without its file in the preview folder of the plan: '
            'shows/x/INFO.yaml; put the file there, or run plan again '
            'with the listing and the catalog of this plan'
        )
        shows_kit, other_kit = (
            (
                [f'{root}/kit/talk.mkv'],
                {},
                f"[[rule]]\nmatch = '^{root}/kit/'\nother = '{root}/kit'\n",
                (
                    f'{STREAM_HEADER}\n{root}/kit/talk.mkv\t1\tMatroska\t60'
                    '\t\tAVC\t\t1920\t1080\t8\t\t\ten:AAC:2:\t\t\n'
                ),
            )
            for root in ('shows', 'other')
        )
        film = (
            [FILM_IN_PLACE],
            {},
            FILM_IN_PLACE_CATALOG,
            FILM_IN_PLACE_STREAMS,
        )
        leaving = (
            [
                'shows/x/INFO.yaml',
                'shows/x/x.s01e02.mkv',
                'shows/x/x.s01e05.mkv',
            ],
            {
                'shows/x/INFO.yaml': (
                    'files:\n  x.s01e02.mkv:\n  x.s01e05.mkv:\n'
                ),
            },
            OLD_INFO_RULE
            + "kept_entries = ['x.s01e02.mkv', 'x.s01e05.mkv']\n\n"
            + "[[rule]]\nmatch = '^shows/x/x\\.s01e05\\.mkv$'\nshow = 'y'\n"
            + 'regular_seasons = 1\n\n'
            + KEEP_SHOWS_CATALOG,
            None,
        )
        namesake = (
            [
                'shows/x/INFO.yaml',
                'shows/x/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv',
                'shows/x/extras/x.s01e02.mkv',
            ],
            {'shows/x/INFO.yaml': NAMESAKE_INFO},
            NAMESAKE_CATALOG.format(
                movers=NAMESAKE_MOVER.format(folder='extras/', show='y')
            ),
            None,
        )
        for number, (label, fixture, cuts, problems) in enumerate(
            (
                ('passes a video in its place', in_place, {}, []),
                (
                    'refuses an episode in its place without its entry',
                    in_place,
                    {'shows/x/INFO.yaml': 'x.s01e01.pilot.mkv'},
                    [
                        (
                            'video without an INFO.yaml entry: '
                            'shows/x/x.s01e01.pilot.mkv'
                        )
                    ],
                ),
                (
                    'refuses an extras video in its place without its entry',
                    in_place,
                    {'shows/x/INFO.yaml': 'x.clip.mkv'},
                    [
                        'video without an INFO.yaml entry: shows/x/extras/x.clip.mkv'
                    ],
                ),
                (
                    'passes a video of a keep rule with its carried entry',
                    (kept, old_info, carried + keep_rules, None),
                    {},
                    [],
                ),
                (
                    'refuses a missing kept entry of a kept video',
                    (kept, old_info, carried + keep_rules, None),
                    {'shows/x/INFO.yaml': 'x.s01e02.mkv'},
                    [f'{kept_line}x.s01e02.mkv in shows/x/INFO.yaml'],
                ),
                (
                    'refuses a missing kept entry of an unlisted file',
                    (
                        ['shows/x/INFO.yaml', NEW],
                        {'shows/x/INFO.yaml': 'files:\n  x.s01e09.mkv:\n'},
                        OLD_INFO_RULE
                        + "kept_entries = ['x.s01e09.mkv']\n\n"
                        + NEW_SHOW_RULE,
                        None,
                    ),
                    {'shows/x/INFO.yaml': 'x.s01e09.mkv'},
                    [f'{kept_line}x.s01e09.mkv in shows/x/INFO.yaml'],
                ),
                (
                    'refuses a missing kept range key',
                    (
                        [
                            'shows/x/INFO.yaml',
                            'shows/x/x.s01e02.mkv',
                            'shows/x/x.s01e03.mkv',
                            NEW,
                        ],
                        {'shows/x/INFO.yaml': 'files:\n  s01e02-s01e03:\n'},
                        OLD_INFO_RULE
                        + "kept_entries = ['s01e02-s01e03']\n\n"
                        + keep_rules,
                        None,
                    ),
                    {'shows/x/INFO.yaml': 's01e02-s01e03'},
                    [f'{kept_line}s01e02-s01e03 in shows/x/INFO.yaml'],
                ),
                (
                    'refuses a missing kept entry beside an entry that leaves',
                    leaving,
                    {'shows/x/INFO.yaml': 'x.s01e02.mkv'},
                    [f'{kept_line}x.s01e02.mkv in shows/x/INFO.yaml'],
                ),
                (
                    'refuses a missing kept entry whose namesake moves',
                    namesake,
                    {'shows/x/INFO.yaml': 'x.s01e02.mkv'},
                    [f'{kept_line}x.s01e02.mkv in shows/x/INFO.yaml'],
                ),
                (
                    'passes a video of a keep rule without an old entry',
                    (
                        kept,
                        {'shows/x/INFO.yaml': 'files:\n  x.s01e03.mkv:\n'},
                        OLD_INFO_RULE + '\n' + keep_rules,
                        None,
                    ),
                    {},
                    [],
                ),
                (
                    'passes a video of a keep rule without an old INFO.yaml',
                    ([*KEPT_SHOW_FILES, NEW], {}, keep_rules, None),
                    {},
                    [],
                ),
                (
                    'passes a keep rule without a created INFO.yaml',
                    (
                        KEPT_SHOW_FILES,
                        {},
                        KEEP_SHOWS_CATALOG,
                        f'{STREAM_HEADER}\n',
                    ),
                    {},
                    [],
                ),
                (
                    'refuses a video of a rule with other in a library',
                    shows_kit,
                    {'shows/kit/INFO.yaml': 'talk.mkv'},
                    ['video without an INFO.yaml entry: shows/kit/talk.mkv'],
                ),
                (
                    'passes a video of a rule with other outside a library',
                    other_kit,
                    {},
                    [],
                ),
                ('passes a film in its place', film, {}, []),
                (
                    'refuses a film in its place without its entry',
                    film,
                    {'movies/film.2001/INFO.yaml': 'film.2001.mkv'},
                    [
                        (
                            'video without an INFO.yaml entry: '
                            'movies/film.2001/film.2001.mkv'
                        )
                    ],
                ),
            )
        ):
            with t.subTest(label):
                folder = t.root.parent / f'kept-{number}'
                inputs, out = _kept_plan(folder, *fixture)
                for info, key in cuts.items():
                    _cut_entry(out / 'preview' / info, key)

                check = check_plan(
                    inputs['listing'],
                    out / 'plan.tsv',
                    catalog=inputs['catalog'],
                )

                t.assertEqual(check.problems, problems)
                t.assertEqual(check.notes, [])

        for label, fixture, removed, note in (
            (
                'notes a video in its place without a planned INFO.yaml',
                in_place,
                'shows/x/INFO.yaml',
                'note: no planned INFO.yaml: shows/x',
            ),
            (
                'notes a video in its place without a preview folder',
                in_place,
                '',
                'note: no preview folder: INFO.yaml cover not tested',
            ),
            (
                'notes a kept entry without a planned INFO.yaml',
                leaving,
                'shows/x/INFO.yaml',
                'note: no planned INFO.yaml: shows/x',
            ),
        ):
            with t.subTest(label):
                folder = t.root.parent / label.replace(' ', '-')
                inputs, out = _kept_plan(folder, *fixture)
                _remove(out / 'preview' / removed)

                check = check_plan(
                    inputs['listing'],
                    out / 'plan.tsv',
                    catalog=inputs['catalog'],
                )

                t.assertEqual(check.problems, [missing_line])
                t.assertEqual(check.notes, [note])

        with t.subTest('refuses a missing kept entry of a file of --preview'):
            folder = t.root.parent / 'kept-second-preview'
            inputs, out = _kept_plan(folder, *leaving)
            info = folder / 'second/shows/x/INFO.yaml'
            info.parent.mkdir(parents=True)
            (out / 'preview/shows/x/INFO.yaml').rename(info)
            _cut_entry(info, 'x.s01e02.mkv')

            check = check_plan(
                inputs['listing'],
                out / 'plan.tsv',
                preview=folder / 'second',
                catalog=inputs['catalog'],
            )

            t.assertEqual(
                check.problems,
                [
                    missing_line,
                    f'{kept_line}x.s01e02.mkv in shows/x/INFO.yaml',
                ],
            )
            t.assertEqual(
                check.notes, ['note: INFO.yaml from --preview: shows/x']
            )

        for label, fixture, text, message in (
            (
                'stops at a fault of the catalog',
                in_place,
                "[[rule]]\nshow = 'x'\n",
                'rule table 1 without match',
            ),
            (
                'stops a plan without a keep row at a fault of the catalog',
                ([NEW], {}, NEW_SHOW_RULE, None),
                "[[rule]]\nshow = 'x'\n",
                'rule table 1 without match',
            ),
            (
                'stops a plan without a keep row at a bad ruling table',
                ([NEW], {}, NEW_SHOW_RULE, None),
                "[[ruling]]\nid = 'Bad Id'\n",
                (
                    "bad ruling id: 'Bad Id'; a text of a-z, 0-9, dot and "
                    'hyphen, with a-z or 0-9 first'
                ),
            ),
        ):
            with t.subTest(label):
                folder = t.root.parent / label.replace(' ', '-')
                inputs, out = _kept_plan(folder, *fixture)
                inputs['catalog'].write_text(text)

                with t.assertRaises(ValueError) as caught:
                    check_plan(
                        inputs['listing'],
                        out / 'plan.tsv',
                        catalog=inputs['catalog'],
                    )

                t.assertEqual(str(caught.exception), message)

    def test_film_in_a_collection(t) -> None:
        with t.subTest('places the files of a film in its collection'):
            folders = ['', 'staging', STAGED, f'{STAGED}/Subs']
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in COLLECTION_FILM)
            )
            t.inputs['catalog'].write_text(COLLECTION_CATALOG)
            release_notes = t.inputs['texts'] / f'{STAGED}/movie.nfo'
            release_notes.parent.mkdir(parents=True)
            release_notes.write_text(RELEASE_NFO_TEXT)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            previews = sorted((t.out / 'preview').rglob('INFO.yaml'))
            info = previews[0].read_text().splitlines() if previews else []
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        f'move\t{STAGED}/Film.2001.1080p.WEB-DL.x264-GRP-'
                        'poster.jpg\t'
                        'movies/saga/020.0.film.2001/film.2001-poster.jpg\t'
                    ),
                    (
                        f'move\t{STAGED_VIDEO}\t'
                        'movies/saga/020.0.film.2001/film.2001.mkv\t'
                    ),
                    (
                        f'move\t{STAGED}/Subs/2_English.srt\t'
                        'movies/saga/020.0.film.2001/film.2001.en.srt\t'
                    ),
                    (
                        f'remove\t{STAGED}/movie.nfo\t'
                        f'_removed/{STAGED}/movie.nfo\t'
                    ),
                    'create\t\tmovies/saga/020.0.film.2001/INFO.yaml\t',
                    f'rmdir\t{STAGED}/Subs\t\t',
                    f'rmdir\t{STAGED}\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(
                [path.relative_to(t.out) for path in previews],
                [Path('preview/movies/saga/020.0.film.2001/INFO.yaml')],
            )
            t.assertEqual(
                info[:4],
                [
                    'collection: saga',
                    "order: '020.0'",
                    'files:',
                    '  film.2001.mkv:',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('puts two labelled copies in one film folder'):
            folders = ['', 'copies', 'copies/en', 'copies/ja']
            t.inputs['listing'].write_text(
                ''.join(f'd\t0\t{name}\n' for name in folders)
                + ''.join(f'f\t1\t{path}\n' for path in TWO_COPIES)
            )
            t.inputs['catalog'].write_text(COLLECTION_COPIES_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tcopies/en/film-poster.jpg\t'
                        'movies/saga/020.0.film.2001/film.2001.en-poster.jpg\t'
                    ),
                    (
                        'move\tcopies/en/film.mp4\t'
                        'movies/saga/020.0.film.2001/film.2001.en.mp4\t'
                    ),
                    (
                        'move\tcopies/ja/film-poster.jpg\t'
                        'movies/saga/020.0.film.2001/film.2001.ja-poster.jpg\t'
                    ),
                    (
                        'move\tcopies/ja/film.mkv\t'
                        'movies/saga/020.0.film.2001/film.2001.ja.mkv\t'
                    ),
                    'create\t\tmovies/saga/020.0.film.2001/INFO.yaml\t',
                    'rmdir\tcopies/en\t\t',
                    'rmdir\tcopies/ja\t\t',
                    'rmdir\tcopies\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('check refuses a bad and a shared order tag'):
            plan = t.out / 'plan.tsv'
            t.inputs['listing'].write_text(
                'd\t0\t\nd\t0\tstaging\n'
                + ''.join(f'f\t1\tstaging/{name}.mkv\n' for name in 'abcd')
            )
            plan.write_text(
                'move\tstaging/a.mkv\tmovies/saga/2a.film.2001/film.2001.mkv\t\n'
                'create\t\tmovies/saga/2a.film.2001/INFO.yaml\t\n'
                'move\tstaging/b.mkv\tmovies/saga/020.0.one.2001/one.2001.mkv\t\n'
                'create\t\tmovies/saga/020.0.one.2001/INFO.yaml\t\n'
                'move\tstaging/c.mkv\tmovies/saga/020.0.two.2002/two.2002.mkv\t\n'
                'create\t\tmovies/saga/020.0.two.2002/INFO.yaml\t\n'
                'move\tstaging/d.mkv\tclips/020.0.foo/x.mkv\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                problems,
                [
                    (
                        'order tag of a wrong form: '
                        'movies/saga/2a.film.2001; give the film an order '
                        'tag of 3 digits, a dot and 1 digit, such as 090.0'
                    ),
                    (
                        'order tag 020.0 names 2 films in movies/saga: '
                        'movies/saga/020.0.one.2001, '
                        'movies/saga/020.0.two.2002'
                    ),
                ],
            )

        with t.subTest('check refuses the order tag of a kept film'):
            plan = t.out / 'plan.tsv'
            files = [KEPT_FILM, KEPT_FILM_INFO, 'staging/a.mkv']
            t.inputs['listing'].write_text(listing_of(files))
            plan.write_text(
                'move\tstaging/a.mkv\t'
                'movies/x/010.0.film.two.2002/film.two.2002.mkv\t\n'
                f'keep\t{KEPT_FILM_INFO}\t{KEPT_FILM_INFO}\t\n'
                f'keep\t{KEPT_FILM}\t{KEPT_FILM}\t\n'
                'create\t\tmovies/x/010.0.film.two.2002/INFO.yaml\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                problems,
                [
                    (
                        'order tag 010.0 names 2 films in movies/x: '
                        'movies/x/010.0.film.one, '
                        'movies/x/010.0.film.two.2002'
                    )
                ],
            )

        for title, kept, expected in (
            (
                'check refuses a kept folder that no video fits',
                'movies/saga/020.0.film.two.2002/clip.mkv',
                (
                    'no video fits the folder name: '
                    'movies/saga/020.0.film.two.2002; give the video or '
                    'the folder another name, so that the folder name is '
                    'an order tag and the name of the video'
                ),
            ),
            (
                'check refuses a kept folder without a video',
                'movies/saga/020.0.film.two.2002/film.two.2002.en.srt',
                (
                    'no video in the film folder: '
                    'movies/saga/020.0.film.two.2002; move a video of the '
                    'film that fits the folder name into the folder, or '
                    'remove the folder'
                ),
            ),
        ):
            with t.subTest(title):
                plan = t.out / 'plan.tsv'
                t.inputs['listing'].write_text(
                    listing_of([kept, 'staging/a.mkv'])
                )
                plan.write_text(
                    'move\tstaging/a.mkv\t'
                    'movies/saga/010.0.film.one.2001/film.one.2001.mkv\t\n'
                    f'keep\t{kept}\t{kept}\t\n'
                    'create\t\tmovies/saga/010.0.film.one.2001/INFO.yaml\t\n'
                    'rmdir\tstaging\t\t\n'
                )
                write_created_files(plan)

                problems = check_plan(t.inputs['listing'], plan).problems

                t.assertEqual(problems, [expected])

        with t.subTest('check refuses words before the movie name'):
            plan = t.out / 'plan.tsv'
            t.inputs['listing'].write_text(
                listing_of(['staging/a.mkv', 'staging/b.mkv'])
            )
            plan.write_text(
                'move\tstaging/a.mkv\t'
                'movies/x/the.film.one.2001/film.one.2001.mkv\t\n'
                'create\t\tmovies/x/the.film.one.2001/INFO.yaml\t\n'
                'move\tstaging/b.mkv\t'
                'movies/x/film.two.2002/film.two.2002.mkv\t\n'
                'create\t\tmovies/x/film.two.2002/INFO.yaml\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                problems,
                [
                    (
                        'no video fits the folder name: '
                        'movies/x/the.film.one.2001; give the video of the '
                        'film the folder name, or give the folder the name '
                        'of the video, alone or after an order tag of 3 '
                        'digits, a dot and 1 digit, such as 090.0'
                    ),
                ],
            )

        with t.subTest('check replays the Kodi reading of a film'):
            plan = t.out / 'plan.tsv'
            files = ['staging/a.mkv', 'staging/b.mkv']
            t.inputs['listing'].write_text(listing_of(files))
            plan.write_text(
                'move\tstaging/a.mkv\t'
                'movies/x/010.0.film.one.2001/film.one.2001.mkv\t\n'
                'create\t\tmovies/x/010.0.film.one.2001/INFO.yaml\t\n'
                'move\tstaging/b.mkv\t'
                'movies/x/020.0.film.two.dc.2002/film.two.dc.2002.mkv\t\n'
                'create\t\tmovies/x/020.0.film.two.dc.2002/INFO.yaml\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                problems,
                [
                    (
                        "Kodi reads 'film two' 2002 from "
                        'movies/x/020.0.film.two.dc.2002/film.two.dc.2002.mkv'
                    ),
                ],
            )

        with t.subTest('check passes a film name without a year'):
            plan = t.out / 'plan.tsv'
            t.inputs['listing'].write_text(listing_of(['staging/a.mkv']))
            plan.write_text(
                'move\tstaging/a.mkv\tmovies/x/010.0.film.one/film.one.mkv\t\n'
                'create\t\tmovies/x/010.0.film.one/INFO.yaml\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(problems, [])

        with t.subTest('check passes a film folder without an order tag'):
            plan = t.out / 'plan.tsv'
            t.inputs['listing'].write_text(listing_of(['staging/a.mkv']))
            plan.write_text(
                'move\tstaging/a.mkv\tmovies/x/film.one/film.one.mkv\t\n'
                'create\t\tmovies/x/film.one/INFO.yaml\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(problems, [])

        with t.subTest('check passes a stem that Kodi reads as the film'):
            plan = t.out / 'plan.tsv'
            folder = 'movies/x/film.one.2001'
            t.inputs['listing'].write_text(listing_of(['staging/a.mkv']))
            plan.write_text(
                f'move\tstaging/a.mkv\t{folder}/film.one.2001-dc.mkv\t\n'
                f'create\t\t{folder}/INFO.yaml\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(problems, [])

        for title, movie, expected in (
            ('check passes a labelled copy with the year', 'film.2001', []),
            (
                'check replays the Kodi reading of a labelled copy',
                'film.one',
                [
                    (
                        "Kodi reads 'film one imax' from "
                        'movies/x/film.one/film.one.imax.mkv'
                    ),
                    (
                        'stem film.one is a prefix of film.one.imax in '
                        'movies/x/film.one'
                    ),
                ],
            ),
        ):
            with t.subTest(title):
                plan = t.out / 'plan.tsv'
                folder = f'movies/x/{movie}'
                t.inputs['listing'].write_text(
                    listing_of(['staging/a.mkv', 'staging/b.mkv'])
                )
                plan.write_text(
                    f'move\tstaging/a.mkv\t{folder}/{movie}.mkv\t\n'
                    f'move\tstaging/b.mkv\t{folder}/{movie}.imax.mkv\t\n'
                    f'create\t\t{folder}/INFO.yaml\t\n'
                    'rmdir\tstaging\t\t\n'
                )
                write_created_files(plan)

                problems = check_plan(t.inputs['listing'], plan).problems

                t.assertEqual(problems, expected)

        with t.subTest('check refuses films with and without an order tag'):
            plan = t.out / 'plan.tsv'
            t.inputs['listing'].write_text(
                listing_of(['staging/a.mkv', 'staging/b.mkv'])
            )
            plan.write_text(
                'move\tstaging/a.mkv\tmovies/x/010.0.film.one/film.one.mkv\t\n'
                'create\t\tmovies/x/010.0.film.one/INFO.yaml\t\n'
                'move\tstaging/b.mkv\tmovies/x/film.two/film.two.mkv\t\n'
                'create\t\tmovies/x/film.two/INFO.yaml\t\n'
                'rmdir\tstaging\t\t\n'
            )
            write_created_files(plan)

            problems = check_plan(t.inputs['listing'], plan).problems

            t.assertEqual(
                problems,
                [
                    (
                        'films with and without an order tag in movies/x; '
                        'give each film an order, or none'
                    )
                ],
            )

        with t.subTest('places a film without an order in its collection'):
            t.inputs['listing'].write_text(listing_of([STAGED_VIDEO]))
            t.inputs['catalog'].write_text(UNORDERED_COLLECTION_CATALOG)

            # check_plan must pass the folder form that write_plan writes.
            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            info = t.out / 'preview/movies/saga/film.2001/INFO.yaml'
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                [
                    row
                    for row in rows
                        if 'movies/' in row
                ],
                [
                    (
                        f'move\t{STAGED_VIDEO}\t'
                        'movies/saga/film.2001/film.2001.mkv\t'
                    ),
                    'create\t\tmovies/saga/film.2001/INFO.yaml\t',
                ],
            )  # fmt: skip
            t.assertEqual(
                info.read_text().splitlines()[:3],
                ['collection: saga', 'files:', '  film.2001.mkv:'],
            )
            t.assertEqual(problems, [])

        with t.subTest('stops on films with and without an order'):
            t.inputs['listing'].write_text(listing_of([STAGED_VIDEO]))
            t.inputs['catalog'].write_text(
                UNORDERED_COLLECTION_CATALOG
                + "\n[[rule]]\nmatch = '^other/'\nmovie = 'film.2002'\n"
                "collection = 'saga'\norder = '010.0'\n"
            )

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                "films with and without an order in the collection 'saga', "
                "such as in the rules '^other/' and '^staging/'; give each "
                'film an order, or none',
            )

        for title, files, catalog, message in (
            (
                'stops on a collection that is the movie of a rule',
                [STAGED_VIDEO],
                SAGA_MOVIE_CATALOG,
                (
                    "collection is the movie of the rule '^other/': 'saga'; "
                    'give the collection another name'
                ),
            ),
            (
                'stops on the retired key series',
                [STAGED_VIDEO],
                SAGA_SERIES_CATALOG,
                (
                    "retired key series in the rule '^other/': "
                    "use collection = 'saga'"
                ),
            ),
            (
                'stops on a rule table without match',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + "[[rule]]\nmovie = 'film.one'\n",
                'rule table 2 without match',
            ),
            (
                'stops on a rule table that is not in an array',
                [STAGED_VIDEO],
                "[rule]\nmatch = '^staging/'\n",
                "bad rule: {'match': '^staging/'}; use [[rule]] tables",
            ),
            (
                'stops on a match that is not a text',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + '[[rule]]\nmatch = 5\n',
                'bad match in the rule table 2: 5; a regular expression',
            ),
            (
                'stops on a match that is not a regular expression',
                [STAGED_VIDEO],
                COLLECTION_CATALOG.replace("'^staging/'", "'(staging/'"),
                (
                    "bad match in the rule '(staging/': missing ), "
                    'unterminated subpattern at position 0'
                ),
            ),
            (
                'stops on a pattern that is not a text',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + 'pattern = 5\n',
                "bad pattern in the rule '^staging/': 5; a regular expression",
            ),
            (
                'stops on a show that is not a text',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + 'show = 5\n',
                "bad show in the rule '^staging/': 5; a text",
            ),
            (
                'stops on a pad that is not an integer in a later rule',
                [STAGED_VIDEO],
                COLLECTION_CATALOG
                + "[[rule]]\nmatch = '^later/'\npad = 2.0\n",
                "bad pad in the rule '^later/': 2.0; an integer",
            ),
            (
                'stops on a pattern that is not a regular expression',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + "pattern = '(x'\n",
                (
                    "bad pattern in the rule '^staging/': missing ), "
                    'unterminated subpattern at position 0'
                ),
            ),
            (
                'stops on a rule key that holds no table',
                [STAGED_VIDEO],
                'rule = 5\n',
                'bad rule: 5; use [[rule]] tables',
            ),
            (
                'stops on a collection key that holds no table',
                [STAGED_VIDEO],
                'collection = 5\n' + COLLECTION_CATALOG,
                'bad collection: 5; use [[collection]] tables',
            ),
            (
                'stops on a label that is not a text',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + 'label = 5\n',
                (
                    "bad label: 5; rule '^staging/'; a text of words of a-z "
                    'and 0-9, with one dot between words'
                ),
            ),
            (
                'stops on a label of another form in a later rule',
                [STAGED_VIDEO],
                COLLECTION_CATALOG
                + "[[rule]]\nmatch = '^later/'\nlabel = 'EN'\n",
                (
                    "bad label: 'EN'; rule '^later/'; a text of words of a-z "
                    'and 0-9, with one dot between words'
                ),
            ),
            (
                'stops on a movie of another form in a later rule',
                [STAGED_VIDEO],
                COLLECTION_CATALOG
                + "[[rule]]\nmatch = '^later/'\nmovie = 'Film.2001'\n",
                (
                    "bad movie in the rule '^later/': 'Film.2001'; a text of "
                    'words of a-z and 0-9, with one dot or hyphen between '
                    'words'
                ),
            ),
            (
                'stops on a collection of another form in a later rule',
                [STAGED_VIDEO],
                COLLECTION_CATALOG
                + "[[rule]]\nmatch = '^later/'\nmovie = 'film.two.2002'\n"
                + "collection = 'shows'\n",
                (
                    "bad collection in the rule '^later/': 'shows'; a text "
                    'of words of a-z and 0-9, with one dot or hyphen between '
                    'words, other than movies or shows'
                ),
            ),
            (
                'stops on an action that is not a text',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + "action = ['keep']\n",
                (
                    "unknown action: ['keep']; rule '^staging/'; one of "
                    'delete, keep, or remove'
                ),
            ),
            (
                'stops on an action of a later rule',
                [STAGED_VIDEO],
                (
                    COLLECTION_CATALOG
                    + "[[rule]]\nmatch = '^other/'\naction = 'kepe'\n"
                ),
                (
                    "unknown action: 'kepe'; rule '^other/'; one of delete, "
                    'keep, or remove'
                ),
            ),
            (
                'stops on an unknown role',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + "role = 'forcd'\n",
                (
                    "unknown role: 'forcd'; rule '^staging/'; one of "
                    'commentary, forced, sdh, singalong, or singalong.sdh'
                ),
            ),
            (
                'stops on an unknown role of a tagless rule',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + "tagless = true\nrole = 'forcd'\n",
                (
                    "unknown role: 'forcd'; rule '^staging/'; a tagless rule "
                    'takes no role'
                ),
            ),
            (
                'stops on an unknown region',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + "region = 'brasil'\n",
                (
                    "unknown region: 'brasil'; rule '^staging/'; one of "
                    'brazil, latam, portugal, simplified, spain, or '
                    'traditional'
                ),
            ),
            (
                'stops on a ruling that is not a text',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + 'ruling = 0\n',
                (
                    "bad ruling: 0; rule '^staging/'; a text of a-z, 0-9, dot "
                    'and hyphen, with a-z or 0-9 first'
                ),
            ),
            (
                'stops on a ruling that no ruling table holds',
                [STAGED_VIDEO],
                COLLECTION_CATALOG + "ruling = 'none'\n",
                "unknown ruling: 'none'; rule '^staging/'",
            ),
            (
                'stops on a ruling of a later rule that no table holds',
                [STAGED_VIDEO],
                (
                    COLLECTION_CATALOG
                    + "[[rule]]\nmatch = '^other/'\nruling = 'none'\n"
                ),
                "unknown ruling: 'none'; rule '^other/'",
            ),
            (
                'stops on a collection that names a folder with a video',
                [STAGED_VIDEO, 'movies/saga/saga.mkv'],
                KEPT_MOVIES_COLLECTION_CATALOG,
                (
                    "collection in the rule '^staging/' names a folder of "
                    "movies/ with a video: 'saga'; give the collection "
                    'another name'
                ),
            ),
            (
                'stops on the collection extras',
                [STAGED_VIDEO],
                EXTRAS_COLLECTION_CATALOG,
                (
                    "bad collection in the rule '^staging/': 'extras'; give "
                    'the collection another name'
                ),
            ),
            (
                'stops on a film folder named extras',
                [STAGED_VIDEO],
                UNORDERED_COLLECTION_CATALOG.replace('film.2001', 'extras'),
                (
                    "bad movie in the rule '^staging/': 'extras'; give the "
                    'movie another name'
                ),
            ),
            (
                'stops on a sort_prefix of a film without an order',
                [STAGED_VIDEO],
                UNORDERED_COLLECTION_CATALOG
                + "\n[[collection]]\nname = 'saga'\nsort_prefix = 'pre'\n",
                (
                    "collection table 'saga' with sort_prefix and a film "
                    "without an order, such as in the rule '^staging/'; "
                    'remove sort_prefix, or give each film an order'
                ),
            ),
        ):
            with t.subTest(title):
                t.inputs['listing'].write_text(listing_of(files))
                t.inputs['catalog'].write_text(catalog)

                with t.assertRaises(ValueError) as caught:
                    write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

                t.assertEqual(str(caught.exception), message)

        with t.subTest('places a collection beside a film folder'):
            files = [*COLLECTION_FILM, 'movies/film.2001/film.2001.mkv']
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(KEPT_MOVIES_COLLECTION_CATALOG)
            release_notes = t.inputs['texts'] / f'{STAGED}/movie.nfo'
            release_notes.parent.mkdir(parents=True, exist_ok=True)
            release_notes.write_text(RELEASE_NFO_TEXT)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertIn(
                (
                    f'move\t{STAGED_VIDEO}\t'
                    'movies/saga/020.0.film.2001/film.2001.mkv\t'
                ),
                rows,
            )
            t.assertEqual(problems, [])

        with t.subTest('moves a collection from the top into movies/'):
            t.inputs['listing'].write_text(listing_of(list(TOP_COLLECTION)))
            t.inputs['catalog'].write_text(TOP_COLLECTION_CATALOG)
            for path in TOP_COLLECTION:
                if path.endswith('.nfo'):
                    copy = t.inputs['texts'] / path
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    copy.write_text(KODI_MOVIE_NFO)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'remove\tsaga/010.0.film.one.2001/INFO.yaml\t'
                        '_removed/saga/010.0.film.one.2001/INFO.yaml\t'
                    ),
                    (
                        'move\tsaga/010.0.film.one.2001/film.one.2001.en.srt\t'
                        'movies/saga/010.0.film.one.2001/film.one.2001.en.srt\t'
                    ),
                    (
                        'move\tsaga/010.0.film.one.2001/film.one.2001.mkv\t'
                        'movies/saga/010.0.film.one.2001/film.one.2001.mkv\t'
                    ),
                    (
                        'move\tsaga/010.0.film.one.2001/film.one.2001.nfo\t'
                        'movies/saga/010.0.film.one.2001/film.one.2001.nfo\t'
                    ),
                    (
                        'remove\tsaga/020.0.film.two.2002/INFO.yaml\t'
                        '_removed/saga/020.0.film.two.2002/INFO.yaml\t'
                    ),
                    (
                        'move\tsaga/020.0.film.two.2002/film.two.2002.en.srt\t'
                        'movies/saga/020.0.film.two.2002/film.two.2002.en.srt\t'
                    ),
                    (
                        'move\tsaga/020.0.film.two.2002/film.two.2002.mkv\t'
                        'movies/saga/020.0.film.two.2002/film.two.2002.mkv\t'
                    ),
                    (
                        'move\tsaga/020.0.film.two.2002/film.two.2002.nfo\t'
                        'movies/saga/020.0.film.two.2002/film.two.2002.nfo\t'
                    ),
                    'create\t\tmovies/saga/010.0.film.one.2001/INFO.yaml\t',
                    'create\t\tmovies/saga/020.0.film.two.2002/INFO.yaml\t',
                    'rmdir\tsaga/010.0.film.one.2001\t\t',
                    'rmdir\tsaga/020.0.film.two.2002\t\t',
                    'rmdir\tsaga\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('places a late subtitle beside a kept film'):
            files = [KEPT_FILM, KEPT_FILM_INFO, LATE_SUBTITLE]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(LATE_SUBTITLE_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    f'keep\t{KEPT_FILM_INFO}\t{KEPT_FILM_INFO}\t',
                    f'keep\t{KEPT_FILM}\t{KEPT_FILM}\t',
                    (
                        f'move\t{LATE_SUBTITLE}\t'
                        'movies/x/010.0.film.one/film.one.en.srt\t'
                    ),
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('places a late subtitle beside a kept plain copy'):
            edition = 'movies/x/010.0.film.one/film.one.extended.mkv'
            files = [KEPT_FILM, KEPT_FILM_INFO, edition, LATE_SUBTITLE]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(LATE_SUBTITLE_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    f'keep\t{KEPT_FILM_INFO}\t{KEPT_FILM_INFO}\t',
                    f'keep\t{edition}\t{edition}\t',
                    f'keep\t{KEPT_FILM}\t{KEPT_FILM}\t',
                    (
                        f'move\t{LATE_SUBTITLE}\t'
                        'movies/x/010.0.film.one/film.one.en.srt\t'
                    ),
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('stops on a late subtitle beside two labelled copies'):
            files = [
                'movies/x/010.0.film.one/film.one.extended.mkv',
                'movies/x/010.0.film.one/film.one.3d.hsbs.mkv',
                LATE_SUBTITLE,
            ]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(LATE_SUBTITLE_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                'subtitle without a video: '
                'staging/Film.One.2001.1080p.WEB-DL.x264-GRP.en.srt; '
                'videos that match it: '
                'movies/x/010.0.film.one/film.one.3d.hsbs.mkv, '
                'movies/x/010.0.film.one/film.one.extended.mkv',
            )

        with t.subTest('stops on a kept film that loses its INFO.yaml entry'):
            files = [KEPT_FILM, KEPT_FILM_INFO, STAGED_VIDEO]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(DROPPED_ENTRY_CATALOG)
            old_info = t.inputs['texts'] / KEPT_FILM_INFO
            old_info.parent.mkdir(parents=True)
            old_info.write_text('files:\n  film.one.mkv:\n')

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                stop_lines(caught.exception),
                entries_stop(KEPT_FILM, KEPT_FILM_INFO, ['film.one.mkv']),
            )

        with t.subTest('reads the INFO.yaml of a film for a second copy'):
            files = [FIRST_COPY, FIRST_COPY_INFO, SECOND_COPY]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(SECOND_COPY_CATALOG)
            old_info = t.inputs['texts'] / FIRST_COPY_INFO
            old_info.parent.mkdir(parents=True, exist_ok=True)
            old_info.write_text(FILM_INFO_TEXT)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            info = (t.out / 'preview' / FIRST_COPY_INFO).read_text()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    f'remove\t{FIRST_COPY_INFO}\t_removed/{FIRST_COPY_INFO}\t',
                    (
                        f'move\t{FIRST_COPY}\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.hd.mkv\t'
                    ),
                    (
                        f'move\t{SECOND_COPY}\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.uhd.mkv\t'
                    ),
                    f'create\t\t{FIRST_COPY_INFO}\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(
                info.splitlines(),
                [
                    'collection: x',
                    "order: '010.0'",
                    'files:',
                    '  film.one.2001.uhd.mkv:',
                    '    source: WEB-DL',
                    '    group: GRP',
                    '  film.one.2001.hd.mkv:',
                ],
            )
            t.assertEqual(problems, [])

    def test_kept_entries_of_a_moved_video(t) -> None:
        with t.subTest('carries the entry of a renamed film folder'):
            folder = t.root.parent / 'renamed-folder'
            folder.mkdir()
            old_info = f'{FILM_ONE}/INFO.yaml'
            texts = {
                old_info: FILM_ONE_INFO,
                f'{FILM_ONE}/film.one.2001.nfo': FILM_NFO_TEXT,
            }
            moves = {
                f'{FILM_ONE}/{old}': f'movies/film.one/{new}'
                for old, new in FILM_ONE_MOVES.items()
            }
            files = [old_info, *moves]
            inputs = listed_inputs(folder, texts, files, RENAMED_FOLDER)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            rows = (out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems
            info = (out / 'preview/movies/film.one/INFO.yaml').read_text()

            t.assertEqual(
                sorted(rows),
                sorted(
                    [
                        *(
                            f'move\t{old}\t{new}\t'
                            for old, new in moves.items()
                        ),
                        f'remove\t{old_info}\t_removed/{old_info}\t',
                        'create\t\tmovies/film.one/INFO.yaml\t',
                        f'rmdir\t{FILM_ONE}/.actors\t\t',
                        f'rmdir\t{FILM_ONE}\t\t',
                    ]
                ),
            )
            t.assertEqual(problems, [])
            t.assertEqual(
                info,
                'files:\n'
                '  film.one.mkv:\n'
                '    source: WEB-DL\n'
                '    group: ONE\n'
                'crc32:\n'
                "  film.one.mkv: 'AABBCCDD'\n"
                'crc32_verified: 2000-01-01\n',
            )

        with t.subTest('carries the entries of two folders into one'):
            folder = t.root.parent / 'copies-folder'
            folder.mkdir()
            inputs = listed_inputs(
                folder, SAGA_TEXTS, SAGA_FILES, COPIES_CATALOG
            )
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems
            info = (
                out / 'preview/movies/film.three.2003/INFO.yaml'
            ).read_text()

            t.assertEqual(problems, [])
            t.assertEqual(
                info,
                'files:\n'
                '  film.three.2003.extended.mkv:\n'
                '    source: WEB-DL\n'
                '    group: GRP\n'
                '  film.three.2003.4k.mkv:\n'
                '    source: WEB-DL\n'
                '    group: ONE\n'
                '  film.three.2003.cut.mkv:\n'
                '    source: WEB-DL\n'
                '    group: TWO\n'
                'crc32:\n'
                "  film.three.2003.4k.mkv: 'AABBCCDD'\n"
                "  film.three.2003.cut.mkv: '11223344'\n"
                'crc32_verified: 2000-01-01\n',
            )

        with t.subTest('keeps the date of a value that moves in'):
            folder = t.root.parent / 'one-date'
            folder.mkdir()
            texts = {
                f'{FILM_ONE}/INFO.yaml': FILM_ONE_INFO,
                'movies/film.one/INFO.yaml': (
                    'files:\n'
                    '  bonus.mkv:\n'
                    '    source: WEB-DL\n'
                    '    group: TWO\n'
                ),
            }
            files = [*texts, f'{FILM_ONE}/film.one.2001.mkv']
            catalog = KEPT_NAME_CATALOG.replace(
                "['film.one.mkv']", "['bonus.mkv']"
            )
            inputs = listed_inputs(folder, texts, files, catalog)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems
            info = (out / 'preview/movies/film.one/INFO.yaml').read_text()

            t.assertEqual(problems, [])
            t.assertEqual(
                info,
                'files:\n'
                '  bonus.mkv:\n'
                '    source: WEB-DL\n'
                '    group: TWO\n'
                '  film.one.mkv:\n'
                '    source: WEB-DL\n'
                '    group: ONE\n'
                'crc32:\n'
                "  film.one.mkv: 'AABBCCDD'\n"
                'crc32_verified: 2000-01-01\n',
            )

        with t.subTest('keeps the entry of a video that stays'):
            folder = t.root.parent / 'stays'
            folder.mkdir()
            texts = {f'{FILM_ONE}/INFO.yaml': STAY_INFO}
            files = [
                *texts,
                f'{FILM_ONE}/bonus.mkv',
                f'{FILM_ONE}/film.one.2001.mkv',
            ]
            inputs = listed_inputs(folder, texts, files, STAY_CATALOG)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            problems = check_plan(inputs['listing'], out / 'plan.tsv').problems
            old = (out / f'preview/{FILM_ONE}/INFO.yaml').read_text()
            new = (out / 'preview/movies/film.one/INFO.yaml').read_text()

            t.assertEqual(problems, [])
            t.assertEqual(
                old,
                'files:\n  bonus.mkv:\n    source: WEB-DL\n    group: TWO\n',
            )
            t.assertEqual(
                new,
                'files:\n'
                '  film.one.mkv:\n'
                '    source: WEB-DL\n'
                '    group: ONE\n',
            )

        with t.subTest('stops at a kept video whose entry is not kept'):
            folder = t.root.parent / 'stays-unkept'
            folder.mkdir()
            texts = {f'{FILM_ONE}/INFO.yaml': STAY_INFO}
            files = [
                *texts,
                f'{FILM_ONE}/bonus.mkv',
                f'{FILM_ONE}/film.one.2001.mkv',
            ]
            catalog = STAY_CATALOG.replace(", 'bonus.mkv'", '')
            inputs = listed_inputs(folder, texts, files, catalog)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                stop_lines(caught.exception),
                entries_stop(
                    'movies/film.one.2001/bonus.mkv',
                    'movies/film.one.2001/INFO.yaml',
                    ['film.one.2001.mkv', 'bonus.mkv'],
                ),
            )

        with t.subTest('stops at a kept entry without a video'):
            folder = t.root.parent / 'gone'
            folder.mkdir()
            texts = {f'{FILM_ONE}/INFO.yaml': GONE_INFO}
            files = [*texts, f'{FILM_ONE}/film.one.2001.mkv']
            inputs = listed_inputs(folder, texts, files, GONE_CATALOG)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: '
                'movies/film.one.2001/INFO.yaml'
                '; no new INFO.yaml there',
            )

        with t.subTest('stops at a carried name that the new folder keeps'):
            folder = t.root.parent / 'held-name'
            folder.mkdir()
            texts = {
                f'{FILM_ONE}/INFO.yaml': (
                    'files:\n'
                    '  film.one.2001.mkv:\n'
                    '    source: WEB-DL\n'
                    '    group: ONE\n'
                ),
                'movies/film.one/INFO.yaml': KEPT_NAME_INFO,
            }
            files = [*texts, f'{FILM_ONE}/film.one.2001.mkv']
            inputs = listed_inputs(folder, texts, files, KEPT_NAME_CATALOG)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: film.one.mkv'
                '; folder movies/film.one: key film.one.mkv',
            )

        with t.subTest('stops at a CRC32 value of a name in a season folder'):
            folder = t.root.parent / 'season-value'
            folder.mkdir()
            texts = {
                'shows/y/INFO.yaml': (
                    'files:\n'
                    '  Show.Y.S01E02.mkv:\n'
                    '    source: WEB-DL\n'
                    'crc32:\n'
                    "  y.s01e02.mkv: '0000AAAA'\n"
                )
            }
            files = [
                *texts,
                'shows/y/Show.Y.S01E02.mkv',
                'shows/y/y.s02e01.mkv',
            ]
            catalog = (
                "[[rule]]\nmatch = '^shows/y/INFO\\.yaml$'\n"
                "action = 'remove'\n"
                "kept_entries = ['Show.Y.S01E02.mkv']\n\n"
                "[[rule]]\nmatch = '^shows/y/Show'\nshow = 'y'\n"
                'regular_seasons = 2\n\n'
                "[[rule]]\nmatch = '^shows/y/y\\.'\naction = 'keep'\n"
            )
            inputs = listed_inputs(folder, texts, files, catalog)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: y.s01e02.mkv; '
                'folder shows/y: crc32 y.s01e02.mkv; take each of these '
                'crc32 lines out of the old file and its copy, then scan '
                'the drive again',
            )

        with t.subTest('stops at a carried name in a season folder'):
            folder = t.root.parent / 'season-name'
            folder.mkdir()
            texts = {
                'shows/x/INFO.yaml': 'files:\n  x.s01e01.mkv:\n',
                'shows/y/INFO.yaml': 'files:\n  y.s01e01.mkv:\n',
            }
            files = [*texts, 'shows/y/y.s01e01.mkv', 'shows/x/x.s02e01.mkv']
            catalog = (
                "[[rule]]\nmatch = '^shows/x/INFO\\.yaml$'\n"
                "action = 'remove'\nkept_entries = ['x.s01e01.mkv']\n\n"
                "[[rule]]\nmatch = '^shows/y/INFO\\.yaml$'\n"
                "action = 'remove'\nkept_entries = ['y.s01e01.mkv']\n\n"
                "[[rule]]\nmatch = '^shows/y/'\nshow = 'x'\n"
                'regular_seasons = 2\n\n'
                "[[rule]]\nmatch = '^shows/x/x\\.'\naction = 'keep'\n"
            )
            inputs = listed_inputs(folder, texts, files, catalog)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries cover new files: x.s01e01.mkv; '
                'folder shows/x: key x.s01e01.mkv',
            )

        with t.subTest('stops at the value of a file outside the listing'):
            folder = t.root.parent / 'unlisted-value'
            folder.mkdir()
            old_text = FILM_ONE_INFO.replace(
                "'AABBCCDD'\n", "'AABBCCDD'\n  unlisted.mkv: '0000AAAA'\n"
            )
            texts = {f'{FILM_ONE}/INFO.yaml': old_text}
            files = [*texts, f'{FILM_ONE}/film.one.2001.mkv']
            inputs = listed_inputs(folder, texts, files, RENAMED_FOLDER)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: '
                'movies/film.one.2001/INFO.yaml'
                '; no new INFO.yaml there',
            )

        with t.subTest('stops at an episode code key of a renamed show'):
            folder = t.root.parent / 'code-key'
            folder.mkdir()
            texts = {'shows/y.old/INFO.yaml': CODE_KEY_INFO}
            files = [*texts, 'shows/y.old/y.old.s01e01.mkv']
            inputs = listed_inputs(folder, texts, files, CODE_KEY_CATALOG)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: shows/y.old/INFO.yaml'
                '; no new INFO.yaml there',
            )

        with t.subTest('stops at an old INFO.yaml without its own rule'):
            folder = t.root.parent / 'no-info-rule'
            folder.mkdir()
            texts = {f'{FILM_ONE}/INFO.yaml': FILM_ONE_INFO}
            files = [*texts, f'{FILM_ONE}/film.one.2001.mkv']
            inputs = listed_inputs(folder, texts, files, FILM_ONE_RULE)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'unplanned files: movies/film.one.2001/INFO.yaml; '
                'give each an action rule above each rule that fits it',
            )

        for name, staying, mover in (
            ('keeps the entry of a video when its extras namesake moves',
             'x.s01e02.mkv', 'extras/'),
            ('keeps the entry of a video when its season namesake moves',
             'x.s01e02.mkv', 'Season 1/'),
            ('keeps the entry of a key without an owner',
             'featurettes/x.s01e02.mkv', 'extras/'),
        ):  # fmt: skip
            with t.subTest(name):
                folder = t.root.parent / name.replace(' ', '-')
                folder.mkdir()
                texts = {'shows/x/INFO.yaml': NAMESAKE_INFO}
                files = [
                    *texts,
                    'shows/x/x.s01e01.mkv',
                    f'shows/x/{staying}',
                    f'shows/x/{mover}x.s01e02.mkv',
                ]
                movers = NAMESAKE_MOVER.format(folder=mover, show='y')
                catalog = NAMESAKE_CATALOG.format(movers=movers)
                inputs = listed_inputs(folder, texts, files, catalog)
                out = folder / 'plan'

                write_plan(**inputs, verified_on='2001-02-03', out=out)
                problems = check_plan(
                    inputs['listing'],
                    out / 'plan.tsv',
                    catalog=inputs['catalog'],
                ).problems
                old = (out / 'preview/shows/x/INFO.yaml').read_text()
                new = (out / 'preview/shows/y/INFO.yaml').read_text()

                t.assertEqual(problems, [])
                t.assertEqual(old, NAMESAKE_INFO)
                t.assertEqual(new, 'files:\n  y.s01e02.mkv:\n')

        with t.subTest('gives the entry to the video at the key path'):
            folder = t.root.parent / 'two-movers'
            folder.mkdir()
            texts = {'shows/x/INFO.yaml': NAMESAKE_INFO}
            files = [
                *texts,
                'shows/x/x.s01e01.mkv',
                'shows/x/x.s01e02.mkv',
                'shows/x/extras/x.s01e02.mkv',
            ]
            extras = NAMESAKE_MOVER.format(folder='extras/', show='z')
            top = NAMESAKE_MOVER.format(folder='x\\.s01e02', show='y')
            catalog = NAMESAKE_CATALOG.format(movers=extras + top)
            inputs = listed_inputs(folder, texts, files, catalog)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            problems = check_plan(
                inputs['listing'],
                out / 'plan.tsv',
                catalog=inputs['catalog'],
            ).problems
            infos = {
                show: (out / f'preview/shows/{show}/INFO.yaml').read_text()
                for show in ('x', 'y', 'z')
            }

            t.assertEqual(problems, [])
            t.assertEqual(
                infos,
                {
                    'x': (
                        'files:\n'
                        '  x.s01e01.mkv:\n'
                        '    group: ONE\n'
                        'crc32:\n'
                        "  x.s01e01.mkv: '11111111'\n"
                        'crc32_verified: 2000-01-01\n'
                    ),
                    'y': (
                        'files:\n'
                        '  y.s01e02.mkv:\n'
                        '    group: OLD\n'
                        'crc32:\n'
                        "  y.s01e02.mkv: 'AABBCCDD'\n"
                        'crc32_verified: 2000-01-01\n'
                    ),
                    'z': 'files:\n  z.s01e02.mkv:\n',
                },
            )

        with t.subTest('stops at an ownerless key whose namesakes all move'):
            folder = t.root.parent / 'ownerless-movers'
            folder.mkdir()
            texts = {'shows/x/INFO.yaml': NAMESAKE_INFO}
            files = [
                *texts,
                'shows/x/x.s01e01.mkv',
                'shows/x/extras/x.s01e02.mkv',
                'shows/x/featurettes/x.s01e02.mkv',
            ]
            extras = NAMESAKE_MOVER.format(folder='extras/', show='y')
            featurettes = NAMESAKE_MOVER.format(
                folder='featurettes/', show='z'
            )
            catalog = NAMESAKE_CATALOG.format(movers=extras + featurettes)
            inputs = listed_inputs(folder, texts, files, catalog)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: shows/x/INFO.yaml'
                '; no new INFO.yaml there',
            )

    def test_kept_entries_of_a_staged_tree(t) -> None:
        texts = {f'{STAGED_SHOW}/INFO.yaml': STAGED_SHOW_INFO}

        with t.subTest('writes a new entry without the staged values'):
            folder = t.root.parent / 'staged-tree'
            folder.mkdir()
            catalog = STAGED_SHOW_CATALOG.format(kept='')
            inputs = listed_inputs(folder, texts, STAGED_SHOW_FILES, catalog)
            out = folder / 'plan'

            write_plan(**inputs, verified_on='2001-02-03', out=out)
            info = (out / 'preview/shows/a.show/INFO.yaml').read_text()

            t.assertEqual(info, 'files:\n  a.show.s01e01.first.mkv:\n')

        with t.subTest('stops at the kept entries of the staged INFO.yaml'):
            folder = t.root.parent / 'staged-kept'
            folder.mkdir()
            kept = "kept_entries = ['s01e01']\n"
            catalog = STAGED_SHOW_CATALOG.format(kept=kept)
            inputs = listed_inputs(folder, texts, STAGED_SHOW_FILES, catalog)
            out = folder / 'plan'

            with t.assertRaises(ValueError) as caught:
                write_plan(**inputs, verified_on='2001-02-03', out=out)

            t.assertEqual(
                str(caught.exception),
                'kept entries without a new file: '
                'staging/shows/a.show/INFO.yaml'
                '; no new INFO.yaml there',
            )

    def test_info_lines_of_the_flat_form(t) -> None:
        with t.subTest('plan stops at a listed file with kept entries'):
            folder = t.root.parent / 'flat-listed-info'
            folder.mkdir()
            texts = {
                'movies/saga/INFO.yaml': (
                    'series: saga\nfiles:\n'
                    '  film.one.mkv:\n    movie: film.one\n'
                )
            }
            files = [*texts, 'movies/saga/film.one.mkv']
            catalog = (
                "[[rule]]\nmatch = '^movies/saga/INFO[.]yaml$'\n"
                "action = 'remove'\nkept_entries = ['film.one.mkv']\n\n"
                "[[rule]]\nmatch = '^movies/saga/film[.]one'\n"
                "movie = 'film.one'\ncollection = 'other.collection'\n"
            )
            inputs = listed_inputs(folder, texts, files, catalog)

            with t.assertRaises(ValueError) as caught:
                write_plan(
                    **inputs, verified_on='2001-02-03', out=folder / 'plan'
                )

            t.assertEqual(
                str(caught.exception),
                "cannot read line 1 of movies/saga/INFO.yaml: 'series: saga'"
                '; correct the line in the old file and its copy, then scan '
                'the drive again',
            )

        with t.subTest('check stops at a preview file'):
            folder = t.root.parent / 'flat-preview-info'
            folder.mkdir()
            inputs = replacement_inputs(folder)
            out = folder / 'plan'
            inputs['listing'].write_text(
                listing_of(['staging/Film.One.2001.mkv'])
            )
            inputs['catalog'].write_text(
                "[[rule]]\nmatch = '^staging/'\nmovie = 'film.one.2001'\n"
            )
            write_plan(**inputs, verified_on='2001-02-03', out=out)
            info = out / 'preview/movies/film.one.2001/INFO.yaml'
            info.write_text(f'series: saga\n{info.read_text()}')

            with t.assertRaises(ValueError) as caught:
                check_plan(inputs['listing'], out / 'plan.tsv').problems

            t.assertEqual(
                str(caught.exception),
                'cannot read line 1 of movies/film.one.2001/INFO.yaml: '
                "'series: saga'",
            )

    def test_actor_images_of_one_name_of_two_copies(t) -> None:
        folder = t.root.parent / 'copies-actors'
        folder.mkdir()
        inputs = replacement_inputs(folder)
        out = folder / 'plan'
        inputs['listing'].write_text(listing_of(SAME_ACTOR_FILES))
        inputs['catalog'].write_text(SAME_ACTOR_CATALOG)

        write_plan(**inputs, verified_on='2001-02-03', out=out)
        problems = check_plan(inputs['listing'], out / 'plan.tsv').problems

        t.assertEqual(problems, [])

    def test_title_notes(t) -> None:
        way = 'to set the words by hand, change the key title of'
        stem = '^staging/Show\\.X\\.S01E0'
        for label, titles, notes in (
            ('a title without a loss', ['Word One'], []),
            (
                'a lost letter and a lost symbol',
                ['Word\u0436', 'Word', 'The B*** Day'],
                [
                    (
                        "note: the title 'Word\u0436' loses \u0436 in its "
                        f"name: {way} the rule '{stem}1' in catalog.toml"
                    ),
                    (
                        "note: the title 'The B*** Day' loses * in its name: "
                        f"{way} the rule '{stem}3' in catalog.toml"
                    ),
                ],
            ),
            (
                '3 lost letters and a backslash',
                ['A\\\u0436', 'B\u0436', 'C\u0436'],
                [
                    (
                        'note: the titles of 3 rules lose a letter, a digit '
                        'or a symbol in their names: '
                        f"'A\\\\\u0436' of the rule '{stem}1', "
                        f"'B\u0436' of the rule '{stem}2', "
                        f"'C\u0436' of the rule '{stem}3': "
                        f'{way} each such rule in catalog.toml'
                    )
                ],
            ),
            (
                '4 lost letters',
                ['A\u0436', 'B\u0436', 'C\u0436', 'D\u0436'],
                [
                    (
                        'note: the titles of 4 rules lose a letter, a digit '
                        'or a symbol in their names: '
                        f"'A\u0436' of the rule '{stem}1', "
                        f"'B\u0436' of the rule '{stem}2', "
                        f"'C\u0436' of the rule '{stem}3' and 1 more: "
                        f'{way} each such rule in catalog.toml'
                    )
                ],
            ),
        ):
            with t.subTest(label):
                numbered = list(enumerate(titles, 1))
                t.inputs['listing'].write_text(
                    'd\t0\tstaging\n'
                    + ''.join(
                        f'f\t1\tstaging/Show.X.S01E0{number}.mkv\n'
                        for number, _ in numbered
                    )
                )
                t.inputs['catalog'].write_text(
                    ''.join(
                        f"[[rule]]\nmatch = '{stem}{number}'\n"
                        "show = 'show.x'\nregular_seasons = 1\n"
                        f"title = '{title}'\n\n"
                        for number, title in numbered
                    )
                )
                out = t.out.with_name(label.replace(' ', '-'))

                ret = write_plan(**t.inputs, verified_on='2001-02-03', out=out)

                found = [
                    line
                    for line in ret.notes
                        if line.startswith('note: the title')
                ]  # fmt: skip
                t.assertEqual(found, notes)

    def test_extras_of_a_collection_in_the_library(t) -> None:
        clips = 'staging/Coll.Extras'
        folders = ['', 'movies', 'movies/coll', 'movies/coll/film.one.2001']
        files = [
            'movies/coll/film.one.2001/film.one.2001.mkv',
            'movies/coll/film.one.2001/INFO.yaml',
            'movies/coll/INFO.yaml',
            f'{clips}/Coll.Clip.One.mp4',
            f'{clips}/Coll.Clip.One.en.srt',
            f'{clips}/Coll.Clip.Two.mp4',
        ]
        t.inputs['listing'].write_text(
            ''.join(f'd\t0\t{name}\n' for name in [*folders, 'staging', clips])
            + ''.join(f'f\t1\t{path}\n' for path in files)
        )
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^movies/coll/INFO\\.yaml$'\n"
            "action = 'remove'\n\n"
            "[[rule]]\nmatch = '^movies/coll/film\\.one\\.2001/'\n"
            "action = 'keep'\n\n"
            "[[rule]]\nmatch = '^staging/Coll\\.Extras/'\n"
            "collection = 'coll'\nextra = true\n"
        )

        old_info_copy(t.inputs['texts'], 'movies/coll/INFO.yaml')
        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        previews = sorted((t.out / 'preview').rglob('INFO.yaml'))
        problems = check_plan(t.inputs['listing'], t.out / 'plan.tsv').problems

        film = 'movies/coll/film.one.2001'
        t.assertEqual(
            rows,
            [
                (
                    'remove\tmovies/coll/INFO.yaml\t'
                    '_removed/movies/coll/INFO.yaml\t'
                ),
                f'keep\t{film}/INFO.yaml\t{film}/INFO.yaml\t',
                f'keep\t{film}/film.one.2001.mkv\t{film}/film.one.2001.mkv\t',
                (
                    f'move\t{clips}/Coll.Clip.One.en.srt\t'
                    'movies/coll/extras/coll.clip.one.en.srt\t'
                ),
                (
                    f'move\t{clips}/Coll.Clip.One.mp4\t'
                    'movies/coll/extras/coll.clip.one.mp4\t'
                ),
                (
                    f'move\t{clips}/Coll.Clip.Two.mp4\t'
                    'movies/coll/extras/coll.clip.two.mp4\t'
                ),
                'create\t\tmovies/coll/INFO.yaml\t',
                'create\t\tmovies/coll/extras/.nomedia\t',
                f'rmdir\t{clips}\t\t',
                'rmdir\tstaging\t\t',
            ],
        )
        t.assertEqual(
            [path.relative_to(t.out) for path in previews],
            [Path('preview/movies/coll/INFO.yaml')],
        )
        t.assertEqual(problems, [])

    def test_extras_of_a_collection_with_its_films(t) -> None:
        pack = 'staging/Coll.Pack'
        t.inputs['listing'].write_text(
            ''.join(
                f'd\t0\t{name}\n'
                for name in ['', 'staging', pack, f'{pack}/Extras']
            )
            + ''.join(
                f'f\t1\t{pack}/{name}\n'
                for name in [
                    'Film.One.2001.1080p.mkv',
                    'Film.Two.2003.1080p.mkv',
                    'Extras/Coll.Clip.One.mp4',
                    'Extras/Coll.Clip.One.en.srt',
                ]
            )
        )
        t.inputs['catalog'].write_text(
            "[[rule]]\nmatch = '^staging/Coll\\.Pack/Film\\.One'\n"
            "movie = 'film.one.2001'\ncollection = 'coll'\n\n"
            "[[rule]]\nmatch = '^staging/Coll\\.Pack/Film\\.Two'\n"
            "movie = 'film.two.2003'\ncollection = 'coll'\n\n"
            "[[rule]]\nmatch = '^staging/Coll\\.Pack/Extras/'\n"
            "collection = 'coll'\nextra = true\n"
        )

        write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
        rows = (t.out / 'plan.tsv').read_text().splitlines()
        previews = sorted((t.out / 'preview').rglob('INFO.yaml'))
        problems = check_plan(t.inputs['listing'], t.out / 'plan.tsv').problems

        t.assertEqual(
            rows,
            [
                (
                    f'move\t{pack}/Extras/Coll.Clip.One.en.srt\t'
                    'movies/coll/extras/coll.clip.one.en.srt\t'
                ),
                (
                    f'move\t{pack}/Extras/Coll.Clip.One.mp4\t'
                    'movies/coll/extras/coll.clip.one.mp4\t'
                ),
                (
                    f'move\t{pack}/Film.One.2001.1080p.mkv\t'
                    'movies/coll/film.one.2001/film.one.2001.mkv\t'
                ),
                (
                    f'move\t{pack}/Film.Two.2003.1080p.mkv\t'
                    'movies/coll/film.two.2003/film.two.2003.mkv\t'
                ),
                'create\t\tmovies/coll/INFO.yaml\t',
                'create\t\tmovies/coll/extras/.nomedia\t',
                'create\t\tmovies/coll/film.one.2001/INFO.yaml\t',
                'create\t\tmovies/coll/film.two.2003/INFO.yaml\t',
                f'rmdir\t{pack}/Extras\t\t',
                f'rmdir\t{pack}\t\t',
                'rmdir\tstaging\t\t',
            ],
        )
        t.assertEqual(
            [path.relative_to(t.out / 'preview') for path in previews],
            [
                Path('movies/coll/INFO.yaml'),
                Path('movies/coll/film.one.2001/INFO.yaml'),
                Path('movies/coll/film.two.2003/INFO.yaml'),
            ],
        )
        t.assertEqual(problems, [])

    def test_subtitle_folder_of_a_collection_film(t) -> None:
        folder = t.root.parent / 'collection-subtitle-folder'
        folder.mkdir()
        inputs = replacement_inputs(folder)
        out = folder / 'plan'
        files = [
            'staging/pack/Film.One.2001.mkv',
            'staging/pack/Film.Two.mkv',
            'staging/pack/one/English.srt',
        ]
        inputs['listing'].write_text(listing_of(files))
        inputs['catalog'].write_text(SUBTITLE_FOLDER_COLLECTION_CATALOG)

        write_plan(**inputs, verified_on='2001-02-03', out=out)
        rows = (out / 'plan.tsv').read_text().splitlines()
        problems = check_plan(inputs['listing'], out / 'plan.tsv').problems

        t.assertEqual(
            sorted(rows),
            [
                'create\t\tmovies/saga/film.one.2001/INFO.yaml\t',
                'create\t\tmovies/saga/film.two/INFO.yaml\t',
                (
                    'move\tstaging/pack/Film.One.2001.mkv\t'
                    'movies/saga/film.one.2001/film.one.2001.mkv\t'
                ),
                (
                    'move\tstaging/pack/Film.Two.mkv\t'
                    'movies/saga/film.two/film.two.mkv\t'
                ),
                (
                    'move\tstaging/pack/one/English.srt\t'
                    'movies/saga/film.one.2001/film.one.2001.en.srt\t'
                ),
                'rmdir\tstaging\t\t',
                'rmdir\tstaging/pack\t\t',
                'rmdir\tstaging/pack/one\t\t',
            ],
        )
        t.assertEqual(problems, [])

    def test_kodi_nfo_of_a_collection_film(t) -> None:
        # The second sub-test extends the texts of the first one, and
        # the stop sub-tests reuse the listing and the catalog of the
        # second one. Each later sub-test writes its own listing and
        # catalog. The sub-tests of a removed copy reuse the text copy of
        # its .nfo file that the first of them writes.
        texts = t.inputs['texts']
        t.inputs['catalog'].write_text(STAGED_FILM_CATALOG)

        with t.subTest('keeps a Kodi .nfo beside its video'):
            files = ['staging/film.one/film.one.mkv', FILM_NFO, RELEASE_NFO]
            t.inputs['listing'].write_text(listing_of(files))
            (texts / 'staging/film.one').mkdir(parents=True)
            (texts / FILM_NFO).write_text(KODI_NFO_TEXT)
            (texts / RELEASE_NFO).write_text(RELEASE_NFO_TEXT)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tstaging/film.one/film.one.mkv\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.mkv\t'
                    ),
                    (
                        f'move\t{FILM_NFO}\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.nfo\t'
                    ),
                    f'remove\t{RELEASE_NFO}\t_removed/{RELEASE_NFO}\t',
                    'create\t\tmovies/x/010.0.film.one.2001/INFO.yaml\t',
                    'rmdir\tstaging/film.one\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('puts a late Kodi .nfo beside the kept film'):
            files = [KEPT_FILM, KEPT_FILM_INFO, LATE_NFO]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(LATE_SUBTITLE_CATALOG)
            (texts / LATE_NFO).write_text(KODI_NFO_TEXT)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    f'keep\t{KEPT_FILM_INFO}\t{KEPT_FILM_INFO}\t',
                    f'keep\t{KEPT_FILM}\t{KEPT_FILM}\t',
                    f'move\t{LATE_NFO}\tmovies/x/010.0.film.one/film.one.nfo\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('stops on a .nfo without a text copy'):
            (texts / LATE_NFO).unlink()

            with t.assertRaises(FileNotFoundError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(caught.exception.filename, str(texts / LATE_NFO))

        with t.subTest('stops on a .nfo with a DOCTYPE'):
            (texts / LATE_NFO).write_text(DOCTYPE_NFO_TEXT)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'.nfo file with a DOCTYPE: {LATE_NFO}'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('stops on a .nfo over the read limit'):
            (texts / LATE_NFO).write_text(KODI_NFO_TEXT.ljust(1048577))

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'text copy over 1048576 bytes: {LATE_NFO}'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('keeps a Kodi movie.nfo beside the film of its rule'):
            files = ['staging/film.one/film.one.mkv', MOVIE_NFO]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(STAGED_FILM_CATALOG)
            (texts / MOVIE_NFO).write_text(KODI_NFO_TEXT)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    (
                        'move\tstaging/film.one/film.one.mkv\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.mkv\t'
                    ),
                    (
                        f'move\t{MOVIE_NFO}\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.nfo\t'
                    ),
                    'create\t\tmovies/x/010.0.film.one.2001/INFO.yaml\t',
                    'rmdir\tstaging/film.one\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('stops on a movie.nfo beside two copies'):
            files = [
                'staging/film.one/film.one.a.mkv',
                'staging/film.one/film.one.b.mkv',
                MOVIE_NFO,
            ]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(NFO_COPIES_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'cannot choose a copy for the .nfo file: {MOVIE_NFO}; '
                'staging/film.one/film.one.a.mkv, '
                'staging/film.one/film.one.b.mkv',
            )

        with t.subTest('stops on a movie.nfo without a video'):
            t.inputs['listing'].write_text(listing_of([MOVIE_NFO]))
            t.inputs['catalog'].write_text(LATE_SUBTITLE_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'.nfo file without a video: {MOVIE_NFO}'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('stops on a Kodi .nfo without a video'):
            t.inputs['listing'].write_text(listing_of([FILM_NFO]))
            t.inputs['catalog'].write_text(LATE_SUBTITLE_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'.nfo file without a video: {FILM_NFO}'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('reads no text copy under a rule with an action'):
            files = ['staging/film.one/film.one.mkv', FILM_NFO, RULED_NFO]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(RULED_NFO_CATALOG)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertEqual(
                rows,
                [
                    f'remove\t{RULED_NFO}\t_removed/{RULED_NFO}\t',
                    (
                        'move\tstaging/film.one/film.one.mkv\t'
                        'movies/x/010.0.film.one/film.one.mkv\t'
                    ),
                    f'move\t{FILM_NFO}\tmovies/x/010.0.film.one/film.one.nfo\t',
                    'create\t\tmovies/x/010.0.film.one/INFO.yaml\t',
                    'rmdir\tstaging/film.one\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )

        with t.subTest('puts the Kodi .nfo of a removed copy beside the film'):
            files = [OUT_COPY, OUT_COPY_NFO, STAY_COPY]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(OUT_COPY_CATALOG)
            (texts / OUT_COPY_NFO).write_text(KODI_NFO_TEXT)

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()
            problems = check_plan(
                t.inputs['listing'], t.out / 'plan.tsv'
            ).problems

            t.assertEqual(
                rows,
                [
                    f'remove\t{OUT_COPY}\t_removed/{OUT_COPY}\t',
                    (
                        f'move\t{OUT_COPY_NFO}\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.nfo\t'
                    ),
                    (
                        f'move\t{STAY_COPY}\t'
                        'movies/x/010.0.film.one.2001/film.one.2001.mkv\t'
                    ),
                    'create\t\tmovies/x/010.0.film.one.2001/INFO.yaml\t',
                    'rmdir\tstaging/film.one\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )
            t.assertEqual(problems, [])

        with t.subTest('stops at two Kodi .nfo files of one new path'):
            files = [
                OUT_COPY,
                OUT_COPY_NFO,
                STAY_COPY,
                STAY_COPY_NFO,
            ]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(OUT_COPY_CATALOG)
            (texts / STAY_COPY_NFO).write_text(KODI_NFO_TEXT)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                'new path used 2 times: '
                'movies/x/010.0.film.one.2001/film.one.2001.nfo; '
                'staging/film.one/film.one.a.nfo by its video '
                'staging/film.one/film.one.b.mkv and '
                'staging/film.one/film.one.b.nfo by its video '
                'staging/film.one/film.one.b.mkv',
            )

        with t.subTest('stops the .nfo of a removed copy beside two copies'):
            files = [
                OUT_COPY,
                OUT_COPY_NFO,
                STAY_COPY,
                'staging/film.one/film.one.c.mkv',
            ]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(OUT_COPY_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'cannot choose a copy for the .nfo file: {OUT_COPY_NFO}; '
                f'{STAY_COPY}, staging/film.one/film.one.c.mkv',
            )

        with t.subTest('stops the .nfo of a removed copy when no copy stays'):
            files = [OUT_COPY, OUT_COPY_NFO]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(OUT_COPY_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'.nfo file without a video: {OUT_COPY_NFO}'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('stops the .nfo of a removed copy beside another film'):
            files = [OUT_COPY, OUT_COPY_NFO, 'staging/film.one/film.one.mkv']
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(OTHER_FILM_CATALOG)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                f'.nfo file without a video: {OUT_COPY_NFO}'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('stops the .nfo of a copy that its name moves out'):
            files = [
                'staging/meta/x_meta.mkv',
                'staging/meta/x_meta.nfo',
                'staging/film.one.mkv',
            ]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(STAGED_FILM_CATALOG)
            (texts / 'staging/meta').mkdir(parents=True)
            (texts / 'staging/meta/x_meta.nfo').write_text(KODI_NFO_TEXT)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: staging/meta/x_meta.nfo'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('stops a language .nfo beside one removed copy'):
            files = [
                OUT_COPY,
                'staging/film.one/en.nfo',
                'staging/film.one.mkv',
            ]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(OUT_COPY_CATALOG)
            (texts / 'staging/film.one/en.nfo').write_text(KODI_NFO_TEXT)

            with t.assertRaises(ValueError) as caught:
                write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)

            t.assertEqual(
                str(caught.exception),
                '.nfo file without a video: staging/film.one/en.nfo'
                "; give it a rule with action = 'keep' "
                '(it stays at its path) or '
                "'remove' (it moves under _removed/) "
                'above each rule that fits it',
            )

        with t.subTest('holds a Kodi .nfo back with its video'):
            files = ['staging/film.one/film.one.mkv', FILM_NFO]
            t.inputs['listing'].write_text(listing_of(files))
            t.inputs['catalog'].write_text(LATE_SUBTITLE_CATALOG)
            t.inputs['streams'].write_text(
                f'{STREAM_HEADER}\n{UNREADABLE_FILM}\n'
            )

            write_plan(**t.inputs, verified_on='2001-02-03', out=t.out)
            rows = (t.out / 'plan.tsv').read_text().splitlines()

            t.assertEqual(
                rows,
                [
                    (
                        'move\tstaging/film.one/film.one.mkv\t'
                        'movies/x/010.0.film.one/film.one.mkv\tstream-unreadable'
                    ),
                    (
                        f'move\t{FILM_NFO}\tmovies/x/010.0.film.one/film.one.nfo\t'
                        'stream-unreadable'
                    ),
                    'create\t\tmovies/x/010.0.film.one/INFO.yaml\tstream-unreadable',
                    'rmdir\tstaging/film.one\t\t',
                    'rmdir\tstaging\t\t',
                ],
            )


class CheckPlanTests(TestCase):
    """Integration tests for video_library.lib.check_plan."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.listing = Path(folder.name) / 'listing.tsv'
        t.plan = Path(folder.name) / 'plan.tsv'

    def test_shared_new_path(t) -> None:
        t.listing.write_text(
            listing_of(['a/poster.jpg', 'b/poster.jpg', 'shows/x/poster.jpg'])
        )
        t.plan.write_text(
            'move\ta/poster.jpg\tshows/x/poster.jpg\t\n'
            'move\tb/poster.jpg\tshows/x/poster.jpg\t\n'
            'keep\tshows/x/poster.jpg\tshows/x/poster.jpg\t\n'
        )

        ret = check_plan(t.listing, t.plan).problems

        t.assertIn(
            'new path used 3 times: shows/x/poster.jpg; rows of a/poster.jpg '
            'and b/poster.jpg and shows/x/poster.jpg',
            ret,
        )

    def test_labelled_copy_beside_a_plain_episode(t) -> None:
        pilot = 'shows/x/x.s01e01.pilot'
        for name, kept, new, expected in (
            ('passes an edition label after the title',
             [f'{pilot}.mkv'], [f'{pilot}.extended.mkv'], []),
            ('passes an edition label without a title',
             ['shows/x/x.s01e01.mkv'], ['shows/x/x.s01e01.extended.mkv'],
             []),
            ('passes the subtitle of an edition copy',
             [f'{pilot}.mkv'],
             [f'{pilot}.uncensored.mkv', f'{pilot}.uncensored.en.srt'], []),
            ('passes a 3D label after an edition label',
             [f'{pilot}.mkv'], [f'{pilot}.extended.3d.hsbs.mkv'], []),
            ('refuses a language label',
             [f'{pilot}.mkv'], [f'{pilot}.ja.mkv', f'{pilot}.ja.srt'],
             [('stem x.s01e01.pilot is a prefix of x.s01e01.pilot.ja in '
               'shows/x')]),
            ('refuses a label of one character',
             [f'{pilot}.mkv'], [f'{pilot}.b.mkv'],
             [('stem x.s01e01.pilot is a prefix of x.s01e01.pilot.b in '
               'shows/x')]),
            ('refuses a second episode code after the plain code',
             ['shows/x/x.s01e01.mkv'], ['shows/x/x.s01e01e02.pilot.mkv'],
             ['stem x.s01e01 is a prefix of x.s01e01e02.pilot in shows/x']),
            ('passes an edition label in extras',
             ['shows/x/extras/x.interview.mkv'],
             ['shows/x/extras/x.interview.director.mkv'], []),
        ):  # fmt: skip
            with t.subTest(name):
                listing, plan = copies_plan(kept, new)
                t.listing.write_text(listing)
                t.plan.write_text(plan)

                ret = check_plan(t.listing, t.plan).problems

                t.assertEqual(ret, expected)

    def test_labelled_copy_beside_a_plain_film(t) -> None:
        film = 'movies/film.2001/film.2001'
        for name, kept, new, expected in (
            ('refuses a language word before 3d',
             [f'{film}.mkv'], [f'{film}.en.3d.mkv'],
             [('stem film.2001 is a prefix of film.2001.en.3d in '
               'movies/film.2001')]),
            ('passes a layout word before 3d',
             [f'{film}.mkv'], [f'{film}.hsbs.3d.mkv'], []),
            ('passes an over-under word before 3d',
             [f'{film}.mkv'], [f'{film}.ou.3d.mkv'], []),
        ):  # fmt: skip
            with t.subTest(name):
                listing, plan = copies_plan(kept, new)
                t.listing.write_text(listing)
                t.plan.write_text(plan)

                ret = check_plan(t.listing, t.plan).problems

                t.assertEqual(ret, expected)

    def test_repeated_info_key(t) -> None:
        catalog = t.plan.with_name('catalog.toml')
        catalog.write_text(
            "[[rule]]\nmatch = '^shows/x/'\nshow = 'x'\nregular_seasons = 1\n"
        )
        info = t.plan.with_name('preview') / 'shows/x/INFO.yaml'
        info.parent.mkdir(parents=True)
        info.write_text('files:\n  x.s01e01.mkv:\n  x.s01e01.mkv:\n')
        placed = copies_plan([], ['shows/x/x.s01e01.mkv'])
        files = ['shows/x/extras/x.s01e01.mkv', 'shows/x/x.s01e01.mkv']
        in_place = (
            listing_of(files),
            ''.join(f'keep\t{path}\t{path}\t\n' for path in files),
        )
        for name, (listing, plan), given in (
            ('a placed video without a catalog', placed, None),
            ('a placed video with a catalog', placed, catalog),
            ('videos in place without a catalog', in_place, None),
            ('videos in place with a catalog', in_place, catalog),
        ):
            with t.subTest(f'refuses the INFO.yaml of {name}'):
                t.listing.write_text(listing)
                t.plan.write_text(f'{plan}create\t\tshows/x/INFO.yaml\t\n')

                ret = check_plan(t.listing, t.plan, catalog=given).problems

                t.assertEqual(
                    ret,
                    [
                        (
                            'INFO.yaml key used 2 times: x.s01e01.mkv in '
                            'shows/x/INFO.yaml'
                        )
                    ],
                )

    def test_library_widths(t) -> None:
        first, second = 'shows/x/x.s01e01.a.mkv', 'shows/x/x.s01e002.b.mkv'
        widths = 'episode numbers of 2 and 3 digits in shows/x: '
        both = f'{widths}x.s01e01.a.mkv, x.s01e002.b.mkv'
        quoted = f'{widths}"x.s01e01.a.mkv", x.s01e002.b.mkv'
        for name, library, kept, new, expected in (
            ('passes without the option', None, [], [second], []),
            ('refuses a kept video of another width without the option',
             None, [first], [second], [both]),
            ('refuses a library video of another width',
             [first], [], [second], [quoted]),
            ('counts a library video with a keep row 1 time',
             [first], [first], [second], [both]),
            ('passes a library video of the same width',
             ['shows/x/x.s01e001.a.mkv'], [], [second], []),
            ('refuses episode 100 beside 2 digits',
             ['shows/x/x.s01e98.a.mkv', 'shows/x/x.s01e99.a.mkv'], [],
             ['shows/x/x.s01e100.b.mkv'],
             [f'{widths}"x.s01e99.a.mkv", x.s01e100.b.mkv']),
            ('passes a library video of another folder',
             ['shows/x/s02/x.s02e01.a.mkv', 'shows/y/y.s01e01.a.mkv'], [],
             [second], []),
            ('passes a save file from after the run',
             ['shows/x/x.s01e001.a.mkv', second], [], [second], []),
            ('passes a library of 2 widths beside a file that is no video',
             [first, second], [], ['shows/x/poster.jpg'], []),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.library_problems(library, kept, new)

                # The way out after the names has its own test.
                heads = [line.partition(';')[0] for line in ret]
                t.assertEqual(heads, expected)

    def test_library_stems(t) -> None:
        first = 'shows/x/x.s01e01.mkv'
        film = 'movies/f.2001/f.2001'
        for name, library, new, expected in (
            ('passes the subtitle of a library video in a library of 2 widths',
             [first, 'shows/x/x.s01e002.mkv'], ['shows/x/x.s01e01.en.srt'],
             []),
            ('refuses a subtitle without a video',
             [first], ['shows/x/x.s01e02.en.srt'],
             ['not a subtitle name: shows/x/x.s01e02.en.srt']),
            ('refuses the stem of a library video',
             [first], ['shows/x/x.s01e01.mp4'],
             [('stem x.s01e01 names 2 videos in shows/x: "x.s01e01.mkv", '
               'x.s01e01.mp4')]),
            ('counts a file from after the run 1 time', [first], [first], []),
            ('refuses a stem that starts the new stem',
             ['shows/x/x.s01e10.mkv'], ['shows/x/x.s01e100.mkv'],
             [('episode numbers of 2 and 3 digits in shows/x: '
               '"x.s01e10.mkv", x.s01e100.mkv'),
              'stem "x.s01e10" is a prefix of x.s01e100 in shows/x']),
            ('passes 2 library videos of 1 stem',
             [first, 'shows/x/x.s01e01.mp4'], ['shows/x/x.s01e02.mkv'], []),
            ('refuses a stack with a library video',
             [f'{film}.ca.mkv'], [f'{film}.da.mkv'],
             [('Kodi stacks "f.2001.ca.mkv" and f.2001.da.mkv in '
               'movies/f.2001')]),
        ):  # fmt: skip
            with t.subTest(name):
                ret = t.library_problems(library, [], new)

                # The way out after the names has its own test.
                heads = [line.partition(';')[0] for line in ret]
                t.assertEqual(heads, expected)

    def test_library_open_rulings(t) -> None:
        video, ten = 'shows/x/x.s01e01.mkv', 'shows/x/x.s01e10.mkv'
        film = 'movies/f.2001/f.2001'
        rows = (
            ('move', video, 'shows/x/x.s01e001.mkv'),
            ('remove', video, f'_removed/{video}'),
            ('delete', video, ''),
            ('move', 'staging/1.mkv', video),
        )
        widths = 'episode numbers of 2 and 3 digits in shows/x: '
        stems = 'stem x.s01e01 names 2 videos in shows/x: '
        prefix = 'stem "x.s01e10" is a prefix of x.s01e100 in shows/x'
        ten_widths = f'{widths}"x.s01e10.mkv", x.s01e100.mkv'
        for library, row, new, expected in (
            *((video, row, 'shows/x/x.s01e002.mkv',
               [f'{widths}"x.s01e01.mkv", x.s01e002.mkv']) for row in rows),
            *((video, row, 'shows/x/x.s01e01.mp4',
               [f'{stems}"x.s01e01.mkv", x.s01e01.mp4']) for row in rows),
            *((video, row, 'shows/x/x.s01e01.en.srt', []) for row in rows),
            (ten, ('remove', ten, f'_removed/{ten}'), 'shows/x/x.s01e100.mkv',
             [ten_widths, prefix]),
            (ten, ('move', 'staging/1.mkv', ten), 'shows/x/x.s01e100.mkv',
             [ten_widths, prefix]),
            (f'{film}.ca.mkv', ('delete', f'{film}.ca.mkv', ''),
             f'{film}.da.mkv',
             [('Kodi stacks "f.2001.ca.mkv" and f.2001.da.mkv in '
               'movies/f.2001')]),
        ):  # fmt: skip
            with t.subTest(row=row, new=new):
                staged = f'staging/0.{new.rpartition(".")[2]}'
                t.listing.write_text(listing_of([row[1], staged]))
                t.plan.write_text(
                    '\t'.join((*row, 'case'))
                    + f'\nmove\t{staged}\t{new}\t\nrmdir\tstaging\t\t\n'
                )

                ret = t.problems_beside([library])

                # The way out after the names has its own test.
                heads = [line.partition(';')[0] for line in ret]
                t.assertEqual(heads, expected)

    def test_library_letter_case(t) -> None:
        new = 'shows/x/x.s01e002.mkv'
        season = 'shows/x/s01/x.s01e002.mkv'
        widths = 'episode numbers of 2 and 3 digits in shows/x'
        names = '"x.s01e01.mkv", x.s01e002.mkv'
        differs = 'library folder differs only in case: '
        for library, kept, path, expected in (
            ('shows/X/x.s01e01.mkv', [], new,
             [f'{differs}"shows/X" and shows/x', f'{widths}: {names}']),
            ('Shows/x/x.s01e01.mkv', [], new,
             [f'{differs}"Shows/x" and shows/x', f'{widths}: {names}']),
            ('shows/x/S01/x.s01e01.mkv', [], season,
             [f'{differs}"shows/x/S01" and shows/x/s01',
              f'{widths}/s01: {names}']),
            ('shows/X/x.s01e01.mkv', ['shows/X/x.s01e01.mkv'], new,
             [f'{differs}"shows/X" and shows/x']),
            ('shows/X/x.s01e02.mkv', [], 'shows/x/x.s01e02.en.srt',
             [f'{differs}"shows/X" and shows/x']),
            ('shows/Y/y.s01e01.mkv', [], new, []),
        ):  # fmt: skip
            with t.subTest(library=library, kept=kept, new=path):
                ret = t.library_problems([library], kept, [path])

                # The way out after the names has its own test.
                heads = [line.partition(';')[0] for line in ret]
                t.assertEqual(heads, expected)

        with t.subTest('passes a plan that renames the library folder'):
            old = 'shows/X/x.s01e02.mkv'
            t.listing.write_text(listing_of([old]))
            t.plan.write_text(f'move\t{old}\t{new}\t\nrmdir\tshows/X\t\t\n')

            ret = t.problems_beside([old])

            t.assertEqual(ret, [])

    def test_library_film_of_a_collection(t) -> None:
        folder = 'movies/c/010.0.f.2001'
        t.listing.write_text('')
        t.plan.write_text(f'create\t\t{folder}/INFO.yaml\t\n')
        write_created_files(t.plan)
        table = t.plan.with_name('library.tsv')
        table.write_text(listing_of([f'{folder}/f.2001.mkv']))
        library = import_listing(table, t.plan.with_name('library.json'))

        ret = check_plan(t.listing, t.plan, library=library).problems

        t.assertEqual(
            ret,
            [
                (
                    f'no video in the film folder: {folder}; move a video of '
                    'the film that fits the folder name into the folder, or '
                    'remove the folder'
                )
            ],
        )

    def library_problems(
        t, library: list[str] | None, kept: list[str], new: list[str]
    ) -> list[str]:
        """Return the problems of the plan that keeps `kept` and adds
        `new`, checked with a new save file of the paths `library`."""
        listing, plan = copies_plan(kept, new)
        t.listing.write_text(listing)
        t.plan.write_text(plan)
        if library is None:
            return check_plan(t.listing, t.plan).problems
        return t.problems_beside(library)

    def problems_beside(t, library: list[str]) -> list[str]:
        """Return the problems of the plan, checked with a new save file of
        the paths `library`."""
        table = t.plan.with_name('library.tsv')
        table.write_text(listing_of(library))
        batch = t.plan.with_name('library.json')
        batch.unlink(missing_ok=True)
        save_file = import_listing(table, batch)
        return check_plan(t.listing, t.plan, library=save_file).problems

    def test_held_titles_line(t) -> None:
        listing, plan = copies_plan([], ['shows/x/x.s01e01.mkv'])
        t.listing.write_text(listing)
        t.plan.write_text(f'{plan}create\t\tshows/x/INFO.yaml\t\n')
        info = t.plan.with_name('preview') / 'shows/x/INFO.yaml'
        info.parent.mkdir(parents=True)

        with t.subTest('passes the line of a show after the TMDb id'):
            info.write_text(
                'tmdb: 7\nheld_titles: true\nfiles:\n  x.s01e01.mkv:\n'
            )

            ret = check_plan(t.listing, t.plan).problems

            t.assertEqual(ret, [])

        with t.subTest('stops at the line in another form'):
            info.write_text(
                'tmdb: 7\nheld_titles: false\nfiles:\n  x.s01e01.mkv:\n'
            )

            with t.assertRaises(ValueError) as caught:
                check_plan(t.listing, t.plan).problems

            t.assertEqual(
                str(caught.exception),
                "cannot read line 2 of shows/x/INFO.yaml: 'held_titles: "
                "false'; write the line held_titles: true 1 time, or remove "
                'it, in the file and each copy of it, '
                'then scan the drive again',
            )

        with t.subTest('refuses the line in a film folder'):
            listing, plan = copies_plan([], ['movies/f1.2001/f1.2001.mkv'])
            t.listing.write_text(listing)
            t.plan.write_text(f'{plan}create\t\tmovies/f1.2001/INFO.yaml\t\n')
            info = t.plan.with_name('preview') / 'movies/f1.2001/INFO.yaml'
            info.parent.mkdir(parents=True)
            info.write_text('held_titles: true\nfiles:\n  f1.2001.mkv:\n')

            ret = check_plan(t.listing, t.plan).problems

            t.assertEqual(
                ret,
                [
                    (
                        'held_titles in the INFO.yaml of a film folder: '
                        'movies/f1.2001/INFO.yaml; take the line out of the '
                        'planned file'
                    )
                ],
            )


def copies_plan(kept: list[str], new: list[str]) -> tuple[str, str]:
    """Return the listing and the plan that keep the paths `kept` and move
    a staged file to each path of `new`."""
    staged = [
        f'staging/{index}.{path.rpartition(".")[2]}'
        for index, path in enumerate(new)
    ]
    rows = [
        *(f'keep\t{path}\t{path}\t\n' for path in kept),
        *(
            f'move\t{old}\t{path}\t\n'
            for old, path in zip(staged, new, strict=True)
        ),
        'rmdir\tstaging\t\t\n',
    ]
    return listing_of([*kept, *staged]), ''.join(rows)


def _kept_plan(
    folder: Path,
    files: list[str],
    texts: dict[str, str],
    catalog: str,
    streams: str | None,
) -> tuple[dict[str, Path], Path]:
    """Write the plan of `files` under `catalog` into `folder`, and return
    the inputs and the plan folder. None keeps the stream table of
    `listed_inputs`."""
    folder.mkdir()
    inputs = listed_inputs(folder, texts, files, catalog)
    if streams is not None:
        inputs['streams'].write_text(streams)
    out = folder / 'plan'
    write_plan(**inputs, verified_on='2001-02-03', out=out)
    return inputs, out


def _cut_entry(info: Path, key: str) -> None:
    """Remove the entry of `key` under `files` from the file `info`."""
    entry = re.compile(rf'^  {re.escape(key)}:\n(?:    .*\n)*', re.MULTILINE)
    info.write_text(entry.sub('', info.read_text()))


def _remove(path: Path) -> None:
    """Remove the file or the folder `path`."""
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


class PlanAdditionTests(TestCase):
    """Integration tests for video_library.lib.plan_addition."""

    def test_plan_addition(t) -> None:
        with t.subTest('refuses a bad listing line before any use'):
            folder = TemporaryDirectory()
            t.addCleanup(folder.cleanup)
            out = Path(folder.name) / 'plan'
            addition = Mock(spec=['listing', 'root'])
            addition.listing = ['x']
            addition.root = Path(folder.name) / 'root'
            addition.root.mkdir()

            with t.assertRaises(ValueError) as caught:
                plan_addition(addition, out)

            t.assertEqual(
                str(caught.exception),
                'bad --listing line 1: 1 of 3 fields; kind, size and path, '
                'separated by tabs',
            )
            t.assertFalse(out.exists())

    def test_stops_at_a_second_name_of_the_root(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        root = Path(folder.name) / 'root'
        (root / 'movies').mkdir(parents=True)
        second = Path(folder.name) / 'second'
        second.symlink_to(root)
        addition = Mock(spec=['listing', 'root'], listing=['x'], root=root)
        for name in ('plan', 'movies/plan', 'none/plan'):
            with t.subTest(out=name):
                with (
                    # As for a second mount, no path test finds the root.
                    patch('video_library.lib.realpath', str),
                    t.assertRaises(ValueError) as caught,
                ):
                    plan_addition(addition, second / name)

                t.assertRegex(
                    str(caught.exception),
                    '^--out lies in the root by another name: ',
                )
                t.assertFalse((second / name).exists())
