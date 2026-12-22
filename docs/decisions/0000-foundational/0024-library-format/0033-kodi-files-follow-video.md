# Move each Kodi .nfo and artwork file with its video

Date: 2026-11-30
Status: Accepted

## Context

Kodi finds the `.nfo` file and the artwork of a video by its stem and its
folder. Before 2026-11-30, `plan` moved each `.nfo` file to `_removed/`.
A film then lost its title, sort title, and set, and each hand edit.

## Decision

A Kodi `.nfo` file, a thumb, and an image that holds the stem of a video
follow that video and take its new stem. `plan` tells a Kodi `.nfo` file
by the root element of its XML text. Another `.nfo` file is plain text.

## Options considered

### The Kodi files follow their video (chosen)

- Kodi shows the same values after the rename. [pro]
- `plan` reads the text copy of each `.nfo` file, and a missing copy
  stops it. [con]
- 2 videos with 1 stem stop `plan` at their shared files. [con]

The sources record no other option.

## Rationale

The values of a `.nfo` file and the artwork belong to 1 video, and Kodi
reads them only beside that video under its stem. A move to `_removed/`
loses what Kodi shows.

## Consequences

- The read of a `.nfo` text copy refuses a DOCTYPE and a copy over
  1 MiB, so that no entity expands and no outside file loads.
- Of 2 copies, an image follows the copy with the longest stem, by a
  default that the owner can reverse.
- Evidence: 7c8c5fdb, 774ed340, 7f8c4db4, 14cebedc; README "Kodi .nfo
  files".
