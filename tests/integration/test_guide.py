"""Tests that hold the agent guide in step with the parser and the catalog.

The guide is the text that `video-library skill` prints.
"""

import re
import shlex
from argparse import ArgumentParser, _SubParsersAction
from contextlib import redirect_stderr
from io import StringIO
from unittest import TestCase

from video_library.catalog import CollectionTable, Rule, Ruling
from video_library.cli import _parser
from video_library.lib import read_guide

CODE_SPAN = re.compile(r'`([^`\n]+)`')
SH_BLOCK = re.compile(r'^```sh\n(.*?)^```$', re.MULTILINE | re.DOTALL)


class GuideTests(TestCase):
    """Integration tests for the guide that video_library.lib.read_guide
    returns."""

    def setUp(t) -> None:
        t.guide = read_guide()
        t.parser = _parser()

    def test_commands(t) -> None:
        tokens = code_tokens(t.guide)

        missing = sorted(commands(t.parser).keys() - tokens)

        t.assertEqual(missing, [])

    def test_options(t) -> None:
        tokens = code_tokens(t.guide)

        missing = sorted(option_strings(t.parser) - tokens)

        t.assertEqual(missing, [])

    def test_catalog_keys(t) -> None:
        spans = set(CODE_SPAN.findall(t.guide))
        for table in (Rule, Ruling, CollectionTable):
            with t.subTest(table.__name__):
                missing = sorted(set(table._fields) - spans)

                t.assertEqual(missing, [])

    def test_examples(t) -> None:
        lines = example_lines(t.guide)
        named = {
            word
            for line in lines
            for word in shlex.split(line)[1:3]
        }  # fmt: skip

        faults = example_faults(t.parser, lines)
        missing = sorted(commands(t.parser).keys() - named)

        with t.subTest('each example parses'):
            t.assertEqual(faults, [])
        with t.subTest('each command has an example'):
            t.assertEqual(missing, [])

    def test_size(t) -> None:
        lines = len(t.guide.splitlines())
        size = len(t.guide.encode('utf-8'))

        with t.subTest('at most 400 lines'):
            t.assertLessEqual(lines, 400)
        with t.subTest('at most 20480 bytes'):
            t.assertLessEqual(size, 20480)

    def test_title(t) -> None:
        title = t.guide.splitlines()[0]

        t.assertEqual(title, '# video-library')

    def test_links(t) -> None:
        # A link target that does not start with `#` leads out of the
        # printed text.
        t.assertNotRegex(t.guide, r'\]\((?!#)')


def code_tokens(text: str) -> set[str]:
    """Return each word of each inline code span of `text`."""
    return {
        word
        for span in CODE_SPAN.findall(text)
        for word in span.split()
    }  # fmt: skip


def commands(parser: ArgumentParser) -> dict[str, ArgumentParser]:
    """Return each command of `parser`, and each action of each command,
    as a parser by its name."""
    found = {}
    for action in parser._actions:
        if isinstance(action, _SubParsersAction):
            for name, command in action.choices.items():
                found[name] = command
                found.update(commands(command))
    return found


def option_strings(parser: ArgumentParser) -> set[str]:
    """Return each option string of `parser` and of its commands."""
    return {
        option
        for each in [parser, *commands(parser).values()]
        for action in each._actions
        for option in action.option_strings
    }  # fmt: skip


def example_lines(text: str) -> list[str]:
    """Return each `video-library` line of each fenced `sh` block of
    `text`, with a line that ends in a backslash joined to the next."""
    blocks = '\n'.join(SH_BLOCK.findall(text))
    return [
        line
        for line in blocks.replace('\\\n', '').splitlines()
            if line.startswith('video-library ')
    ]  # fmt: skip


def example_faults(parser: ArgumentParser, lines: list[str]) -> list[str]:
    """Return each line of `lines` that `parser` refuses, with the last
    line of its error."""
    faults = []
    for line in lines:
        stderr = StringIO()
        try:
            with redirect_stderr(stderr):
                parser.parse_args(shlex.split(line)[1:])
        except SystemExit:
            faults.append(f'{line}: {stderr.getvalue().splitlines()[-1]}')
    return faults
