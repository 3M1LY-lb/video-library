# Give a folder name to 1 title only

Date: 2026-12-24
Status: Accepted

## Context

A film can keep a name by hand that is the cut title of its film (0076), such as
`tale.2001` for the film `Tale Extended`. That name is also the library name of
the film `Tale` of 2001. Only a person can tell which of the 2 films the folder
holds. A pin can also give a name to a title after its folder is gone. 2 folders
of 1 title can also take 1 name.

## Decision

A folder name belongs to 1 title. Each command that gives a title a name asks the
folder object of that name which title it holds, also when no folder has the name
and only a pin tells its title. The command prints a question when the answer is
another title. No flag hides that question.

A film fits a folder by its title and its year, by its title alone when the
cache holds no year of it, or by a title that is the whole name, such as
`Tale 2001` for `tale.2001`. The folder holds a film for certain only when
exactly 1 film with a valid cache entry fits, or when a pin tells which. Else
`identify`, `add`, and `tidy` ask for a pin of the whole folder name, whatever
the years of the films are.

A name by hand can be the cut title of its film only until the
cache holds another film with that library name, and `tidy` then asks for another
name. When 2 folders hold 1 title for certain, `tidy` asks for a merge.

## Options considered

### Ask the folder object at each place that takes a name (chosen)

- `FilmFolder` and `ShowFolder` already tell which title a folder holds, so no
  new reading of a name comes in. [pro]
- 1 rule covers a held folder, a folder that is gone, and 2 folders of 1
  name. [pro]
- A film that joins the cache can bring back the question on a name by
  hand. [con]

### Refuse the cut title as a name by hand

- No new name by hand can meet the name of another film. [pro]
- A library that holds such a name gets no answer. [con]
- The best name for Kodi is often the cut title, and no other film needs it
  yet. [con]

### A warning in the README only

- No code changes. [pro]
- The tool still does not ask which film has the name. [con]

## Rationale

A question costs 1 step, and it names that step. The question waits until
another film has the name, because until then no name in the library is wrong.
Only a person knows which film is in a folder, so the question asks for a pin.

## Consequences

- `identify` asks when 2 or more films with a valid cache entry fit a held folder
  and no pin tells which. A property test states when an arrival joins a held
  folder.
- A new film in the cache can open a question on a folder that had none.
- 2 films, or 2 shows, of 1 title and 1 year have 1 library name. The commands
  ask while the cache holds a valid entry of each title, but no answer gives the
  2 titles 2 names.
- The library name of a film without a year in the cache is its whole title, so
  `Tale 2001` shares the name `tale.2001` with the film `Tale` of 2001. A pin of
  the whole name tells which film a folder holds.
- For a show, the entry that states the year goes before an entry without a year.
- A pin of a folder that is gone costs 1 question when another title takes the
  name. After a name by hand, `tidy` asks again while the old pin stays.
- A pin of a title without a year can tell the title of a held folder and of a
  new folder. `identify` does not ask there, because another pin would change the
  held folder.
- Evidence: dc1fac63, daf3e02a, 5a59b25e, 8f8131f5, 3d99d0f6, 9f775ad1,
  94932427, 15fda556, 9822d603, 7669f554, d3ca5dd7, 4d76046b, fa1d9d5f,
  d253b68b, 2201b976, a171bb1a, 09d48cb3, b635fad9, da2e9c41, 7305b9ce,
  4611d5dc.
