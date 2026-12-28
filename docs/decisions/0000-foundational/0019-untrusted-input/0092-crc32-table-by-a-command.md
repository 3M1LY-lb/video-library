# Make the CRC32 table by a command of its own

Date: 2026-12-28
Status: Accepted

## Context

`plan` reads the result of a CRC32 test of each video from a table (0007),
and an `ok` row gives the `INFO.yaml` of the video its test date. No command
wrote that table, so a person ran a script by hand. A wrong row then marks a
damaged video as tested, and no test of the tool covers the script.

The stream table has the same place in the run: a slow read of each video
makes it, and `plan` reads it later without the drive. The command
`inspect streams` writes it (0064).

## Decision

The command `inspect crc32` writes the CRC32 table, in the form of
`inspect streams`: the same listing, root, output file and folder limit, 1 row
per video, and a rerun that keeps the rows that hold.

- The command tests a video whose name holds a value. It reads that value with
  the code of `plan`, so both find the same value.
- The drive reader that refuses links and other devices reads the content.
- The inputs of `plan` stay. `plan` reads the table and its date as before,
  and the command prints both options.
- A video that the drive does not give whole gets a printed line and no row,
  because the table has no result for it.
- The command replaces no table that holds a row of another form.

Whether the tables move into the save file stays open.

## Options considered

### A command that writes the table (chosen)

- 1 tested command replaces each script by hand. [pro]
- `plan` and its tables do not change. [pro]
- A person can still read, correct, or write the table. [pro]
- The table has no column for the time of a file, so a rerun compares the last
  change of the file with the time of the table file. [con]

### The results in the save file

- 1 file holds the listing and each fact of the videos. [pro]
- Each row could hold the time of its read. [pro]
- `plan` needs a second way to take each table, and the stream table would
  have to move too. [con]

### A read of the drive by `plan`

- A run needs no table and no date. [pro]
- `plan` would need the drive, against 0007. [con]
- Each new plan would read the whole library again. [con]

## Rationale

The stream table shows that a table between a slow read and `plan` works. The
read runs 1 time, an interrupt loses little of it, and each later `plan` takes
seconds. A second table of the same form needs no new idea from a reader.

The move into the save file is a decision on each table at once, and this
command does not need it. The command keeps that way open, because it adds no
format.

## Consequences

- A save gives the table file the time of the start of its run, so a rerun
  tests a video that changed after that start. While the drive does not open
  the video of a kept row, the time of the earlier table stays, and a rerun
  tests such a video in scope first.
- A rerun drops each row of a table with a time after the start of the rerun,
  because such a time can hide a later change. It prints the count of these
  rows. A stop after 3 failed reads, or an interrupt, then leaves a table
  without them.
- A rerun does not see another root folder, or a renamed folder in the place of
  a tested one, because the files in it hold older times. A new table tests
  each video again. The README names the other changes that a rerun does not
  see, such as a change before an edit of the table.
- The table has no place for the identity of a file. A store for that identity
  belongs to the open decision on the tables and the save file.
- `plan` takes 1 date for the whole table, so a rerun on a later day gives
  that day to the rows that it keeps. The command prints a note with the count
  of these rows.
- Each save writes the whole table. A run therefore saves when 60 seconds
  passed since the last save, and not after a count of reads.
- `inspect streams` and `inspect crc32` share the code of the table file and
  of the videos in scope, so a change of a stop changes both.
- The damage record stays a table by hand.
- Evidence: 6a1628f5, ed1aa9ea, b751ae86, 05d6b923, f86f73e5, 08cf2196,
  a0b0cf31, 0135333b. The tests are
  `tests/integration/test_crc32_scan.py` and
  `tests/cli/test_inspect_crc32.py`.
