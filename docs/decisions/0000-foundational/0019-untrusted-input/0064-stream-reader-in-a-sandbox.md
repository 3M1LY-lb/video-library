# Start the stream reader in a sandbox, by a fixed path

Date: 2026-12-23
Status: Accepted

## Context

`plan` reads the stream facts of each video from a table (0007). `inspect
streams` makes that table with `mediainfo`, the first program that the tool
starts. That program parses each byte of a video that nobody has checked,
and a video can name other files.

## Decision

`inspect streams` starts `/usr/bin/mediainfo`, or the absolute path that
`--reader` gives, in a sandbox of `/usr/bin/bwrap`. The reader has no
network, no home folder, and a read-only view of 1 video and of the
libraries of the system. 5 choices hold for each run:

- Without a working sandbox, the command stops. No option turns the
  sandbox off.
- The reader starts with a new, empty session keyring. On a processor type
  that the tool does not know, the command stops.
- A failed read gives no row, a line `failed:`, and exit code 1. It never
  gives an empty row.
- The tool keeps no output of the reader. The table holds only cells of a
  closed form.
- A read ends after 120 seconds, or above 4 MiB of output (0022).

1 module starts programs, and a test fails for a start in another module.

## Options considered

### A sandbox, and a fixed path (chosen)

- The sandbox limits what a fault of the reader can reach. [pro]
- The search path of the shell does not decide which program runs. [pro]
- The limit depends on the kernel and on `bwrap`. [con]
- The host needs the package `bubblewrap`. [con]

### The reader without a sandbox

- The host needs 1 package less. [pro]
- The reader has the rights of the user while it parses an unchecked
  file. [con]

### A Python package that reads the streams

- The tool starts no program. [pro]
- The package runs inside the tool, with the rights of the user, and ends
  the rule of 0041. [con]

## Rationale

A video is untrusted input, and the reader is a large parser. The sandbox
limits what a fault of the reader can reach, and it depends on the kernel
and on `bwrap`. A video can still give false facts about itself, so a person
approves each plan. An option to turn the sandbox off would become the
normal way to run on a host without `bubblewrap`.

`plan` recommends the removal of a video whose row has an empty container.
A failed read says nothing about the video, so it gives no row, and `plan`
keeps the stream facts that it had.

The full output of the reader holds texts of the video, and `plan` needs
only a few cells of it. The time limit is far above the few seconds of a
normal read, and a report on 1 video is far below 4 MiB. So a read that
passes a limit is a fault, and the run goes on with the next video.

The tool still imports no package (0041). `mediainfo` and `bwrap` are
programs of the system, and only this command needs them. But 0041 says that
only the code of the project and of Python touches the drive, and
`mediainfo` reads videos of the drive, so this record changes that sentence.
The output of the reader is a new input path, so the rule of 0042 covers each
change of it.

## Consequences

- A host without `mediainfo` or `bubblewrap` runs each other command.
- `plan` and `check` still read recorded facts and never the drive (0007).
- A new fact of the streams needs a cell with a closed form, and a new read
  of each video.
- A change of the command line of the sandbox needs a new security review.
- Evidence: 92d4d342, b9bcbbfb, cb86edf6, efdcd766, 93676508, 68033a8c,
  31ed1d00, 38938495, 7b8f3e59, c46de033, 55b37e36, 4128f058.
