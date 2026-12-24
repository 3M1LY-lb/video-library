"""Property tests of the form of an outside value in a line of the tool."""

from ast import literal_eval
from string import ascii_letters, digits
from unittest import TestCase

from hypothesis import example, given
from hypothesis import strategies as st

from video_library.controls import escaped, quoted, quoted_if_needed, visible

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
