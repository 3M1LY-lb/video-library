# Replay the name reading of Kodi 21 in code

Date: 2026-11-24
Status: Accepted

## Context

Kodi 21, the player of the library, reads the show, the season, the
episode, the title, and the year from a file or folder name. It also
stacks some names of one folder into one entry. A name that Kodi reads
otherwise puts a video under a wrong episode or a wrong film. Some
faults look harmless: in `x.s01e01.3d.mkv`, Kodi reads sub-episode 3.

## Decision

The tool replays the episode, title, and stack walks of Kodi 21.3 in
code, with the default expressions of that version. `check` refuses
each new name that the replay reads otherwise than the plan intends.

## Options considered

### A replay of the Kodi reading in code (chosen)

- `check` finds a misread name before the drive changes. [pro]
- The replay runs in the tests, without a Kodi install. [pro]
- The replay binds the tool to one version of Kodi. [con]
- Its rules rest on reads of the Kodi code, rarely on a run. [con]

The sources record no other option.

## Rationale

Each rule of the replay answers a misread name, such as a label read as
a sub-episode, a last title word read as a year, or a letter that
Python folds to ASCII and Kodi does not. A replay in code runs on each
plan and before each drive run, and a scan of Kodi shows a misread name
only after the files moved (inferred from the code and the README).

## Consequences

- A new version of Kodi needs a new read of its code and new test cases.
- The replay matches Kodi in detail, such as case folding in ASCII only
  (c892e9ca). Each limit of a code read stays stated beside the rule.
- The replay grows with the layout (72b82562, de90a696).
- Evidence: a8300ff2, c892e9ca, 72b82562, de90a696; README "Commands".
