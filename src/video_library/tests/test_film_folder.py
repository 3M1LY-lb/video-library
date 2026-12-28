from unittest import TestCase
from unittest.mock import Mock, PropertyMock, call, patch, sentinel

from video_library import film_folder

SRC = 'video_library.film_folder'


class FilmFolderTests(TestCase):
    """Unit tests for video_library.film_folder.FilmFolder."""

    def setUp(t) -> None:
        t.cache = Mock(spec=film_folder.Cache)
        t.cache.is_pinned.return_value = False
        t.cache.named.return_value = []
        t.film_folder = film_folder.FilmFolder('F1 (2001)', t.cache)

    def test_title(t) -> None:
        t.film_folder._name_read = ('F1', '2001')
        ret = t.film_folder.title
        t.assertEqual(ret, 'F1')

    def test__name_read(t) -> None:
        for label, cut, fits, title in (
            ('no cut word', '', False, 'F1 Pal'),
            ('a film of the whole title', 'F1', True, 'F1 Pal'),
            ('no film of the whole title', 'F1', False, 'F1'),
        ):
            with t.subTest(label):
                vars(t.film_folder).pop('_name_read', None)
                read = film_folder.TitleRead('F1 Pal', cut, '2001')
                t.film_folder._title_read = read
                t.film_folder._fits_whole = fits

                ret = t.film_folder._name_read

                t.assertEqual(ret, (title, '2001'))

    @patch(f'{SRC}.FolderName', autospec=True)
    def test__title_read(t, folder_name: Mock) -> None:
        ret = t.film_folder._title_read

        t.assertIs(ret, folder_name.return_value.title_read)
        folder_name.assert_called_once_with('F1 (2001)')

    def test__fits_whole(t) -> None:
        film = Mock(spec=film_folder.Entry, id=1001, year=2001)
        film.names = ['f1.pal']
        later = Mock(spec=film_folder.Entry, id=1002, year=2005)
        later.names = ['f1.pal']
        for label, year, films, pins, expected in (
            ('a film of the year', '2001', [film], (), True),
            ('a film of another year', '2001', [later], (), False),
            ('a film beside a name without a year', '', [later], (), True),
            ('no film', '2001', [], (), False),
            ('a pin of the whole title', '2001', [], ('F1 Pal',), True),
            ('a pin of the whole name', '2001', [], ('F1 (2001)',), False),
        ):
            with t.subTest(label):
                vars(t.film_folder).pop('_fits_whole', None)
                read = film_folder.TitleRead('F1 Pal', 'F1', year)
                t.film_folder._title_read = read
                t.cache.named.side_effect = lambda _, name, films=films: (
                    films if name == 'F1 Pal' else []
                )
                t.cache.is_pinned.side_effect = lambda _, name, pins=pins: (
                    name in pins
                )

                ret = t.film_folder._fits_whole

                t.assertIs(ret, expected)

    def test_whole_title(t) -> None:
        for label, cut, year, is_pinned, fits, expected in (
            (
                'a cut word before the year',
                'F1',
                '2001',
                False,
                False,
                'F1 Pal',
            ),
            ('no cut word', '', '2001', False, False, ''),
            ('no year', 'F1', '', False, False, ''),
            ('a pin of the whole name', 'F1', '2001', True, False, ''),
            ('a film of the whole title', 'F1', '2001', False, True, ''),
        ):
            with t.subTest(label):
                read = film_folder.TitleRead('F1 Pal', cut, year)
                t.film_folder._title_read = read
                t.film_folder._fits_whole = fits
                t.cache.is_pinned.return_value = is_pinned

                ret = t.film_folder.whole_title

                t.assertEqual(ret, expected)

    def test_drops_undated_words(t) -> None:
        for label, cut, year, is_pinned, fits, expected in (
            ('a cut word without a year', 'F1', '', False, False, True),
            ('no cut word', '', '', False, False, False),
            ('a year', 'F1', '2001', False, False, False),
            ('a pin of the whole name', 'F1', '', True, False, False),
            ('a film of the whole title', 'F1', '', False, True, False),
        ):
            with t.subTest(label):
                read = film_folder.TitleRead('F1 Pal', cut, year)
                t.film_folder._title_read = read
                t.film_folder._fits_whole = fits
                t.cache.is_pinned.return_value = is_pinned

                ret = t.film_folder.drops_undated_words

                t.assertIs(ret, expected)

    def test_year(t) -> None:
        for label, text, year in (
            ('reads the year of the name', '2001', 2001),
            ('is None without a year', '', None),
        ):
            with t.subTest(label):
                t.film_folder._name_read = ('F1', text)

                ret = t.film_folder.year

                t.assertEqual(ret, year)

    @patch(f'{SRC}.held_id', autospec=True)
    def test__dated_id(t, held_id: Mock) -> None:
        miss = film_folder.Miss('miss: movie f1.1895')
        films = film_folder.Miss('candidate 1', 'candidate 2')
        old, other, twin = (
            Mock(spec=['id', 'year'], id=ident, year=year)
            for ident, year in ((1001, 1895), (1002, 1950), (1003, 1895))
        )
        t.film_folder._name_read = ('F1 1895', '')
        with t.subTest('finds the film whose year ends the title'):
            held_id.side_effect = miss
            t.cache.named.return_value = [old, other]

            ret = t.film_folder._dated_id

            t.assertEqual(ret, 1001)
            held_id.assert_called_with(t.cache, 'movie', 'F1 1895', None)
            t.cache.named.assert_called_with('movie', 'f1')

        for label, text, stop, named in (
            ('misses 2 films of that year', '', miss, [old, twin]),
            ('misses films of other years', '', miss, [other]),
            ('misses 2 films of the whole title', '', films, [old]),
            ('misses beside a year word', '2001', miss, [old]),
        ):
            with t.subTest(label):
                held_id.side_effect = stop
                t.cache.named.return_value = named
                t.film_folder._name_read = ('F1 1895', text)

                with t.assertRaises(film_folder.Miss) as caught:
                    t.film_folder._dated_id

                t.assertIs(caught.exception, stop)

    @patch(f'{SRC}.held_id', autospec=True)
    def test_id(t, held_id: Mock) -> None:
        t.cache.find.return_value = 1001
        miss = film_folder.Miss('miss: movie f1')
        alone = [call('movie', 'F1', None)]
        for label, text, found, year, lookups in (
            ('finds the film of the title', '2001', [1001], 2001, []),
            ('falls back to the title alone', '2001', miss, 2001, alone),
            ('finds the film without a year', '', [1001], None, []),
        ):
            with t.subTest(label):
                t.cache.find.reset_mock()
                held_id.side_effect = found
                t.film_folder._name_read = ('F1', text)

                ret = t.film_folder.id

                t.assertEqual(ret, 1001)
                held_id.assert_called_with(t.cache, 'movie', 'F1', year)
                t.assertEqual(t.cache.find.mock_calls, lookups)

        t.cache.find.reset_mock()
        films = film_folder.Miss('candidate 1', 'candidate 2')
        for label, text, stop in (
            ('misses a name without a year', '', miss),
            ('misses 2 films of the year', '2001', films),
        ):
            with t.subTest(label):
                held_id.side_effect = stop
                t.film_folder._name_read = ('F1', text)

                with t.assertRaises(film_folder.Miss) as caught:
                    t.film_folder.id

                t.assertIs(caught.exception, stop)
                t.cache.find.assert_not_called()

        with t.subTest('misses 2 films that fit'):
            two = [
                Mock(spec=['candidate'], candidate=f'fitting film {number}')
                for number in (1, 2)
            ]
            t.enterContext(patch(f'{SRC}.FilmFolder.candidates', two))
            held_id.reset_mock()

            with t.assertRaises(film_folder.Miss) as caught:
                t.film_folder.id

            t.assertEqual(
                [*caught.exception.lines], ['fitting film 1', 'fitting film 2']
            )
            held_id.assert_not_called()

        with t.subTest('finds the film of a pin of the whole name'):
            t.cache.is_pinned.return_value = True

            ret = t.film_folder.id

            t.assertEqual(ret, 1001)
            t.cache.find.assert_called_once_with('movie', 'F1 (2001)', None)
            t.cache.is_pinned.assert_called_with('movie', 'F1 (2001)')

    def test_pinned_id(t) -> None:
        t.film_folder._name_read = ('F', '2049')
        whole, title = ('F1 (2001)', None), ('F', 2049)
        clash = film_folder.OtherYear('pin of another year')
        for label, pins, found, ident, asked in (
            ('the whole name first', {'F1 (2001)', 'F'}, [1001], 1001, whole),
            ('the title', {'F'}, [1002], 1002, title),
            ('no pin of another year', {'F'}, clash, None, title),
        ):
            with t.subTest(label):
                t.cache.is_pinned.side_effect = lambda _, name, held=pins: (
                    name in held
                )
                t.cache.find.side_effect = found

                ret = t.film_folder.pinned_id

                t.assertEqual(ret, ident)
                t.cache.find.assert_called_with('movie', *asked)

        with t.subTest('is None without a pin'):
            t.cache.is_pinned.side_effect = None

            ret = t.film_folder.pinned_id

            t.assertIsNone(ret)

    @patch(f'{SRC}.FilmFolder.whole_title', 'F1 Pal')
    @patch(f'{SRC}.FilmFolder.id', 1001)
    def test_holds_a_film_of_a_cut_title(t) -> None:
        t.film_folder._name_read = ('F1', '2001')
        for label, ident, holds in (
            ('does not know the film of the cut title', 1001, None),
            ('tells another film', 1002, False),
        ):
            with t.subTest(label):
                entry = Mock(spec=film_folder.Entry, id=ident, year=2001)
                entry.joined_names = set()

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)

    def test_holds(t) -> None:
        found = PropertyMock()
        t.enterContext(patch(f'{SRC}.FilmFolder.id', found))
        year_word = t.enterContext(
            patch.object(
                film_folder.FilmFolder,
                'has_year_word',
                autospec=True,
                return_value=False,
            )
        )
        for label, ident, year, entry_year, holds in (
            ('finds the film of the year', 1001, 2001, 2001, True),
            (
                'finds the film of a name without a year',
                1001,
                None,
                2001,
                True,
            ),
            ('finds the film of an entry without a year', 1001, 1, None, True),
            ('tells another film', 1002, 2001, 2001, False),
        ):
            with t.subTest(label):
                entry = Mock(spec=film_folder.Entry, id=1001, year=entry_year)
                found.return_value = ident
                t.film_folder._name_read = ('F1', year)

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)

        found.side_effect = film_folder.Miss('miss')
        for label, names, year, holds in (
            ('does not know a title of the film', {'f1'}, 2001, None),
            ('tells a title of no entry', {'f2'}, 2001, False),
        ):
            with t.subTest(label):
                entry = Mock(
                    spec=film_folder.Entry, joined_names=names, year=2001
                )
                t.film_folder._name_read = ('F1', year)

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)

        t.film_folder._name_read = ('F1', 2001)
        found.side_effect = film_folder.OtherYear('pin')
        entry = Mock(spec=film_folder.Entry, id=1001, year=2001)
        with t.subTest('reads the years at a pin of another year'):
            by_year = t.enterContext(
                patch(f'{SRC}.held_by_year', autospec=True)
            )

            ret = t.film_folder.holds(entry)

            t.assertIs(ret, by_year.return_value)
            by_year.assert_called_once_with(
                t.cache, 'movie', 'F1', 2001, entry
            )

        with t.subTest('raises the stop of a bad pin file'):
            bad = ValueError('bad pin file')
            found.side_effect = bad

            with t.assertRaises(ValueError) as caught:
                t.film_folder.holds(entry)

            t.assertIs(caught.exception, bad)

        with t.subTest('reads a film of another year'):
            other_year = t.enterContext(
                patch.object(
                    film_folder.FilmFolder, '_holds_other_year', autospec=True
                )
            )
            t.film_folder._name_read = ('F1', 2002)

            ret = t.film_folder.holds(entry)

            t.assertIs(ret, other_year.return_value)
            other_year.assert_called_once_with(t.film_folder, entry)

        year_word.return_value = True
        pinned = t.enterContext(
            patch(f'{SRC}.FilmFolder.pinned_id', new_callable=PropertyMock)
        )
        fitting = t.enterContext(
            patch(
                f'{SRC}.FilmFolder._fitting_films', new_callable=PropertyMock
            )
        )
        film = Mock(spec=['id'], id=1001)
        for label, ident, films, holds in (
            ('reads the year word as a word of the title', None, [film], True),
            ('tells a title of joined words', None, [], False),
            ('takes a pin of the title', 1001, [], True),
            ('tells a pin of the title to another film', 1002, [film], False),
        ):
            with t.subTest(label):
                pinned.return_value = ident
                fitting.return_value = films

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)
        year_word.assert_called_with(t.film_folder, entry)

        with t.subTest('does not know which of 2 films fits'):
            films = [Mock(spec=['id'], id=ident) for ident in (1002, 1001)]
            t.enterContext(patch(f'{SRC}.FilmFolder.candidates', films))

            ret = t.film_folder.holds(entry)

            t.assertIsNone(ret)

        found.side_effect = None
        t.cache.is_pinned.return_value = True
        for label, ident, holds in (
            ('takes a pin of the whole name at another year', 1001, True),
            ('tells a pin of the whole name to another film', 1002, False),
        ):
            with t.subTest(label):
                found.return_value = ident

                ret = t.film_folder.holds(entry)

                t.assertIs(ret, holds)

    @patch(f'{SRC}.held_id', autospec=True)
    @patch(f'{SRC}.FolderName', autospec=True)
    def test_differs_by_article(t, folder_name: Mock, held_id: Mock) -> None:
        t.film_folder._name_read = ('F1', '2001')
        differs = folder_name.return_value.differs_by_article
        entry = Mock(spec=film_folder.Entry, names={'f1'}, year=2001)
        miss = film_folder.Miss('miss: movie f1')
        clash = film_folder.OtherYear('pin of another year')
        for label, near, is_pinned, found, expected in (
            ('asks about a name of no entry', True, False, miss, True),
            ('asks at a pin of another year', True, False, clash, True),
            ('knows the film of the folder', True, False, [1002], False),
            ('knows the pin of the whole name', True, True, miss, False),
            ('tells another title', False, False, miss, False),
        ):
            with t.subTest(label):
                differs.return_value = near
                t.cache.is_pinned.return_value = is_pinned
                held_id.side_effect = found

                ret = t.film_folder.differs_by_article(entry)

                t.assertIs(ret, expected)

        folder_name.assert_called_with('F1 (2001)')
        differs.assert_called_with({'f1'}, 2001)
        held_id.assert_called_with(t.cache, 'movie', 'F1', 2001)

    @patch(f'{SRC}.FilmFolder.pinned_id', new_callable=PropertyMock)
    @patch(f'{SRC}.held_entries', autospec=True)
    def test_has_year_word(
        t, held_entries: Mock, pinned_id: PropertyMock
    ) -> None:
        entry = Mock(spec=film_folder.Entry, id=1001, joined_names={'f2049'})
        for label, title, year, ident, fits, expected in (
            ('reads the last word of the title', 'F', 2049, None, [], True),
            ('goes after a film', 'F', 2049, None, [entry], False),
            ('takes a pin to the film', 'F', 2049, 1001, [entry], True),
            ('tells a pin to another', 'F', 2049, 1002, [entry], False),
            ('tells another title', 'F2', 2049, None, [], False),
            ('needs a year', 'F2049', None, None, [], False),
        ):
            with t.subTest(label):
                t.film_folder._name_read = (title, year)
                pinned_id.return_value = ident
                held_entries.return_value = fits

                ret = t.film_folder.has_year_word(entry)

                t.assertIs(ret, expected)

        held_entries.assert_called_with(t.cache, 'movie', 'F', 2049)

    @patch(f'{SRC}.held_entries', autospec=True)
    def test__holds_other_year(t, held_entries: Mock) -> None:
        t.film_folder._name_read = ('F', 2049)
        entry = Mock(spec=film_folder.Entry, id=1001, year=2001)
        for label, names, pins, fits, holds in (
            ('takes a film of the year first', {'f2'}, ['f'], [entry], False),
            ('tells a film of another year', {'f'}, ['f'], [], False),
            ('takes a name that only a pin gives', {'f2'}, ['f'], [], True),
            ('tells a film of another title', {'f2'}, ['f3'], [], False),
        ):
            with t.subTest(label):
                entry.joined_names = names
                t.cache.pin_names.return_value = pins
                held_entries.return_value = fits

                ret = t.film_folder._holds_other_year(entry)

                t.assertIs(ret, holds)

        held_entries.assert_called_with(t.cache, 'movie', 'F', 2049)
        t.cache.pin_names.assert_called_with('movie', 1001)

    @patch.object(film_folder.FilmFolder, 'has_year_word', autospec=True)
    @patch(f'{SRC}.FilmTitle', autospec=True)
    def test_library_name(t, film_title: Mock, has_year_word: Mock) -> None:
        entry = Mock(spec=film_folder.Entry, title='F 1', year=2002)
        t.film_folder._name_read = ('F1', '2001')
        for label, is_year_word, year in (
            ('gives the year of the name', False, 2001),
            ('gives no year for a year word', True, None),
        ):
            with t.subTest(label):
                has_year_word.return_value = is_year_word

                ret = t.film_folder.library_name(entry)

                t.assertEqual(ret, film_title.return_value.name)
                film_title.assert_called_with('F 1', 2002, year)

        has_year_word.assert_called_with(t.film_folder, entry)

    @patch(f'{SRC}.FilmFolder.library_name', autospec=True)
    def test_hand_name(t, library_name: Mock) -> None:
        entry = Mock(spec=film_folder.Entry, year=2001)
        part = '3d.tab.f1.2001'
        hand = 'f1.2001'
        cut = 'f1.3d.2001'
        for label, name, title_name, stems, expected in (
            ('a 3D copy', hand, part, ['f1.2001.3d.hsbs'], hand),
            ('signs', 'F1 (2001)', part, ['F1 (2001).3D.HSBS'], ''),
            ('signs of a video', hand, part, ['F1 (2001).3D.HSBS'], hand),
            ('a cut title', hand, cut, [hand], hand),
            ('a 3D copy of a cut title', hand, cut, ['f1.2001.3d.hsbs'], hand),
            ('a cut name', 'f1.pal.2001', cut, ['f1.pal.2001'], ''),
            ('a sample', 'f1.sample.2001', cut, ['f1.sample.2001'], ''),
            ('a release name', 'F1.2001', cut, ['F1.2001'], ''),
            ('a 3D release name', 'F1.2001', cut, ['f1.2001.3d.hsbs'], ''),
            ('an old video', hand, cut, ['f1.2001.1080p-grp'], ''),
            ('a cut title of another year', 'f1.2002', cut, ['f1.2002'], ''),
            (
                'a cut title with a 3D part',
                '3d.sbs.2001',
                cut,
                ['3d.sbs.2001'],
                '',
            ),
            ('the old order', hand, part, ['f1.2001.ou.3d'], hand),
            ('2 videos', hand, part, [hand, 'f1.2001.3d.hsbs'], hand),
            ('a plain copy', hand, part, [hand], ''),
            ('another stem', hand, part, ['f2.2001.3d.hsbs'], ''),
            ('a word after it', hand, part, ['f1.2001.3d.hsbs.a'], ''),
            ('no 3D part', hand, 'f.1.2001', ['f1.2001.3d.hsbs'], ''),
            ('no year', 'f1', part, ['f1.3d.hsbs'], ''),
            ('another year', 'f1.2002', part, ['f1.2002.3d.hsbs'], ''),
            ('a 3D part', '3d.sbs.2001', part, ['3d.sbs.2001.3d.hsbs'], ''),
        ):
            with t.subTest(label):
                library_name.return_value = title_name
                t.film_folder._name = name
                videos = [f'movies/F1/{stem}.mkv' for stem in stems]

                ret = t.film_folder.hand_name(entry, videos)

                t.assertEqual(ret, expected)

        with t.subTest('no year in the cache'):
            entry.year = None
            library_name.return_value = part
            t.film_folder._name = hand

            ret = t.film_folder.hand_name(entry, ['a/f1.2001.3d.hsbs.mkv'])

            t.assertEqual(ret, hand)
            library_name.assert_called_with(t.film_folder, entry)

        with t.subTest('a year that Kodi reads as a word'):
            entry.year = 1895
            library_name.return_value = 'f1.3d.1895'
            t.film_folder._name = 'f1.1895'

            ret = t.film_folder.hand_name(entry, ['a/f1.1895.mkv'])

            t.assertEqual(ret, 'f1.1895')

        with t.subTest('the name of another film'):
            entry.year = 2001
            library_name.return_value = cut
            t.film_folder._name = hand
            other_film = t.enterContext(
                patch.object(
                    film_folder.FilmFolder, 'other_film', autospec=True
                )
            )

            ret = t.film_folder.hand_name(entry, ['a/f1.2001.mkv'])

            t.assertEqual(ret, '')
            other_film.assert_called_once_with(t.film_folder, entry)

    @patch(f'{SRC}.FilmFolder._named_films', new_callable=PropertyMock)
    @patch(
        f'{SRC}.FilmFolder.library_name',
        autospec=True,
        side_effect=lambda _, film: film.title,
    )
    def test_other_film(
        t, library_name: Mock, _named_films: PropertyMock
    ) -> None:
        own, twin, third, other = (
            Mock(spec=['id', 'title'], id=ident, title=title)
            for ident, title in (
                (1001, ''), (1001, 'f1.2001'),
                (1002, 'f2.2001'), (1003, 'f1.2001'),
            )
        )  # fmt: skip
        for label, name, named, expected in (
            ('finds a film of the name', 'f1.3d.2001', [third, other], other),
            ('passes the film of the folder', 'f1.3d.2001', [twin], None),
            ('passes a film of another name', 'f1.3d.2001', [third], None),
            ('is None at the library name', 'f1.2001', [other], None),
        ):
            with t.subTest(label):
                own.title = name
                _named_films.return_value = named

                ret = t.film_folder.other_film(own)

                t.assertIs(ret, expected)
        library_name.assert_called_with(t.film_folder, own)

    @patch(f'{SRC}.FilmFolder._whole_films', [sentinel.whole])
    @patch(f'{SRC}.FilmFolder._ending_films', [sentinel.ending])
    def test__named_films(t) -> None:
        t.cache.named.return_value = [sentinel.named]

        ret = t.film_folder._named_films

        t.assertEqual(ret, [sentinel.named, sentinel.ending, sentinel.whole])
        t.cache.named.assert_called_once_with('movie', 'F1')

    @patch(f'{SRC}.FilmFolder._fitting_films', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmFolder.pinned_id', new_callable=PropertyMock)
    def test_candidates(
        t, pinned_id: PropertyMock, _fitting_films: PropertyMock
    ) -> None:
        films = [sentinel.film, sentinel.other]
        for label, ident, fitting, expected in (
            ('finds 2 films', None, films, films),
            ('is empty for 1 film', None, films[:1], []),
            ('is empty beside a pin', 1001, films, []),
        ):
            with t.subTest(label):
                pinned_id.return_value = ident
                _fitting_films.return_value = fitting

                ret = t.film_folder.candidates

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FilmFolder._title_forms', {'f'})
    @patch(f'{SRC}.FilmFolder._whole_films', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmFolder._ending_films', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmFolder._dated_films', new_callable=PropertyMock)
    def test__fitting_films(
        t,
        _dated_films: PropertyMock,
        _ending_films: PropertyMock,
        _whole_films: PropertyMock,
    ) -> None:
        film, other, third, joins = (
            Mock(spec=['id', 'names'], id=ident, names=names)
            for ident, names in (
                (1001, {'f'}), (1002, {'f', 'g'}), (1003, {'f'}),
                (1004, {'f.f'}),
            )
        )  # fmt: skip
        for label, dated, ending, whole, expected in (
            ('finds 3 films', [film], [other], [third], [film, other, third]),
            ('counts a film once', [film], [], [film], [film]),
            ('takes the exact title first', [joins, film], [], [], [film]),
            ('finds a title of joined words', [joins], [], [], [joins]),
        ):
            with t.subTest(label):
                _dated_films.return_value = dated
                _ending_films.return_value = ending
                _whole_films.return_value = whole

                ret = t.film_folder._fitting_films

                t.assertEqual(ret, expected)

    def test__dated_films(t) -> None:
        film, other, bare = (
            Mock(spec=['year'], year=year) for year in (2001, 2005, None)
        )
        t.cache.named.return_value = [film, other, bare]
        for label, year, expected in (
            ('drops a film of another year', '2001', [film, bare]),
            ('takes each year without a year', '', [film, other, bare]),
        ):
            with t.subTest(label):
                t.film_folder._name_read = ('F', year)

                ret = t.film_folder._dated_films

                t.assertEqual(ret, expected)
        t.cache.named.assert_called_with('movie', 'F')

    def test__title_forms(t) -> None:
        for title, year, expected in (
            ('F G', '2049', {'f.g', 'f.g.2049'}),
            ('F 1895', '', {'f.1895', 'f'}),
        ):
            with t.subTest(title):
                t.film_folder._name_read = (title, year)

                ret = t.film_folder._title_forms

                t.assertEqual(ret, expected)

    @patch(f'{SRC}.FilmFolder._whole_films', new_callable=PropertyMock)
    @patch(f'{SRC}.FilmFolder.candidates', new_callable=PropertyMock)
    def test_pin_name(
        t, candidates: PropertyMock, _whole_films: PropertyMock
    ) -> None:
        whole_title = PropertyMock()
        t.enterContext(patch(f'{SRC}.FilmFolder.whole_title', whole_title))
        film = sentinel.film
        for label, is_pinned, films, whole, cut, expected in (
            ('takes the title', False, [], [], '', 'F1'),
            ('takes the name of 2 films', False, [film], [], '', 'F1 (2001)'),
            ('takes the name of a title', False, [], [film], '', 'F1 (2001)'),
            (
                'takes the whole name of a cut title',
                False,
                [],
                [],
                'F1 Pal',
                'F1 (2001)',
            ),
            ('takes a pinned whole name', True, [], [], '', 'F1 (2001)'),
        ):
            with t.subTest(label):
                t.cache.is_pinned.return_value = is_pinned
                whole_title.return_value = cut
                candidates.return_value = films
                _whole_films.return_value = whole

                ret = t.film_folder.pin_name

                t.assertEqual(ret, expected)

    def test__whole_films(t) -> None:
        bare, dated = (Mock(spec=['year'], year=year) for year in (None, 2001))
        t.cache.named.return_value = [bare, dated]
        for label, year, films in (
            ('finds a film of each year', '2049', [bare, dated]),
            ('needs a year in the name', '', []),
        ):
            with t.subTest(label):
                t.film_folder._name_read = ('F', year)

                ret = t.film_folder._whole_films

                t.assertEqual(ret, films)
        t.cache.named.assert_called_once_with('movie', 'F 2049')


class FilmVideosTests(TestCase):
    """Unit tests for video_library.film_folder.film_videos."""

    def test_folder(t) -> None:
        paths = [
            'movies/x/b.mkv',
            'movies/x/cd1/a.mkv',
            'movies/x/a.srt',
            'movies/x/Sample/c.mkv',
            'movies/x/cd1/extras/d.mkv',
            'movies/x.y/e.mkv',
        ]

        ret = film_folder.film_videos('movies/x', paths)

        t.assertEqual(ret, ['movies/x/b.mkv', 'movies/x/cd1/a.mkv'])
