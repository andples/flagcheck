# Benchmark

Experiments for the paper. Scripts are committed; downloaded sources
(`data/`) and tool outputs (`runs/`) are not. Committed copies of result
summaries are in `results/`. Methods, results and exact reproduction
commands: `docs/experiments/RECORD.md`; every run: `docs/experiments/LOG.md`.

Requires `cargo build --release` (scripts call `flagcheck segment` and
`flagcheck check`). Python 3.11+, standard library only (GECToR has its
own venv).

## Corpora

| Corpus (CORPORA name) | Script | Output |
|---|---|---|
| 10 arXiv papers, LaTeX (`latex`) | `corpus.py` | `data/papers/*.tex`, `corpus/manifest.json` |
| Injected errors (E2) | `inject.py` | `data/injected/*.tex`, `*.gold.jsonl` |
| Invented markup (`invented`) | `invent.py` | `data/invented/{clean,injected}/*.glyph` |
| 40 papers in 3 formats (`c2-latex`, `c2-markdown`, `c2-typst`) | `c2.py select`, `c2.py build` | `data/c2/<format>/`, `corpus/c2/manifest.json` |
| W&I+LOCNESS dev, real learner errors (`wi`, `wi-packed`) | `wi.py` | `data/wi/`, `data/wi-packed/`, `corpus/wi/` (licence: non-commercial, never commit data or outputs) |

Corpus rules (arXiv): cs papers first submitted July 2026 or later (after
the models' training cutoff, read from the arXiv identifier), licensed
CC BY, CC BY-SA or CC0, version 1, 2,000-15,000 words of prose, source
under 5 MB. Selection is a fixed hash order, so reruns pick the same
papers.

## Tools

| Tool | Script | Notes |
|---|---|---|
| flagcheck, flag-only | `run.py --only flagcheck` | settings via `--settings` JSON; any backend |
| suggest-then-diff (rewrite) | `suggest.py` | experiment only, never in the server; `--backend openai` for local models |
| Harper | `run.py --only harper` | default and tuned |
| LTeX+ (LanguageTool) | `ltex.py` | default and tuned; `--ngrams DIR` adds the n-gram data |
| GECToR | `gector.py` (own venv) | default and `--config bea` |

Runs go to `runs/<run>/<tool>/{clean,injected}/<file>.jsonl` with
`runs/<run>/meta.json` (commit, versions, settings, usage, cost).

## Analysis

| Script | What |
|---|---|
| `score.py RUN` | recall (by type), clean flags per 1k, with and without the markup filter |
| `stats.py RUN` | Wilson / bootstrap intervals, paired McNemar and bootstrap tests, output reliability |
| `vote.py RUN TAG` | k-of-n voting over repeated runs; `--write` saves voted flags as a tool |
| `hybrid.py RUN A B...` | combinations of two flag sources |
| `sheet.py`, `precision.py` | blind labelling sheets and precision / agreement |
| `label_server.py` | local labelling page (localhost:7385) |
| `unpack.py` | maps flags from the packed W&I copy back to essays |
| `replay.py` | E5 typing replay through the language server |
