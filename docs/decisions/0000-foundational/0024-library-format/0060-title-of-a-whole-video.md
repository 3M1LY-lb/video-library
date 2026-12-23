# Give a video of 2 episodes the title that they share

Date: 2026-12-22
Status: Accepted

## Context

A database can split 1 story into 2 episodes, such as `A (1)` and `A (2)`.
When 1 video holds both, the title of the first episode names only a part of
the video, such as `show.x.s01e01e02.a.1`.

## Decision

A video of 2 or more episodes takes the title that its episodes share.
Equal titles share that title. Titles that differ only in letter case and in
a part marker at the end, with numbers that rise by 1, share the text before
the marker. A part marker is a number in brackets or after a part word. In
each other case, `tidy` gives a ruling.

## Options considered

### The shared title, else a ruling (chosen)

- The name says what the whole video holds. [pro]
- A held video with that name keeps it, without a ruling. [pro]
- The list of markers can miss a form, and the owner then rules. [con]

### The title of the first episode with a ruling

- It does not need a marker list. [pro]
- The owner corrects each such name by hand. [con]

### The titles of all episodes in the name

- No word of a title goes. [pro]
- The name grows with each episode and repeats the shared words. [con]

## Rationale

A name that `tidy` writes without a ruling must be certain (0055). A part
word or a bracket shows that a number counts parts. A bare number, as in
`A II`, can belong to the name, so it does not count as a marker.

## Consequences

- A title of only a marker, such as `Part 1`, leaves no text, so it keeps
  the ruling. So does an episode that the cache lacks.
- `plan`, `identify`, and `add` do not read the shared title.
- The title text of the database now decides whether a video of 2 or more
  episodes passes without the ruling `two-codes`. That ruling also held back
  its subtitles, thumb, picture, and `.nfo` file.
- `tidy` prints 1 `note:` line for each video whose title leaves out its part
  markers. The note stops nothing.
- Evidence: 0f93e572, 8a30f828, e06a44b7, 37a98bbd, 90129e27, c397f88c.
