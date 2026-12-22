# Keep TMDb facts in a local cache, with no network code

Date: 2026-12-11
Status: Accepted

## Context

A planner needs the TMDb facts of a show or a film, and each batch read
the pages of a title again. The TMDb API needs a key and has terms of use.

## Decision

`lookup take` checks an answer file that a planner saved from the TMDb
website as untrusted text, and stores it as the entry of its title in a
local cache. The other `lookup` commands read the cache. The tool holds
no network code.

## Options considered

### Build the API path now, turned off

- The API path is ready when the owner sets up a key. [pro]
- The tool carries network code that no run uses. [con]

### Build the cache now, and hold the API path (chosen)

- A run reads each title 1 time, and the tool needs no network. [pro]
- The cache serves both paths, so the API path can join later. [pro]
- A planner gathers the facts from the web pages until then. [con]

### Drop the API path

- The tool stays without network code. [pro]
- Each new title needs a read of the web pages, also in the future. [con]

## Rationale

The owner first chose the API path, turned off. A clause of its terms was
open, so the owner chose the cache now and the API path after a check of it.

## Consequences

- `lookup prune` removes each entry past 6 months, the limit of the terms.
- A cache entry is untrusted input, under the caps of 0022.
- Evidence: 983ea766, d1d19e1c; README "TMDb lookup".
