# Read the words that Kodi cuts before the year

Date: 2026-12-24
Status: Accepted

## Context

Kodi cuts words such as `extended`, `limited`, and `3d` from a name, with each
word after them, before it reads the title. Such a word can be an edition word
or a word of the title, so `tale.extended.2001` can stand for the film
`Tale Extended` or for the film `Tale`. 0077 states which film fits a folder by
its title and its year. It does not state which title a name with such a word
has.

## Decision

The commands read 2 titles from a name: the whole title, with each word that
Kodi cuts before the year, and the cut title. A pin of the whole name goes
first, and then a film of the whole title. When no film fits the whole title,
the cut title follows the rules and the questions of 0077. When those give 1
film without a question, the command asks which film it is, and the question
names both titles. 1 pin of the whole name ends the question for a held folder,
and `--id` ends it for an arrival. A word after the year asks nothing. A 3D part
at the end of the title, such as `3D.HSBS`, asks nothing when Kodi cuts each of
its words. A layout word that Kodi keeps, as in `The.Big.Tab.3D`, is a word of
both titles. Behind a cut word, `tab` and `ou` directly before `3d` stay words
of the whole title, as in `Tale.Extended.Tab.3D`. When the cut title holds no
Latin letter and no digit, the name has no title.

## Options considered

### Read the whole title first, and ask when only the cut title fits (chosen)

- The film of the whole title gets its folder without a question about the
  cut. [pro]
- The question comes before a rename, and 1 step ends it. [pro]
- A folder whose name holds an edition word before the year needs 1 pin. [con]

### Take the cut title and print a `note:`

- No folder needs a new pin. [pro]
- The reader can miss the note. [con]

### Ask for a pin at each name with a cut word

- No name with a cut word depends on the films in the cache. [pro]
- A folder asks although exactly 1 film has its whole title. [con]

## Rationale

A word such as `extended` is an edition word in one name and a title word in
another, and the name alone does not tell which. The cache tells it when it
holds a film of the whole title. When it does not, only the reader of the
question knows the film.

## Consequences

- 1 member reads the cut words. `identify`, `add`, and the `tidy` of a film
  folder use it. A property test states the order of the titles with a model of
  its own.
- A pin of the cut title alone does not settle a folder whose name holds a cut
  word before the year. That folder needs 1 pin of its whole name.
- In `tidy`, the question comes after the other questions of a folder, so a
  folder can ask more than once. In `identify` and `add`, the questions about
  the film follow the answer. Each answer ends 1 question.
- When neither title has a film, the question about the missing film names the
  cut title only.
- A name without a year, and without a season word for a series, has no place
  where the cut words end. When no title fits the whole name, the commands take
  the cut title without a question.
- A pin settles a held folder and not an arrival. Each arrival with such a name
  needs `--id` until the cache holds its film.
- Evidence: 87770358, 119b4af6, 37afc4df, 61c5748a, 109f0370, 74711d13,
  15c3459a, 931e3ce6, e6a89b46, 2151e268.
