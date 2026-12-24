# Keep a placeholder title out of the name

Date: 2026-12-23
Status: Accepted

## Context

For some episodes, the database holds no real title, only a placeholder such
as `Episode 5`. `tidy` wrote that text into the name, such as
`show.x.s01e05.episode.5.mkv`.

## Decision

A database title of only the word `Episode` and a number counts as no title.
The name of such an episode ends at the code, such as `show.x.s01e05.mkv`.

When the cache holds each episode of a video and none has a title, the name
ends at the codes, without a ruling. This narrows the sentence "In each other
case, `tidy` gives a ruling." of 0060.

## Options considered

### Drop the placeholder where the cache entry gives its titles (chosen)

- `tidy` reads each episode title from this 1 place. [pro]
- A `title` that the owner sets by hand still stands. [pro]
- A real title of that form goes too, and the owner sets it by hand. [con]

### Keep the text of the database

- The tool does not judge a title. [pro]
- The name repeats the code and says nothing about the episode. [con]

### Drop the placeholder from an old name too

- An arrival gets the short name before `tidy` runs. [pro]
- `plan` would change words that the owner can see in the old name. [con]

## Rationale

A placeholder says nothing about the content of an episode, and the code of
the name gives its number. 2 episodes without a title do not conflict, so a
ruling would ask a question without a choice.

## Consequences

- A video that holds a placeholder in its name gets a new name at the next
  `tidy`.
- 1 title beside 1 placeholder keeps the ruling of 0060, and its default is
  the title of the first episode.
- An episode with a placeholder and a hand label `3d.<layout>` stops `plan`
  with `3D copy of an episode without a title: <old path>`. A `title` key by
  hand ends the stop. Before this decision, `plan` accepted such a video,
  because the placeholder stood as its title.
- An arrival whose old name holds `Episode.5` keeps those words until `tidy`
  runs on its folder.
- Evidence: 786fbe8e, 5d76b829.
