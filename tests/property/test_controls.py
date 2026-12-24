"""Property tests of the form of an outside value in a line of the tool."""

from ast import literal_eval
from string import ascii_letters, digits
from unittest import TestCase

from hypothesis import example, given
from hypothesis import strategies as st

from video_library.controls import (
    escaped,
    quoted,
    quoted_if_needed,
    typed,
    visible,
)

# The characters of a plain name, stated apart from the pattern of the module.
PLAIN = frozenset(ascii_letters + digits + '_./-')
# Controls, bidirectional controls, zero-width characters, blanks, selectors
# and a surrogate, which no form shows as they are.
HIDDEN = (
    '\t\n\r\x00\x0b\x1b\x7f\x85\xa0\u061c\u200b\u200d\u200e\u2028\u2029\u202e'
    '\u2066\u2069\u2800\u3000\ufe0f\ufeff\udcff\U000e0041\U000e0100'
)
# Quote signs, a backslash, the letters of an escape form, separators, and the
# hidden characters.
SPECIAL = '\'"\\xu0129abnrt-;,= ' + HIDDEN
TEXTS = st.text(
    st.sampled_from(SPECIAL)
    | st.sampled_from('é\u0301ñßжあ漢\U0001f600')
    | st.sampled_from(sorted(PLAIN))
    | st.characters()
)
PLAIN_TEXTS = st.text(st.sampled_from(sorted(PLAIN)))
# A text that 1 character keeps from a plain name.
NEAR_PLAIN = st.builds(
    '{}{}{}'.format, PLAIN_TEXTS, st.sampled_from(SPECIAL), PLAIN_TEXTS
)
NAMES = TEXTS | PLAIN_TEXTS | NEAR_PLAIN
CUTS = st.integers(0, 8)
# Values of a JSON file: texts, other scalars, and lists and objects of them.
SCALARS = st.none() | st.booleans() | st.integers() | st.floats() | TEXTS
VALUES = (
    SCALARS
    | st.lists(SCALARS, max_size=3)
    | st.dictionaries(TEXTS, SCALARS, max_size=3)
)
# Values that Python reads back from their form, without a text alone.
FINITE = (
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=False, allow_infinity=False)
)
OTHERS = (
    FINITE
    | st.binary(max_size=12)
    | st.lists(FINITE | TEXTS, max_size=3)
    | st.dictionaries(TEXTS, FINITE | TEXTS, max_size=3)
)


@st.composite
def pairs(draw: st.DrawFn) -> tuple[str, str]:
    """Draw a text, and another text or a form of the first one."""
    text = draw(NAMES)
    forms = (
        escaped(text),
        visible(text),
        quoted(text),
        quoted_if_needed(text),
        text,
    )
    return text, draw(NAMES | st.sampled_from(forms))


def is_plain(text: str) -> bool:
    """Return whether the model calls `text` a plain name."""
    return bool(text) and text[0] != '-' and PLAIN.issuperset(text)


def parts(value: bytes | dict | list) -> list[object]:
    """Return the bytes, the values or the members of `value`."""
    return list(value.items() if isinstance(value, dict) else value)


class ValueFormTests(TestCase):
    """Property tests for quoted, quoted_if_needed and visible of
    video_library.controls."""

    @given(text=TEXTS)
    def test_quoted_reads_back(t, text: str) -> None:
        ret = literal_eval(quoted(text))
        t.assertEqual(ret, text)

    @given(pair=pairs())
    def test_two_values_have_two_forms(t, pair: tuple[str, str]) -> None:
        first, second = pair
        for form in (quoted, quoted_if_needed, visible):
            with t.subTest(form.__name__):
                ret = form(first) == form(second)
                t.assertEqual(ret, first == second)

    @given(text=NAMES)
    def test_no_hidden_character(t, text: str) -> None:
        for form in (quoted, quoted_if_needed, visible):
            with t.subTest(form.__name__):
                ret = form(text)

                t.assertEqual(ret, escaped(ret))
                t.assertEqual(set(ret) & set(HIDDEN), set())
                t.assertTrue(ret.isprintable())

    @given(text=NAMES)
    @example(text='Show X')
    @example(text='-tale')
    @example(text='tale\n')
    def test_quoted_if_needed_keeps_a_plain_name(t, text: str) -> None:
        ret = quoted_if_needed(text) == text
        t.assertEqual(ret, is_plain(text))

    @given(text=NAMES, cut=CUTS)
    def test_cut(t, text: str, cut: int) -> None:
        for form in (quoted, quoted_if_needed, typed):
            with t.subTest(form.__name__):
                ret = form(text, cut)
                whole = form(text)

                t.assertEqual(ret.endswith("'..."), len(text) > cut)
                t.assertTrue(ret.isprintable())
                t.assertEqual(set(ret) & set(HIDDEN), set())
                if len(text) > cut:
                    t.assertEqual(literal_eval(ret[:-3]), text[:cut])
                else:
                    t.assertEqual(ret, whole)

    @given(first=VALUES, second=VALUES)
    @example(first=['a\u2800', 5], second="['a\\u2800', 5]")
    def test_typed(t, first: object, second: object) -> None:
        ret = typed(first)
        other = typed(second)

        if isinstance(first, str):
            t.assertEqual(ret, quoted(first))
        else:
            t.assertEqual(ret, escaped(repr(first)))
        t.assertEqual(ret == other, repr(first) == repr(second))
        t.assertTrue(ret.isprintable())
        t.assertEqual(set(ret) & set(HIDDEN), set())

    @given(value=OTHERS, cut=CUTS)
    def test_typed_cuts_a_value_that_is_not_a_text(
        t, value: object, cut: int
    ) -> None:
        whole = typed(value)

        ret = typed(value, cut)

        form = ret.removesuffix('...')
        t.assertTrue(ret.isprintable())
        t.assertEqual(ret.endswith('...'), len(whole) > cut)
        t.assertEqual(ret == whole, len(whole) <= cut)
        # The signs of an empty value stand at each cut: b'', [] and {}.
        t.assertLessEqual(len(form), max(cut, 3))
        if isinstance(value, bytes | dict | list):
            start = literal_eval(form)
            t.assertIs(type(start), type(value))
            t.assertEqual(parts(start), parts(value)[: len(start)])
            if ret != whole:
                longer = type(value)(parts(value)[: len(start) + 1])
                t.assertGreater(len(typed(longer)), cut)
        else:
            t.assertEqual(form, whole[:cut])
