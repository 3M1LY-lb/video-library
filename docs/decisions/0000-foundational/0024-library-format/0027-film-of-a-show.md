# Place a film of a show in a folder of the show, numbered from 900

Date: 2026-12-09
Status: Accepted

## Context

A film can follow a season of a show. The library had no form for such a
film: as a film it stood apart from its show, and as a special it mixed
with the specials of season 0.

## Decision

The rule key `film_folder` on a show rule of season 0 places a film in
`shows/x/s01.film.one/`, the folder of the season that it follows and its
name, or `shows/x/s01.2.film.two/` when several films follow 1 season. Its
files keep the episode form with numbers from 900, such as
`x.s00e901.film.one.mkv`. Its entry goes into the `INFO.yaml` of the show.

## Options considered

### A film folder in the show, numbers from 900 (chosen)

- The film stays with its show, after the season that it follows. [pro]
- The film keeps the episode form, so the player reads it as part of the
  show. [pro]
- A number of 900 needs 3 digits in its folder (0025). [con]

The sources record no other option.

## Rationale

The owner ruled this form on 2026-12-09. The film folder holds the film
apart from the season folders and from the specials, and the episode
form keeps it in the show (inferred from the code and the README).

## Consequences

- `plan` creates no `.nomedia` in a film folder, so the player scans it.
- A range key of `INFO.yaml` never joins a file of a film folder with a
  file of another folder.
- The width of episode numbers goes by folder (0025), so a film at 900
  does not widen the seasons.
- Evidence: d57e55dc, e65a6ece; README "Inputs".
