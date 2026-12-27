# Give a video of several episodes its first code by default

Date: 2026-12-27
Status: Accepted

## Context

A video can hold 2 or more episodes. 0026 gives such a video each code: "A
file of 2 listed episodes takes both codes". The owner wants 1 code in the
name of a video. A show can also hold videos that join episodes beside videos
that split them, so the choice is per video. The episodes that a name does
not state stay on record in the `INFO.yaml` entry of the video (0082).

## Decision

A video that the plan places as an episode takes the code of its first
episode only. This supersedes the quoted sentence of 0026. The key
`episode_count` in the rule of a video wins over the default and sets the
count of the codes. The rest of 0026 stays: the database sets the first number,
and `episode_count` wins over the source name. A rule that gives another
`season` or `episode` without `episode_count` records the episodes of the old
name from the new first code.

`tidy` writes the count into the rule of each video of 2 or more episodes, as
a comment where the video takes its first code. The option `--codes` of
[`tidy`](../../../../README.md#tidy) chooses the videos that keep their codes.
By default, a library name that states 2 or more codes keeps them, because
such a name states a choice of the owner.

`tidy` and `plan` name the videos that lose codes and the ways to keep them.
`tidy` also names the videos that keep their codes by their name.

## Options considered

### The first code by default, with a choice per video (chosen)

- The name is short. [pro]
- The count stands in the rule, so 1 edit keeps the codes of 1 video. [pro]
- The player lists each later episode as missing. 0026 names this cost, and
  the owner accepts it. [con]

### Each code by default

- The player lists each episode. [pro]
- The owner writes a count into the rule of nearly each such video. [con]

### 1 choice per show

- The choice needs no key in the rule of a video. [pro]
- It fails for a show that joins some episodes and splits others. [con]

## Rationale

The entry of a video records its episodes (0082), so the first code loses no
fact, also when a rule gives the video another `season` or `episode`. Such a
rule with `episode_count` corrects a misread name, so the episodes of that
name do not go on record. A library name with 2 codes can be the result of an
earlier choice, so a second `tidy` does not undo it without a word from the
owner.

## Consequences

- The owner removes the `.nfo` blocks of the later episodes by hand.
- `plan` sees no copy when a second video holds only a later episode, and
  `inspect node` shows the codes of the name.
- A hand edit that changes the codes of a video with a kept name also needs
  the `keep` rules of its files out of the catalog, because `plan` stops at a
  `keep` rule that parts a file from its video.
- The entry of a renamed video gets the line of its episodes also under
  `kept_entries`. This supersedes a sentence of 0082: "An entry of
  `kept_entries` stands as it is, so it gets no new line".
- Evidence: 56444c87, 3556564a, c0a81268, 7fa7f51d, c37e5986, c9f4d681,
  3720341e, 3502190e, 1e761937, 5a25fbcd, 70d6aca4, 03b02110, 85268281,
  ce2092fc.
