# Ask for a name by hand for a show that Kodi does not read whole

Date: 2026-12-28
Status: Accepted

## Context

A show folder takes its name from the title of the title database. Kodi cuts
some of these names, such as `show.3d` for the title `Show 3D`, and then
finds another show or none. Kodi also skips a video with the word `sample` in
its name, so `check` refuses that word in a new path. A film with such a
title has a way out: a name by hand (0076, 0085). A show had none: `tidy` and
`identify` gave the cut name, `tidy` put it back in place of a name by hand,
and `check` passed it.

## Decision

A show follows the rule of a film. `tidy` and `identify` ask for a name by
hand when Kodi does not read the library name of a show whole, or when that
name holds the word `sample`. The owner writes the rule of the show by hand
and pins the name, and the tool then keeps the folder name.

`check` replays the reading of each new show folder name by the rules of
0004, and refuses a name from which Kodi reads another title.

A title that ends in a year word, with no year in the cache, gets the
question too. It names 2 ways out: an answer that holds the year of the show,
or a name by hand.

This record supersedes 2 records in part. This sentence of 0054 no longer
holds:

- "Limit: without a year in the cache, the name of such a show is its title,
  such as `show.1999`, and a reader can take the last word for the year." The
  show gets the question in place of that name.

These sentences of 0085 no longer hold:

- "The title of a show with the word gets no question yet." It gets the
  question of this record.
- "A `--label` with the word gets no question either." `identify` and `add`
  ask for another label.

## Options considered

### The question of a film, for a show (chosen)

- Films and shows have 1 way out, with the same words. [pro]
- The folder name records the choice, so no second list exists. [pro]
- Each such show needs a rule by hand and a pin 1 time. [con]

### A year or another word in the name, by rule

- The owner does nothing. [pro]
- Kodi cuts a name such as `show.3d.2001` at the same word. [con]
- The tool changes a title without a word of the owner. [con]

### The refusal of `check` as the only signal

- 1 module changes. [pro]
- The refusal comes after the plan and names no way out. [con]

## Rationale

The fault is the same for a film and a show: Kodi does not find it by the name
of its title. No rule can tell which words replace the word that Kodi cuts, so
a person chooses them. The question comes before the plan, where the owner can
still choose. `check` tests the names that a rule by hand gives, because no
question stands before them.

## Consequences

- The tool keeps a folder name by hand only when Kodi reads it whole and no
  other show has it. Otherwise the question gives the reason.
- `check` tests only a show folder that the plan makes or renames. A folder
  that already holds a listed file passes with its old name.
- `check` passes a name such as `some.show.2021`, because the name alone does
  not tell a year word of the title from the year of the show.
- The catalog takes a label with the word `sample`, because a held file can
  stand at a name with that word.
- Evidence: 1a2318be, 998f95bf, d89ac0b7, 9d7ca8a5, 0978f2f2, 8ca0d633,
  9dcbab48.
