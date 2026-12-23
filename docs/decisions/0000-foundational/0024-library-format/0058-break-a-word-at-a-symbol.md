# Break a word at a symbol, and note a title that loses one

Date: 2026-12-22
Status: Accepted

## Context

A title can hold a symbol, such as a currency or a mathematical sign.
Without a rule for it, 2 words with only a symbol between them join, such
as `wordword`, and a title part of only symbols goes without a message.

## Decision

Names stay plain: `a-z`, `0-9`, dots between words, and a hyphen inside a
word. A symbol, or a dash other than `-`, breaks a word, such as
`word.word`. The joiners `.`, `_`, `&`, `+`, and `/` break a word as a
space does, and they give no note. An apostrophe and each other punctuation
mark go without a break. The symbols U+0060 and U+00B4 stand for an
apostrophe in titles, so they go as it does. `tidy`, `identify`, and `add`
print 1 `note:` line for each title that loses a symbol, with the key that
sets the words by hand.

## Options considered

### Plain names with a break and a note (chosen)

- Held names and titles still meet in 1 plain form. [pro]
- The note names each lost symbol of the decomposed title. [pro]
- The owner writes the words of a symbol by hand. [con]

### True symbols stay in the name

- The name shows the title as it is. [pro]
- A held folder with a plain name no longer matches its title. [con]
- A second form of each name must serve the match. [con]

### Each sign that is valid in a file name stays

- No sign of a title goes without need. [pro]
- 9 signs are unsafe on a network share, so a list must drop them. [con]
- Brackets change how a media player reads a name. [con]

## Rationale

`slug` gives the new names, and it also matches held names with titles. A
sign that stays in a name cuts each held folder from its title. A lost
symbol changes nothing in the run, so it gives a note, not a question
(0055).

## Consequences

- A held name that joins the words, such as `wordword`, no longer matches
  its title. `tidy` asks a question, and a pin ends it. `identify` and
  `add` can place an arrival in a new folder beside the held folder without
  a question. Run `tidy` on the held folder first, so that the plan renames
  it, then bring the arrival.
- A symbol in place of a letter breaks its word: `W$rd` gives `w.rd`.
- A dash loses no word, so it gives no note.
- A symbol that decomposes to letters, such as U+2122, and a letter without
  an ASCII base give no note.
- `identify` and `add` print no note while a question is open, because no
  rule then holds the name.
- Evidence: 6adedefe, 7524b826, e61ceeaf, 6340e2fd, 9e6c7152, 17a5ef80,
  1e366de9, 597dee32.
