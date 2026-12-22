# Group the films of a set in a collection folder

Date: 2026-11-30
Status: Accepted

## Context

The library keeps the films of a series together, and Kodi groups
them as a set from the Kodi `.nfo` file. The tool first named such a
group by the rule key `series`, a word that reads like a TV series.

## Decision

A collection is a folder `movies/<collection>/` that holds each film in a
film folder of its own. The optional rule key `order` puts an order tag
in front of the film folder name, such as `010.0.film.one.2001/`. The words
"collection" and "set" are the words of Kodi.

## Options considered

### A collection folder with 1 folder per film (chosen)

- Kodi reads the sub-folders without a problem. [pro]
- Each film folder is a library folder, with its own `INFO.yaml`. [pro]
- The collections in the flat form move again. [con]

### A flat shared folder, rule key `series`

- All files of the group sit in 1 folder. [pro]
- 2 films share 1 folder, and `check` tells them apart by stem. [con]
- The tool needs more work than for the folder form. [con]

## Rationale

The owner ruled that sub-folders are the standard form, because Kodi
reads them and they cost less work. The owner asked for the terms of
Kodi in place of `series`, and ruled that the order tag is optional.

## Consequences

- On 2026-12-02 the flat form left the tool: a rule with `series` stops
  `plan`, and a `movie:` line stops `plan` and `check`.
- `check` refuses the videos of 2 films in 1 folder below `movies/`.
- `check` knows a collection only by a new film folder in it.
- Evidence: af5cdaac, 816d8911, 11cc52f9; README "A film in a collection".
