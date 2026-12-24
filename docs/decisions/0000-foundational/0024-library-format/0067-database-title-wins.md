# Let the title of the database win, except in a show that keeps its held titles

Date: 2026-12-23
Status: Accepted

## Context

A held file name and the database can give 2 titles for 1 episode. The
number of an episode follows the database (0026), but no record says which
title the name takes. `tidy` used the title of the database each time, so
each run renamed the videos of a show whose owner wants the held titles.
Record 0063 decides how a show records that choice, and leaves open which
command reads it.

## Decision

The title of the database wins for the name of an episode. The 1 exception
is a show that keeps its held titles, as its `INFO.yaml` records it (0063).
`tidy` follows that choice, sets it, and ends it.

## Options considered

### The database, with 1 recorded exception per show (chosen)

- 1 rule holds for each show without a choice. [pro]
- The exception comes back at each later `tidy` without new work. [pro]
- `tidy` reads a new input, the text copy of 1 `INFO.yaml`. [con]

### The held title wins

- No run renames a video for its title. [pro]
- An error in a held name stays, and nothing reports it. [con]

### A ruling per video

- Each title gets a decision of its own. [pro]
- 1 choice for a show takes a ruling for each of its episodes, and the next
  run asks again. [con]

## Rationale

A name from 1 source is the same on each run, and most shows hold no other
title. The titles of a show come from 1 origin, so the owner decides for the
show and not for the video.

## Consequences

- `tidy` reads the choice only on request. When it did not read the
  `INFO.yaml` and the choice can change a name, it asks (0055), because a
  silent default brings the renames back.
- The read takes only the choice from the text, through the reader and the
  limits of `plan` (0022, 0023). `plan` and `tidy` stop at a copy whose size
  is not the listed size, because it can lack the choice of the saved file.
- The held title is the words of a name in the library form, when Kodi reads
  exactly the episodes of the video from the new name (0004). A video without
  such words gets the same title with and without the choice. In a show with
  the choice, `tidy` counts the videos that lose a word this way.
- The rule on a placeholder title (0062) holds for the database. A held
  placeholder stays with the choice.
- `tidy` writes the held title into the catalog, so the catalog stays the
  only place that gives `plan` a title.
- A plan that writes no new `INFO.yaml` cannot record the choice, and `tidy`
  says so.
- `identify` does not follow the choice: an arrival takes the title of its
  release name.
- Evidence: 24fb990e, 3e4247f1, b3f85830, f68890bb, 69f2164e, b4cf7e29,
  baa1b772, 1f0719b4, 26067ec1, 120107c1, 5539b335, 256c8df7, 04b14cf7.
