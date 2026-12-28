from unittest import TestCase

from video_library import copy_label

# The words of a name, the words before its copy label, and the number of it.
WORDS = (
    ('a copy label', 'a.copy2', 'a', 2),
    ('a number of 2 digits', 'a.b.copy10', 'a.b', 10),
    ('capital letters and spaces', 'A - Copy1', 'A', 1),
    ('no other word', 'copy1', '', 1),
    ('a sign before the label', '.copy1', '', 1),
    ('2 labels', 'a.copy1.copy2', 'a.copy1', 2),
    ('a longer word', 'a1copy1', 'a1copy1', 0),
    ('a letter with an accent', '\u00e9copy1', '\u00e9copy1', 0),
    ('a word after the label', 'copy1.a', 'copy1.a', 0),
    ('the number 0', 'a.copy0', 'a.copy0', 0),
    ('a zero before the number', 'a.copy01', 'a.copy01', 0),
    ('a number of 251 digits', f'a.copy{"1" * 251}', 'a', int('1' * 251)),
    ('a longer number', f'a.copy{"1" * 5000}', f'a.copy{"1" * 5000}', 0),
    ('no number', 'a.copy', 'a.copy', 0),
    ('no words', '', '', 0),
)


class CopyLabelTests(TestCase):
    """Unit tests for video_library.copy_label.CopyLabel."""

    def test_before(t) -> None:
        for label, words, before, _ in WORDS:
            with t.subTest(label):
                ret = copy_label.CopyLabel(words).before

                t.assertEqual(ret, before)

    def test_number(t) -> None:
        for label, words, _, number in WORDS:
            with t.subTest(label):
                ret = copy_label.CopyLabel(words).number

                t.assertEqual(ret, number)
