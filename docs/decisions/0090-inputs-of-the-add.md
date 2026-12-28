# Give `add` the inputs of `plan`, and bound its catalog

Date: 2026-12-28
Status: Accepted

## Context

`add --plan` (0047) took the stream table alone. A damage record, a CRC32 test,
and a rule of the owner each needed a second plan by hand, from the listing and
the catalog that `add` writes. A rule by hand above the `keep` rules of that
catalog can move a file that the library holds.

## Decision

`add` takes the damage record, the CRC32 table with the date of its test, and a
catalog, each in the form of `plan`. It takes no folder of text copies, because
it reads each text below the root.

The rules of the catalog stand below the rules of `add` for the library folders
and above the rules of the arrivals. `add` reads the file alone first, and
stops at a top level that is not only arrays of rules, rulings, and
collections.

Before the write, `add` tests the rows of the plan, and stops at a row out of
these bounds:

- Each new path has the form that `check` accepts for a path.
- Each moved or created file lies in the film folder of an arrival.
- Each removed file keeps the path of its old folder below `_removed/`.
- No row deletes a file.

A plan can leave each video of an arrival out of its film folder. `add` then
prints a note and does not stop, because a rule of the owner can want that. A
film folder that holds an `INFO.yaml` is the exception: without `--replace` and
without a new video, no new file can take its values, and `add` stops.

## Options considered

### The inputs of `plan`, with bounds on the result (chosen)

- 1 call replaces the edit by hand and the second `plan`. [pro]
- The bounds hold for each rule that a catalog can state. [pro]
- A rule of the file cannot stand above a `keep` rule of `add`. [con]

### Leave the inputs to a second `plan`

- `add` stays as it is. [pro]
- Each damaged or tested film needs the edit by hand. [con]
- No test bounds the catalog that the owner edits. [con]

### The file above each rule of `add`

- A rule of the owner can change each row. [pro]
- A wide `match` moves the files that the library holds. [con]

### A folder of text copies as a 4th input

- `add` and `plan` take the same options. [pro]
- The copy of a text can only equal the text on the drive or be out of
  date. [con]

## Rationale

The addition changes the arrivals and leaves the library as it is, with 2
exceptions. The film folder that `--replace` names moves to `_removed/`. The
`INFO.yaml` of a film folder that takes a new copy gets a new text, which holds
its old entries. The order of the rules keeps that promise for each other
listed file of the library. The test of the rows keeps it for each new path,
also in a folder that the listing of `add` does not hold. The collection folder
does not count as a film folder, because it also holds the other films of the
collection.

A key above the first table of the file would join the last rule of `add`,
because both texts make 1 catalog. The read of the file alone finds such a key.

## Consequences

- An extra of a collection, and a rule for a listed library file, go through
  `plan`.
- With 2 arrivals, a rule can place a file of 1 arrival in the film folder of
  the other.
- A new input of `plan` needs a decision for `add` too.
- Evidence: 99604104, 27903392, f3ff7257, d5079d88, b5111d26, 671f61e2,
  076fd769, a0623513, ca37ecd8, 3cd0d422.
