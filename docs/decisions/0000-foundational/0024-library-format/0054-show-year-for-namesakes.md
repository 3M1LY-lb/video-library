# Give a show folder a year only when the library holds 2 shows of 1 name

Date: 2026-12-22
Status: Proposed

## Context

2 shows can have 1 name, such as a show and its remake, and their folders
then need a year to differ. This case is far less frequent for shows
than for films, whose folders always take the year (0053).

## Decision

The name of a show folder is the title name, such as `shows/show.x/`.
When the library holds 2 shows of 1 name, the name also takes the year of
the show, such as `shows/show.x.2001/`. The library alone decides, not
the title database.

## Options considered

### The library decides (chosen)

- No change outside the library changes a name. [pro]
- Almost all show names stay short. [pro]
- A second show of a name brings a rename of the first folder. [con]

### The year always, as for films

- Films and shows follow 1 rule, and no name ever changes. [pro]
- Each show name carries a year that almost no show needs. [con]

### The count of the title database decides

- The name is ready for a second show before it arrives. [pro]
- A new entry in an outside database makes an old name wrong. [con]

## Rationale

The rename of the first folder comes only when the owner adds a second
show of that name. That event is rare, and the owner causes it.

## Consequences

- `tidy` follows this rule (000fd436).
- Not built yet: `add` and `identify` share a name form that always
  gives a show the year (5b97b0d2). A fix makes each command read 1
  shared rule (0057).
