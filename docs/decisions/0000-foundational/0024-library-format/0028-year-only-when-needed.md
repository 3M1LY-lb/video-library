# Give a folder a year only to tell 2 equal names apart

Date: 2026-12-01
Status: Superseded by 0053

## Context

Kodi reads a year at the end of a folder or a file name. Until
2026-12-01, `check` refused each film folder under `movies/` whose name
did not end in a year, also a folder that grouped several films.

## Decision

A film folder and its files take a year only when 2 different films
have 1 title. Then the year goes into the folder name and
into each file name, such as `movies/film.one.2001/film.one.2001.mkv`.

## Options considered

### A year only where 2 titles clash (chosen)

- Names stay short, and a year appears where Kodi needs it. [pro]
- `check` must replay 2 readings of Kodi: with a year and without.
  [con]

### A year on each folder

- 1 form of name, and Kodi always gets a year. [pro]
- `check` refuses each folder that the owner names without a year.
  [con]

## Rationale

The owner ruled that a folder needs a year only to tell it apart from a
folder of an equal name and another year. The ruling gives the match of
Kodi as its reason: for a remake, 2 films have 1 title, so the year must
stand in the folder name and in each file name.

## Consequences

- Without a year word, Kodi reads the whole folder name as the title,
  and `check` replays that reading.
- A labelled copy needs the year when Kodi does not know the first word
  of its label.
- Evidence: 62fd3187; README "Names and order tags".
