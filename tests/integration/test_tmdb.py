"""Integration tests for the TMDb cache."""

import json
import os
import stat
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest import TestCase
from unittest.mock import patch

from tests.cli.test_cli import (
    store,
    tmdb_film,
    tmdb_show,
)
from video_library.tmdb import (
    Cache,
    Miss,
    Pins,
)

NOW = datetime(2001, 2, 3, 4, 5, 6, tzinfo=UTC)
READ = '2001-02-01T00:00:00Z'
ENTRY = (
    'an object with format, version, kind, id, language, fetched, feeder, '
    'pages, facts'
)
TEXT = 'a text of 1 to 300 characters'
NUMBER = 'a whole number from 1 to 999999999'
EPISODE = 'an object with number, title, air_date, runtime'
CHANGES = (
    (
        'an unknown member',
        lambda d: d.update(plot='w'),
        f'member "plot": unknown; {ENTRY}',
    ),
    (
        'an unknown member of an episode',
        lambda d: d['facts']['seasons'][1]['episodes'][0].update(plot='w'),
        f'member "facts.seasons.2.episodes.1.plot": unknown; {EPISODE}',
    ),
    (
        'a missing member',
        lambda d: d['facts'].pop('title'),
        f'member facts.title: missing; {TEXT}',
    ),
    (
        'another format',
        lambda d: d.update(format='other'),
        'member format: "other"; "video-library-tmdb"',
    ),
    (
        'another version',
        lambda d: d.update(version=2),
        'member version: 2; 1',
    ),
    (
        'another language',
        lambda d: d.update(language='de-DE'),
        'member language: "de-DE"; "en-US"',
    ),
    (
        'the feeder api',
        lambda d: d.update(feeder='api'),
        'member feeder: "api"; "website"',
    ),
    (
        'a text over 300 characters',
        lambda d: d['facts'].update(title='x' * 301),
        f'member facts.title: "{"x" * 39}...; {TEXT}',
    ),
    (
        'a control character',
        lambda d: d['facts'].update(title='x' + chr(7)),
        'member facts.title: holds U+0007; remove it from the answer',
    ),
    (
        'an empty text',
        lambda d: d['facts'].update(original_title=''),
        f'member facts.original_title: ""; {TEXT}',
    ),
    (
        'a year out of its range',
        lambda d: d['facts'].update(year=1869),
        'member facts.year: 1869; a whole number from 1870 to 2199',
    ),
    (
        'true in place of an id',
        lambda d: d.update(id=True),
        f'member id: true; {NUMBER}',
    ),
    (
        'a path in the id',
        lambda d: d.update(id='../x'),
        f'member id: "../x"; {NUMBER}',
    ),
    (
        'a path in the kind',
        lambda d: d.update(kind='../tv'),
        'member kind: "../tv"; "tv" or "movie"',
    ),
    (
        'a season number 2 times',
        lambda d: d['facts']['seasons'][1].update(number=0),
        'member facts.seasons.2.number: 0 2 times; one item per number',
    ),
    (
        'an episode number 2 times',
        lambda d: d['facts']['seasons'][1]['episodes'][1].update(number=1),
        'member facts.seasons.2.episodes.2.number: 1 2 times; one item per number',
    ),
    (
        'a page of another site',
        lambda d: d.update(pages=['http://w/7']),
        'member pages.1: "http://w/7"; a text of at most 300 characters that starts with https://www.themoviedb.org/',
    ),
    (
        'a day that the calendar lacks',
        lambda d: d['facts']['seasons'][1]['episodes'][0].update(
            air_date='2001-02-30'
        ),
        'member facts.seasons.2.episodes.1.air_date: "2001-02-30"; a day in the form YYYY-MM-DD',
    ),
    (
        'a time that the clock lacks',
        lambda d: d.update(fetched='2001-02-01T24:00:00Z'),
        'member fetched: "2001-02-01T24:00:00Z"; a time in UTC from 2000 on, in the form YYYY-MM-DDTHH:MM:SSZ',
    ),
    (
        'a read after the clock',
        lambda d: d.update(fetched='2001-02-04T00:00:00Z'),
        'member fetched: 2001-02-04T00:00:00Z lies after the clock; the time of the read, in UTC',
    ),
    (
        'a read before 2000',
        lambda d: d.update(fetched='1999-12-31T23:59:59Z'),
        'member fetched: "1999-12-31T23:59:59Z"; a time in UTC from 2000 on, in the form YYYY-MM-DDTHH:MM:SSZ',
    ),
    (
        'NaN in place of an id',
        lambda d: d.update(id=float('nan')),
        f'member id: NaN; {NUMBER}',
    ),
    (
        'a lone surrogate in a title',
        lambda d: d['facts'].update(title=chr(0xD800)),
        'member facts.title: holds U+D800; remove it from the answer',
    ),
    (
        'an override of text direction in a title',
        lambda d: d['facts'].update(title='x' + chr(0x202E)),
        'member facts.title: holds U+202E; remove it from the answer',
    ),
    (
        'an object in place of a title',
        lambda d: d['facts'].update(title={'NOTE': 'x'}),
        f'member facts.title: an object of 1 member; {TEXT}',
    ),
    (
        'more pages than 501',
        lambda d: d.update(pages=['https://www.themoviedb.org/tv/7'] * 502),
        'member pages: a list of 502 items; a list of 1 to 501 items',
    ),
    (
        'more seasons than 500',
        lambda d: d['facts'].update(
            seasons=[
                {'number': number, 'episodes': [{'number': 1}]}
                for number in range(501)
            ]
        ),
        'member facts.seasons: a list of 501 items; a list of 1 to 500 items',
    ),
    (
        'more episodes than 5000 in a season',
        lambda d: d['facts']['seasons'][1].update(
            episodes=[{'number': number} for number in range(1, 5002)]
        ),
        'member facts.seasons.2.episodes: a list of 5001 items; a list of 0 to 5000 items',
    ),
    (
        'a season without the member episodes',
        lambda d: d['facts']['seasons'][1].pop('episodes'),
        'member facts.seasons.2.episodes: missing; a list of 0 to 5000 items',
    ),
)
TEXTS = (
    (
        'a member 2 times',
        '{"id": 7, "id": 7}',
        'member "id" 2 times; one value per member',
    ),
    ('a text that is no object', '[]', f'not a JSON object; {ENTRY}'),
    (
        'more than 6 levels of objects and lists',
        '{"facts": ' * 7 + '1' + '}' * 7,
        (
            'more than 6 levels of objects and lists; a JSON object of the entry '
            'form'
        ),
    ),
    (
        'objects 40000 levels deep',
        '{"NOTE": ' * 40000 + '1' + '}' * 40000,
        (
            'more than 6 levels of objects and lists; a JSON object of the entry '
            'form'
        ),
    ),
    (
        'a file over 4 MiB',
        ' ' * (4 * 1024 * 1024 + 1),
        'more than 4194304 bytes; a TMDb answer of at most 4194304 bytes',
    ),
)


