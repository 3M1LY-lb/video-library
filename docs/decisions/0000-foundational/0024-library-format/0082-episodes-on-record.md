# Record the episodes that the name of a video does not state

Date: 2026-12-24
Status: Accepted

## Context

The owner decided that a video of 2 or more episodes is to take only its first
episode code in its name by default. The default is a later change, and a rule
with `episode_count = 1` gives such a name now. A name such as
`show.x.s01e01.tale.avi` no longer says that the video holds episode 2. Two
records read the episodes of a video from its name:

- 0026 numbers a file by the episodes that the database lists.
- 0060 gives a video the title that its episodes share.

So the next `tidy` reads the video as 1 episode, gives it the title of that
episode, and renames it again.

## Decision

The `INFO.yaml` entry of a video records the episodes that the video holds
when its name states fewer. The record is 1 line with a range of 1 season,
such as `episodes: s01e01-s01e02`. `plan` writes and carries the line, `tidy`
reads it for the title, and a line that does not fit the name stops the run.

## Options considered

### A line in the entry of the video (chosen)

- The record moves with the library and needs no other file. [pro]
- The old values of an entry already carry through each plan. [pro]
- A hand edit can make the line false, so each reader tests it. [con]

### No record

- The entry keeps its present keys. [pro]
- Such a video takes the title of its first episode, so 0060 no longer
  holds for it. [con]
- No later run can find the other episodes again. [con]

### A second key in the catalog

- The owner states the episodes beside the other rules of the video. [pro]
- A catalog serves 1 plan, so the owner writes the key again for each
  later plan. [con]

## Rationale

The episodes are a fact of the video, as its stream values are, and
`INFO.yaml` is the 1 record of such facts per folder (0009). An entry whose
name states each episode gets no line, so the name stays the 1 source where it
can be.

## Consequences

- The default of 1 code can follow without a loss of the other episodes.
- The numbers of the copies of an episode and the largest number of a season
  do not read the line. `inspect node` shows the codes of the name.
- A source name that states more episodes than the video holds gives a false
  line. The owner takes the line out of the `INFO.yaml` after the run, and the
  next plan then writes none.
- An entry of `kept_entries` stands as it is, so it gets no new line.
- An older version of the tool stops at the unknown key.
- Evidence: a70a5cfc, 2147070e, 404b23a4, 47a3c465, 154d7c4c, 171b65f4,
  a331ebad, 58f11602.
