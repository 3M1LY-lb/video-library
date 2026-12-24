# Accept 2 videos of `extras/` whose stems meet

Date: 2026-12-23
Status: Accepted

## Context

The player pairs a subtitle with each video whose stem starts the subtitle
name (0029). So `check` refuses a new video whose stem starts another stem
of its folder, and 2 videos of 1 stem. It did so in `extras/` too, apart
from some labelled copies. When a library folder gets a new
name, its extras move along and take the library form (0059). A common pair,
such as `Trailer.mkv` and `Trailer 2.mkv`, then gave a plan that `check`
refused.

## Decision

`check` accepts both pairs in the `extras/` folder of a show, a film, or a
collection, and in each folder below it. The other tests of a name hold
there. This record supersedes a part of 0029, the consequence that `check`
refuses labels that start each other: it does not hold in `extras/`.

## Options considered

### Accept both pairs in `extras/` (chosen)

- The 2 rules protect the pairs that the player makes, and the player does
  not scan `extras/` (0034). [pro]
- Such a pair moves along with its folder, without a hand step. [pro]
- A second subtitle of `Trailer.mkv` with the name `Trailer.2.srt` takes the
  stem of `Trailer 2.mkv` after the move. [con]

### Accept a pair when no other file reads the stem of the wrong video

- No subtitle changes its video. [pro]
- It refuses `Trailer 2.srt` beside the pair, which names its own video.
  [con]
- `tidy` does not know the condition, so `check` can still refuse the plan
  of an untouched catalog. [con]

### A ruling of `tidy` for each pair

- `check` keeps 1 rule for each folder. [pro]
- The owner renames files for a player that does not read them. [con]

## Rationale

The name of an extra serves only the owner (0059). A refusal for a player
that skips the folder costs a hand step and protects nothing on the screen.

## Consequences

- `tidy` does not write a ruling for either pair.
- `check` still refuses the word `sample` and a name outside the library form
  in `extras/`.
- Evidence: 710ff4d6, 400597ca, 52ca4b33, 2a53d8e5; issue 182;
  README "Commands".
