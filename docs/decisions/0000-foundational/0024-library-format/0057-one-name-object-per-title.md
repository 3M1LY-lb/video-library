# Give each name of a film and of a show 1 builder

Date: 2026-12-22
Status: Proposed

## Context

`tidy` and `add` each held a copy of the naming rules. The copies drifted
apart: the 2 commands gave different answers for the year of a film and
for the year of a show.

## Decision

2 classes per kind name a film or a show, and each name has exactly 1
builder:

- A title class (0010), `FilmTitle` or `ShowTitle`, gives the catalog key:
  the name that `tidy` and `identify` write into a rule.
- `Film` and `Show` build each folder name and each file name from the keys
  of the catalog.

## Options considered

### A title class and a catalog class per kind (chosen)

- 2 commands cannot disagree on a name. [pro]
- A hand edit of a key in the catalog changes each name. [pro]
- A reader meets 2 classes for 1 film or 1 show. [con]

### 1 class with the title cache that gives each name

- 1 class holds each rule of a name. [pro]
- A hand edit of a key then changes no name. [con]
- `plan` needs the title cache. [con]

### 1 shared function per rule

- The change is smaller. [pro]
- Each caller still joins the rules into a name by itself. [con]

### A rule per command, with a test that compares them

- The commands do not change. [pro]
- Each change of a rule needs 2 edits, and the test sees only the names
  that it holds. [con]

## Rationale

A person can edit a key in the catalog, and `plan` reads the catalog
without a title cache. The key is thus the border between the 2 classes.

## Consequences

- `FilmTitle` gives the key of a film (0053), and `ShowTitle` the key of a
  show (0054).
- Not built yet: `Show` as the only builder of the names of a show.
- `check` keeps its own readers (0003).
- Evidence: 0b13b27b, 96b60d15, 4cff20c8, 7ba4e500.
- Evidence for `FolderName`, the reader of a folder name: f98e8bd1, 82db9377.
- Evidence for `Film`: 21cae7f8, e3b1b970, e26858e6, b3af264d, 6247e009.
