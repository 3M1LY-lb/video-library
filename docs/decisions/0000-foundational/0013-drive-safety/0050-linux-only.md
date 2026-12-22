# Run on Linux only, for the rename that refuses to replace a file

Date: 2026-11-24
Status: Accepted

## Context

Each rename of a drive run must refuse an existing target in the same
call (0016). The tool gets that rename from the Linux call `renameat2`,
which it loads from the C library at run time.

## Decision

The tool supports Linux only. The README states that the tool needs
Linux and Python 3.12 or newer, and the pixi workspace lists the
platform `linux-64` only. The code holds no test of the platform: where
the C library lacks `renameat2`, each rename fails with `ENOSYS`.

## Options considered

### Linux only (chosen)

- 1 rename call serves each system that the tool supports. [pro]
- A real drive run cannot change a drive on another system. [con]

The sources record no other option. 0016 records why a test of the
target before a plain rename does not take the place of the call.

## Rationale

The pixi workspace states the reason: the no-replace rename calls the
Linux `renameat2` (4f1a89a0). A replaced file is lost, and no journal
can restore it (0016).

## Consequences

- On a system without `renameat2`, the probe of a real `apply` or
  `undo` fails, and the run stops before its first change (0016).
- The gate runs on Linux only, because the workspace lists no other
  platform.
- A port to another system needs a rename there that refuses an
  existing target in the same call.
- The README states the requirement since 2026-12-14.
- Evidence: 4ebf8165, 4f1a89a0; README "Requirements and tests".
