"""The catalog: what each release on the drive is, and the open cases.

The catalog is a TOML text. Each `[[rule]]` table matches old paths by
a regular expression, and the first matching rule decides a file. Each
`[[ruling]]` table holds one case that the plan cannot settle alone.
Each `[[collection]]` table holds the Kodi values of one collection.
"""

import re
import tomllib
from collections.abc import Collection, Sequence
from functools import cached_property
from typing import Any, NamedTuple

from .controls import SHOWN_VALUE, quoted, typed
from .names import NAME, TMDB_IDS

ROLES = frozenset(
    ('forced', 'sdh', 'singalong', 'singalong.sdh', 'commentary')
)
REGIONS = frozenset(
    ('spain', 'latam', 'portugal', 'brazil', 'simplified', 'traditional')
)
LANGUAGES = {
    'en': 'en', 'eng': 'en', 'english': 'en',
    'es': 'es', 'spa': 'es', 'spanish': 'es',
    'ja': 'ja', 'jpn': 'ja', 'japanese': 'ja',
    'fr': 'fr', 'fre': 'fr', 'french': 'fr',
    'de': 'de', 'ger': 'de', 'german': 'de',
}  # fmt: skip
# The rule keys that take a value from a fixed set.
TAG_CHOICES = {
    'role': ROLES,
    'region': REGIONS,
}
# The codec of each code page that the rule key `encoding` names.
ENCODINGS = {'cp437': 'cp437', 'cp1252': 'cp1252'}
EXPRESSION_KEYS = ('match', 'pattern')
# The form of a language code in a subtitle name that `check` accepts. A code
# that is also a role, `sdh`, reads as the role.
LANGUAGE_CODE = '[a-z]{2,3}'
RULE_ACTIONS = frozenset(('remove', 'delete', 'keep'))
REST_ACTIONS = frozenset(('remove',))
LABEL = re.compile('[a-z0-9]+(?:[.][a-z0-9]+)*')
# The form that `LABEL` matches, in the words of a stop line.
_LABEL_FORM = 'a text of words of a-z and 0-9, with one dot between words'
# The form that `NAME` matches, in the words of a stop line.
_NAME_FORM = (
    'a text of words of a-z and 0-9, with one dot or hyphen between words'
)
# The numbers that the files of a film or an episode in parts can take.
_PARTS = range(1, 10)
# The layout words of a 3D label, in the order of the stop line that lists
# them. The 3D part of a label is the word `3d` and one layout word.
LAYOUT_WORDS = ('hsbs', 'htab', 'sbs', 'tab')
# A layout word of a file name, in words joined by dots: a half word, then
# the kind of the layout.
LAYOUT = r'(h(?:alf)?\.?)?(sbs|tab|ou)(?![^.])'
# The over-under words, which the 3D part of a rule label cannot take. A
# 3D label in the old order `<word>.3d` takes one of them in the place of
# a layout word, such as `ou.3d`, so that a library name with such a
# label stays a 3D label.
OVER_UNDER_WORDS = ('hou', 'ou')
# A label that ends in its 3D part, with the dot that joins it to a stem.
# The 3D part stands in the order `3d.<layout>` or in the old order
# `<layout>.3d`. Group 1 holds the words before the 3D part, with their
# dot. Group 2 holds a 3D part in the order `3d.<layout>`, and it is None
# for the old order.
LABEL_3D_PART = re.compile(
    rf'((?:\.[^.]+)*)\.(?:(3d\.(?:{"|".join(LAYOUT_WORDS)}))'
    rf'|(?:{"|".join(LAYOUT_WORDS)})\.3d)'
)
# A ruling id ends a row of plan.tsv, so its form keeps out each space and
# control character.
RULING_ID = re.compile('[a-z0-9][a-z0-9.-]*')
# The form that `RULING_ID` matches, in the words of a stop line.
_RULING_ID_FORM = 'a text of a-z, 0-9, dot and hyphen, with a-z or 0-9 first'
# A fixed width gives each order tag one spelling, and tags sort as text.
ORDER = re.compile('[0-9]{3}[.][0-9]')
# The keys that place a film in a collection, with the form of each value.
FILM_KEYS = {'collection': NAME, 'order': ORDER}
FILM_NEEDS = ('collection', 'movie')
_TABLE_KEYS = ('rule', 'ruling', 'collection')
# The rule keys that give the folder of a README.md, one of which a readme
# rule without action needs.
_README_NEEDS = ('show', 'movie', 'other')
LIBRARY_ROOTS = frozenset(('shows', 'movies'))
ORDER_FORM = '3 digits, a dot and 1 digit, such as 090.0'
# The digit counts that a show rule can give its episode numbers.
EPISODE_DIGITS = range(2, 5)
# The folder of a film of a show: `s`, the 2 digits of the season that the
# film follows, an optional number that orders several films after one
# season, and a library name.
FILM_FOLDER = re.compile(rf's[0-9]{{2}}[.](?:[0-9]+[.])?(?:{NAME.pattern})')
# The form that `FILM_FOLDER` matches, in the words of a stop line.
_FILM_FOLDER_FORM = (
    's<NN>.<name> or s<NN>.<k>.<name>, with 2 digits for NN, 1 or more '
    f'digits for k, and for name {_NAME_FORM}'
)
# The rule keys that the placement step reads as a text or as a whole
# number, with the type of each value.
VALUE_TYPES = {
    'show': str,
    'other': str,
    'title': str,
    'name': str,
    'language': str,
    'regular_seasons': int,
    'season': int,
    'episode': int,
    'episode_count': int,
    'episode_offset': int,
    'pad': int,
}
# The range of each number key that shapes a new name. An episode number
# has at most 4 digits (`EPISODE_DIGITS`). A negative offset lowers a number.
_NUMBER_RANGES = {
    'season': range(10000),
    'episode': range(10000),
    'episode_count': range(1, 10000),
    'episode_offset': range(-9999, 10000),
    'pad': range(10000),
}
# The least number of over 4300 digits, which Python does not convert to or
# from a decimal text.
_LONG_NUMBER = 10**4300
# A decimal number of over 4300 digits in a TOML text.
_LONG_DECIMAL = re.compile(r'(?<![\w.])[+-]?[0-9](?:_?[0-9]){4300,}(?![\w.])')
# The words of each type of `VALUE_TYPES` in a stop line.
_TYPE_FORMS = {str: 'a text', int: 'an integer'}
# The rule keys that take a truth value.
_TRUTH_KEYS = (
    'extra', 'tagless', 'subtitle_folder', 'readme', 'held_titles',
)  # fmt: skip


