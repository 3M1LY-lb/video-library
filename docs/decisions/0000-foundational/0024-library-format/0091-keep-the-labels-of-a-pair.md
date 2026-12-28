# Keep the labels of a held pair, and open no case for it

Date: 2026-12-28
Status: Accepted

## Context

`tidy` drops the edition label of a held name, and an open copies case then
gives the copies the labels `copy1` and `copy2`. The names of a pair change,
although the library already holds 2 correct names. The case of a pair whose
names do not change opens again at each `tidy`, so a show with such a pair
never comes to an empty plan.

## Decision

A held name states its label. `tidy` writes the label of each copy of an
episode into the catalog only when these 4 conditions hold:

- The episode has 2 or more videos.
- The name is a library name.
- The name holds no release word, except a resolution, and its label names no
  part, no extra, and no episode.
- No other copy takes the same title and the same label.

A label that `plan` gave, `copy<n>`, stays beside a release word too. For a
code that the cache lacks, the title is the rest of the held words.

`plan` opens no copies case when each copy of the episode keeps its path and
no 2 copies have 1 stem. It prints 1 note with the count of these cases and
the ways to open one. A subtitle in a key folder treats such a case as a ruled
one, except that a key that fits 2 copies does not choose the plain copy.

This record supersedes 0029 and 0066 in part. These sentences do not hold:

- 0029: "For 2 copies of an episode, `plan` opens a ruling case: keep 1 copy,
  or keep both." A pair that keeps its names gets no case.
- 0066: "An edition label of a held name still goes: `tidy` reads only a 3D
  label, with the words before it in the library name of an episode."
- 0066: "A held pair with correct names opens the case again at each `tidy`."
- 0066: "The owner still rules each case (0006)." The names of a held pair
  settle its case.

## Options considered

### The held names settle the case (chosen)

- A second round changes no name and asks nothing. [pro]
- The catalog still states each label, so the owner can change it. [pro]
- 2 copies of the same content under library names raise no question. [con]

### A ruling that the library keeps for the next round

- Only an answer of the owner ends a case. [pro]
- The library needs a place for the ruling, and it can differ from the files.
  [con]

### A label for each held name, a lone video too

- An edition keeps its label without a second copy. [pro]
- A word of an old title becomes a label, and nothing shows the error. [con]

## Rationale

The names of the files are the record of the last ruling: a pair takes 2
library names only through a plan that the owner approved, or by hand. A
release word tells how a file came to be and not which copy it is, so a pair of
release names still opens the case.

## Consequences

- To get the case of a settled pair, give 1 copy another label, or write the
  `[[ruling]]` table of the case without an outcome.
- A plain copy beside a copy with a label such as `ja` keeps its case until
  the plain copy has a label.
- A lone video with an edition label gets no label. A new title from the
  database drops the word.
- Evidence: 6f822eb6, 84ce2367, f21463bb, 434309b0, dceefeba.
