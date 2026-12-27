# Spell 8 letters in ASCII, and note each letter that a name loses

Date: 2026-12-27
Status: Accepted

## Context

A name holds only `a-z`, `0-9`, dots, and hyphens (0058). An accent goes,
and its letter stays, because Unicode splits the 2. Some Latin letters,
such as U+00F8, have no such split. A name drops them, so it loses a letter
of the title, or a whole word when the letter stands alone. No message tells
the owner, because 0058 gives no note for such a letter.

## Decision

8 letters take a fixed ASCII spelling, each also as a capital letter:

- U+00E6 `ae`, U+0153 `oe`, U+00F8 `o`, U+00DF `ss`;
- U+00F0 `d`, U+00FE `th`, U+0142 `l`, U+0111 `d`.

Each other letter without an ASCII form still goes without a break. The note
of 0058 on a lost symbol now names such a letter, and also a sign `*`
directly beside a letter, which stands for left-out letters. This record
changes 0058 in that point only.

## Options considered

### A table of 8 letters and a note (chosen)

- The common Latin letters without a split stay in the name. [pro]
- The note names each other letter without an ASCII form, and the run
  goes on. [pro]
- A language can spell a letter in another way, such as `oe` for U+00F8,
  so the owner then sets the words by hand. [con]

### A stop at each letter without an ASCII form

- No letter goes without an answer of the owner. [pro]
- 1 title in another script stops the plan of a whole batch. [con]

### A transliteration of each script

- A title in any script gets a name. [pro]
- It needs a large table or a package, and many scripts have more than 1
  standard. [con]

## Rationale

A lost letter changes the name but not the result of the run, so it gives a
note, as a lost symbol does (0055). The table covers the letters that a
title in a Latin script holds most, and it stays short enough to read.

## Consequences

- A held name without 1 of the 8 letters no longer equals the name of its
  title. `tidy` gives the file its new name, or asks for the title of the
  folder.
- A pin that an earlier run made for a folder name with 1 of the 8
  letters stands under the old form of the name, so `tidy` asks again, and
  the `lookup pin` command that it prints sets the pin again.
- For another spelling, the owner sets the key `title`, `show`, or `movie`
  in the catalog.
- A modifier letter, such as U+02BC, stands for an apostrophe, so it gives
  no note.