class CacheTests(TestCase):
    """Integration tests for video_library.tmdb.Cache."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)

    @patch.dict(os.environ)
    def test_default(t) -> None:
        with t.subTest('makes each folder of the path with mode 700'):
            home = t.root / 'new'
            home.mkdir()
            os.environ['HOME'] = str(home)

            ret = Cache.default(NOW).pin('tv', 'X Y', 5, False)

            t.assertEqual(ret, ['pinned\tkind=tv\tname=x.y\tid=5'])
            cache = home / '.cache' / 'video-library' / 'tmdb'
            modes = [
                stat.S_IMODE(path.stat().st_mode)
                for path in (
                    cache.parents[1],
                    cache.parent,
                    cache,
                    cache / 'pins.json',
                )
            ]
            t.assertEqual(modes, [0o700, 0o700, 0o700, 0o600])

        with t.subTest('keeps the mode of a folder that exists'):
            home = t.root / 'kept'
            (home / '.cache').mkdir(parents=True)
            (home / '.cache').chmod(0o755)
            os.environ['HOME'] = str(home)

            ret = Cache.default(NOW).pin('tv', 'X Y', 5, False)

            t.assertEqual(ret, ['pinned\tkind=tv\tname=x.y\tid=5'])
            cache = home / '.cache' / 'video-library' / 'tmdb'
            modes = [
                stat.S_IMODE(path.stat().st_mode)
                for path in (cache.parents[1], cache.parent, cache)
            ]
            t.assertEqual(modes, [0o755, 0o700, 0o700])

    def test_take(t) -> None:
        with t.subTest('stores the answer as the entry of its title'):
            cache, answer = place(t.root, 'stores', tmdb_show(READ))

            ret = Cache(cache, NOW).take(answer, False)

            t.assertEqual(ret, ['taken: tv 7, 2 seasons, 3 episodes'])
            t.assertEqual(
                (cache / 'tv' / '7.json').read_text(),
                json.dumps(
                    tmdb_show(READ), ensure_ascii=False, separators=(',', ':')
                )
                + '\n',
            )

        with t.subTest('replaces the entry by an answer of a newer read'):
            cache, answer = place(t.root, 'newer', tmdb_show(NEWER))
            stored = cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True)
            stored.write_text(json.dumps(tmdb_show(READ)))

            ret = Cache(cache, NOW).take(answer, False)

            t.assertEqual(ret, ['taken: tv 7, 2 seasons, 3 episodes'])
            t.assertEqual(json.loads(stored.read_text()), tmdb_show(NEWER))

        for count in (15, 501):
            with t.subTest(f'stores an answer of {count} pages'):
                document = tmdb_show(READ)
                document['pages'] = ['https://www.themoviedb.org/tv/7'] * count
                cache, answer = place(t.root, f'{count} pages', document)

                ret = Cache(cache, NOW).take(answer, False)

                t.assertEqual(ret, ['taken: tv 7, 2 seasons, 3 episodes'])
                t.assertEqual(
                    json.loads((cache / 'tv' / '7.json').read_text()),
                    document,
                )

        with t.subTest('stores a season with 0 episodes'):
            document = tmdb_show(READ)
            document['facts']['seasons'].append({'number': 2, 'episodes': []})
            cache, answer = place(t.root, 'empty season', document)

            ret = Cache(cache, NOW).take(answer, False)

            t.assertEqual(ret, ['taken: tv 7, 3 seasons, 3 episodes'])
            t.assertEqual(
                json.loads((cache / 'tv' / '7.json').read_text()), document
            )

        for label, change, problem in CHANGES:
            with t.subTest(label):
                document = tmdb_show(READ)
                change(document)
                cache, answer = place(t.root, label, document)

                with t.assertRaises(ValueError) as caught:
                    Cache(cache, NOW).take(answer, False)

                t.assertEqual(
                    str(caught.exception),
                    f'bad TMDb answer {answer}: {problem}',
                )
                t.assertFalse(cache.exists())

        for label, text, problem in TEXTS:
            with t.subTest(label):
                cache, answer = place(t.root, label, None)
                answer.write_text(text)

                with t.assertRaises(ValueError) as caught:
                    Cache(cache, NOW).take(answer, False)

                t.assertEqual(
                    str(caught.exception),
                    f'bad TMDb answer {answer}: {problem}',
                )
                t.assertFalse(cache.exists())

        with t.subTest('refuses a symbolic link in place of the answer file'):
            cache, answer = place(t.root, 'answer link', None)
            target = answer.with_name('target.json')
            target.write_text(json.dumps(tmdb_show(READ)))
            answer.symlink_to(target)

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                str(caught.exception),
                f'bad TMDb answer {answer}: a symbolic link; a regular file',
            )
            t.assertFalse(cache.exists())

        with t.subTest('refuses an answer of a read before the stored entry'):
            cache, answer = place(t.root, 'older', tmdb_show(OLDER))
            stored = cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True)
            stored.write_text(json.dumps(tmdb_show(READ)))

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                str(caught.exception),
                f'bad TMDb answer {answer}: member fetched: {OLDER} lies '
                f'before {READ} of the stored entry; an answer of a newer read',
            )
            t.assertEqual(json.loads(stored.read_text()), tmdb_show(READ))

        with t.subTest('refuses a symbolic link in place of a cache folder'):
            cache, answer = place(t.root, 'folder link', tmdb_show(READ))
            other = cache.with_name('other')
            other.mkdir()
            cache.mkdir()
            (cache / 'tv').symlink_to(other)

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                str(caught.exception),
                f'cache folder {cache / "tv"} is a symbolic link; a folder '
                'that lookup take makes',
            )
            t.assertEqual(list(other.iterdir()), [])

        with t.subTest(
            'replaces a symbolic link in place of the stored entry'
        ):
            cache, answer = place(t.root, 'entry link', tmdb_show(READ))
            stored = cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True)
            target = cache.with_name('target.json')
            target.write_text('{}')
            stored.symlink_to(target)

            ret = Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                ret[1], 'replaced: tv/7.json: a symbolic link; a regular file'
            )
            t.assertFalse(stored.is_symlink())
            t.assertEqual(target.read_text(), '{}')

        with t.subTest('makes each folder with mode 700 and the entry 600'):
            cache, answer = place(t.root, 'modes', tmdb_show(READ))
            umask = os.umask(0o277)
            try:
                Cache(cache, NOW).take(answer, False)
            finally:
                os.umask(umask)

            modes = [
                stat.S_IMODE(path.stat().st_mode)
                for path in (cache, cache / 'tv', cache / 'tv' / '7.json')
            ]
            t.assertEqual(modes, [0o700, 0o700, 0o600])

        with t.subTest('keeps the mode of each folder that exists'):
            cache, answer = place(t.root, 'tight', tmdb_show(READ))
            (cache / 'tv').mkdir(parents=True)
            for folder in (cache, cache / 'tv'):
                folder.chmod(0o775)

            Cache(cache, NOW).take(answer, False)

            modes = [
                stat.S_IMODE(path.stat().st_mode)
                for path in (cache, cache / 'tv')
            ]
            t.assertEqual(modes, [0o775, 0o775])

        with t.subTest(
            'takes an answer through a cache folder that is a link'
        ):
            cache, answer = place(t.root, 'linked root', tmdb_show(READ))
            real = cache.with_name('real')
            real.mkdir()
            real.chmod(0o775)
            cache.symlink_to(real)

            ret = Cache(cache, NOW).take(answer, False)

            t.assertEqual(ret, ['taken: tv 7, 2 seasons, 3 episodes'])
            t.assertTrue((real / 'tv' / '7.json').is_file())
            t.assertEqual(stat.S_IMODE(real.stat().st_mode), 0o775)

        with t.subTest('stops on a cache folder that is a loop of links'):
            cache, answer = place(t.root, 'loop', tmdb_show(READ))
            cache.symlink_to(cache)

            with t.assertRaises(OSError):
                Cache(cache, NOW).take(answer, False)

        with t.subTest('stops on a cache folder that is a dangling link'):
            cache, answer = place(t.root, 'dangling', tmdb_show(READ))
            cache.symlink_to(t.root / 'nowhere')

            with t.assertRaises(ValueError):
                Cache(cache, NOW).take(answer, False)

            t.assertFalse((t.root / 'nowhere').exists())

        with t.subTest('replaces a stored entry that does not load'):
            cache, answer = place(t.root, 'bad entry', tmdb_show(READ))
            stored = cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True)
            stored.write_text('{not json')

            ret = Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                ret,
                [
                    'taken: tv 7, 2 seasons, 3 episodes',
                    (
                        'replaced: tv/7.json: not JSON: Expecting property name '
                        'enclosed in double quotes: line 1 column 2 (char 1); a '
                        'JSON object of the entry form'
                    ),
                ],
            )
            t.assertEqual(json.loads(stored.read_text()), tmdb_show(READ))

        with t.subTest('replaces a stored entry of a read after the clock'):
            cache, answer = place(t.root, 'late entry', tmdb_show(READ))
            stored = cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True)
            stored.write_text(json.dumps(tmdb_show('9999-12-31T23:59:59Z')))

            ret = Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                ret[1],
                'replaced: tv/7.json: member fetched: 9999-12-31T23:59:59Z '
                'lies after the clock; the time of the read, in UTC',
            )

        with t.subTest('refuses an answer of another title'):
            document = tmdb_show(NEWER)
            document['facts']['title'] = 'Hostile Rename'
            cache, answer = place(t.root, 'rename', document)
            stored = cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True)
            stored.write_text(json.dumps(tmdb_show(READ)))

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                str(caught.exception),
                f'bad TMDb answer {answer}: title "Hostile Rename" differs '
                'from "x" of the stored entry; give --replace to store it',
            )
            t.assertEqual(json.loads(stored.read_text()), tmdb_show(READ))

        with t.subTest('stores an answer of another title by replace'):
            document = tmdb_show(NEWER)
            document['facts']['title'] = 'Hostile Rename'
            cache, answer = place(t.root, 'replace', document)
            stored = cache / 'tv' / '7.json'
            stored.parent.mkdir(parents=True)
            stored.write_text(json.dumps(tmdb_show(READ)))

            ret = Cache(cache, NOW).take(answer, True)

            t.assertEqual(ret, ['taken: tv 7, 2 seasons, 3 episodes'])
            t.assertEqual(json.loads(stored.read_text()), document)

        with t.subTest('refuses an answer of a read more than 180 days ago'):
            cache, answer = place(
                t.root, 'expired', tmdb_show('2000-08-01T00:00:00Z')
            )

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).take(answer, False)

            t.assertEqual(
                str(caught.exception),
                f'bad TMDb answer {answer}: member fetched: '
                '2000-08-01T00:00:00Z expired on 2001-01-28; an answer of a '
                'read in the last 180 days',
            )
            t.assertFalse(cache.exists())

    def test_read(t) -> None:
        cache = t.root / 'cache'
        store(cache, tmdb_show(READ))

        with t.subTest('returns the records of a show and its seasons'):
            ret = Cache(cache, NOW).read('tv', 7, None)

            t.assertEqual(
                ret,
                [
                    (
                        f'title\tid=7\ttitle=x\toriginal_title=w\tyear=2001\t'
                        f'fetched={READ}'
                    ),
                    'season\tnumber=0\tname=Specials\tepisodes=1',
                    'season\tnumber=1\tname=Season 1\tepisodes=2',
                ],
            )

        with t.subTest('returns the records of the specials'):
            ret = Cache(cache, NOW).read('tv', 7, 0)
            t.assertEqual(ret, ['episode\tcode=s00e01\ttitle=f'])

        with t.subTest('returns each episode of a season of 202 episodes'):
            document = tmdb_show(READ)
            document['id'] = 8
            document['facts']['seasons'][1]['episodes'] = [
                {'number': number} for number in range(1, 203)
            ]
            store(cache, document)

            ret = Cache(cache, NOW).read('tv', 8, 1)

            t.assertEqual(len(ret), 202)
            t.assertEqual(ret[201], 'episode\tcode=s01e202')

        with t.subTest('refuses a season that the show lacks'):
            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).read('tv', 7, 2)

            t.assertEqual(
                str(caught.exception),
                'tv 7 holds no season 2; run lookup show without --season '
                'for its seasons',
            )

        with t.subTest('refuses an entry that does not load'):
            bad = cache / 'tv' / '10.json'
            bad.write_text('{not json')

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).read('tv', 10, None)

            t.assertEqual(
                str(caught.exception),
                f'bad TMDb entry {bad}: not JSON: Expecting property name '
                'enclosed in double quotes: line 1 column 2 (char 1); a JSON '
                'object of the entry form; hand over a new website answer '
                "with 'lookup take'",
            )

        with t.subTest('refuses an entry of a read after the clock'):
            store(cache, {**tmdb_show('9999-12-31T23:59:59Z'), 'id': 11})

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).read('tv', 11, None)

            t.assertEqual(
                str(caught.exception),
                f'bad TMDb entry {cache / "tv" / "11.json"}: member fetched: '
                '9999-12-31T23:59:59Z lies after the clock; the time of the '
                "read, in UTC; hand over a new website answer with 'lookup "
                "take'",
            )

        with t.subTest('misses an entry of a read more than 180 days ago'):
            store(cache, {**tmdb_show('2000-08-01T00:00:00Z'), 'id': 9})

            with t.assertRaises(Miss) as caught:
                Cache(cache, NOW).read('tv', 9, None)

            t.assertEqual(
                caught.exception.lines,
                [
                    (
                        'miss: tv 9 expired on 2001-01-28; hand over a new website '
                        "answer with 'lookup take'"
                    )
                ],
            )

        with t.subTest('misses a title without an entry'):
            with t.assertRaises(Miss) as caught:
                Cache(cache, NOW).read('movie', 5, None)

            t.assertEqual(
                caught.exception.lines,
                [
                    "miss: movie 5; hand over the website answer with 'lookup take'"
                ],
            )

    def test_find(t) -> None:
        cache = t.root / 'cache'
        store(cache, tmdb_show(READ))
        other = tmdb_show(READ)
        other['id'] = 8
        other['facts']['year'] = 2003
        store(cache, other)

        with t.subTest('returns the id of the title of a name and year'):
            ret = Cache(cache, NOW).find('tv', 'X', 2001)
            t.assertEqual(ret, 7)

        with t.subTest('finds a title by its original title'):
            ret = Cache(cache, NOW).find('tv', 'W', 2003)
            t.assertEqual(ret, 8)

        with t.subTest('raises a miss with a candidate record per match'):
            with t.assertRaises(Miss) as caught:
                Cache(cache, NOW).find('tv', 'x', None)

            t.assertEqual(
                caught.exception.lines,
                [
                    'candidate\tid=7\ttitle=x\tyear=2001',
                    'candidate\tid=8\ttitle=x\tyear=2003',
                ],
            )

        with t.subTest('raises a miss for a name without a title'):
            with t.assertRaises(Miss) as caught:
                Cache(cache, NOW).find('movie', 'x', None)

            t.assertEqual(
                caught.exception.lines,
                [
                    "miss: movie 'x'; hand over the website answer with 'lookup take'"
                ],
            )

        with t.subTest('leaves out an expired entry of a name'):
            store(cache, {**tmdb_show('2000-08-01T00:00:00Z'), 'id': 9})

            ret = Cache(cache, NOW).find('tv', 'X', 2001)

            t.assertEqual(ret, 7)

        with t.subTest('skips an entry that does not load'):
            (cache / 'tv' / '13.json').write_text('{not json')

            reader = Cache(cache, NOW)

            ret = reader.find('tv', 'X', 2001)

            t.assertEqual(ret, 7)
            t.assertEqual(
                reader.skipped,
                [
                    (
                        'skipped: tv/13.json: not JSON: Expecting property '
                        'name enclosed in double quotes: line 1 column 2 '
                        '(char 1); a JSON object of the entry form'
                    )
                ],
            )

        with t.subTest('returns the id of a pinned name'):
            pinned = t.root / 'pinned'
            store(pinned, tmdb_show(READ))
            other = tmdb_show(READ)
            other['id'] = 8
            other['facts']['year'] = 2003
            store(pinned, other)
            (pinned / 'pins.json').write_text('{"tv:x":8}\n')
            reader = Cache(pinned, NOW)

            ret = reader.find('tv', 'X', None)

            t.assertEqual(ret, 8)
            t.assertEqual(reader.pinned, ['pin\tkind=tv\tname=x\tid=8'])

        with t.subTest('stops on a pinned entry of another year'):
            other_year = t.root / 'other year'
            store(other_year, tmdb_show(READ))
            (other_year / 'pins.json').write_text('{"tv:x":7}\n')

            with t.assertRaises(ValueError) as caught:
                Cache(other_year, NOW).find('tv', 'X', 2003)

            t.assertEqual(
                str(caught.exception),
                'pin tv:x holds id 7 of year 2001, not 2003; remove the pin '
                "with 'lookup pin --kind tv --name x --remove'",
            )

        with t.subTest('misses a name of expired entries only'):
            store(cache, tmdb_film('2000-08-01T00:00:00Z'))

            with t.assertRaises(Miss) as caught:
                Cache(cache, NOW).find('movie', 'F', None)

            t.assertEqual(
                caught.exception.lines,
                [
                    (
                        "miss: movie 'F' expired on 2001-01-28; hand over a new "
                        "website answer with 'lookup take'"
                    )
                ],
            )

    def test_pin(t) -> None:
        with t.subTest('pins a name in a cache without an entry'):
            cache = t.root / 'new'

            ret = Cache(cache, NOW).pin('tv', 'X Y', 5, False)

            t.assertEqual(ret, ['pinned\tkind=tv\tname=x.y\tid=5'])
            t.assertEqual(
                (cache / 'pins.json').read_bytes(), b'{"tv:x.y":5}\n'
            )
            modes = [
                stat.S_IMODE(path.stat().st_mode)
                for path in (cache, cache / 'pins.json')
            ]
            t.assertEqual(modes, [0o700, 0o600])

        with t.subTest('refuses another id and keeps the file'):
            cache = t.root / 'other id'
            cache.mkdir()
            (cache / 'pins.json').write_bytes(b'{"tv:x.y":5}\n')

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).pin('tv', 'x y', 6, False)

            t.assertEqual(
                str(caught.exception),
                'pin tv:x.y holds id 5, not 6; compare both ids, then give '
                '--replace to pin the new id',
            )
            t.assertEqual(
                (cache / 'pins.json').read_bytes(), b'{"tv:x.y":5}\n'
            )

        with t.subTest('replaces another id'):
            cache = t.root / 'replace'
            cache.mkdir()
            (cache / 'pins.json').write_bytes(b'{"tv:x.y":5}\n')

            ret = Cache(cache, NOW).pin('tv', 'x y', 6, True)

            t.assertEqual(ret, ['pinned\tkind=tv\tname=x.y\tid=6\treplaced=5'])
            t.assertEqual(
                (cache / 'pins.json').read_bytes(), b'{"tv:x.y":6}\n'
            )

        with t.subTest('removes a pin'):
            cache = t.root / 'remove'
            cache.mkdir()
            (cache / 'pins.json').write_bytes(b'{"movie:f":5,"tv:x.y":6}\n')

            ret = Cache(cache, NOW).unpin('tv', 'X.Y')

            t.assertEqual(ret, ['unpinned\tkind=tv\tname=x.y\tid=6'])
            t.assertEqual(
                (cache / 'pins.json').read_bytes(), b'{"movie:f":5}\n'
            )

        with t.subTest('keeps each pin of 2 pins on 1 cache'):
            cache = t.root / 'two pins'
            reader = Cache(cache, NOW)
            reader.pin('tv', 'a', 1, False)

            ret = reader.pin('tv', 'b', 2, False)

            t.assertEqual(ret, ['pinned\tkind=tv\tname=b\tid=2'])
            t.assertEqual(
                (cache / 'pins.json').read_bytes(), b'{"tv:a":1,"tv:b":2}\n'
            )

        with t.subTest('pins through a cache folder that is a link'):
            real = t.root / 'real'
            real.mkdir()
            linked = t.root / 'linked'
            linked.symlink_to(real)

            ret = Cache(linked, NOW).pin('movie', 'f', 5, False)

            t.assertEqual(ret, ['pinned\tkind=movie\tname=f\tid=5'])
            t.assertEqual(
                (real / 'pins.json').read_bytes(), b'{"movie:f":5}\n'
            )

        with t.subTest('refuses a pin file that is a link'):
            cache = t.root / 'pin link'
            cache.mkdir()
            target = t.root / 'target.json'
            target.write_bytes(b'{}\n')
            (cache / 'pins.json').symlink_to(target)

            with t.assertRaises(ValueError) as caught:
                Cache(cache, NOW).pin('movie', 'f', 5, False)

            t.assertEqual(
                str(caught.exception),
                f'bad pin file {cache.resolve() / "pins.json"}: a symbolic '
                'link; a regular file',
            )
            t.assertEqual(target.read_bytes(), b'{}\n')

    def test_prune(t) -> None:
        old = '2000-08-01T00:00:00Z'
        with t.subTest('lists each entry past its date and removes nothing'):
            cache = t.root / 'list'
            store(cache, tmdb_show(old))
            store(cache, tmdb_film(READ))
            store(cache, {**tmdb_film(old), 'id': 6})

            ret = Cache(cache, NOW).prune(False)

            t.assertEqual(
                ret,
                [
                    'expired\tkind=tv\tid=7\texpiry=2001-01-28',
                    'expired\tkind=movie\tid=6\texpiry=2001-01-28',
                ],
            )
            t.assertTrue((cache / 'tv' / '7.json').exists())
            t.assertTrue((cache / 'movie' / '6.json').exists())

        with t.subTest('removes each entry past its date and keeps its pin'):
            cache = t.root / 'real'
            store(cache, tmdb_show(old))
            store(cache, tmdb_film(READ))
            (cache / 'pins.json').write_text('{"tv:x":7}\n')
            (cache / 'tv' / '9.json').write_text('{not json')
            reader = Cache(cache, NOW)

            ret = reader.prune(True)

            t.assertEqual(
                ret, ['removed\tkind=tv\tid=7\texpiry=2001-01-28\tpin=x']
            )
            t.assertEqual(
                sorted(
                    str(path.relative_to(cache)) for path in cache.rglob('*')
                ),
                ['movie', 'movie/5.json', 'pins.json', 'tv', 'tv/9.json'],
            )
            t.assertEqual((cache / 'pins.json').read_text(), '{"tv:x":7}\n')
            t.assertEqual(len(reader.skipped), 1)

        with t.subTest('keeps a link in place of an entry'):
            cache = t.root / 'link'
            target = t.root / 'outside.json'
            target.write_text(json.dumps(tmdb_show(old)))
            (cache / 'tv').mkdir(parents=True)
            (cache / 'tv' / '7.json').symlink_to(target)

            ret = Cache(cache, NOW).prune(True)

            t.assertEqual(ret, [])
            t.assertTrue((cache / 'tv' / '7.json').is_symlink())
            t.assertTrue(target.exists())


class PinsTests(TestCase):
    """Integration tests for video_library.tmdb.Pins."""

    def setUp(t) -> None:
        folder = TemporaryDirectory()
        t.addCleanup(folder.cleanup)
        t.root = Path(folder.name)

    def test_ids(t) -> None:
        with t.subTest('returns the id of each key of the file'):
            path = t.root / 'good.json'
            path.write_bytes(b'{"movie:f":5,"tv:x.y":7}\n')

            ret = Pins(path).ids

            t.assertEqual(ret, {'movie:f': 5, 'tv:x.y': 7})

        with t.subTest('returns no key without the file'):
            ret = Pins(t.root / 'none.json').ids

            t.assertEqual(ret, {})

        rows = (
            (
                'a file over 1 MiB',
                b' ' * 1048577,
                'more than 1048576 bytes; a pin file of at most 1048576 bytes',
            ),
            (
                'a repeated key',
                b'{"tv:x":1,"tv:x":2}',
                'member "tv:x" 2 times; one value per member',
            ),
            (
                'a key of a path form',
                b'{"tv:../x":1}',
                'member "tv:../x": 1; a JSON object of keys tv:<name form> or movie:<name form>, each with an id from 1 to 999999999',
            ),
        )
        for label, data, reason in rows:
            with t.subTest(label):
                path = t.root / f'{label}.json'
                path.write_bytes(data)

                with t.assertRaises(ValueError) as caught:
                    Pins(path).ids

                t.assertEqual(
                    str(caught.exception), f'bad pin file {path}: {reason}'
                )


NEWER = '2001-02-02T00:00:00Z'
OLDER = '2001-01-01T00:00:00Z'


def place(
    root: Path, label: str, document: dict[str, Any] | None
) -> tuple[Path, Path]:
    """Return the cache folder and the answer file of the sub-case `label`
    in a folder of its own, with `document` in the answer file when
    given."""
    folder = root / label
    folder.mkdir()
    answer = folder / 'answer.json'
    if document is not None:
        answer.write_text(json.dumps(document))
    return folder / 'cache', answer
