# Example library

A small library of mostly empty files with synthetic names, its inputs,
and its end state: an agent runs 1 full trial on a copy with this guide.

## Cases

The files of each case are under `library/`.

- a: `in/Show.X.S01E01`, `S01E02`, `S02E01`: an arrival show, 2 seasons.
- b: `in/Show.X.S01E01.Pilot.720p-GRP.srt`: a subtitle without a
  language. It opens a ruling.
- c: `in/Show.X.S00E01.Special`: a special.
- d: `in/Show.X.Behind.The.Scenes`: an extra.
- e: `in/Show.X.Film.X.2001`: a film of a show.
- f: `in/Film.A.2001.Extended...` and `movies/film.a.2001/`: a second
  copy of a held film. `kept_entries` keeps the old entry and its CRC32.
- g: `in/C.Collection/`: 2 films of a collection, with 2 order tags.
- h: `in/Film.E.2005/`: an arrival folder with an old `INFO.yaml`: the
  plan reads no value of it. Its names hold CRC32 tags.
- i: `shows/show.y/`: a held show with old names, for `tidy`.
- j: `shows/show.y/Show.Y.S01E03.Third.mkv`: a name that is wrong only
  in letter case. `tidy` keeps it.

## Before you start

- Work on a copy of this folder, never on the folder in the checkout.
- Run the blocks below in order, in one shell session: they share the
  folder, the variables, and the function `vl` of step 1. Where each
  call starts a new shell, write the blocks in order into one script
  and run it with `bash`.
- The commands need bash and the GNU forms of `find`, `sed`, and
  `install`.
- Give each command its output paths inside the copy: `--cache`,
  `--out`, `--batch`, and `--journal`. Without `--cache`, `lookup take`
  and `tidy` use `~/.cache/video-library`.
- The tool needs Python 3.12 or later as `python3`.

## The trial

Each step gives the commands, the lines to look for when they pass, and
the purpose of the step. A command that fails exits non-zero.

### 1. Copy the folder

Start in the checkout folder.

```bash
CHECKOUT=$PWD
COPY=$(mktemp -d)/examples
cp -a "$CHECKOUT/tests/examples" "$COPY"
cd "$COPY"
vl() { python3 -I "$CHECKOUT/bin/video-library" "$@"; }
```

Passes: no output. Purpose: the trial changes the library of the copy.

### 2. Scan the library

```bash
vl inspect scan --root library --batch batch1.json
```

```text
files: 21
```

Purpose: the count shows that the copy is whole.

### 3. Write the listing and the texts

```bash
(cd library && find . -mindepth 1 -printf '%y\t%s\t%P\n') > listing1.tsv
(cd library && find . -type f \( -name '*.yaml' -o -name '*.nfo' \) \
  -exec install -D -m 644 {} ../texts1/{} \;)
wc -l < listing1.tsv
```

```text
29
```

Purpose: `plan` reads the listing and the text files of the library.

### 4. Store the facts of show Y

```bash
sed "s/FETCHED/$(date -u +%FT%TZ)/" inputs/answer-show-y.json > answer.json
vl lookup take --answer answer.json --cache cache
```

```text
taken: tv 1001, 1 season, 3 episodes
```

Purpose: `tidy` reads the episode titles of show Y from the cache.

### 5. Plan leg 1

```bash
chmod 644 inputs/streams.tsv inputs/crc32.tsv
vl plan --listing listing1.tsv --streams inputs/streams.tsv \
  --damage inputs/damage.tsv --crc32 inputs/crc32.tsv --texts texts1 \
  --catalog inputs/catalog.toml --verified-on 2001-02-03 --out plan1
```

```text
rows: 30
rulings: 1
```

Purpose: the subtitle of case b opens a ruling. `plan` takes a streams file
and a CRC32 file that only your account can write.

### 6. Settle the ruling and plan again

```bash
cat - inputs/catalog.toml > catalog1.toml <<'EOF'
[[rule]]
match = '^in/Show[.]X[.]S01E01[.]Pilot[.]720p-GRP[.]srt$'
show = 'show.x'
regular_seasons = 2
language = 'en'

EOF
vl plan --listing listing1.tsv --streams inputs/streams.tsv \
  --damage inputs/damage.tsv --crc32 inputs/crc32.tsv --texts texts1 \
  --catalog catalog1.toml --verified-on 2001-02-03 --out plan1b
```

```text
rulings: 0
```

Purpose: a rule on top of the catalog gives the subtitle its language.

### 7. Check plan 1

```bash
vl check --listing listing1.tsv --plan plan1b/plan.tsv \
  --catalog catalog1.toml
```

```text
check passed: 30 rows
```

Purpose: `check` reads the plan again against the listing and the rules.

### 8. Run leg 1

```bash
d1='--listing listing1.tsv --plan plan1b/plan.tsv --root library --journal j1'
vl preflight $d1 --catalog catalog1.toml
vl apply $d1 --catalog catalog1.toml
vl apply $d1 --catalog catalog1.toml --real
vl verify $d1
```