class Rule(NamedTuple):
    match: re.Pattern[str]
    show: str = ''
    regular_seasons: int | None = None
    episode_digits: int | None = None
    movie: str = ''
    label: str = ''
    part: int | None = None
    collection: str = ''
    order: str = ''
    other: str = ''
    action: str = ''
    rest: str = ''
    season: int | None = None
    episode: int | None = None
    episode_count: int | None = None
    episode_offset: int = 0
    title: str | None = None
    pattern: re.Pattern[str] | None = None
    extra: bool = False
    name: str = ''
    pad: int = 0
    language: str = ''
    tagless: bool = False
    role: str | None = None
    region: str = ''
    subtitle_folder: bool = False
    source: str | None = None
    group: str | None = None
    edition: str | None = None
    readme: bool = False
    encoding: str = ''
    kept_entries: Sequence[str] = ()
    ruling: str = ''
    film_folder: str = ''
    tmdb: int | None = None
    held_titles: bool | None = None


class Ruling(NamedTuple):
    id: str
    case: str
    options: tuple[str, ...]
    recommendation: str
    outcome: str = ''


class CollectionTable(NamedTuple):
    name: str
    set: str = ''
    sort_prefix: str = ''


class Catalog:
    """The rules and the rulings of one drive."""

    def __init__(self, text: str) -> None:
        self._text = text

    def rule(self, path: str) -> Rule | None:
        """Return the first rule whose match fits `path`, or None."""
        fitting = (rule for rule in self._rules if rule.match.search(path))
        return next(fitting, None)

    @cached_property
    def _rules(self) -> list[Rule]:
        """The rules, in catalog order.

        Raises
        ------
        ValueError
            The key rule holds a value other than an array of tables.
            A rule table is not a table, or holds no match.
            A rule holds a match or a pattern that is not a text or not a
            regular expression.
            A rule holds an unknown key or names an unknown ruling.
            A rule names a ruling that `RULING_ID` does not match in full.
            A rule names an unknown action.
            A rule names an unknown role, or a tagless rule names a role.
            A rule names an unknown region, or a tagless rule names a region.
            A rule names an encoding that is no key of `ENCODINGS`.
            A rule holds a label that is not one word or more of lower-case
            ASCII letters and digits, joined by single dots.
            A rule without the action keep holds a 3D label in the old
            order `<layout>.3d`.
            A rule holds a movie that is not a library name.
            A rule holds a part that is not a whole number from 1 to 9, a
            part without a movie or a show, or a part with a label or with
            extra.
            A rule holds the retired key series.
            A rule holds a collection that is not a library name or that
            is `shows` or `movies`, or an order that is not 3 digits, a
            dot and 1 digit.
            A rule holds a collection without a movie, and it is not an
            extra of the collection: `extra = true` without an order, a
            show, an action or `other`.
            A rule holds an order without a collection or a movie.
            A rule holds the collection `extras`, or a collection that is
            the movie of a rule without a collection.
            A rule holds the movie `extras` with a collection and without
            an order.
            The rules of one collection hold an order in one rule and none
            in another.
            A rule holds an episode_digits that is not a whole number from
            2 to 4, or an episode_digits without a show.
            A rule without action holds readme without show, movie or
            other.
            A rule holds a film_folder that `FILM_FOLDER` does not match in
            full, or a film_folder without a show, without season 0, or
            with extra.
            A rule holds a tmdb that is not a whole number from 1 to
            999999999, a tmdb without a show or a movie, or a tmdb with a
            film_folder.
            A rule holds a held_titles without a show or with a movie.
            A rule holds a key of `VALUE_TYPES` with a value of another
            type, also a false value, or a boolean in place of an
            integer.
            A rule holds a number outside its range in `_NUMBER_RANGES`.
            A rule holds an episode and an episode_offset whose sum is
            outside the range of episode.
            A rule holds a show that is not a library name.
            A rule holds an other that is an absolute path, ends with a
            slash, or has an empty, `.` or `..` part.
            A rule holds a language that is not a code of 2 or 3 lowercase
            letters, or that is a role.
            A rule holds a key of `_TRUTH_KEYS` with a value other than
            true or false.
            A collection table holds a name that no rule holds as its
            collection, or a fault that `collection_tables` names.
            A collection table holds a sort_prefix, and a rule of its
            collection holds no order.
        """
        rules = [
            self._rule(number, table)
            for number, table in enumerate(self._array_of_tables('rule'), 1)
        ]
        film_folders = {
            rule.movie: rule.match.pattern
            for rule in rules
                if rule.movie and not rule.collection
        }  # fmt: skip
        for rule in rules:
            if rule.collection in film_folders:
                raise ValueError(
                    'collection is the movie of the rule '
                    f'{quoted(film_folders[rule.collection])}: '
                    f'{quoted(rule.collection)}; give the collection another '
                    'name'
                )
        plain = {
            rule.collection: rule.match.pattern
            for rule in rules
                if rule.movie and rule.collection and not rule.order
        }  # fmt: skip
        for rule in rules:
            if rule.order and rule.collection in plain:
                raise ValueError(
                    'films with and without an order in the collection '
                    f'{quoted(rule.collection)}, such as in the rules '
                    f'{quoted(rule.match.pattern)} and '
                    f'{quoted(plain[rule.collection])}; give each film an '
                    'order, or none'
                )
        for name in self.collection_tables:
            if not any(rule.collection == name for rule in rules):
                raise ValueError(
                    f'collection table {quoted(name)} without a rule'
                )
            if self.collection_tables[name].sort_prefix and name in plain:
                raise ValueError(
                    f'collection table {quoted(name)} with sort_prefix and a '
                    'film without an order, such as in the rule '
                    f'{quoted(plain[name])}; remove sort_prefix, or give each '
                    'film an order'
                )
        return rules

    def parse(self) -> None:
        """Read the rule tables, the collection tables and the ruling tables.

        Raises
        ------
        ValueError
            A rule table, a collection table or a ruling table holds a
            fault, such as a rule table without match or a ruling with a
            bad id.
        """
        self._rules, self.collection_tables, self.rulings  # noqa: B018

    def check_tables(self) -> None:
        """Check that the top level holds only arrays of tables, for a text
        that joins other catalog text: a key above the tables would join
        another table. An array on 1 line, such as `rule = [{}]`, passes.

        Raises
        ------
        ValueError
            The text is not TOML, or it holds a number of over 4300 digits
            or too many nested levels.
            A top-level key is not `rule`, `ruling` or `collection`, or its
            value is not an array of tables.
        """
        for key, value in self._tables.items():
            if key not in _TABLE_KEYS:
                raise ValueError(
                    'unknown top-level key in the catalog: '
                    f'{quoted(key, SHOWN_VALUE)}; the top level takes only '
                    '[[rule]], [[ruling]] and [[collection]] tables'
                )
            if not _is_array_of_tables(value):
                raise ValueError(_tables_problem(key, value, SHOWN_VALUE))

    @cached_property
    def rulings(self) -> dict[str, Ruling]:
        """The rulings by id.

        Raises
        ------
        ValueError
            The key `ruling` holds another value than an array of tables.
            A ruling table holds no id, options other than a list of texts,
            or an outcome that is not a text.
            A ruling holds an id that `RULING_ID` does not match in full.
        """
        rulings: list[Ruling] = []
        for number, table in enumerate(self._array_of_tables('ruling'), 1):
            try:
                ruling_id = table['id']
            except KeyError as error:
                raise ValueError(
                    f'ruling table {number} without id'
                ) from error
            options = table.get('options', [])
            if not _is_text_list(options):
                raise ValueError(
                    f'bad options in the ruling {typed(ruling_id)}: '
                    f'{typed(options)}; a list of texts'
                )
            outcome = table.get('outcome', '')
            if not isinstance(outcome, str):
                raise ValueError(  # noqa: TRY004
                    f'bad outcome in the ruling {typed(ruling_id)}: '
                    f'{typed(outcome)}; a text'
                )
            rulings.append(
                Ruling(
                    id=ruling_id,
                    case=table.get('case', ''),
                    options=tuple(options),
                    recommendation=table.get('recommendation', ''),
                    outcome=outcome,
                )
            )
        for ruling in rulings:
            if not _is_ruling_id(ruling.id):
                raise ValueError(
                    f'bad ruling id: {typed(ruling.id)}; {_RULING_ID_FORM}'
                )
        return {ruling.id: ruling for ruling in rulings}

    @cached_property
    def collection_tables(self) -> dict[str, CollectionTable]:
        """The collection tables by collection name.

        Raises
        ------
        ValueError
            The key collection holds a value other than an array of
            tables.
            A collection table does not hold a name of 1 or more
            characters.
            A collection table holds an unknown key.
            A collection table holds a set or a sort_prefix that is not a
            text with a character other than white space.
            Two collection tables hold the same name.
        """
        tables: dict[str, CollectionTable] = {}
        for number, table in enumerate(self._array_of_tables('collection'), 1):
            name = table.get('name') if isinstance(table, dict) else None
            if not (isinstance(name, str) and name):
                raise ValueError(f'collection table {number} without a name')
            for key, value in table.items():
                if key not in CollectionTable._fields:
                    raise ValueError(
                        'unknown key in the collection table '
                        f'{quoted(name)}: {quoted(key)}'
                    )
                if key != 'name' and not (
                    isinstance(value, str) and value.strip()
                ):
                    raise ValueError(
                        f'bad {key} in the collection table {quoted(name)}: '
                        f'{typed(value)}'
                    )
            if name in tables:
                raise ValueError(f'collection table {quoted(name)} twice')
            tables[name] = CollectionTable(**table)
        return tables

    @cached_property
    def collections(self) -> dict[str, Rule]:
        """The first rule of each collection, by the collection."""
        rules: dict[str, Rule] = {}
        for rule in self._rules:
            if rule.collection:
                rules.setdefault(rule.collection, rule)
        return rules

    @cached_property
    def _tables(self) -> dict[str, Any]:
        """The parsed TOML text.

        Raises
        ------
        ValueError
            The text is not TOML, or it holds a number of over 4300 digits
            or too many nested levels (`_long_key`).
        """
        if self._long_key is not None:
            raise ValueError(
                'number of over 4300 digits in the key '
                f'{quoted(self._long_key)}; write a shorter number'
            )
        return self._parsed

    @cached_property
    def _long_key(self) -> str | None:
        """The key of the first number of over 4300 digits, or None.

        Raises
        ------
        ValueError
            The text is not TOML, or its arrays and tables have more levels
            than the parse or the search for the number can follow.
        """
        try:
            return _long_number_key(self._parsed)
        except RecursionError as error:
            raise ValueError(
                'arrays or tables nested too deep in the catalog; write fewer '
                'levels'
            ) from error

    @cached_property
    def _parsed(self) -> dict[str, Any]:
        """The parsed TOML text. `tomllib` does not read a decimal number
        of over 4300 digits, so `_LONG_NUMBER` in hexadecimal form takes the
        place of each one."""
        try:
            return tomllib.loads(self._text)
        except ValueError:
            text = _LONG_DECIMAL.sub(hex(_LONG_NUMBER), self._text)
            return tomllib.loads(text)

    def _array_of_tables(self, key: str) -> list[Any]:
        """Return the tables of the top-level key `key`, or [] without the
        key or with an empty text or table.

        Raises
        ------
        ValueError
            The value is not an array of tables, such as a number or a
            single table.
        """
        value = self._tables.get(key, [])
        if isinstance(value, list):
            return value
        if value in ('', {}):
            return []
        raise ValueError(_tables_problem(key, value))

    def _rule(self, number: int, table: object) -> Rule:
        """Return the rule of one `[[rule]]` table, the table `number` of
        the catalog, counted from 1."""
        if not isinstance(table, dict):
            raise ValueError(f'rule table {number} without match')  # noqa: TRY004
        match = table.get('match', '')
        # The retired key stops before the test of an unknown key, and
        # both stop before the test of match, so that their lines name
        # the fix.
        if 'series' in table:
            raise ValueError(
                f'retired key series in the rule {typed(match)}: '
                f'use collection = {typed(table["series"])}'
            )
        for key in table:
            if key not in Rule._fields:
                raise ValueError(f'unknown rule key: {quoted(key)}')
        if 'match' not in table:
            raise ValueError(f'rule table {number} without match')
        if not isinstance(match, str):
            raise ValueError(  # noqa: TRY004
                f'bad match in the rule table {number}: {typed(match)}; '
                'a regular expression'
            )
        rule = quoted(match)
        # A bad truth value stops before the tests that read the key by its
        # truth, such as the role test of a tagless rule.
        for key in _TRUTH_KEYS:
            value = table.get(key)
            if key in table and type(value) is not bool:
                raise ValueError(
                    f'bad {key} in the rule {rule}: {typed(value)}; '
                    'true or false'
                )
        ruling = table.get('ruling', '')
        if ruling != '' and not _is_ruling_id(ruling):
            raise ValueError(
                f'bad ruling: {typed(ruling)}; rule {rule}; {_RULING_ID_FORM}'
            )
        if ruling and ruling not in self.rulings:
            raise ValueError(f'unknown ruling: {quoted(ruling)}; rule {rule}')
        action = table.get('action')
        if action and not _is_choice(action, RULE_ACTIONS):
            raise ValueError(
                f'unknown action: {typed(action)}; rule {rule}; one of '
                f'{_choices(RULE_ACTIONS)}'
            )
        rest = table.get('rest')
        if rest and not _is_choice(rest, REST_ACTIONS):
            raise ValueError(
                f'unknown rest: {typed(rest)}; rule {rule}; one of '
                f'{_choices(REST_ACTIONS)}'
            )
        for key, allowed in TAG_CHOICES.items():
            value = table.get(key)
            if value and not _is_choice(value, allowed):
                form = (
                    f'a tagless rule takes no {key}'
                    if table.get('tagless')
                    else f'one of {_choices(allowed)}'
                )
                raise ValueError(
                    f'unknown {key}: {typed(value)}; rule {rule}; {form}'
                )
            if value and table.get('tagless'):
                raise ValueError(f'{key} on a tagless rule: {quoted(value)}')
        encoding = table.get('encoding')
        if 'encoding' in table and not _is_choice(encoding, ENCODINGS):
            raise ValueError(
                f'unknown encoding: {typed(encoding)}; rule {rule}; one of '
                f'{_choices(ENCODINGS)}'
            )
        label = table.get('label', '')
        fits = isinstance(label, str) and LABEL.fullmatch(label)
        if label != '' and not fits:
            raise ValueError(
                f'bad label: {typed(label)}; rule {rule}; {_LABEL_FORM}'
            )
        if problem := _label_3d_problem(label, match, action):
            raise ValueError(problem)
        movie = table.get('movie', '')
        fits = isinstance(movie, str) and NAME.fullmatch(movie)
        if movie != '' and not fits:
            raise ValueError(
                f'bad movie in the rule {rule}: {typed(movie)}; {_NAME_FORM}'
            )
        part = table.get('part')
        fits = type(part) is int and part in _PARTS
        if part is not None and not fits:
            raise ValueError(
                f'bad part in the rule {rule}: {typed(part)}; a whole number '
                f'from {_PARTS[0]} to {_PARTS[-1]}'
            )
        if part is not None and not (movie or table.get('show')):
            raise ValueError(f'part without movie or show in the rule {rule}')
        if part is not None and label:
            raise ValueError(
                f'part with label in the rule {rule}: a film or an episode '
                'in parts takes no label; take 1 of the 2 keys out of the '
                'rule'
            )
        if part is not None and table.get('extra'):
            raise ValueError(
                f'part with extra in the rule {rule}: an extra is no part of '
                'the film or the episode; take 1 of the 2 keys out of the '
                'rule'
            )
        film_keys = [key for key in FILM_KEYS if table.get(key, '') != '']
        for key in film_keys:
            value = table[key]
            fits = isinstance(value, str) and FILM_KEYS[key].fullmatch(value)
            if not fits or value in LIBRARY_ROOTS:
                form = (
                    f'an order is {ORDER_FORM}'
                    if key == 'order'
                    else f'{_NAME_FORM}, other than '
                    + ' or '.join(sorted(LIBRARY_ROOTS))
                )
                raise ValueError(
                    f'bad {key} in the rule {rule}: {typed(value)}; {form}'
                )
        if table.get('collection') == 'extras':
            raise ValueError(
                f"bad collection in the rule {rule}: 'extras'; give the "
                'collection another name'
            )
        # A film of a collection without an order takes its movie as the
        # name of its film folder, and `check` reads a folder `extras` there
        # as the extras of a film.
        if movie == 'extras' and film_keys == ['collection']:
            raise ValueError(
                f"bad movie in the rule {rule}: 'extras'; give the movie "
                'another name'
            )
        missing = [key for key in FILM_NEEDS if not table.get(key)]
        collection_extra = (
            film_keys == ['collection']
            and table.get('extra') is True
            and not table.get('show')
            and not table.get('action')
            and not table.get('other')
        )
        if film_keys and missing and not collection_extra:
            raise ValueError(
                f'{film_keys[0]} without {missing[0]} in the rule {rule}'
            )
        digits = table.get('episode_digits')
        fits = isinstance(digits, int) and digits in EPISODE_DIGITS
        if digits is not None and not fits:
            raise ValueError(
                f'bad episode_digits in the rule {rule}: {typed(digits)}; '
                'a whole number from 2 to 4'
            )
        if digits is not None and not table.get('show'):
            raise ValueError(f'episode_digits without show in the rule {rule}')
        if (
            table.get('readme')
            and not table.get('action')
            and not any(map(table.get, _README_NEEDS))
        ):
            raise ValueError(
                'readme without show, movie or other in the rule '
                f'{rule}; give the rule the folder of the README.md'
            )
        folder = table.get('film_folder', '')
        fits = isinstance(folder, str) and FILM_FOLDER.fullmatch(folder)
        if folder != '' and not fits:
            raise ValueError(
                f'bad film_folder in the rule {rule}: {typed(folder)}; '
                f'{_FILM_FOLDER_FORM}'
            )
        if folder and not table.get('show'):
            raise ValueError(f'film_folder without show in the rule {rule}')
        if folder and table.get('season') != 0:
            raise ValueError(
                f'film_folder without season 0 in the rule {rule}'
            )
        if folder and table.get('extra'):
            raise ValueError(f'film_folder with extra in the rule {rule}')
        tmdb = table.get('tmdb')
        fits = type(tmdb) is int and tmdb in TMDB_IDS
        if tmdb is not None and not fits:
            raise ValueError(
                f'bad tmdb in the rule {rule}: {typed(tmdb)}; '
                'a whole number from 1 to 999999999'
            )
        if tmdb is not None and not (table.get('show') or table.get('movie')):
            raise ValueError(f'tmdb without show or movie in the rule {rule}')
        if tmdb is not None and folder:
            raise ValueError(f'tmdb with film_folder in the rule {rule}')
        if 'held_titles' in table and (movie or not table.get('show')):
            fault = 'with movie' if movie else 'without show'
            raise ValueError(
                f'held_titles {fault} in the rule {rule}: only the rule of '
                'a show takes the key; take it out of the rule'
            )
        kept = table.get('kept_entries', [])
        if not _is_text_list(kept):
            raise ValueError(
                f'bad kept_entries in the rule {rule}: {typed(kept)}; '
                'a list of entry keys'
            )
        compiled = {
            key: _expression(table[key], key, match)
            for key in EXPRESSION_KEYS
                if key in table
        }  # fmt: skip
        for key, kind in VALUE_TYPES.items():
            value = table.get(key)
            if key in table and type(value) is not kind:
                raise ValueError(
                    f'bad {key} in the rule {rule}: {typed(value)}; '
                    f'{_TYPE_FORMS[kind]}'
                )
        for key, numbers in _NUMBER_RANGES.items():
            if key in table and table[key] not in numbers:
                raise ValueError(
                    f'bad {key} in the rule {rule}: {table[key]}; '
                    f'a whole number from {numbers[0]} to {numbers[-1]}'
                )
        if 'episode' in table:
            total = table['episode'] + table.get('episode_offset', 0)
            episodes = _NUMBER_RANGES['episode']
            if total not in episodes:
                raise ValueError(
                    'bad sum of episode and episode_offset in the rule '
                    f'{rule}: {table["episode"]} and '
                    f'{table["episode_offset"]}; change episode_offset, so '
                    f'that the sum is from {episodes[0]} to {episodes[-1]}'
                )
        show = table.get('show', '')
        if show and not NAME.fullmatch(show):
            raise ValueError(
                f'bad show in the rule {rule}: {quoted(show)}; give the '
                f'library name, such as show.x: {_NAME_FORM}'
            )
        other = table.get('other', '')
        # `check` refuses each path with one of these parts. The part
        # before a leading / and the part after a closing / are empty.
        if other and {'', '.', '..'} & set(other.split('/')):
            raise ValueError(
                f'bad other in the rule {rule}: {quoted(other)}; write a '
                'relative path, such as other/kit, without a / at its end '
                'and without an empty, . or .. part'
            )
        language = table.get('language', '')
        if language and (
            language in ROLES or not re.fullmatch(LANGUAGE_CODE, language)
        ):
            raise ValueError(
                f'bad language in the rule {rule}: {quoted(language)}; write '
                'a language code of 2 or 3 lowercase letters that is no '
                'role, such as ja'
            )
        return Rule(**(table | compiled))


