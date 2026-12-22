# Model the library as 1 tree that each reader asks for a fact

Date: 2026-12-12
Status: Proposed

## Context

The tool had no single model of the library: `plan` held part of a
show, and `check` built none. The code derived each of several facts,
such as the width of an episode number, in many places, and some of
these derivations disagreed.

## Decision

The library is 1 tree: the root, the film side and the show side, their
folders, and in each folder its entries. An entry is 1 video with its
followers, placed or kept alike. A folder derives its facts, such as its
kind and its width, from what it holds, and each reader of `plan` asks
the tree. `check` keeps its own readers (0003).

## Options considered

### 1 tree of the library (chosen)

- Each fact has 1 home, so 2 readers cannot disagree on it. [pro]
- The tree carries a save, a load, and the insert of a new title. [pro]
- The refactor rewrites unit tests of private names. [con]

### The present structure, with 1 module for the episode code

- 1 small change ends the disagreement of the 2 episode-name parsers. [pro]
- Each later feature teaches each fact again to each code path. [con]
- The disagreements on kept files, followers, and folders stay. [con]

## Rationale

The owner chose the tree for a more agile code base, for the whole
library, films too.

## Consequences

- `check` keeps its own readers to stay an independent verifier of `plan`.
- A fact gets 1 home, but the main class does not get smaller by that.
- Built so far: the tree class and the first steps of the route
  (4c529067, 3c9325cf, a05142eb, 3030ae53; 0046).