```text
preflight passed: 23 steps
dry run: 38 steps, nothing changed
run done: 38 steps
verify passed: 23 rows
```

Purpose: the moves, the new `INFO.yaml` files, and the removals of leg 1
land in the library of the copy.

### 9. Scan again and tidy show Y

```bash
vl inspect scan --root library --batch batch2.json
vl tidy shows/show.y --batch batch2.json --cache cache --out tidy-y
```

```text
files: 27
rulings: 1
case-only names: 1
```

Purpose: `tidy` writes a listing and a catalog for the held show. Its
ruling asks about the sample file. `tidy` also prints a plan command:
step 11 runs it with the texts folder and a fixed date.

### 10. Settle the sample ruling and write the texts

```bash
sed -i 's/^recommendation = \(.*\)$/&\noutcome = \1/' tidy-y/catalog.toml
(cd library && find . -type f \( -name '*.yaml' -o -name '*.nfo' \) \
  -exec install -D -m 644 {} ../texts2/{} \;)
grep -c '^outcome = "remove"$' tidy-y/catalog.toml
```

```text
1
```

Purpose: the outcome follows the recommendation of `tidy`, and the
texts are those of the library after leg 1.

### 11. Plan, check, and run leg 2

```bash
t='--listing tidy-y/listing.tsv'
vl plan $t --streams tidy-y/no-streams.tsv --damage tidy-y/no-damage.tsv \
  --crc32 tidy-y/no-crc32.tsv --texts texts2 \
  --catalog tidy-y/catalog.toml --verified-on 2001-02-03 --out plan2
vl check $t --plan plan2/plan.tsv --catalog tidy-y/catalog.toml
d2="$t --plan plan2/plan.tsv --root library --journal j2"
vl preflight $d2 --catalog tidy-y/catalog.toml
vl apply $d2 --catalog tidy-y/catalog.toml --real
vl verify $d2
```

```text
rulings: 0
check passed: 8 rows
preflight passed: 5 steps
run done: 8 steps
verify passed: 5 rows
```

Purpose: show Y gets its library names, and the sample moves out.

### 12. Compare the end state

```bash
(cd library && find . -mindepth 1 | sed 's#^\./##' | LC_ALL=C sort) |
  diff - expected-tree.txt && echo same
```

```text
same
```

Purpose: `expected-tree.txt` holds each path of the end state.

### 13. Undo both legs

```bash
vl undo $d2 --real
vl undo $d1 --real
cut -f3 listing1.tsv | LC_ALL=C sort > start-tree.txt
(cd library && find . -mindepth 1 | sed 's#^\./##' | LC_ALL=C sort) |
  diff - start-tree.txt && echo same
```

```text
undo done: 8 steps
undo done: 38 steps
same
```

Purpose: `undo` restores the start state, newest journal first. After
the trial, remove the folder that step 1 made with `mktemp -d`.

## What stops a first run

1. `lookup take` refuses an answer whose `fetched` lies more than 180
   days back, and a page address off the lookup site. Step 4 writes a
   fresh `fetched` and keeps the page address of the answer file.
2. `plan` stops on an arrival `INFO.yaml` that no rule gives an
   `action` (case h).
3. A subtitle stem holds the full stem of its video, the CRC32 tag
   included (case h).
4. A rule with `film_folder` needs `season = 0`, `episode`, and
   `regular_seasons` (case e).
5. The drive commands take `--listing`, not `--batch`.

## What an empty file cannot exercise

- Stream facts: an empty file holds no streams. `inputs/streams.tsv`
  stands in, with 1 row per video.
- Sizes: every file holds 0 bytes, so each check that compares sizes
  stays unexercised: actor namesakes, the sizes of `delete`, and a short
  copy. A row in `inputs/damage.tsv` stands in for a damaged file. This
  trial leaves `damage.tsv` empty.
- CRC32: `00000000` is the true CRC32 of an empty file, so the `ok` rows
  of `inputs/crc32.tsv` are honest.

## End state

- `in/` is gone.
- `shows/show.x/` holds `s00/`, `s00.film.x/`, `s01/`, `s02/`,
  `extras/`, and `INFO.yaml`.
- `movies/c/` holds 2 folders with order tags.
- `movies/film.a.2001/` holds 2 copies. Its `INFO.yaml` holds 2 CRC32
  values.
- `shows/show.y/` holds library names, and `Show.Y.S01E03.Third.mkv`
  keeps its name.
- `_removed/` holds the 2 old `INFO.yaml` files and the sample.

## The end-to-end test

`tests/e2e/test_examples.py` runs this trial on a copy in a temporary
folder and compares the end state with `expected-tree.txt`. Run it with
`pixi run e2e`. When a change of the tool changes the end state on
purpose, write the output of the step 12 pipeline before `diff` into
`expected-tree.txt`.
