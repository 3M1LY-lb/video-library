import re
from math import inf
from tomllib import TOMLDecodeError
from unittest import TestCase
from unittest.mock import Mock, PropertyMock, patch, sentinel

from video_library.catalog import (
    Catalog,
    CollectionTable,
    Rule,
    Ruling,
    _choices,
    _expression,
    _is_choice,
    _is_ruling_id,
    _label_3d_problem,
    _long_number_key,
)

TEXT = """
[[rule]]
match = '^Show One/Extras/'
show = 'show.one'
extra = true
pattern = 'Show One - (?P<name>.+)'
pad = 2
ruling = 'first-case'

[[rule]]
match = '^Show One/'
show = 'show.one'
season = 1
episode_count = 2
episode_offset = 4
language = 'en'

[[rule]]
match = '^Film/'
movie = 'film.title.2001'
group = 'GRP'
edition = 'Cut'

[[rule]]
match = '^Junk/'
action = 'delete'

[[rule]]
match = '^Old/INFO\\.yaml$'
action = 'remove'
kept_entries = ['s02e01-s02e08']

[[ruling]]
id = 'first-case'
case = 'The case text.'
options = ['a: one way', 'b: another way']
recommendation = 'a'

[[ruling]]
id = 'settled-case'
outcome = 'b, as ruled.'
"""

# A typed text with a quote sign, a backslash and a blank that does not show,
# and its form in a stop line.
TYPED = "a'b\\.\u2800"
SHOWN = "'a\\'b\\\\.\\u2800'"


def plain(rule: Rule) -> Rule:
    """Return `rule` with its expressions as text."""
    pattern = rule.pattern.pattern if rule.pattern else None
    return rule._replace(match=rule.match.pattern, pattern=pattern)


