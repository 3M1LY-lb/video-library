# Keep a film name by hand when Kodi does not read the name of the title whole

Date: 2026-12-24
Status: Accepted

> **Superseded in part** by 0077

## Context

A film folder takes its name from the title of the database and the year
(0053, 0057). Kodi cuts a name at some words after the first word, such as
`3d`, `extended`, or `pal`, and drops a file extension at the end, such as
`opus`. From `tale.3d.2001` it reads the film `tale` of 2001. `check` refuses
such a name (0004), but `tidy` wrote it without a question. It also renamed a
name by hand back to the refused name, except for a 3D copy of a title with a
3D part.

## Decision

When Kodi does not read the name of the title whole, the owner gives the film
a name by hand. `tidy` asks for that name and writes no catalog. The folder
name is the only record of the name by hand: `tidy` keeps it when Kodi reads
it whole, it holds the year and no 3D part, and the video has the name of the
folder, with or without a 3D label. When Kodi reads the library name
whole and it holds no 3D part, the film keeps no name by hand.

The name by hand can be the words that Kodi reads, such as `tale.2001`. The
question and a note name the title of the database, so the difference stays
visible. A film that has a refused name already gets the question too. An
arrival of a film that the library holds takes no name of its own: the held
folder gets its name by hand through `tidy` first.

## Options considered

### A name by hand, with the folder name as its record (chosen)

- The owner chooses the words, and Kodi finds what the owner wants. [pro]
- The library itself holds the choice: no new key and no new file. [pro]
- `tidy` already keeps such a name for a 3D copy. [pro]
- A film needs a rule by hand and a pin 1 time. [con]

### A key in the `INFO.yaml` for the name by hand

- The choice is explicit, as for the held titles of a show (0063). [pro]
- The key and the folder name hold the same fact, and can differ. [con]

### Another name by the tool, without the cut word or with joined words

- The owner does nothing. [pro]
- Without the cut word, `Tale 3D` takes the name of the film `Tale`. [con]
- Joined words, such as `tale3d`, are no words of the title. [con]

### A `check` that accepts the cut title

- Each film keeps the name of its title. [pro]
- Kodi then looks for another film, which `check` is there to prevent. [con]

## Rationale

No rule can tell which words replace a cut word, so a person chooses them. A
name in the library cannot get lost apart from the film. That is why the
folder name is the better record than a key or the lookup cache. The question
comes before the plan, because `check` finds the fault only after it.

## Consequences

- The way out is a rule by hand and a pin. A rename on the drive would leave
  the old `INFO.yaml` with the old file name, and the entry would lose its
  values.
- A rename of the folder to a name of another form brings the question back.
- 1 reading of a name, by the replay of 0004, gives the question and tests the
  name by hand. A new cut word of Kodi changes the replay alone.
- A folder whose only video has an edition label, such as `extended`, gets the
  question again, because `tidy` reads only a 3D label (0066).
- With the cut title as its name, Kodi and the tool can take the film for
  another film.
- The question covers only a name that the replay cuts. `check` can refuse a
  title for another reason, such as a word that it takes for a sample.
- Evidence: a4d7b43c, eaeb0ad6, 6277638a, 00b7df58, 6d19df70.
