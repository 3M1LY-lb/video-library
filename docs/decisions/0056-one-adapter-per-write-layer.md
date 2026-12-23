# Write through 1 adapter per layer: the drive, the files, the formats

Date: 2026-12-22
Status: Proposed

## Context

The safety rules of a write are spread over the code. `apply` changes the
drive by path name at about 10 call sites. 4 implementations write the
files of the tool. The escape function has about 180 calls in 19 modules,
and other escape forms stand beside it. Each new call site can miss a
rule.

## Decision

Each layer that writes has 1 adapter, and each caller goes through it:

- 1 drive adapter alone renames, creates, and removes on the drive. It
  holds the root rule, the no-link rule, and the no-replace rule.
- 1 file writer writes each file of the tool: the plan folder, the
  journal, the cache, and the catalog.
- 1 format writer per output format owns the escape of that format. A
  message builder passes raw values.

## Options considered

### 1 adapter per layer (chosen)

- A safety rule in 1 adapter holds for each caller. [pro]
- The change touches most modules, in several steps. [con]

### Adapters for the disk writes only

- The change is smaller, and each message keeps its text code. [pro]
- Each new message can still miss its escape. [con]

### A fix per finding

- Each fix is small. [pro]
- The next call site can miss the same rule again. [con]

## Rationale

The 3 adapters follow from 1 reason: a rule with 1 home holds
also for a caller that does not know it.

## Consequences

- The file writer is built. The drive adapter comes next, and then the
  format writers.
- 1 walk by descriptor serves the text copies and the plan folder, and
  later the drive adapter. It refuses a link and another device.
- A property test proves equal output before the format writers land.
- The rules of 0016, 0021, and 0023 stay, and each gets 1 home.
- Evidence: f2c1adf0, 083efb39, 60f35f12, 65a443e0, a0f3b79c, 21fe57d1,
  4c1e295c, 49697d86.
