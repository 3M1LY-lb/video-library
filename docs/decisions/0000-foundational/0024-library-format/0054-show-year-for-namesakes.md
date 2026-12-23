# Give a show folder a year only when the library holds 2 shows of 1 name

Date: 2026-12-22
Status: Accepted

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

- `tidy` and `identify` read this rule from 1 class, `ShowTitle` (0057).
- A title that ends in a year word always takes the year of its cache
  entry, such as `show.1999.2001`, so that no reader takes that word for
  the year.
- `show_folder.py` reads a name that ends in a year word both ways, for
  `tidy` and `identify`: the whole name counts when no cache entry can be
  the show of the words before the year, and 2 shows give a question.
- Limit: without a year in the cache, the name of such a show is its
  title, such as `show.1999`, and a reader can take the last word for the
  year.
- Limit: a pin of the name to a show of another year hides that 2 other
  shows have that name and 1 year.
- Limit: without a year in the cache, an arrival with the year of a season
  gets a second folder.
- Evidence: 000fd436, 4cff20c8, f34a4160, 7ba4e500, b011ed9a.
- Evidence of the 2 readings: aac2b937, 212d1cce, 45b5796c, 3b1ae33a.