class CatalogTests(TestCase):
    """Unit tests for video_library.catalog.Catalog."""

    def setUp(t) -> None:
        t.catalog = Catalog(TEXT)

    def test_rule(t) -> None:
        with t.subTest('returns the first rule whose match fits'):
            ret = t.catalog.rule('Show One/Extras/Show One - Clip.mkv')
            t.assertEqual(ret.extra, True)

        with t.subTest('returns None when no rule fits'):
            ret = t.catalog.rule('Elsewhere/file.mkv')
            t.assertIsNone(ret)

    def test__rules(t) -> None:
        with t.subTest('reads each rule with its defaults'):
            ret = t.catalog._rules
            t.assertEqual(
                list(map(plain, ret)),
                [
                    Rule(
                        match='^Show One/Extras/',
                        show='show.one',
                        extra=True,
                        pattern='Show One - (?P<name>.+)',
                        pad=2,
                        ruling='first-case',
                    ),
                    Rule(
                        match='^Show One/',
                        show='show.one',
                        season=1,
                        episode_count=2,
                        episode_offset=4,
                        language='en',
                    ),
                    Rule(
                        match='^Film/',
                        movie='film.title.2001',
                        group='GRP',
                        edition='Cut',
                    ),
                    Rule(match='^Junk/', action='delete'),
                    Rule(
                        match=r'^Old/INFO\.yaml$',
                        action='remove',
                        kept_entries=['s02e01-s02e08'],
                    ),
                ],
            )

        with t.subTest('reads an empty fact apart from a missing one'):
            t.catalog._tables = {
                'rule': [
                    {'match': 'x', 'source': '', 'edition': '', 'group': ''},
                    {'match': 'y'},
                ]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [(rule.source, rule.edition, rule.group) for rule in ret],
                [('', '', ''), (None, None, None)],
            )

        with t.subTest('raises ValueError on an unknown rule key'):
            t.catalog._tables = {'rule': [{'match': 'x', 'shwo': 'y'}]}
            t.catalog.__dict__.pop('_rules', None)
            with t.assertRaises(ValueError) as caught:
                t.catalog._rules
            t.assertEqual(str(caught.exception), "unknown rule key: 'shwo'")

        with t.subTest('raises ValueError on an unknown ruling id'):
            t.catalog._tables = {'rule': [{'match': 'x', 'ruling': 'none'}]}
            t.catalog.__dict__.pop('_rules', None)
            t.catalog.__dict__.pop('rulings', None)
            with t.assertRaises(ValueError) as caught:
                t.catalog._rules
            t.assertEqual(
                str(caught.exception), "unknown ruling: 'none'; rule 'x'"
            )

        with t.subTest('raises ValueError on an unknown id of a later rule'):
            tables = [{'match': 'x'}, {'match': 'y', 'ruling': 'none'}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)
            t.catalog.__dict__.pop('rulings', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception), "unknown ruling: 'none'; rule 'y'"
            )

        form = '; a text of a-z, 0-9, dot and hyphen, with a-z or 0-9 first'
        for ruling, message in (
            ('\r', "bad ruling: '\\r'; rule 'x'" + form),
            (0, "bad ruling: 0; rule 'x'" + form),
            ('-case', "bad ruling: '-case'; rule 'x'" + form),
        ):
            with t.subTest(
                'raises ValueError on a ruling of another form', ruling=ruling
            ):
                tables = [{'match': 'x', 'ruling': ruling}]
                t.catalog._tables = {'rule': tables}
                t.catalog.__dict__.pop('_rules', None)
                t.catalog.rulings = {ruling: sentinel.ruling}

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        with t.subTest('reads each action, also an empty one'):
            tables = [
                {'match': 'remove', 'action': 'remove'},
                {'match': 'delete', 'action': 'delete'},
                {'match': 'keep', 'action': 'keep'},
                {'match': 'empty', 'action': ''},
            ]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [rule.action for rule in ret],
                [table['action'] for table in tables],
            )

        with t.subTest('raises ValueError on an unknown action'):
            tables = [{'match': 'x\\.y', 'action': 'kepe'}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown action: 'kepe'; rule 'x\\\\.y'; one of delete, keep, "
                'or remove',
            )

        with t.subTest('raises ValueError on an action that is not a text'):
            t.catalog._tables = {'rule': [{'match': 'x', 'action': ['keep']}]}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown action: ['keep']; rule 'x'; one of delete, keep, "
                'or remove',
            )

        with t.subTest('raises ValueError on an action of a later rule'):
            tables = [{'match': 'x'}, {'match': 'y', 'action': 'kepe'}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown action: 'kepe'; rule 'y'; one of delete, keep, "
                'or remove',
            )

        with t.subTest('reads rest'):
            tables = [{'match': 'x', 'rest': 'remove'}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(ret[0].rest, 'remove')

        with t.subTest('raises ValueError on an unknown rest'):
            tables = [{'match': 'x', 'rest': 'keep'}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown rest: 'keep'; rule 'x'; one of remove",
            )

        with t.subTest('raises ValueError on a rest that is not a text'):
            tables = [{'match': 'x', 'rest': ['remove']}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown rest: ['remove']; rule 'x'; one of remove",
            )

        with t.subTest('reads each role, also an empty one'):
            tables = [
                {'match': 'forced', 'role': 'forced'},
                {'match': 'sdh', 'role': 'sdh'},
                {'match': 'singalong', 'role': 'singalong'},
                {'match': 'singalong-sdh', 'role': 'singalong.sdh'},
                {'match': 'commentary', 'role': 'commentary'},
                {'match': 'empty', 'role': ''},
                {'match': 'tagless-empty', 'tagless': True, 'role': ''},
            ]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [rule.role for rule in ret],
                [table['role'] for table in tables],
            )

        with t.subTest('raises ValueError on an unknown role'):
            t.catalog._tables = {'rule': [{'match': 'x', 'role': 'forcd'}]}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown role: 'forcd'; rule 'x'; one of commentary, forced, "
                'sdh, singalong, or singalong.sdh',
            )

        with t.subTest('raises ValueError on an unknown tagless role'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'tagless': True, 'role': 'forcd'}]
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown role: 'forcd'; rule 'x'; a tagless rule takes no "
                'role',
            )

        with t.subTest('raises ValueError on a role of a later rule'):
            tables = [{'match': 'x'}, {'match': 'y', 'role': 'forcd'}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown role: 'forcd'; rule 'y'; one of commentary, forced, "
                'sdh, singalong, or singalong.sdh',
            )

        with t.subTest('raises ValueError on a role of a tagless rule'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'tagless': True, 'role': 'sdh'}]
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception), "role on a tagless rule: 'sdh'"
            )

        with t.subTest('reads each region, also an empty one'):
            tables = [
                {'match': 'spain', 'region': 'spain'},
                {'match': 'latam', 'region': 'latam'},
                {'match': 'portugal', 'region': 'portugal'},
                {'match': 'brazil', 'region': 'brazil'},
                {'match': 'simplified', 'region': 'simplified'},
                {'match': 'traditional', 'region': 'traditional'},
                {'match': 'empty', 'region': ''},
                {'match': 'tagless-empty', 'tagless': True, 'region': ''},
            ]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [rule.region for rule in ret],
                [table['region'] for table in tables],
            )

        with t.subTest('raises ValueError on an unknown region'):
            t.catalog._tables = {'rule': [{'match': 'x', 'region': 'brasil'}]}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown region: 'brasil'; rule 'x'; one of brazil, latam, "
                'portugal, simplified, spain, or traditional',
            )

        with t.subTest('raises ValueError on an unknown tagless region'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'tagless': True, 'region': 'brasil'}]
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown region: 'brasil'; rule 'x'; a tagless rule takes no "
                'region',
            )

        with t.subTest('raises ValueError on a region of a later rule'):
            tables = [{'match': 'x'}, {'match': 'y', 'region': 'brasil'}]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "unknown region: 'brasil'; rule 'y'; one of brazil, latam, "
                'portugal, simplified, spain, or traditional',
            )

        with t.subTest('raises ValueError on a region of a tagless rule'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'tagless': True, 'region': 'latam'}]
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception), "region on a tagless rule: 'latam'"
            )

        with t.subTest('reads each label, also an empty or a missing one'):
            tables = [
                {'match': 'language', 'label': 'en'},
                {'match': 'edition', 'label': 'extended'},
                {'match': 'resolution', 'label': '1080p'},
                {'match': 'words', 'label': '3d.hsbs'},
                {'match': 'empty', 'label': ''},
                {'match': 'missing'},
            ]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [rule.label for rule in ret],
                ['en', 'extended', '1080p', '3d.hsbs', '', ''],
            )

        suffix = (
            "; rule 'x'; a text of words of a-z and 0-9, with one dot "
            'between words'
        )
        for label, message in (
            ('EN', "bad label: 'EN'" + suffix),
            ('en-us', "bad label: 'en-us'" + suffix),
            ('.3d', "bad label: '.3d'" + suffix),
            ('3d.', "bad label: '3d.'" + suffix),
            ('3d..hsbs', "bad label: '3d..hsbs'" + suffix),
            ('3d/hsbs', "bad label: '3d/hsbs'" + suffix),
            ('3D.hsbs', "bad label: '3D.hsbs'" + suffix),
            ('3d hsbs', "bad label: '3d hsbs'" + suffix),
            ('é', "bad label: 'é'" + suffix),
            ('en\n', "bad label: 'en\\n'" + suffix),
        ):
            with t.subTest('raises ValueError on a bad label', label=label):
                t.catalog._tables = {
                    'rule': [{'match': 'good'}, {'match': 'x', 'label': label}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        with t.subTest('raises ValueError on a 3D label without a layout'):
            t.catalog._tables = {'rule': [{'match': 'x', 'label': '3d.en'}]}
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "3D label without a layout word in the rule 'x': write "
                '3d.hsbs, 3d.htab, 3d.sbs, or 3d.tab',
            )

        for label, right in (
            ('hsbs.3d', '3d.hsbs'),
            ('ja.hsbs.3d', 'ja.3d.hsbs'),
            ('3d.tab.3d', '3d.tab'),
        ):
            for action in ({}, {'action': 'remove'}):
                with t.subTest(
                    'raises ValueError on a 3D label in the old order',
                    label=label,
                    **action,
                ):
                    t.catalog._tables = {
                        'rule': [{'match': 'x', 'label': label, **action}]
                    }
                    t.catalog.__dict__.pop('_rules', None)

                    with t.assertRaises(ValueError) as caught:
                        t.catalog._rules

                    t.assertEqual(
                        str(caught.exception),
                        "3D label in the old order in the rule 'x': "
                        f"'{label}'; write '{right}'",
                    )

        with t.subTest('reads a 3D label in the old order on a keep rule'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'label': 'hsbs.3d', 'action': 'keep'}]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(ret[0].label, 'hsbs.3d')

        with t.subTest('reads a label with the word sample'):
            t.catalog._tables = {'rule': [{'match': 'x', 'label': 'sample'}]}
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(ret[0].label, 'sample')

        with t.subTest('reads a 3D label'):
            t.catalog._tables = {
                'rule': [
                    {'match': label, 'label': label}
                    for label in ('ja.3d.hsbs', '3d.tab')
                ]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [rule.label for rule in ret], ['ja.3d.hsbs', '3d.tab']
            )

        with t.subTest('reads a collection and an order, also empty ones'):
            tables = [
                {
                    'match': 'whole',
                    'movie': 'film.2001',
                    'collection': 'saga-one.two',
                    'order': '020.0',
                },
                {
                    'match': 'decimal',
                    'movie': 'film.2001',
                    'collection': 'saga',
                    'order': '030.5',
                },
                {'match': 'empty', 'collection': '', 'order': ''},
                {'match': 'missing'},
            ]
            t.catalog._tables = {'rule': tables}
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [(rule.collection, rule.order) for rule in ret],
                [
                    ('saga-one.two', '020.0'),
                    ('saga', '030.5'),
                    ('', ''),
                    ('', ''),
                ],
            )

        film = {'movie': 'film.2001', 'collection': 'saga', 'order': '020.0'}
        form = '; an order is 3 digits, a dot and 1 digit, such as 090.0'
        name_form = (
            '; a text of words of a-z and 0-9, with one dot or hyphen '
            'between words'
        )
        collection_form = name_form + ', other than movies or shows'
        for key, value, message in (
            (
                'collection',
                'Saga',
                "bad collection in the rule 'x': 'Saga'" + collection_form,
            ),
            (
                'collection',
                'a/b',
                "bad collection in the rule 'x': 'a/b'" + collection_form,
            ),
            (
                'collection',
                '..',
                "bad collection in the rule 'x': '..'" + collection_form,
            ),
            (
                'collection',
                '.a',
                "bad collection in the rule 'x': '.a'" + collection_form,
            ),
            (
                'collection',
                '\x1b',
                "bad collection in the rule 'x': '\\x1b'" + collection_form,
            ),
            (
                'collection',
                'a\n',
                "bad collection in the rule 'x': 'a\\n'" + collection_form,
            ),
            (
                'collection',
                1,
                "bad collection in the rule 'x': 1" + collection_form,
            ),
            (
                'collection',
                'shows',
                "bad collection in the rule 'x': 'shows'" + collection_form,
            ),
            (
                'collection',
                'movies',
                "bad collection in the rule 'x': 'movies'" + collection_form,
            ),
            (
                'collection',
                'extras',
                (
                    "bad collection in the rule 'x': 'extras'; give the "
                    'collection another name'
                ),
            ),
            ('order', '2', "bad order in the rule 'x': '2'" + form),
            ('order', '02', "bad order in the rule 'x': '02'" + form),
            ('order', '3.5', "bad order in the rule 'x': '3.5'" + form),
            ('order', '20.0', "bad order in the rule 'x': '20.0'" + form),
            ('order', '0200.0', "bad order in the rule 'x': '0200.0'" + form),
            ('order', '020', "bad order in the rule 'x': '020'" + form),
            ('order', '020.', "bad order in the rule 'x': '020.'" + form),
            ('order', '020.00', "bad order in the rule 'x': '020.00'" + form),
            ('order', '020,0', "bad order in the rule 'x': '020,0'" + form),
            ('order', '/020.0', "bad order in the rule 'x': '/020.0'" + form),
            (
                'order',
                '020.0\n',
                "bad order in the rule 'x': '020.0\\n'" + form,
            ),
            (
                'order',
                '02\u0660.0',
                "bad order in the rule 'x': '02\u0660.0'" + form,
            ),
            ('order', 20, "bad order in the rule 'x': 20" + form),
            ('order', 20.5, "bad order in the rule 'x': 20.5" + form),
            ('order', 0, "bad order in the rule 'x': 0" + form),
        ):
            with t.subTest(f'raises ValueError on a bad {key}', value=value):
                t.catalog._tables = {
                    'rule': [
                        {'match': 'good'},
                        {'match': 'x', **film, key: value},
                    ]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        for value, message in (
            ('a/b.2001', "bad movie in the rule 'x': 'a/b.2001'" + name_form),
            (
                '../film.2001',
                "bad movie in the rule 'x': '../film.2001'" + name_form,
            ),
            ('..', "bad movie in the rule 'x': '..'" + name_form),
            (
                '.film.2001',
                "bad movie in the rule 'x': '.film.2001'" + name_form,
            ),
            (
                'Film.2001',
                "bad movie in the rule 'x': 'Film.2001'" + name_form,
            ),
            (' ', "bad movie in the rule 'x': ' '" + name_form),
            (
                'film.2001\n',
                "bad movie in the rule 'x': 'film.2001\\n'" + name_form,
            ),
            (2001, "bad movie in the rule 'x': 2001" + name_form),
            (0, "bad movie in the rule 'x': 0" + name_form),
        ):
            with t.subTest('raises ValueError on a bad movie', value=value):
                t.catalog._tables = {
                    'rule': [{'match': 'good'}, {'match': 'x', 'movie': value}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        for value, shown in (
            (0, '0'),
            (1, '1'),
            (5, '5'),
            (3.0, '3.0'),
            ('3', "'3'"),
            (True, 'True'),
        ):
            with t.subTest(
                'raises ValueError on bad episode_digits', value=value
            ):
                t.catalog._tables = {
                    'rule': [
                        {'match': 'x', 'show': 'x', 'episode_digits': value}
                    ]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(
                    str(caught.exception),
                    f"bad episode_digits in the rule 'x': {shown}; "
                    'a whole number from 2 to 4',
                )

        for value, shown in (
            (True, 'True'),
            (1, '1'),
            ('key', "'key'"),
            (['key', 1], "['key', 1]"),
        ):
            with t.subTest(
                'raises ValueError on bad kept_entries', value=value
            ):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'kept_entries': value}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(
                    str(caught.exception),
                    f"bad kept_entries in the rule 'x': {shown}; "
                    'a list of entry keys',
                )

        for value, shown in (
            (0, '0'),
            (-7, '-7'),
            (1000000000, '1000000000'),
            (7.0, '7.0'),
            ('7; x', "'7; x'"),
            (True, 'True'),
        ):
            with t.subTest('raises ValueError on bad tmdb', value=value):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'show': 'x', 'tmdb': value}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(
                    str(caught.exception),
                    f"bad tmdb in the rule 'x': {shown}; "
                    'a whole number from 1 to 999999999',
                )

        for key, part in (('movie', 1), ('movie', 9), ('show', 2)):
            with t.subTest('takes a part', key=key, part=part):
                t.catalog._tables = {
                    'rule': [{'match': 'x', key: 'x', 'part': part}]
                }
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual([rule.part for rule in ret], [part])

        for value, shown in (
            (0, '0'),
            (10, '10'),
            (-1, '-1'),
            (1.0, '1.0'),
            ('1', "'1'"),
            ('', "''"),
            (True, 'True'),
        ):
            with t.subTest('raises ValueError on a bad part', value=value):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'movie': 'film.x', 'part': value}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(
                    str(caught.exception),
                    f"bad part in the rule 'x': {shown}; "
                    'a whole number from 1 to 9',
                )

        for table, message in (
            ({}, "part without movie or show in the rule 'x'"),
            (
                {'movie': 'film.x', 'label': 'extended'},
                (
                    "part with label in the rule 'x': a film or an episode "
                    'in parts takes no label; take 1 of the 2 keys out of '
                    'the rule'
                ),
            ),
            (
                {'movie': 'film.x', 'extra': True},
                (
                    "part with extra in the rule 'x': an extra is no part of "
                    'the film or the episode; take 1 of the 2 keys out of '
                    'the rule'
                ),
            ),
        ):
            with t.subTest('raises ValueError on part', message=message):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'part': 2, **table}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        for table, message in (
            (
                {'collection': 'c', 'extra': True},
                "tmdb without show or movie in the rule 'x'",
            ),
            (
                {'show': 'x', 'season': 0, 'film_folder': 's01.film.one'},
                "tmdb with film_folder in the rule 'x'",
            ),
        ):
            with t.subTest('raises ValueError on tmdb', message=message):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'tmdb': 7, **table}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        for table, message in (
            (
                {'movie': 'f1.2001', 'held_titles': True},
                (
                    "held_titles with movie in the rule 'x\\t': only the "
                    'rule of a show takes the key; take it out of the rule'
                ),
            ),
            (
                {'movie': 'f1.2001', 'show': 'x', 'held_titles': False},
                (
                    "held_titles with movie in the rule 'x\\t': only the "
                    'rule of a show takes the key; take it out of the rule'
                ),
            ),
            (
                {'action': 'keep', 'held_titles': True},
                (
                    "held_titles without show in the rule 'x\\t': only the "
                    'rule of a show takes the key; take it out of the rule'
                ),
            ),
        ):
            with t.subTest('raises ValueError on held_titles', table=table):
                t.catalog._tables = {'rule': [{'match': 'x\t', **table}]}
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        for table, expected in (
            ({'held_titles': True}, True),
            ({'held_titles': False}, False),
            (
                {
                    'season': 0,
                    'film_folder': 's01.film.one',
                    'held_titles': True,
                },
                True,
            ),
        ):
            with t.subTest('reads held_titles', table=table):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'show': 'x', **table}]
                }
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertIs(ret[0].held_titles, expected)

        for table, expected in (
            ({'show': 'x', 'tmdb': 1}, 1),
            ({'movie': 'f1.2001', 'tmdb': 999999999}, 999999999),
            ({'show': 'x'}, None),
        ):
            with t.subTest('reads tmdb', table=table):
                t.catalog._tables = {'rule': [{'match': 'x', **table}]}
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual(ret[0].tmdb, expected)

        for value in (2, 4):
            with t.subTest('reads episode_digits', value=value):
                t.catalog._tables = {
                    'rule': [
                        {'match': 'x', 'show': 'x', 'episode_digits': value}
                    ]
                }
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual(ret[0].episode_digits, value)

        with t.subTest('reads a collection without an order'):
            t.catalog._tables = {
                'rule': [
                    {'match': 'x', 'movie': 'film.2001', 'collection': 'saga'}
                ]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                [(rule.collection, rule.order) for rule in ret],
                [('saga', '')],
            )

        with t.subTest('raises ValueError on a film folder named extras'):
            t.catalog._tables = {
                'rule': [
                    {'match': 'x', 'movie': 'extras', 'collection': 'saga'}
                ]
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "bad movie in the rule 'x': 'extras'; give the movie another "
                'name',
            )

        with t.subTest('accepts an extra beside the films of a collection'):
            t.catalog._tables = {
                'rule': [
                    {
                        'match': 'x',
                        'movie': 'film.2001',
                        'collection': 'saga',
                        'order': '010.0',
                    },
                    {'match': 'y', 'collection': 'saga', 'extra': True},
                ]
            }
            t.catalog.__dict__.pop('_rules', None)

            try:
                ret = t.catalog._rules
            except ValueError as stop:
                t.fail(f'stops: {stop}')

            t.assertEqual(
                [(rule.movie, rule.collection, rule.extra) for rule in ret],
                [('film.2001', 'saga', False), ('', 'saga', True)],
            )

        with t.subTest('raises ValueError on films with and without an order'):
            t.catalog._tables = {
                'rule': [
                    {'match': 'x', 'movie': 'film.2001', 'collection': 'saga'},
                    {
                        'match': 'y',
                        'movie': 'film.2002',
                        'collection': 'saga',
                        'order': '010.0',
                    },
                    {'match': 'z', 'movie': 'film.2003', 'collection': 'x'},
                ]
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "films with and without an order in the collection 'saga', "
                "such as in the rules 'y' and 'x'; give each film an order, "
                'or none',
            )

        for value in ('s01.film.one', 's01.1.film.one', 's01.12.film.one'):
            with t.subTest(
                'reads film_folder of a show rule of season 0', value=value
            ):
                t.catalog._tables = {
                    'rule': [
                        {
                            'match': 'x',
                            'show': 'x',
                            'season': 0,
                            'film_folder': value,
                        }
                    ]
                }
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual(ret[0].film_folder, value)

        folder_form = (
            '; s<NN>.<name> or s<NN>.<k>.<name>, with 2 digits for NN, 1 or '
            'more digits for k, and for name a text of words of a-z and 0-9, '
            'with one dot or hyphen between words'
        )
        film = {'show': 'x', 'season': 0}
        for table, message in (
            (
                {'film_folder': 's01.film.one', 'season': 0},
                "film_folder without show in the rule 'x'",
            ),
            (
                {'film_folder': 's01.film.one', 'show': 'x'},
                "film_folder without season 0 in the rule 'x'",
            ),
            (
                {**film, 'film_folder': 's01.film.one', 'season': 1},
                "film_folder without season 0 in the rule 'x'",
            ),
            (
                {**film, 'film_folder': 's01.film.one', 'extra': True},
                "film_folder with extra in the rule 'x'",
            ),
            (
                {**film, 'film_folder': 's01'},
                "bad film_folder in the rule 'x': 's01'" + folder_form,
            ),
            (
                {**film, 'film_folder': 's1.film.one'},
                "bad film_folder in the rule 'x': 's1.film.one'" + folder_form,
            ),
            (
                {**film, 'film_folder': 'S01.film.one'},
                "bad film_folder in the rule 'x': 'S01.film.one'"
                + folder_form,
            ),
            (
                {**film, 'film_folder': 's001.film.one'},
                "bad film_folder in the rule 'x': 's001.film.one'"
                + folder_form,
            ),
            (
                {**film, 'film_folder': 's01.film one'},
                "bad film_folder in the rule 'x': 's01.film one'"
                + folder_form,
            ),
            (
                {**film, 'film_folder': 's01..film.one'},
                "bad film_folder in the rule 'x': 's01..film.one'"
                + folder_form,
            ),
            (
                {**film, 'film_folder': 'film.one'},
                "bad film_folder in the rule 'x': 'film.one'" + folder_form,
            ),
            (
                {**film, 'film_folder': 's01.1.'},
                "bad film_folder in the rule 'x': 's01.1.'" + folder_form,
            ),
            (
                {**film, 'film_folder': 1},
                "bad film_folder in the rule 'x': 1" + folder_form,
            ),
        ):
            with t.subTest('raises ValueError on a film_folder rule', **table):
                t.catalog._tables = {'rule': [{'match': 'x', **table}]}
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        for table, message in (
            (
                {'movie': 'film.2001', 'order': '020.0'},
                "order without collection in the rule 'x'",
            ),
            (
                {'show': 'x', 'collection': 'saga', 'order': '020.0'},
                "collection without movie in the rule 'x'",
            ),
            (
                {'collection': 'saga'},
                "collection without movie in the rule 'x'",
            ),
            (
                {'collection': 'saga', 'order': '020.0', 'extra': True},
                "collection without movie in the rule 'x'",
            ),
            (
                {'show': 'x', 'collection': 'saga', 'extra': True},
                "collection without movie in the rule 'x'",
            ),
            (
                {'collection': 'saga', 'extra': True, 'action': 'remove'},
                "collection without movie in the rule 'x'",
            ),
            (
                {'collection': 'saga', 'extra': True, 'other': 'movies/x'},
                "collection without movie in the rule 'x'",
            ),
            (
                {'episode_digits': 3},
                "episode_digits without show in the rule 'x'",
            ),
            (
                {'readme': True},
                (
                    "readme without show, movie or other in the rule 'x'; "
                    'give the rule the folder of the README.md'
                ),
            ),
            (
                {'collection': 'saga', 'extra': True, 'readme': True},
                (
                    "readme without show, movie or other in the rule 'x'; "
                    'give the rule the folder of the README.md'
                ),
            ),
        ):
            with t.subTest(
                'raises ValueError on a key without its partners', **table
            ):
                t.catalog._tables = {'rule': [{'match': 'x', **table}]}
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        for table in (
            {'match': 'x', 'movie': 'film', 'series': 'saga'},
            {'match': 'x', 'unknown': 'key', 'series': 'saga'},
        ):
            with t.subTest(
                'raises ValueError on the retired key series', **table
            ):
                t.catalog._tables = {'rule': [table]}
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(
                    str(caught.exception),
                    "retired key series in the rule 'x': "
                    "use collection = 'saga'",
                )

        with t.subTest('passes a false value of the type of its key'):
            false = {'show': '', 'other': '', 'title': '', 'season': 0}
            t.catalog._tables = {'rule': [{'match': 'x', **false}]}
            t.catalog.__dict__.pop('collection_tables', None)
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(plain(ret[0]), Rule(match='x', **false))

        for number, count, offset in ((0, 1, 9999), (9999, 9999, -9999)):
            with t.subTest('reads a number at its bound', number=number):
                numbers = {
                    'season': number,
                    'episode': number,
                    'episode_count': count,
                    'episode_offset': offset,
                    'pad': number,
                }
                t.catalog._tables = {'rule': [{'match': 'x', **numbers}]}
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual(
                    list(map(plain, ret)), [Rule(match='x', **numbers)]
                )

        for other in ('kit', 'other/kit.x', '_removed/kit'):
            with t.subTest('reads a relative path', other=other):
                rule = {'match': 'x', 'other': other}
                t.catalog._tables = {'rule': [rule]}
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual(ret[0].other, other)

        with t.subTest('reads a negative offset without an episode'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'episode_offset': -1}]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(ret[0].episode_offset, -1)

        for language in ('en', 'jpn', 'und', ''):
            with t.subTest('reads a language code', language=language):
                rule = {'match': 'x', 'language': language}
                t.catalog._tables = {'rule': [rule]}
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual(ret[0].language, language)

        language_form = (
            '; write a language code of 2 or 3 lowercase letters that is no '
            'role, such as ja'
        )
        number_form = '; a whole number from 0 to 9999'
        count_form = '; a whole number from 1 to 9999'
        sum_form = '; change episode_offset, so that the sum is from 0 to 9999'
        show_form = (
            '; give the library name, such as show.x: a text of words of a-z '
            'and 0-9, with one dot or hyphen between words'
        )
        other_form = (
            '; write a relative path, such as other/kit, without a / at '
            'its end and without an empty, . or .. part'
        )
        for tables, message in (
            ([{'movie': 'film'}], 'rule table 1 without match'),
            ([{'match': 'x'}, 5], 'rule table 2 without match'),
            ([{'series': 'saga'}],
             "retired key series in the rule '': use collection = 'saga'"),
            ([{'mach': 'x'}], "unknown rule key: 'mach'"),
            ([{'match': 5}],
             'bad match in the rule table 1: 5; a regular expression'),
            ([{'match': 'x', 'label': 5}],
             ("bad label: 5; rule 'x'; a text of words of a-z and 0-9, with "
              'one dot between words')),
            ([{'match': 'x', 'label': False}],
             ("bad label: False; rule 'x'; a text of words of a-z and 0-9, "
              'with one dot between words')),
            ([{'match': 'x', 'show': 5}],
             "bad show in the rule 'x': 5; a text"),
            ([{'match': 'x', 'show': 'Show X'}],
             "bad show in the rule 'x': 'Show X'" + show_form),
            ([{'match': 'good'}, {'match': 'x', 'show': 'a/b'}],
             "bad show in the rule 'x': 'a/b'" + show_form),
            ([{'match': 'x', 'show': 'show.x\n'}],
             "bad show in the rule 'x': 'show.x\\n'" + show_form),
            ([{'match': 'x', 'show': 'Show X', 'pad': 'one'}],
             "bad pad in the rule 'x': 'one'; an integer"),
            ([{'match': 'x', 'other': ['x']}],
             "bad other in the rule 'x': ['x']; a text"),
            ([{'match': 'x', 'other': 'other/kit/'}],
             "bad other in the rule 'x': 'other/kit/'" + other_form),
            ([{'match': 'x', 'other': '/other/kit'}],
             "bad other in the rule 'x': '/other/kit'" + other_form),
            ([{'match': 'x', 'other': 'other//kit'}],
             "bad other in the rule 'x': 'other//kit'" + other_form),
            ([{'match': 'x', 'other': './kit'}],
             "bad other in the rule 'x': './kit'" + other_form),
            ([{'match': 'x', 'other': 'other/../kit'}],
             "bad other in the rule 'x': 'other/../kit'" + other_form),
            ([{'match': 'x', 'title': 5}],
             "bad title in the rule 'x': 5; a text"),
            ([{'match': 'x', 'regular_seasons': 'one'}],
             "bad regular_seasons in the rule 'x': 'one'; an integer"),
            ([{'match': 'x', 'season': 'one'}],
             "bad season in the rule 'x': 'one'; an integer"),
            ([{'match': 'x', 'episode': {'a': 1}}],
             "bad episode in the rule 'x': {'a': 1}; an integer"),
            ([{'match': 'x', 'episode_count': 1.5}],
             "bad episode_count in the rule 'x': 1.5; an integer"),
            ([{'match': 'x', 'episode_offset': 'one'}],
             "bad episode_offset in the rule 'x': 'one'; an integer"),
            ([{'match': 'x', 'name': 5}],
             "bad name in the rule 'x': 5; a text"),
            ([{'match': 'x', 'pad': 1.5}],
             "bad pad in the rule 'x': 1.5; an integer"),
            ([{'match': 'x', 'language': 5}],
             "bad language in the rule 'x': 5; a text"),
            ([{'match': 'x', 'language': 'en/../ja'}],
             "bad language in the rule 'x': 'en/../ja'" + language_form),
            ([{'match': 'x', 'language': 'EN'}],
             "bad language in the rule 'x': 'EN'" + language_form),
            ([{'match': 'x', 'language': 'e'}],
             "bad language in the rule 'x': 'e'" + language_form),
            ([{'match': 'x', 'language': 'engl'}],
             "bad language in the rule 'x': 'engl'" + language_form),
            ([{'match': 'x', 'language': 'en\n'}],
             "bad language in the rule 'x': 'en\\n'" + language_form),
            ([{'match': 'x', 'language': 'sdh'}],
             "bad language in the rule 'x': 'sdh'" + language_form),
            ([{'match': 'x', 'title': 0}],
             "bad title in the rule 'x': 0; a text"),
            ([{'match': 'x', 'season': ''}],
             "bad season in the rule 'x': ''; an integer"),
            ([{'match': 'x', 'season': True}],
             "bad season in the rule 'x': True; an integer"),
            ([{'match': 'x', 'season': 10000}],
             "bad season in the rule 'x': 10000" + number_form),
            ([{'match': 'x', 'season': -1}],
             "bad season in the rule 'x': -1" + number_form),
            ([{'match': 'good'}, {'match': 'x', 'episode': 12345678901}],
             "bad episode in the rule 'x': 12345678901" + number_form),
            ([{'match': 'x', 'episode': -1}],
             "bad episode in the rule 'x': -1" + number_form),
            ([{'match': 'x', 'episode_count': 10000}],
             "bad episode_count in the rule 'x': 10000" + count_form),
            ([{'match': 'x', 'episode_count': 0}],
             "bad episode_count in the rule 'x': 0" + count_form),
            ([{'match': 'x', 'pad': 10000}],
             "bad pad in the rule 'x': 10000" + number_form),
            ([{'match': 'x', 'pad': -1}],
             "bad pad in the rule 'x': -1" + number_form),
            ([{'match': 'x', 'episode_offset': 10000}],
             ("bad episode_offset in the rule 'x': 10000; a whole number "
              'from -9999 to 9999')),
            ([{'match': 'x', 'episode_offset': -10000}],
             ("bad episode_offset in the rule 'x': -10000; a whole number "
              'from -9999 to 9999')),
            ([{'match': 'x', 'episode': 5, 'episode_offset': -6}],
             ("bad sum of episode and episode_offset in the rule 'x': 5 and "
              '-6' + sum_form)),
            ([{'match': 'x', 'episode': 0, 'episode_offset': -1}],
             ("bad sum of episode and episode_offset in the rule 'x': 0 and "
              '-1' + sum_form)),
            ([{'match': 'x', 'episode': 9999, 'episode_offset': 1}],
             ("bad sum of episode and episode_offset in the rule 'x': 9999 "
              'and 1' + sum_form)),
            ([{'match': 'x', 'season': 10000, 'title': 5}],
             "bad title in the rule 'x': 5; a text"),
            ([{'match': 'x', 'extra': 'no'}],
             "bad extra in the rule 'x': 'no'; true or false"),
            ([{'match': 'x', 'tagless': 'no'}],
             "bad tagless in the rule 'x': 'no'; true or false"),
            ([{'match': 'x', 'tagless': 'no', 'role': 'forced'}],
             "bad tagless in the rule 'x': 'no'; true or false"),
            ([{'match': 'x', 'subtitle_folder': 1}],
             "bad subtitle_folder in the rule 'x': 1; true or false"),
            ([{'match': 'x', 'readme': 'no'}],
             "bad readme in the rule 'x': 'no'; true or false"),
            ([{'match': 'x', 'show': 'x', 'held_titles': 'held'}],
             "bad held_titles in the rule 'x': 'held'; true or false"),
            ([{'match': 'x', 'show': 'x', 'held_titles': 1}],
             "bad held_titles in the rule 'x': 1; true or false"),
            ([{'match': 'good'}, {'match': 'x', 'pad': 2.0}],
             "bad pad in the rule 'x': 2.0; an integer"),
            ([{'match': 'x', 'show': 5, 'pattern': 5}],
             "bad pattern in the rule 'x': 5; a regular expression"),
            ([{'match': '(', 'show': 5}],
             ("bad match in the rule '(': missing ), unterminated subpattern "
              'at position 0')),
            ([{'match': f'a{{{"9" * 20}}}'}],
             (f"bad match in the rule 'a{{{'9' * 20}}}': the repetition "
              'number is too large; write a smaller number')),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on a bad rule table', tables=tables
            ):
                t.catalog._tables = {'rule': tables}
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        film = {'film_folder': 's01.film.one', 'show': 'x'}
        for table, message in (
            ({'series': TYPED},
             (f'retired key series in the rule {SHOWN}: use collection = '
              f'{SHOWN}')),
            ({TYPED: 1}, f'unknown rule key: {SHOWN}'),
            ({'extra': TYPED},
             f'bad extra in the rule {SHOWN}: {SHOWN}; true or false'),
            ({'ruling': TYPED},
             (f'bad ruling: {SHOWN}; rule {SHOWN}; a text of a-z, 0-9, dot '
              'and hyphen, with a-z or 0-9 first')),
            ({'ruling': 'none'}, f"unknown ruling: 'none'; rule {SHOWN}"),
            ({'action': TYPED},
             (f'unknown action: {SHOWN}; rule {SHOWN}; one of delete, keep, '
              'or remove')),
            ({'rest': TYPED},
             f'unknown rest: {SHOWN}; rule {SHOWN}; one of remove'),
            ({'role': TYPED},
             (f'unknown role: {SHOWN}; rule {SHOWN}; one of commentary, '
              'forced, sdh, singalong, or singalong.sdh')),
            ({'encoding': TYPED},
             (f'unknown encoding: {SHOWN}; rule {SHOWN}; one of cp1252, or '
              'cp437')),
            ({'label': TYPED},
             (f'bad label: {SHOWN}; rule {SHOWN}; a text of words of a-z and '
              '0-9, with one dot between words')),
            ({'movie': TYPED},
             f'bad movie in the rule {SHOWN}: {SHOWN}' + name_form),
            ({'collection': TYPED},
             f'bad collection in the rule {SHOWN}: {SHOWN}' + collection_form),
            ({'collection': 'extras'},
             (f"bad collection in the rule {SHOWN}: 'extras'; give the "
              'collection another name')),
            ({'movie': 'extras', 'collection': 'saga'},
             (f"bad movie in the rule {SHOWN}: 'extras'; give the movie "
              'another name')),
            ({'collection': 'saga'},
             f'collection without movie in the rule {SHOWN}'),
            ({'episode_digits': TYPED},
             (f'bad episode_digits in the rule {SHOWN}: {SHOWN}; a whole '
              'number from 2 to 4')),
            ({'episode_digits': 3},
             f'episode_digits without show in the rule {SHOWN}'),
            ({'readme': True},
             (f'readme without show, movie or other in the rule {SHOWN}; '
              'give the rule the folder of the README.md')),
            ({'film_folder': TYPED},
             f'bad film_folder in the rule {SHOWN}: {SHOWN}' + folder_form),
            ({'film_folder': 's01.film.one'},
             f'film_folder without show in the rule {SHOWN}'),
            (film, f'film_folder without season 0 in the rule {SHOWN}'),
            ({**film, 'season': 0, 'extra': True},
             f'film_folder with extra in the rule {SHOWN}'),
            ({'tmdb': TYPED},
             (f'bad tmdb in the rule {SHOWN}: {SHOWN}; a whole number from 1 '
              'to 999999999')),
            ({'tmdb': 7}, f'tmdb without show or movie in the rule {SHOWN}'),
            ({'part': 1}, f'part without movie or show in the rule {SHOWN}'),
            ({**film, 'season': 0, 'tmdb': 7},
             f'tmdb with film_folder in the rule {SHOWN}'),
            ({'held_titles': True},
             (f'held_titles without show in the rule {SHOWN}: only the rule '
              'of a show takes the key; take it out of the rule')),
            ({'kept_entries': TYPED},
             (f'bad kept_entries in the rule {SHOWN}: {SHOWN}; a list of '
              'entry keys')),
            ({'pad': TYPED},
             f'bad pad in the rule {SHOWN}: {SHOWN}; an integer'),
            ({'season': 10000},
             f'bad season in the rule {SHOWN}: 10000' + number_form),
            ({'episode': 0, 'episode_offset': -1},
             ('bad sum of episode and episode_offset in the rule '
              f'{SHOWN}: 0 and -1' + sum_form)),
            ({'show': TYPED},
             f'bad show in the rule {SHOWN}: {SHOWN}' + show_form),
            ({'other': f'/{TYPED}'},
             (f"bad other in the rule {SHOWN}: '/{SHOWN[1:]}"
              + other_form)),
        ):  # fmt: skip
            with t.subTest('quotes a typed text', table=table):
                t.catalog._tables = {'rule': [{'match': TYPED, **table}]}
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        film = {'match': TYPED, 'movie': 'film', 'collection': 'saga'}
        for tables, message in (
            ([{'match': TYPED, 'movie': 'saga'}, film],
             (f"collection is the movie of the rule {SHOWN}: 'saga'; give "
              'the collection another name')),
            ([film, {**film, 'order': '010.0'}],
             ("films with and without an order in the collection 'saga', "
              f'such as in the rules {SHOWN} and {SHOWN}; give each film an '
              'order, or none')),
        ):  # fmt: skip
            with t.subTest('quotes the match of each rule', tables=tables):
                t.catalog._tables = {'rule': tables}
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

        with t.subTest('reads a false action and an empty tag'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'action': False, 'role': []}]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(len(ret), 1)

        for value in ('latin1', 'CP437', '', 437):
            with t.subTest(
                'raises ValueError on another encoding', value=value
            ):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'encoding': value}]
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(
                    str(caught.exception),
                    f"unknown encoding: {value!r}; rule 'x'; one of cp1252, or "
                    'cp437',
                )

        for value in ('cp437', 'cp1252'):
            with t.subTest('reads the encoding of a rule', value=value):
                t.catalog._tables = {
                    'rule': [{'match': 'x', 'encoding': value}]
                }
                t.catalog.__dict__.pop('_rules', None)

                [ret] = t.catalog._rules

                t.assertEqual(ret.encoding, value)

        with t.subTest('reads readme on a rule with an action'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'readme': True, 'action': 'remove'}]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(
                list(map(plain, ret)),
                [Rule(match='x', readme=True, action='remove')],
            )

        with t.subTest('reads false in each truth-value key'):
            t.catalog._tables = {
                'rule': [
                    {
                        'match': 'x',
                        'extra': False,
                        'tagless': False,
                        'subtitle_folder': False,
                        'readme': False,
                    }
                ]
            }
            t.catalog.__dict__.pop('_rules', None)

            ret = t.catalog._rules

            t.assertEqual(list(map(plain, ret)), [Rule(match='x')])

        collection = {'match': 'y', 'movie': 'film', 'collection': 'saga'}
        for title, table, message in (
            (
                'raises ValueError on a collection that is a movie',
                {'match': 'x', 'movie': 'saga'},
                (
                    "collection is the movie of the rule 'x': 'saga'; give "
                    'the collection another name'
                ),
            ),
        ):
            for order in ({'order': '010.0'}, {}):
                with t.subTest(title, **order):
                    t.catalog._tables = {'rule': [table, collection | order]}
                    t.catalog.__dict__.pop('_rules', None)

                    with t.assertRaises(ValueError) as caught:
                        t.catalog._rules

                    t.assertEqual(str(caught.exception), message)

        for title, tables in (
            (
                'reads a collection that is the movie of its own film',
                [
                    {
                        'match': 'x',
                        'movie': 'saga',
                        'collection': 'saga',
                        'order': '010.0',
                    }
                ],
            ),
        ):
            with t.subTest(title):
                t.catalog._tables = {'rule': tables}
                t.catalog.__dict__.pop('_rules', None)

                ret = t.catalog._rules

                t.assertEqual(ret[-1].collection, 'saga')

        with t.subTest('raises ValueError on a sort_prefix without orders'):
            t.catalog._tables = {
                'rule': [{'match': 'x', 'movie': 'm', 'collection': 'saga'}]
            }
            t.catalog.collection_tables = {
                'saga': CollectionTable(name='saga', sort_prefix='pre')
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception),
                "collection table 'saga' with sort_prefix and a film without "
                "an order, such as in the rule 'x'; remove sort_prefix, or "
                'give each film an order',
            )

        with t.subTest('raises ValueError on a collection without a rule'):
            t.catalog._tables = {
                'rule': [
                    {
                        'match': 'x',
                        'movie': 'm',
                        'collection': 'x',
                        'order': '010.0',
                    }
                ]
            }
            t.catalog.collection_tables = {
                'x': CollectionTable(name='x'),
                'y': CollectionTable(name='y'),
            }
            t.catalog.__dict__.pop('_rules', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog._rules

            t.assertEqual(
                str(caught.exception), "collection table 'y' without a rule"
            )

        for name, message in (
            ('saga',
             ("collection table 'saga' with sort_prefix and a film without "
              f'an order, such as in the rule {SHOWN}; remove sort_prefix, '
              'or give each film an order')),
            (TYPED, f'collection table {SHOWN} without a rule'),
        ):  # fmt: skip
            with t.subTest('quotes a text of a collection table', name=name):
                t.catalog._tables = {'rule': [film]}
                t.catalog.collection_tables = {
                    name: CollectionTable(name=name, sort_prefix='pre')
                }
                t.catalog.__dict__.pop('_rules', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog._rules

                t.assertEqual(str(caught.exception), message)

    @patch.object(Catalog, 'rulings', new_callable=PropertyMock)
    @patch.object(Catalog, 'collection_tables', new_callable=PropertyMock)
    @patch.object(Catalog, '_rules', new_callable=PropertyMock)
    def test_parse(
        t,
        rules: PropertyMock,
        collection_tables: PropertyMock,
        rulings: PropertyMock,
    ) -> None:
        ret = t.catalog.parse()

        t.assertIsNone(ret)
        rules.assert_called_once_with()
        collection_tables.assert_called_once_with()
        rulings.assert_called_once_with()

    def test_check_tables(t) -> None:
        with t.subTest('passes the 3 arrays of tables'):
            text = '[[rule]]\n[[ruling]]\n[[collection]]\n'
            Catalog(text).check_tables()

        with t.subTest('passes an empty text'):
            Catalog('').check_tables()

        for label, text, expected in (
            (
                'stops at a key above the tables',
                'rest = "remove"\n[[rule]]\n',
                (
                    "unknown top-level key in the catalog: 'rest'; the top "
                    'level takes only [[rule]], [[ruling]] and [[collection]] '
                    'tables'
                ),
            ),
            (
                'cuts a long key',
                f'{"k" * 41} = 1\n',
                (
                    f"unknown top-level key in the catalog: '{'k' * 40}'...; "
                    'the top level takes only [[rule]], [[ruling]] and '
                    '[[collection]] tables'
                ),
            ),
            (
                'stops at a single table',
                '[rule]\n',
                'bad rule: {}; use [[rule]] tables',
            ),
            (
                'stops at a text, and cuts a long one',
                f'ruling = "{"v" * 41}"\n',
                f"bad ruling: '{'v' * 40}'...; use [[ruling]] tables",
            ),
            (
                'stops at an empty array',
                'ruling = []\n',
                'bad ruling: []; use [[ruling]] tables',
            ),
            (
                'stops at an array of numbers',
                'collection = [1]\n',
                'bad collection: [1]; use [[collection]] tables',
            ),
        ):
            with t.subTest(label):
                with t.assertRaises(ValueError) as caught:
                    Catalog(text).check_tables()

                t.assertEqual(str(caught.exception), expected)

    def test_rulings(t) -> None:
        with t.subTest('reads each ruling by its id'):
            ret = t.catalog.rulings
            t.assertEqual(
                ret,
                {
                    'first-case': Ruling(
                        id='first-case',
                        case='The case text.',
                        options=('a: one way', 'b: another way'),
                        recommendation='a',
                    ),
                    'settled-case': Ruling(
                        id='settled-case',
                        case='',
                        options=(),
                        recommendation='',
                        outcome='b, as ruled.',
                    ),
                },
            )

        form = '; a text of a-z, 0-9, dot and hyphen, with a-z or 0-9 first'
        for ruling_id, message in (
            ('\r', "bad ruling id: '\\r'" + form),
            ('\nrmdir\tunlisted-empty\t\t',
             "bad ruling id: '\\nrmdir\\tunlisted-empty\\t\\t'" + form),
            (5, 'bad ruling id: 5' + form),
            ('-case', "bad ruling id: '-case'" + form),
            ('', "bad ruling id: ''" + form),
            (TYPED, f'bad ruling id: {SHOWN}' + form),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on an id of another form', id=ruling_id
            ):
                t.catalog._tables = {'ruling': [{'id': ruling_id}]}
                t.catalog.__dict__.pop('rulings', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog.rulings

                t.assertEqual(str(caught.exception), message)

        for key, value, message in (
            ('options', 5,
             "bad options in the ruling 'r1': 5; a list of texts"),
            ('options', 'a',
             "bad options in the ruling 'r1': 'a'; a list of texts"),
            ('options', ['a', 5],
             "bad options in the ruling 'r1': ['a', 5]; a list of texts"),
            ('outcome', 5, "bad outcome in the ruling 'r1': 5; a text"),
            ('outcome', False,
             "bad outcome in the ruling 'r1': False; a text"),
        ):  # fmt: skip
            with t.subTest(
                'raises ValueError on a value of another type',
                key=key,
                value=value,
            ):
                t.catalog._tables = {'ruling': [{'id': 'r1', key: value}]}
                t.catalog.__dict__.pop('rulings', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog.rulings

                t.assertEqual(str(caught.exception), message)

        with t.subTest('raises ValueError on a ruling table without id'):
            t.catalog._tables = {
                'ruling': [{'id': 'first-case'}, {'case': 'no id'}]
            }
            t.catalog.__dict__.pop('rulings', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog.rulings

            t.assertEqual(str(caught.exception), 'ruling table 2 without id')

        with t.subTest('raises ValueError on a single [ruling] table'):
            t.catalog._tables = {'ruling': {'id': 'first-case'}}
            t.catalog.__dict__.pop('rulings', None)

            with t.assertRaises(ValueError) as caught:
                t.catalog.rulings

            t.assertEqual(
                str(caught.exception),
                "bad ruling: {'id': 'first-case'}; use [[ruling]] tables",
            )

        with t.subTest('passes on the error of a ruling that is not a table'):
            t.catalog._tables = {'ruling': ['first-case']}
            t.catalog.__dict__.pop('rulings', None)

            with t.assertRaises(TypeError):
                t.catalog.rulings

    def test_collection_tables(t) -> None:
        with t.subTest('holds no table when the catalog holds none'):
            ret = t.catalog.collection_tables
            t.assertEqual(ret, {})

        with t.subTest('reads each table by its name, with its defaults'):
            t.catalog._tables = {
                'collection': [
                    {'name': 'x', 'set': 'set one', 'sort_prefix': 'pre'},
                    {'name': 'y'},
                ]
            }
            t.catalog.__dict__.pop('collection_tables', None)

            ret = t.catalog.collection_tables

            t.assertEqual(
                ret,
                {
                    'x': CollectionTable(
                        name='x', set='set one', sort_prefix='pre'
                    ),
                    'y': CollectionTable(name='y', set='', sort_prefix=''),
                },
            )

        for tables, message in (
            ([{'name': 'x'}, {'set': 'set one'}],
             'collection table 2 without a name'),
            ([1], 'collection table 1 without a name'),
            ([{'name': ''}], 'collection table 1 without a name'),
            ([{'name': ['x']}], 'collection table 1 without a name'),
            ([{'name': 'x', 'colour': 'red'}],
             "unknown key in the collection table 'x': 'colour'"),
            ([{'name': 'x', 'set': 3}],
             "bad set in the collection table 'x': 3"),
            ([{'name': 'x', 'set': 0}],
             "bad set in the collection table 'x': 0"),
            ([{'name': 'x', 'set': False}],
             "bad set in the collection table 'x': False"),
            ([{'name': 'x', 'set': ''}],
             "bad set in the collection table 'x': ''"),
            ([{'name': 'x', 'set': ' '}],
             "bad set in the collection table 'x': ' '"),
            ([{'name': 'x', 'set': ['a']}],
             "bad set in the collection table 'x': ['a']"),
            ([{'name': 'x', 'sort_prefix': ''}],
             "bad sort_prefix in the collection table 'x': ''"),
            ([{'name': 'x', 'sort_prefix': '\t\n'}],
             "bad sort_prefix in the collection table 'x': '\\t\\n'"),
            ([{'name': 'x', 'sort_prefix': {'a': 1}}],
             "bad sort_prefix in the collection table 'x': {'a': 1}"),
            ([{'name': 'x'}, {'name': 'x'}], "collection table 'x' twice"),
            ([{'name': TYPED}, {'name': TYPED}],
             f'collection table {SHOWN} twice'),
            ([{'name': TYPED, TYPED: 'red'}],
             f'unknown key in the collection table {SHOWN}: {SHOWN}'),
            ([{'name': TYPED, 'set': ''}],
             f"bad set in the collection table {SHOWN}: ''"),
            (5, 'bad collection: 5; use [[collection]] tables'),
        ):  # fmt: skip
            with t.subTest('raises ValueError on a bad table', tables=tables):
                t.catalog._tables = {'collection': tables}
                t.catalog.__dict__.pop('collection_tables', None)

                with t.assertRaises(ValueError) as caught:
                    t.catalog.collection_tables

                t.assertEqual(str(caught.exception), message)

    def test_collections(t) -> None:
        rules = [
            Rule(re.compile('^a/'), movie='m', collection='x'),
            Rule(re.compile('^b/'), movie='n', collection='x'),
            Rule(re.compile('^c/'), movie='o', collection='y'),
            Rule(re.compile('^d/'), show='s'),
        ]
        t.catalog._rules = rules

        ret = t.catalog.collections

        t.assertEqual(ret, {'x': rules[0], 'y': rules[2]})

    def test__array_of_tables(t) -> None:
        for value, expected in (
            ([sentinel.table], [sentinel.table]),
            ('', []),
            ({}, []),
        ):
            with t.subTest('returns the tables', value=value):
                t.catalog._tables = {'key': value}
                ret = t.catalog._array_of_tables('key')
                t.assertEqual(ret, expected)

        with t.subTest('returns no tables without the key'):
            t.catalog._tables = {}
            ret = t.catalog._array_of_tables('key')
            t.assertEqual(ret, [])

        for value, message in (
            ('x', "bad key: 'x'; use [[key]] tables"),
            (TYPED, f'bad key: {SHOWN}; use [[key]] tables'),
            ({'match': 'x'}, "bad key: {'match': 'x'}; use [[key]] tables"),
            (5, 'bad key: 5; use [[key]] tables'),
        ):
            with t.subTest('raises ValueError on another value', value=value):
                t.catalog._tables = {'key': value}

                with t.assertRaises(ValueError) as caught:
                    t.catalog._array_of_tables('key')

                t.assertEqual(str(caught.exception), message)

    def test__tables(t) -> None:
        t.catalog._parsed = {'pad': 1}

        with t.subTest('returns the parsed text'):
            t.catalog._long_key = None

            ret = t.catalog._tables

            t.assertIs(ret, t.catalog._parsed)

        with t.subTest('raises ValueError on a number of over 4300 digits'):
            t.catalog.__dict__.pop('_tables', None)
            t.catalog._long_key = 'pad'

            with t.assertRaises(ValueError) as caught:
                t.catalog._tables

            t.assertEqual(
                str(caught.exception),
                "number of over 4300 digits in the key 'pad'; write a shorter "
                'number',
            )

        with t.subTest('quotes the key of the number'):
            t.catalog.__dict__.pop('_tables', None)
            t.catalog._long_key = TYPED

            with t.assertRaises(ValueError) as caught:
                t.catalog._tables

            t.assertEqual(
                str(caught.exception),
                f'number of over 4300 digits in the key {SHOWN}; write a '
                'shorter number',
            )

    @patch('video_library.catalog._long_number_key', autospec=True)
    def test__long_key(t, _long_number_key: Mock) -> None:
        t.catalog._parsed = {'pad': 1}

        ret = t.catalog._long_key

        t.assertEqual(ret, _long_number_key.return_value)
        _long_number_key.assert_called_once_with(t.catalog._parsed)

        with t.subTest('raises ValueError on too many levels'):
            t.catalog.__dict__.pop('_long_key', None)
            _long_number_key.side_effect = RecursionError

            with t.assertRaises(ValueError) as caught:
                t.catalog._long_key

            t.assertEqual(
                str(caught.exception),
                'arrays or tables nested too deep in the catalog; write fewer '
                'levels',
            )

    def test__parsed(t) -> None:
        least = 10**4300
        for name, text, expected in (
            ('a decimal number', f'pad = {"9" * 4301}', {'pad': least}),
            ('a negative number', f'pad = -{"9" * 4301}', {'pad': least}),
            ('digit groups', f'pad = {"9_" * 4300}9', {'pad': least}),
            ('4300 digits', f'pad = {"9" * 4300}', {'pad': least - 1}),
            ('a text of digits', f"a = '{'9' * 4301}'", {'a': '9' * 4301}),
            (
                'a long fraction before a long number',
                f'a = 0.{"9" * 4301}\npad = {"9" * 4301}',
                {'a': 1.0, 'pad': least},
            ),
            (
                'a long number with a fraction before a long number',
                f'a = {"9" * 4301}.5\npad = {"9" * 4301}',
                {'a': inf, 'pad': least},
            ),
        ):
            with t.subTest(f'reads {name}'):
                t.catalog.__dict__.pop('_parsed', None)
                t.catalog._text = text

                ret = t.catalog._parsed

                t.assertEqual(ret, expected)

        with t.subTest('raises TOMLDecodeError on a text that is not TOML'):
            t.catalog.__dict__.pop('_parsed', None)
            t.catalog._text = 'season ='

            with t.assertRaises(TOMLDecodeError):
                t.catalog._parsed


class IsRulingIdTests(TestCase):
    """Unit tests for video_library.catalog._is_ruling_id."""

    def test_accepts_a_text_of_the_form(t) -> None:
        for value in (
            'case',
            'copies-show.one.s01e01',
            'subtitles-film.2001',
            '0',
        ):
            with t.subTest(value=value):
                ret = _is_ruling_id(value)
                t.assertIs(ret, True)

    def test_refuses_a_text_of_another_form(t) -> None:
        for value in (
            '',
            'Case',
            'a case',
            'a_case',
            '-case',
            '.case',
            'case\n',
            '\r',
            'é',
        ):
            with t.subTest(value=value):
                ret = _is_ruling_id(value)
                t.assertIs(ret, False)

    def test_refuses_a_value_that_is_not_text(t) -> None:
        for value in (0, 5, 1.5, True, None):
            with t.subTest(value=value):
                ret = _is_ruling_id(value)
                t.assertIs(ret, False)


class LongNumberKeyTests(TestCase):
    """Unit tests for video_library.catalog._long_number_key."""

    def test__long_number_key(t) -> None:
        least = 10**4300
        for name, table, key in (
            ('a number', {'a': 1, 'b': least}, 'b'),
            ('a negative number', {'a': -least}, 'a'),
            ('a number in an array', {'a': [1, least]}, 'a'),
            ('a number in a table', {'a': [{'b': 'x', 'c': least}]}, 'c'),
            ('a number of 4300 digits', {'a': least - 1}, None),
            ('no number', {'a': 'x', 'b': []}, None),
        ):
            with t.subTest(name):
                ret = _long_number_key(table)
                t.assertEqual(ret, key)


class Label3dProblemTests(TestCase):
    """Unit tests for video_library.catalog._label_3d_problem."""

    def test__label_3d_problem(t) -> None:
        without = (
            "3D label without a layout word in the rule 'x': write 3d.hsbs, "
            '3d.htab, 3d.sbs, or 3d.tab'
        )
        after = (
            "3D label with a word after the layout word in the rule 'x': "
            "'3d.hsbs.tab'"
        )
        old = "3D label in the old order in the rule 'x': "
        for name, label, expected in (
            ('no 3D part', 'ja', ''),
            ('a 3D part', 'ja.3d.hsbs', ''),
            ('the old order', 'hsbs.3d', old + "'hsbs.3d'; write '3d.hsbs'"),
            ('the old order after another word', 'ja.hsbs.3d',
             old + "'ja.hsbs.3d'; write 'ja.3d.hsbs'"),
            ('3d alone', '3d', without),
            ('a word outside the list', '3d.en', without),
            ('3d twice', '3d.3d', without),
            ('a word outside the list before 3d', 'en.3d', without),
            ('two words outside the list before 3d', 'ja.en.3d', without),
            ('a word after the layout word', '3d.hsbs.tab', after),
        ):  # fmt: skip
            with t.subTest(name):
                ret = _label_3d_problem(label, 'x', None)
                t.assertEqual(ret, expected)

        for label, expected in (
            ('hsbs.3d',
             (f"3D label in the old order in the rule {SHOWN}: 'hsbs.3d'; "
              "write '3d.hsbs'")),
            ('3d',
             (f'3D label without a layout word in the rule {SHOWN}: write '
              '3d.hsbs, 3d.htab, 3d.sbs, or 3d.tab')),
            ('3d.hsbs.tab',
             ('3D label with a word after the layout word in the rule '
              f"{SHOWN}: '3d.hsbs.tab'")),
        ):  # fmt: skip
            with t.subTest('quotes the match of the rule', label=label):
                ret = _label_3d_problem(label, TYPED, None)
                t.assertEqual(ret, expected)

        with t.subTest('the old order on a keep rule'):
            ret = _label_3d_problem('hsbs.3d', 'x', 'keep')
            t.assertEqual(ret, '')


class IsChoiceTests(TestCase):
    """Unit tests for video_library.catalog._is_choice."""

    def test_accepts_a_text_of_the_choices(t) -> None:
        ret = _is_choice('choice', frozenset(('choice',)))
        t.assertIs(ret, True)

    def test_refuses_another_text(t) -> None:
        ret = _is_choice('other', frozenset(('choice',)))
        t.assertIs(ret, False)

    def test_refuses_a_value_that_is_not_text(t) -> None:
        for value in (['choice'], {'choice': 1}, 5, True):
            with t.subTest(value=value):
                ret = _is_choice(value, frozenset(('choice',)))
                t.assertIs(ret, False)


class ChoicesTests(TestCase):
    """Unit tests for video_library.catalog._choices."""

    def test_joins_the_choices_in_sorted_order(t) -> None:
        ret = _choices(frozenset(('b', 'c', 'a')))
        t.assertEqual(ret, 'a, b, or c')

    def test_gives_one_choice_alone(t) -> None:
        ret = _choices(frozenset(('a',)))
        t.assertEqual(ret, 'a')


class ExpressionTests(TestCase):
    """Unit tests for video_library.catalog._expression."""

    def test_compiles_a_text(t) -> None:
        ret = _expression('^x', 'pattern', 'rule')
        t.assertEqual(ret, re.compile('^x'))

    def test_raises_on_a_bad_value(t) -> None:
        for value, message in (
            ('(x',
             ("bad pattern in the rule 'rule': missing ), unterminated "
              'subpattern at position 0')),
            (False,
             "bad pattern in the rule 'rule': False; a regular expression"),
            (5, "bad pattern in the rule 'rule': 5; a regular expression"),
        ):  # fmt: skip
            with t.subTest(value=value):
                with t.assertRaises(ValueError) as caught:
                    _expression(value, 'pattern', 'rule')
                t.assertEqual(str(caught.exception), message)

        for value, message in (
            ('(',
             (f'bad pattern in the rule {SHOWN}: missing ), unterminated '
              'subpattern at position 0')),
            (5, f'bad pattern in the rule {SHOWN}: 5; a regular expression'),
        ):  # fmt: skip
            with t.subTest('quotes the match of the rule', value=value):
                with t.assertRaises(ValueError) as caught:
                    _expression(value, 'pattern', TYPED)
                t.assertEqual(str(caught.exception), message)

        with t.subTest('groups nested too deep'):
            with t.assertRaises(ValueError) as caught:
                _expression('(' * 3000 + ')' * 3000, 'pattern', 'rule')
            t.assertRegex(
                str(caught.exception),
                "^bad pattern in the rule 'rule': maximum recursion depth",
            )