def _tables_problem(key: str, value: object, cut: int | None = None) -> str:
    """Return the stop line of the top-level key `key` whose `value` is not
    an array of tables, with at most `cut` characters of the value."""
    return f'bad {key}: {typed(value, cut)}; use [[{key}]] tables'


def _long_number_key(value: object, key: str | None = None) -> str | None:
    """Return the key of the first number of over 4300 digits in `value`,
    the value of `key`, or None."""
    if isinstance(value, int):
        return key if abs(value) >= _LONG_NUMBER else None
    if isinstance(value, dict):
        items = list(value.items())
    elif isinstance(value, list):
        items = [(key, item) for item in value]
    else:
        return None
    keys = (_long_number_key(item, name) for name, item in items)
    return next((found for found in keys if found is not None), None)


def _label_3d_problem(label: str, match: str, action: str | None) -> str:
    """Return the stop line of the rule `match` for a bad 3D part of
    `label`, or ''. A 3D part is the word `3d` and one layout word of
    `LAYOUT_WORDS`. A label that ends in its 3D part in the old order
    (`LABEL_3D_PART`) passes only with the action `keep`, because that
    rule states the label of a name that the library holds."""
    words = label.split('.')
    part = LABEL_3D_PART.fullmatch(f'.{label}')
    if part and part[2] is None:
        if action == 'keep':
            return ''
        *lead, layout = (word for word in words if word != '3d')
        right = '.'.join((*lead, '3d', layout))
        return (
            f'3D label in the old order in the rule {quoted(match)}: '
            f'{quoted(label)}; write {quoted(right)}'
        )
    if '3d' not in words:
        return ''
    after = words[words.index('3d') + 1 :]
    if not after or after[0] not in LAYOUT_WORDS:
        *lead, last = (f'3d.{word}' for word in LAYOUT_WORDS)
        return (
            '3D label without a layout word in the rule '
            f'{quoted(match)}: write {", ".join(lead)}, or {last}'
        )
    if len(after) > 1:
        return (
            '3D label with a word after the layout word in the rule '
            f'{quoted(match)}: {quoted(label)}'
        )
    return ''


