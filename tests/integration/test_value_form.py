"""The guard on the form of an outside value in the lines of the package."""

import ast
from collections.abc import Iterator
from itertools import pairwise
from unittest import TestCase

from tests.integration.test_wholefile import PACKAGE, name_of

# The 4 rules of the value form (record 0069).
FIRST_FIELD = 'a value in the first field of a question or a note'
ESCAPED = 'a use of escaped outside its owners'
SHOWN = 'a use of shown of wholefile.py'
QUOTES = 'a value after a typed quote sign, or by repr or ascii'
# The modules that own a form of `escaped`.
OWNERS = frozenset(('controls.py', 'records.py', 'report.py'))
# The calls whose value the first field takes: a printed command, a slug and
# a number.
FIRST_FIELD_CALLS = frozenset(('pin_command', 'slug', 'counted', 'len'))
# Not converted yet: the modules that wait for the rules on `escaped`, on
# `shown` and on quote signs. A module leaves the set when it takes the form.
WAITING = frozenset(
    (
        'addition.py', 'apply.py', 'carryover.py', 'check.py',
        'cli.py', 'drive.py', 'files.py', 'film_title.py', 'folder_name.py',
        'info.py', 'journal.py', 'lib.py', 'library.py',
        'names.py', 'nfo.py', 'placement.py', 'reading.py',
        'tidy.py', 'tmdb.py', 'wholefile.py',
    )
)  # fmt: skip
# Not converted yet: the modules that wait for the rule on the first field.
WAITING_FIRST_FIELD = frozenset(
    (
        'check.py', 'cli.py', 'files.py', 'film_title.py', 'identity.py',
        'library.py', 'names.py', 'show_folder.py', 'tidy.py',
    )
)  # fmt: skip
# Each lasting place outside the rules, with its reason.
EXCEPTIONS = {
    ('controls.py', 'quoted', QUOTES): 'It makes the quoted form.',
    ('controls.py', 'typed', QUOTES): (
        'A value that is not a text shows as Python writes it, so that 5 and '
        "'5' differ."
    ),
    ('catalog_text.py', '_toml_char', ESCAPED): (
        'It finds each character that a TOML text takes in the escape form '
        'of TOML.'
    ),
    ('catalog_text.py', 'toml_value', QUOTES): (
        'It writes a TOML text, which a TOML reader reads back.'
    ),
}


class ValueFormTests(TestCase):
    """The guard on the modules of the package video_library. In a first
    field, it takes only literal text as the words of the tool. Its limits:

    - It does not tell a path from a number, so it passes a bare value in a
      stop.
    - It does not follow a value or a text through a name.
    - It does not read a text of `%` or `format`, or the texts that `join`
      puts together.
    - It sees a typed quote sign only directly before a value.
    - It passes a value in the JSON form of `dumps`, and a text that a slice
      cuts without a mark.
    - An entry of `EXCEPTIONS` covers its whole function."""

    def setUp(t) -> None:
        t.found = {
            (path.name, place, rule)
            for path in PACKAGE.rglob('*.py')
                if 'tests' not in path.relative_to(PACKAGE).parts
            for place, rule in broken_rules(ast.parse(path.read_text()))
        }  # fmt: skip

    def test_modules(t) -> None:
        ret = {
            (module, place, rule)
            for module, place, rule in t.found
                if module not in waiting(rule)
                and not (rule == ESCAPED and module in OWNERS)
        }  # fmt: skip
        t.assertEqual(ret, set(EXCEPTIONS))

    def test_waiting(t) -> None:
        for rules, modules in (
            ((FIRST_FIELD,), WAITING_FIRST_FIELD),
            ((ESCAPED, SHOWN, QUOTES), WAITING),
            ((ESCAPED,), OWNERS),
        ):
            with t.subTest(rules=rules):
                ret = {module for module, _, rule in t.found if rule in rules}
                t.assertLessEqual(modules, ret)

    def test_broken_rules(t) -> None:
        for source, rule in (
            ("f'question: {title}: give a name'", FIRST_FIELD),
            ("f'note: {count} files' + tail", FIRST_FIELD),
            ("'note: the folder ' + path + ' stays'", FIRST_FIELD),
            ("f'note: {len(files)} files of {name}\\tx={x}'", FIRST_FIELD),
            ("f'note:{title}'", FIRST_FIELD),
            ("print('question:', title)", FIRST_FIELD),
            ("f'path {escaped(path)}'", ESCAPED),
            ("', '.join(map(escaped, names))", ESCAPED),
            ('controls.escaped(path)', ESCAPED),
            ('from .controls import escaped as shown', ESCAPED),
            ("f'path {shown(path, 200)}'", SHOWN),
            ('wholefile.shown(path)', SHOWN),
            ('from .wholefile import shown', SHOWN),
            ('from .wholefile import shown as cut', SHOWN),
            ("f'bad key: {key!r}'", QUOTES),
            ("f'bad key: {repr(key)}'", QUOTES),
            ("', '.join(map(repr, keys))", QUOTES),
            ("f'bad key: {key!a}'", QUOTES),
            ("f'bad key: {ascii(key)}'", QUOTES),
            ("""f"the title '{title} {year}' of" """, QUOTES),
            ("""f"the title '{title}' of" """, QUOTES),
            ("""f'the title "{title}" of'""", QUOTES),
            ("""f"the title '{title:>4}'" """, QUOTES),
            ('''"the title '" + title + "' of"''', QUOTES),
        ):
            with t.subTest(source, rule=rule):
                tree = ast.parse(f'class A:\n def b(t):\n  {source}')

                ret = set(broken_rules(tree))

                t.assertEqual(ret, {('A.b', rule)})
        for source in (
            "'question: no cache entry: give an id'",
            "f'question: {len(ids)} entries: {pin_command(ids)}'",
            "f'note: {counted(count, name)}'",
            "f'question: the path is taken\\tpath={path}'",
            "f'path {quoted_if_needed(path)} of {quoted(match)}'",
            "f'the note: {name}'",
            'from .controls import escaped',
            "f'path {shown} of {t._shown(path)}'",
            """f"it's {slug(path)}, not {slug(other)}'s" """,
            'first + second',
            "f''",
        ):
            with t.subTest(source, kind='no broken rule'):
                ret = list(broken_rules(ast.parse(source)))

                t.assertEqual(ret, [])


