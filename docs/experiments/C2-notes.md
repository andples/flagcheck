# Corpus C2: 40 papers in LaTeX, Markdown and Typst

Built 2026-12-06 with `bench/c2.py`. No API calls; downloads were arXiv
(corpus.py's 3 s spacing and User-Agent) and the pandoc release tarball.

Name clash: RECORD.md uses "C2" for the injected-errors section. Here
"c2" means the second corpus (manifest `bench/corpus/c2/manifest.json`).

## Result

| Format | CORPORA name | Papers | Prose words | Injected errors |
|---|---|---|---|---|
| LaTeX | `c2-latex` | 40 | 285,343 | 1,161 |
| Markdown | `c2-markdown` | 39 | 287,481 | 1,064 |
| Typst | `c2-typst` | 39 | 270,523 | 1,077 |

- 10 papers from c1 (68,201 words, unchanged bytes) + 30 new (217,142
  words). 38 CC BY 4.0, 2 CC BY-SA 4.0; first submitted 2026-08 (3) and
  2026-09 (37).
- Dropped from Markdown and Typst: 2609.38411 (c1 paper). pandoc fails on
  its `\def\@maketitle` (exit 64, "unexpected \end"). It stays in LaTeX, so
  for cross-format comparisons use the 39 shared papers (LaTeX on those 39:
  276,404 words, 1,124 errors).
- 1,062 injected errors are present in all three formats (same paper, same
  word, same change, same `latex_index`).
- Prose words are words outside flagcheck's mask (`flagcheck segment`, which
  picks the scanner from the extension: latex, markdown, typst). Markdown is
  a bit above LaTeX mostly because pipe/simple tables are plain text in
  Markdown, not masked. Typst is a bit below. Per-paper ratios against LaTeX
  are 0.89-1.19.
- Error types (LaTeX / Markdown / Typst): spell-swap 232/213/214,
  spell-drop 216/187/190, spell-double 130/122/123, agreement 242/223/226,
  article 125/116/117, repetition 105/98/99, homophone 111/105/108.

## Selection

Same rules as corpus.py (RECORD.md section 2): same OAI listing (set cs,
2026-10-01..02, cached in `bench/data/oai/`), same eligibility, same
sha256(id) order, v1 source, archive under 5 MB, flattened main .tex,
2,000-15,000 prose words. The 10 c1 papers come first; then the order
continues past them until there are 40.

