# Find a held folder by each name of its title, and drop none for a year

Date: 2026-12-23
Status: Accepted

## Context

`tidy` reads a held folder by the cache, and `identify` compared 2 names. So
`identify` planned a second folder, without a question, beside a folder with
a suffix, with the original title of a film, or with a name that joins 2
words of the title. It also dropped a held show that the id had found, when
the arrival name held the year of a season.

## Decision

- **The names.** A held folder matches its title through each name of the
  cache entry: the title, the original title, and each pin. The name that
  `tidy` gives the folder stays the name of 0053 and 0054.
- **A joined name.** A held name that joins the words of a title, such as
  `wordword` for `Word Word`, matches without a pin when exactly 1 title of
  the cache fits. A title of the very name and year goes first. 2 titles
  that fit give a question. This supersedes the first consequence of 0058,
  that a joined name no longer matches its title. The rest of 0058 stands.
- **The year.** A year never drops a match that an id made. It decides only
  between 2 cache entries of 1 title. A side without a year fits each year,
  unless another entry of that title states the year. 2 titles that join to
  1 form are 2 titles, so the year does not choose between them. When 2
  entries fit, the command asks. It asks too when a pin of the name points
  at a title of another year, and its pin command then holds `--replace`.
- **An article.** 2 names that are equal only after 1 English article at
  the start goes, or `the` at the end goes, give a question: the cache does
  not tell whether they are 1 title. A pin of the folder name ends it. A last
  `a` or `an` is a word of the title, such as `Plan A`.
- **A show of another year.** The command asks about a held show with a year
  that no cache entry states, when the arrival has no year or that year. Only
  a pin that tells the show of the folder ends it. An id, and a pin of the
  title to the show of the other year, tell the arriving show and not the
  show of the folder.
- **A film folder of another year.** A folder whose year word is the last
  word of the title, such as `film.2049`, holds that film. So does a folder
  whose name only a pin gives, such as `old.name.2002`. A film that fits
  the year goes first. A folder with a title of the film and another year
  holds another film.

`FilmFolder` and `ShowFolder` hold the match, as 1 class holds each name
(0057), and both read the rule of the year from 1 place. An arrival name does
not match by its joined form: no folder in the library vouches for it.

## Options considered

### The folder objects of `tidy` decide for each command (chosen)

- `identify`, `add`, and `tidy` give 1 answer on 1 folder. [pro]
- A wide form of a name only selects the folders to ask, so it makes no
  wrong match. [pro]
- A joined name can fit a title that the owner did not mean. `tidy` writes a
  plan that the owner reads first. [con]

### The TMDb id in the `INFO.yaml` of each folder

- The match survives a rename to an unrelated name. [pro]
- A folder that no plan wrote has no such line. [con]
- The scan then opens files in the library, a new input to check. [con]

### A question for each folder of a doubtful name

- No command takes a joined name without the owner. [pro]
- The question comes back for each such folder, although 1 title fits. [con]

## Rationale

A second folder of 1 title is a silent fault that the owner finds late. A
question costs 1 step, and a match by 1 title costs none. The year of a name
is a claim: a season, a release, and a file name each give their own year. An
id is a fact, so it goes first. Where the facts leave 2 titles, a choice by
the tool is a guess, so the owner decides.

## Consequences

- The limit of 0054 on the year of a season ends.
- When the cache holds no year and 2 folders hold 1 show, the year of the
  arrival chooses between the 2 folders.
- A film whose cache entry lacks a year gets a question when the arrival and
  the folder differ in the year, with `--label` too.
- A season without a year, or with the year of the folder, costs the owner of
  a show and its remake 1 pin for the folder that the cache does not know.
- Limit: 2 titles of 1 name count as 1 while the cache holds 1 entry without
  a year. A cache answer with the year tells them apart.
- Limit: for an arrival of 2001, `identify` does not ask about
  `film.x.2002` or `show.x.2002` when the cache holds only the title of
  2001. The 2 years can stand for a title and its remake.
- Limit: a folder that differs from the title by an article and by the year,
  such as `the.film.x.2002` for `Film X` of 2001, gives no question. When it
  holds the arriving title, the copy gets a second folder. A question would
  cost the owner of 2 different titles 1 pin for each such folder.
- Limit: the cache entry holds no alternative titles, so a folder of such a
  title, or of a title with an article of another language, needs a pin.
- Evidence: 4ae167bd, 7a4fbf55, 216d7acf, d017633c, 7c0c26ef, 0ec017a1,
  7a6e195a, 5615e9c7, 036df9df, b41d9997, 6606e175, 32cd009a, 67bc4a6f.
