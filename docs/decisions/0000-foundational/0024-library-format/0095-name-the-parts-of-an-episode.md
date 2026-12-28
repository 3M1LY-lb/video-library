# Name the parts of an episode by the rule key of a film part

Date: 2026-12-28
Status: Accepted

## Context

An old release can hold one episode in 2 or more files. The tool reads such
files as copies: they open a copies case, and they take the names `copy1` and
`copy2`, which hide the order. The key `part` names the files of a film, and a
rule of an episode refuses it.

Kodi does not join the files of an episode. It lists each file as a row of its
own with the same episode number, and it reads a bare number directly after the
episode code as a part of the episode number.

## Decision

The key `part` serves an episode too. The name of a part ends in the word of a
film part, `cd<n>`, directly after the title. A rule with `part` takes no
`label`, so a part has no edition and no 3D form.

An episode with a part holds the parts 1 to n, with n of 2 or more, without a
gap, with one title, and with no other video. `plan` and `check` apply the test
of a film to the names, except the test for 1 extension. Parts open no copies
case. A choice between the parts and a whole file is a `remove` rule.

`tidy` writes `title` and `part` without a question when the names of an episode
give a full set of parts. It prints a note that names such episodes. A
part number without a full set keeps the result that it has without this
decision, and a second note names it. `tidy` reads only `cd`, `pt`, and `part`
with a number.

This record supersedes 0088 in part. This sentence does not hold: "`tidy`,
`identify`, and `add` do not write the key, and an episode in parts has no form."
`tidy` writes the key for an episode, and an episode in parts has a form. For a
film, `tidy` still writes no key. 0091 stands: a part is no label.

## Options considered

### The word `cd<n>` of a film part (chosen)

- One object names and reads both kinds of part. [pro]
- `check` tells a part from a title, also for an episode without a title. [pro]
- A title or a label that ends in `cd1` to `cd9` reads as a part. [con]

### A bare number after the title

- The name is shorter. [pro]
- `check` cannot tell the number from a title such as `yarn.13`. [con]
- Without a title, Kodi reads another episode number. [con]

### A label for each part

- The catalog needs no new key for an episode. [pro]
- Each part needs a ruling, and nothing finds a missing part. [con]

## Rationale

The full test of a film finds a missing file, and Kodi shows no sign of one. The
word before the number makes the test possible from the names alone, which `check`
needs, because it trusts no result of `plan`.

`tidy` asks nothing, because the plan shows each new name before `apply`. With a
question, or without the key, each later `tidy` gives held parts the names of
copies again. The words before the number and before the episode code must be
the same. A database title with a part number of its own must be equal to the
words before the number, because 2 episodes under 1 wrong code look like 2
parts.

## Consequences

- Part 1 cannot enter the library before part 2.
- A new video whose title or label ends in `cd1` to `cd9` stops without a full
  set. So does a new copy beside a held video with such a name.
- An extended or a 3D episode in parts has no form.
- 2 files with a part word and 1 wrong code become parts when the database title
  holds no part number. The rows of the plan are the only guard.
- `identify` and `add` do not write the key.
- Evidence: 424672ab, d467d956, 0197b371, 065cd768, 5570484c, 344c813e,
  07e1e805, d5590d43, b06c75be, d3457763, ef7b2df4, 05d45a23, b56564b3,
  769dd27d, 8367e786.