One added rule for new papers only: both conversions must be clean enough
(below), so the formats share the paper set. Rejected while picking the 30
(manifest `rejected`, which also keeps c1's 4 rejections): 18 too large, 2
pandoc errors (2609.39337, 2609.38282: "unexpected Optimization" /
"unexpected Distillation", custom macros), 1 under 2,000 words
(2609.38252), 1 over 15,000 (2609.08062), 1 without a main .tex
(2609.38910).

## Conversion

pandoc 3.14, official static linux-amd64 build, in
`~/.local/opt/pandoc-3.14/` (tarball sha256
c5f4720cdefb3f7bdc5d07202ef579feef0d1370773c873804dd8fdaa8c4f1b8).

    pandoc -f latex -t markdown|typst --wrap=preserve -L bench/c2-abstract.lua FILE.tex

- Body only (not standalone). `c2-abstract.lua` puts the abstract back as
  an "Abstract" section at the top; without it pandoc keeps the abstract
  in metadata and a body-only output drops it. Title and authors are not
  kept (no prose).
- Runs in an empty directory: next to the source, pandoc tried to parse
  the papers' own .sty files and failed on one c1 paper.
- `--wrap=preserve` keeps LaTeX line breaks, so clean and injected
  conversions line up.
- Clean enough = pandoc exits 0 and the converted prose word count is
  0.8-1.2 times the LaTeX count. Math pandoc cannot parse stays as raw TeX
  in math delimiters (warnings only); not checked beyond the word ratio.
- Not checked: whether the Typst output compiles (no typst compiler here),
  how Markdown renders. Spot-checked by eye: headings, emphasis, citations
  (`[@key]`, `@key`), tables and math look normal. Some raw blocks remain,
  e.g. ACM CCSXML.

## Injection

- LaTeX: exactly inject.py v2 (`inject.inject`, same seed per paper id).
  The 10 c1 papers' injected files are byte-identical to
  `bench/data/injected/` (checked; manifest `same_as_c1_injected`).
- Markdown and Typst carry the same errors. For each paper the injected
  LaTeX is converted too; a word diff between the converted clean and
  converted injected text locates each change; changes are paired with
  the LaTeX gold by a common subsequence of (original, injected) and kept
  only if most words within 200 bytes also occur near the LaTeX site.
  The injected file is then the converted clean file with only those
  changes applied (so it differs from clean by exactly the gold edits).
- A change is kept only where its word is unmasked prose in that format
  (flagcheck segment of the clean file, and again of the injected file).
- Lost per format (manifest per paper: `not_found`, `masked`,
  `stray_diffs`): Markdown 48 not found + 12 masked, Typst 42 + 5. Not
  found = in text pandoc drops (e.g. custom environments) or the pairing
  check failed. `stray_diffs` (19 / 25) are diff hunks with no gold match,
  mostly gold text that pandoc repeats; they do not enter the files.
- Density stays about one per 250 prose words; the 40-word minimum gap
  holds in LaTeX word positions, approximately in the others.
- Every gold line has `latex_index`, its index in the paper's LaTeX gold.
  Gold files verified: each range holds the injected text and replacing
  all ranges with the originals gives the clean file byte for byte (3,302
  gold lines, all formats).
- `bench/corpus/c2/injection-invalid.json` carries over the one c1 item
  judged still-correct English (2609.39426, index 26, is -> are; present
  in all three formats). The validity check of the agreement injections in
  the 30 new papers (187 in LaTeX) was done 2026-12-07 (LOG C4): 6 judged
  acceptable English and added; 7 items in all. The scorer reads this
  file, keyed by `latex_index`.

## Script changes

- New: `bench/c2.py` (`select`, `build`), `bench/c2-abstract.lua`.
- `bench/score.py`: CORPORA gains `c2-latex`, `c2-markdown`, `c2-typst`;
  per-format files and prose words come from the c2 manifest; the c2
  invalid list is keyed by `latex_index`. The old corpora behave as
  before: scoring copies of r1 and r2-invented with the old and new
  score.py gave byte-identical scores.json and output.
- `bench/ltex.py`: language id markdown for .md, typst for .typ (LTeX+
  18.7 has a Typst parser); .tex and .glyph unchanged.
- run.py needs no change (`--corpus` takes the new names). Harper lints
  .md and .typ.

## Reproduce

```sh
cargo build --release
# pandoc: https://github.com/jgm/pandoc/releases/download/3.14/pandoc-3.14-linux-amd64.tar.gz
#   tar xzf ... -C ~/.local/opt     (or set PANDOC=/path/to/pandoc)
python3 -I bench/c2.py select --n 40   # downloads to bench/data/c2/src, manifest
python3 -I bench/c2.py build           # conversions, injection, gold, totals
python3 -I bench/run.py c2l-r1 --corpus c2-latex --only harper
python3 -I bench/run.py c2m-r1 --corpus c2-markdown --only harper
python3 -I bench/run.py c2t-r1 --corpus c2-typst --only harper
python3 -I bench/score.py c2m-r1
```

`build` is deterministic (rerun gave identical files and manifest).
`select` reuses downloads already in `bench/data/c2/src`.

## Open points

- Agreement validity for the 30 new papers: done (LOG C4).
- flagcheck binary used for segmentation: rebuilt 2026-12-07 after the
  Typst label fix (LOG C5); LaTeX and Markdown unchanged, Typst 1,077 ->
  1,074 injected errors. A change to the scanners
  changes prose counts and which injections count as prose.
- Markdown and Typst are converted LaTeX, not documents written in those
  formats; their markup is pandoc's style (e.g. `{reference-type="ref"}`
  attributes, `#emph[...]`). Say so when reporting format results.
- Typst files do not compile (LOG C4: missing images, citations without a
  bibliography, references to labels pandoc dropped). They are valid as
  text to check, not as documents.
