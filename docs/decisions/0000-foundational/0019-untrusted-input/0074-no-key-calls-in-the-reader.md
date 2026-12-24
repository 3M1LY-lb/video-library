# Refuse the 3 key calls of the kernel in the stream reader

Date: 2026-12-24
Status: Accepted

## Context

The stream reader parses unchecked videos in a sandbox (0064). It starts
with a new, empty session keyring. The kernel has 3 calls for its key
service: `add_key`, `request_key`, and `keyctl`. A report on a video needs
none of them.

## Decision

Each start of the sandbox gives `bwrap` a seccomp filter. Under the filter,
the 3 calls fail with `ENOSYS`, the error of a call that the kernel does not
have. Each other call passes.

- The filter knows the numbers of the 3 calls for each way to make a call on
  the machine type of the run: x86_64 with x32 and i386, and aarch64 with
  32-bit ARM. A table holds them by the architecture value of the kernel. A
  call that states another architecture fails with `ENOSYS` too.
- The same table gives the number of the call that joins the new session
  keyring. On a machine type without a row, the command stops before the
  first read.
- The new, empty session keyring of 0064 stays.

## Options considered

### A filter that refuses 3 calls (chosen)

- The reader and its libraries keep each call that they need, on each
  version. [pro]
- A reader can check the table against the headers of the kernel. [pro]
- The kernel keeps each other call open to the reader. [con]
- A new machine type needs a row before the command runs on it. [con]

### A filter that permits a list of calls

- The reader reaches a smaller part of the kernel. [pro]
- The calls of `mediainfo` and its libraries differ by version and by
  machine type, and the project controls neither. [con]
- A call that the list lacks fails the read of a good video. [con]

### A filter that kills the reader at a key call

- A key call ends the run of that video, so it does not stay unseen. [pro]
- A library that only asks whether the kernel has the calls ends the read of
  a good video. [con]

### The empty session keyring alone

- The tool builds no filter. [pro]
- The reader keeps 3 calls that no read needs. [con]

## Rationale

The project does not know which calls the reader needs, but it knows 3 that
no report on a video needs. A list of permitted calls would follow a program
that the project does not ship, and each gap in it would look like a broken
video. `ENOSYS` is the answer of a kernel without a key service, so a
library that asks for the service goes on without it.

A filter with only the 64-bit numbers would leave the calls open to a
program that makes them in another way. A guess for an unknown machine type
could refuse the wrong calls and permit the 3, so the command stops there.

The filter and the empty keyring are 2 limits that do not depend on each
other. The keyring also holds for `bwrap` itself, which starts before the
filter does.

## Consequences

- The start needs a kernel with seccomp filters. Without them, `bwrap` ends
  with an error, and the command stops before the first video.
- `bwrap` reads the filter to its end, so each start gets a new pipe. The
  command must write no file apart from its table, so the tool uses no
  temporary file.
- A new machine type needs its numbers from the kernel source, and a test of
  the whole program of its filter.
- This record changes 1 part of 0064: the sandbox also has the filter. Each
  other part of 0064 holds.
- Evidence: `src/video_library/tests/test_key_calls.py`, the classes
  `KeyFilterTests` and `RunTests` of
  `src/video_library/tests/test_stream_reader.py`, the class `KeyCallTests`
  of `tests/integration/test_stream_reader.py`, and the section
  `inspect streams` of the README.
