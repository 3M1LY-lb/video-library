# Escape each output line that holds a text of an input

Date: 2026-12-27
Status: Accepted

## Context

0021 says that each output line passes through the escape function. 3 texts
of the output do not: the guide, the usage text, and the help text. All 3 are
fixed texts of the package, so no text of an input reaches them.

## Decision

Each output line that holds a text of an input passes through the escape
function. These 3 fixed texts do not:

- the guide that `skill` prints;
- the usage text above the message of a usage error. The message can hold a
  text of the command line, so it passes through the escape function;
- the help text of `--help`.

This record supersedes 0021 in part. This sentence of its consequences no
longer holds: "Each output line passes through 1 escape function." The rest
of 0021 stays.

## Options considered

### Name the 3 fixed texts as the exception (chosen)

- The rule covers each text that can hide a character from the reader. [pro]
- The code already works so. [pro]
- A new fixed text needs a check that no text of an input reaches it. [con]

### Pass the 3 fixed texts through the escape function too

- The sentence of 0021 holds without an exception. [pro]
- The function also escapes a line end, so each text needs a split into lines
  first. [con]
- `argparse` prints 2 of the texts, so the tool must replace its print
  methods. [con]

## Rationale

The escape shows the reader what an input holds. A fixed text comes from the
package, so the escape protects nothing there.

## Consequences

- A usage text or a help text that takes a text of an input, such as the name
  of a file, leaves the exception and needs the escape.
- Evidence: in `src/video_library/cli.py`, `main` prints the guide with
  `print(read_guide())`, and `_CommandParser.error` gives `escaped(message)`
  to `ArgumentParser.error`. In `argparse`, that method prints the usage text
  before the message, and `ArgumentParser.print_help` prints the help text.
