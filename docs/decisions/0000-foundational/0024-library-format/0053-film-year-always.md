# Give each film folder name the year of the film

Date: 2026-12-22
Status: Accepted
Supersedes: 0028

## Context

Under 0028, a film folder took a year only when 2 films had 1 title. The
name of a folder then depended on the state of the title database or of
the library at the time of a run. A later film of the same name changed
the answer, and a folder that was in form needed a rename.

## Decision

The name of a film folder is `<title name>.<year>`, such as
`movies/film.one.2001/`. The year is the year of the entry in the title
database, or else the year word of the given name. When both lack a
year, the name holds no year.

## Options considered

### The year always (chosen)

- A name depends on its own film only, so a later film never changes
  it. [pro]
- The naming guide of Kodi recommends a year in each name. [pro]
- Each name is longer, and a folder without a year needs 1 rename. [con]

### The year when the title database holds 2 or more films of the name

- Most names stay short. [pro]
- A new entry in an outside database makes an old name wrong. [con]

### The year when the library holds a folder of the same name

- The rule reads no outside data. [pro]
- A second film of the name forces a rename of the first folder. [con]

## Rationale

A stable name is worth more than a short name. A folder in form stays in
form, whatever film the title database or the library gains.

## Consequences

- `tidy` and `add` read this rule from 1 class, `FilmTitle` (0057).
- `tidy` writes no `namesake` record for a film.
- A film folder with a labelled copy (0029) takes the year by this rule.
- Evidence: 0b13b27b, 96b60d15.