def waiting(rule: str) -> frozenset[str]:
    """Return the modules that wait for `rule`."""
    return WAITING_FIRST_FIELD if rule == FIRST_FIELD else WAITING


def broken_rules(node: ast.AST, place: str = '') -> Iterator[tuple[str, str]]:
    """Yield the class and function path of each broken rule in the syntax
    tree `node`, which lies at `place`, and the rule."""
    for child in ast.iter_child_nodes(node):
        for rule, breaks in (
            (FIRST_FIELD, first_field_holds_a_value),
            (ESCAPED, uses_escaped),
            (SHOWN, uses_shown),
            (QUOTES, quotes_a_value),
        ):
            if breaks(child):
                yield place, rule
        if isinstance(child, ast.ClassDef | ast.FunctionDef):
            yield from broken_rules(child, f'{place}.{child.name}'.strip('.'))
        else:
            yield from broken_rules(child, place)


def first_field_holds_a_value(node: ast.AST) -> bool:
    """Return whether `node` is a text of a question or a note with a value
    before its first tab, apart from a call of `FIRST_FIELD_CALLS`."""
    pieces = pieces_of(node)
    if not pieces or not str(pieces[0]).startswith(('question:', 'note:')):
        return False
    for piece in pieces:
        if isinstance(piece, str):
            if '\t' in piece:
                return False
        elif not (
            isinstance(piece, ast.Call)
            and name_of(piece.func) in FIRST_FIELD_CALLS
        ):
            return True
    return False


def uses_escaped(node: ast.AST) -> bool:
    """Return whether `node` names `escaped`, or imports it under another
    name."""
    if isinstance(node, ast.alias):
        return node.name == 'escaped' and node.asname is not None
    return name_of(node) == 'escaped'


def uses_shown(node: ast.AST) -> bool:
    """Return whether `node` calls `shown`, or imports it."""
    if isinstance(node, ast.alias):
        return node.name == 'shown'
    return isinstance(node, ast.Call) and name_of(node.func) == 'shown'


def quotes_a_value(node: ast.AST) -> bool:
    """Return whether `node` shows a value by `repr` or `ascii`, or
    directly after a typed quote sign."""
    if isinstance(node, ast.FormattedValue):
        return node.conversion in (ord('a'), ord('r'))
    pieces = pieces_of(node)
    return name_of(node) in ('ascii', 'repr') or any(
        isinstance(before, str)
        and not isinstance(value, str)
        and before[-1:] in ("'", '"')
        for before, value in pairwise(pieces)
    )


def pieces_of(node: ast.AST) -> list[str | ast.AST]:
    """Return the fixed texts and the values of a text, or of the arguments
    of a `print`, in their order, or `node` alone."""
    if isinstance(node, ast.Call) and name_of(node.func) == 'print':
        return [piece for text in node.args for piece in pieces_of(text)]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return [piece for value in node.values for piece in pieces_of(value)]
    if isinstance(node, ast.FormattedValue):
        return [node.value]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return pieces_of(node.left) + pieces_of(node.right)
    return [node]
