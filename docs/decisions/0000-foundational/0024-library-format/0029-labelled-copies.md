# Keep two copies of a title; the listed copy keeps the plain name

Date: 2026-11-29
Status: Accepted

## Context

The library holds 2 copies of some titles, such as 2 editions or 2 audio
languages. The player pairs a subtitle with each video whose stem starts
the subtitle name, and it has no versions of an episode.

## Decision

Both copies stay in 1 folder. The copy that the database lists keeps the
plain name, and the other takes a label, such as `film.one.2001.extended.mkv`.
A language label such as `ja` reads as a subtitle tag, so 2 language
copies each take a label. For 2 copies of an episode, `plan` opens a
ruling case: keep 1 copy, or keep both.

## Options considered

### A label on the second copy only (chosen)

- The listed copy, its subtitles, and its artwork keep their names. [pro]
- The plain stem starts the labelled stem: subtitles pair with both. [con]

### A label on each copy

- No stem starts the other, so each subtitle belongs to 1 copy. [pro]
- A second copy renames the first copy and its followers. [con]

### One copy to `_removed/`

- Each title has 1 video and no label. [pro]
- The library loses a language or an edition that it keeps. [con]

## Rationale

The first form labelled each copy, for clean subtitle pairs. On
2026-12-01 the owner changed it: the listed edition keeps the plain name.

## Consequences

- `check` refuses labels that the player stacks, or that start each other.
- Evidence: 4924385f, d9de9364, e230a98e; README "Two copies of an episode".
