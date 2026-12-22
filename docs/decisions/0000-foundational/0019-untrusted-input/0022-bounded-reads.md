# Cap the size, depth, and count of each read

Date: 2026-12-08
Status: Accepted

## Context

The tool loads files that it did not write in the same run: the save
file of a batch, and a local cache of catalog answers that a planner
copies from the web. Such a file can be broken or hostile. It can be
huge, nest deep, hold a number that no drive holds, or be a FIFO that
blocks a read.

## Decision

Each load caps what it reads, and refuses a file that is not regular.
The load of the save file caps its size and its numbers, and the load of
a cache entry caps its size and its depth of objects and lists (README
"Inputs", "TMDb lookup"). A stop names the file and the cap.

## Options considered

### A cap on each read (chosen)

- A broken or hostile file stops the load with 1 line, before it fills
  the memory or blocks the run. [pro]
- A real file above a cap stops too, and the cap changes only in
  code. [con]

The sources record no other option.

## Rationale

The cache treats each answer as untrusted web data. A FIFO at the save
path would hang the load. Each cap lies far above a real file, so that
it stops only a broken or a hostile file (inferred from the code and
the README).

## Consequences

- Each new reader of an input takes caps of its own, through the shared
  capped read.
- Evidence: ca0507f7, 42e9e92e (save file); 058dd35c, 983ea766
  (cache); README "Inputs", "TMDb lookup".
- The reads of the tables, the catalog, and the text copies meet this
  record since 213e4012 and 33917c84.