def _is_array_of_tables(value: object) -> bool:
    """Return whether `value` is a list of 1 or more tables."""
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(table, dict) for table in value)
    )


def _is_text_list(value: object) -> bool:
    """Return whether `value` is a list of 0 or more texts."""
    return isinstance(value, list) and all(
        isinstance(item, str) for item in value
    )


def _is_ruling_id(value: object) -> bool:
    """Return whether `value` is a text that `RULING_ID` matches in full."""
    return isinstance(value, str) and bool(RULING_ID.fullmatch(value))


def _is_choice(value: object, choices: Collection[str]) -> bool:
    """Return whether `value` is a text of `choices`."""
    return isinstance(value, str) and value in choices


def _choices(choices: Collection[str]) -> str:
    """Return `choices` in sorted order, joined by commas, with `or`
    before the last, or the one choice alone."""
    *lead, last = sorted(choices)
    return f'{", ".join(lead)}, or {last}' if lead else last


def _expression(value: object, key: str, match: str) -> re.Pattern[str]:
    """Return `value`, the `key` of the rule `match`, compiled.

    Raises
    ------
    ValueError
        `value` is not a text or not a regular expression, its groups nest
        too deep for Python, or it repeats a part too many times.
    """
    if isinstance(value, str):
        try:
            return re.compile(value)
        except (re.error, RecursionError) as error:
            raise ValueError(
                f'bad {key} in the rule {quoted(match)}: {error}'
            ) from error
        except OverflowError as error:
            raise ValueError(
                f'bad {key} in the rule {quoted(match)}: {error}; write a '
                'smaller number'
            ) from error
    raise ValueError(
        f'bad {key} in the rule {quoted(match)}: {typed(value)}; a regular '
        'expression'
    )
