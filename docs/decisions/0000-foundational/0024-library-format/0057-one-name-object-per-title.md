# Name each film and each show through 1 object

Date: 2026-12-22
Status: Proposed

## Context

`tidy` and `add` each held a copy of the naming rules. The copies drifted
apart: the 2 commands gave different answers for the year of a film and
for the year of a show.

## Decision

1 demand-driven class (0010) represents a film, and another class
represents a show. The object gives the folder name and the file names of
its title. `tidy` and `add` read each name from it.

## Options considered

### 1 object per kind (chosen)

- 2 commands cannot disagree on a name. [pro]
- A test reads each name from the object, without a command. [pro]
- Each command needs a change to read the object. [con]

### 1 shared function per rule

- The change is smaller. [pro]
- Each caller still joins the rules into a name by itself. [con]

### A rule per command, with a test that compares them

- The commands do not change. [pro]
- Each change of a rule needs 2 edits, and the test sees only the names
  that it holds. [con]

## Rationale

The rule of a name belongs to the title, not to the command that asks for
it.

## Consequences

- `FilmTitle` gives the folder name of a film (0053): the first step.
- Not built yet: the file names, and the class of a show (0054). Both
  follow a design read.
- `check` keeps its own readers (0003).
- Evidence: 0b13b27b, 96b60d15.
