# Use no third-party package at run time, and run as `python3 -I`

Date: 2026-11-24
Status: Accepted

## Context

The tool moves, renames, and deletes files on a library drive. Each
module that it imports runs with that access. Python also searches the
current folder for a module, so a file there can take the place of a
module of the tool or of the standard library.

## Decision

The project declares no run-time dependency: the tool imports only the
standard library of Python 3.12. The drive commands run from the
checkout as `python3 -I bin/video-library`. The development tools stay
in the development environment (0040).

## Options considered

### The standard library only (chosen)

- Only the code of the project and of Python can touch the drive. [pro]
- A user needs only Python 3.12 to run the tool. [pro]
- The project writes its own code where a package would serve, such as
  the writer of `INFO.yaml`. [con]

The sources record no other option.

## Rationale

`-I` stops a file in the current folder from taking the place of a
module. A third-party package is code that the project does not
control, and it would run with the same access to the drive (inferred
from the code and the README). Without
such a package, the code that touches the drive is the code of the
repository and of Python itself.

## Consequences

- The `video-library` command of the development environment starts
  Python without `-I`, so a module on `PYTHONPATH` can take the place of
  a module. A drive run therefore uses `python3 -I bin/video-library`.
- Evidence: 96b38f90; README "Commands", "Pixi environment".
