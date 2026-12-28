# Give an arrival of a show the titles of the database

Date: 2026-12-28
Status: Accepted

## Context

`identify` prints 1 rule for an arrival of a show, and that rule holds no title.
Each episode then takes the words of its release name, or no title at all. The
title of the database reaches the file only when `tidy` runs on the show folder
later, which renames each file a second time.

The cache holds the title of each episode when `identify` runs. `plan` reads no
cache, so a title must stand in the catalog.

## Decision

`identify` prints 1 rule for each video that states an episode code, outside
a sample folder and `extras/`, with the title that `tidy` takes for a held
video. The rule of the show follows as the
last rule and places each other file.

A rule holds no title when the cache lacks it, when `identify` finds it refused,
or when the name of the video holds a second episode code outside its range. A
note names the first such video, and `plan` can still stop at the words of its
old name. The rule of a name that is too long keeps the full title, and a second
note names the first such video that `identify` finds. Only `check` finds a name
that `plan` makes longer, such as the name of a copy. A video with the word
`sample` in its name gets no rule of its own.

`plan` compares no title with the database. `identify` prints no line for a
release name with another title.

This record supersedes 3 records in part. These sentences do not hold:

- 0067: "an arrival takes the title of its release name". `identify` still does
  not read the choice of a show that keeps its held titles.
- 0060: "`plan`, `identify`, and `add` do not read the shared title". It stands
  for `plan` and `add`.
- 0062: "An arrival whose old name holds `Episode.5` keeps those words until
  `tidy` runs on its folder".

## Options considered

### A rule for each episode, a note for a title that does not fit (chosen)

- The first name in the library holds the title. [pro]
- A title that `identify` finds refused does not reach a rule, so that title
  does not block the other episodes of a season. [pro]
- The table grows by about 6 lines for each episode. [con]
- A key by hand for all videos goes into each rule. [con]

### A question for a title that does not fit

- No file moves with the words of its old name unseen. [pro]
- 1 title blocks a season, and the user must write each rule by hand. [con]

### The titles of `tidy` after the arrival

- `identify` stays as it is. [pro]
- Each file gets 2 names, and a second plan. [con]

## Rationale

`identify` and `tidy` read the same cache entry, so 1 object gives both the
title, the count of the episodes, and the 3D label. The 2 commands then read a
title by the same code.

A note is enough where a title does not fit: the plan gives the name that it
gives without this decision, and the user sees each new name before `apply`.

## Consequences

- An arrival of a show that keeps its held titles gets the titles of the
  database. A later `tidy` keeps them.
- The words of an edition in a release name go, unless `--label` gives them.
- Nothing reports a release name whose title differs from the database, so a
  wrong episode code gets a title that looks right.
- 2 videos of 1 episode get 1 title. With one `--label` for both, `plan` can stop
  until each rule has a label of its own.
- `identify` writes no key for the parts of an episode.
- A title that reads as a part or as an episode code stays in the rule, and
  `plan` or `check` stops at it.
- Evidence: 08c81508, 378b6a1b, a74f9331, e34d4ef5, e938ab95, b7339201,
  d052256d, 4d680866, 6b87051b, 965dbc6b, dd6e9a95, cf65f2b0, b700080b,
  3d1a2e2f.
