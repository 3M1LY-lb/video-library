# Name each subtitle by language, region, and role

Date: 2026-11-28
Status: Accepted

## Context

A title can have several subtitles of 1 language: full, forced, SDH, or
regional. The tool numbered them by a sort of the old path, so a forced
file could take the plain name and play as the normal subtitle.

## Decision

A subtitle name holds the language code, a region word on each file of a
regional pair, and a role word, such as `forced`, `sdh`, or `singalong`.
A label takes the place of a number, as in `film.one.2001.es.latam.forced.srt`.
The content of a file sets its role, not its old name.

## Options considered

### Region and role words in place of numbers (chosen)

- The player shows the region and role words in the track name. [pro]
- A planner reads each file to set its role. [con]

### Numbers in sort order

- The tool does not read the content of a file. [pro]
- A forced file can take the plain name. [con]

### A region word on the second file only

- The first file of a pair keeps its plain name. [pro]
- The name of the first file does not state its region. [con]

## Rationale

The owner ruled `sdh` for the whole library, a region word on both files
of a pair, no number beside a label, and `singalong.sdh` over
`sdh.singalong`. The player reads the mark `hi` as Hindi.

## Consequences

- `check` refuses a number beside a label.
- Evidence: 44797456, e9146f36, 9984f0c5, 50228842; README "Inputs".
