# Change only the plan folder that the run made

Date: 2026-12-23
Status: Accepted

## Context

`plan` can write into a folder that exists, and `add` makes a new one. Both
gave the folder the shared mode, and `add` removed it after a failed write.

## Decision

A run sets the mode only of a folder that it made. A cleanup removes the
files of the run, and then the folder when it is empty. `plan` replaces a
`preview` folder only beside a `plan.tsv`. `plan` stops at a plan folder,
and at a `preview` folder in it, that another account owns.

## Options considered

### The folder that the run made (chosen)

- In a new folder, a run changes only what it made. In a folder that
  exists, it replaces only the plan files and the `preview` folder. [pro]
- A plan folder that a person made can lack the write right of the group.
  [con]

### Each folder at `--out`

- Each plan folder is group-writable. [pro]
- A wrong `--out` changes the mode of another folder, or removes its
  `preview` folder. [con]

### Only a new folder for each plan

- No run meets an older file. [pro]
- Each new run of `plan` needs another `--out`. [con]

## Rationale

A run knows its own files. It cannot know who uses a folder that stood
there before.

## Consequences

- The person who makes a plan folder also sets its mode.
- A plan folder without its `plan.tsv` stops `plan` until its `preview`
  folder goes.
- In a plan folder that exists, `plan` still replaces the plan files, and
  the `preview` folder beside `plan.tsv`.
- Evidence: 22c1593a, 86a73a78, 7c4036bd, ef9bc473, 9219a1b5, 5e5f91e8,
  29d3e961, 299c22a4, 8aa86d4a, 9039b548.
