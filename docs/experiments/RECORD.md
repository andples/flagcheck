# Experiment record

Facts for writing the paper, organised by topic. `LOG.md` is the
chronological diary with every run, failure and cost; entry IDs below
(R1, S1, ...) point into it. Numbers in `bench/results/` are the committed
copies of the run outputs. Update this file whenever a result changes.

## 1. System as evaluated

- Server: Rust, `server/`. Model: `claude-haiku-5-5` via the Messages API,
  API version 2026-10-21, structured output (`output_config.format`, JSON
  schema), `effort: medium`, thinking disabled, no sampling parameters
  (the model rejects them), `max_tokens` 8000. Prompt: `server/src/
  prompt.rs`, `PROMPT_VERSION` 2 for every benchmark run so far.
- Request layout: system prompt, then the whole document (cached
  prefix), then the paragraphs to check with ids. Documents over 60k
  estimated tokens are split into fixed overlapping windows (none of the
  10 papers needed it).
- The model returns, per error: paragraph id, verbatim quote, the 1-4
  words before it, a category (11 values), a reason of at most 5 words.
- Post-processing (deterministic, in this order): anchor the quote in the
  paragraph (exact on word boundaries, then disambiguate with the preceding
  words, then whitespace-insensitive; misspellings repeated in a paragraph
  flag every copy); drop unanchored quotes; drop category `other`; shape
  filters (spelling quote with more than one word; reason mentioning
  spelling variety; quote over 6 words); markup mask (drop flags with no
  prose letters; spelling flags touching markup); sanitise the reason so it
  cannot carry a correction.
- Settings varied in experiments: `batch` (paragraphs per request: 16
  default, 8, 4, 1), `votes` (independent runs; flag kept if overlapping
  flags occur in at least k runs), format (`unknown` = no scanner, no
  mask).
- Determinism: none. Repeated runs differ; reported as spread over runs.

## 2. Corpus (C1)

- Source: arXiv OAI-PMH, set cs, records updated 2026-10-01..02.
- Rules: primary category cs.*; licence CC BY 4.0, CC BY-SA 4.0 or CC0;
  first submitted 2026-07 or later (from the identifier's YYMM, after the
  model's June 2026 training cutoff); version 1 source; source archive
  under 5 MB; main .tex flattened (`\input`, `\include`); 2,000-15,000
  prose words (words outside flagcheck's mask). Fixed hash order picks the
  papers.
- Result: 10 papers, 68,201 prose words, 1,423 paragraphs, first submitted
  2026-08/09, 9 CC BY 4.0 + 1 CC BY-SA 4.0. IDs, titles, licences, hashes:
  `bench/corpus/manifest.json`.
- Note: arXiv accepts no Typst; the corpus is LaTeX only so far.
- Larger corpus c2 (C3 in LOG.md): 40 papers, LaTeX + pandoc-converted
  Markdown and Typst (39 each), 1,062 identical injected errors across
  formats. Not yet run.
- c2 Typst does not compile (C4 in LOG.md): typst 0.15.1 fails on all 39
  clean and 39 injected files (missing figure files; references and
  citations to labels pandoc's body-only output does not define). Text
  only; render-level claims would need fixing the files.

## 3. Injected errors (C2)

- `bench/inject.py`, version 2, rule-based, no LLM, seeded per paper.
  Prose only (outside flagcheck's mask), sites at least 40 words apart, one
  per ~250 prose words. Operator chosen first by weight, then a site.
- Operators and counts (278 total): spell-swap 59, spell-drop 58,
  spell-double 30 (all non-words per Harper's 138k-word list); agreement 55
  (is/are, was/were, has/have, does/do); a/an 25; repetition 25 (short
  function word doubled); homophone 26 (its/it's, than->then,
  their->there).
- Validity of agreement swaps (L2a): owner labelled all 55; after
  discussion with Claude (not blind), 1 is still correct English ("a
  population of players are"), 54 are errors. The invalid item is listed
  in `bench/corpus/injection-invalid.json` and left out of recall: 277
  gold errors. Other operators produce errors by construction.
- c2 (C4): the 187 agreement swaps in the 30 new papers, judged by one
  Claude subagent: 181 errors, 6 still correct English (data are; a
  compound subject; "X or Y is"; others). All 7 c2 invalid items are in
  `bench/corpus/c2/injection-invalid.json` and left out of recall.
- Bias: errors are placed only where flagcheck's own scanner sees prose.

## 4. Invented markup (E6a)

- `bench/invent.py`: every LaTeX command name -> a fixed nonsense word
  (`\cite` -> `◆vutor`), `{}` -> `⟨⟩`, option `[]` -> `⟦⟧`, `$` -> `¤`,
  `&` -> `¦`, `%` -> `;;`. Prose bytes unchanged; gold offsets mapped and
  verified byte for byte.

## 5. Baselines

- Harper 3.2.0 (harper-cli). No LaTeX support: reads .tex as plain text;
  silently stops partway on 4 of 10 papers (last lint at 0 %, 40 %, 60 %,
  89 % of the file; 54 of 278 injected errors lie after that point).
- LTeX+ 18.7.0 (LanguageTool for LaTeX), queried through its language
  server for exact ranges.
- Each in two configurations: default (US English, no dictionary) and
  tuned (US or British, whichever gives fewer flags on the clean paper,
  plus a dictionary of every word the tool flags as a misspelling at least
  twice in the clean paper: Harper 1-73 words, LTeX+ 8-37 per paper).
- On the invented format: Harper falls back to plain English; LTeX+ uses
  languageId plaintext.
- LTeX+ with LanguageTool's English n-gram data (B1): ltex-ngram-default /
  -tuned, same settings plus `ltex.additionalRules.languageModel`
  (ngrams-en-20150817, 15.4 GB unpacked). Same language and dictionary as
  ltex-tuned on every paper.
- GECToR (B2), non-LLM neural corrector: gotutiyan/gector a4a342e,
  `gotutiyan/gector-roberta-large-5k` rev 21257fa, 5 iterations; default
  thresholds (0/0) and the author's BEA-dev thresholds (bea: keep 0.0,
  min error prob 0.6). Input: raw paragraph source from `flagcheck
  segment`, sentence-split, GEC-tokenized, chunked to the 80-subword
  window; corrections diffed into flags with suggest.py's `regions`.

## 6. Metrics

- Recall (E2): an injected error is found if any flag overlaps its byte
  range. Reported overall and per operator.
- Flag rate (E1): flags per 1,000 prose words on the clean papers.
- Shared markup filter ("masked"): a flag is dropped if every letter or
  digit in it is inside flagcheck's mask. Applied to all tools.
- Precision (E1): blind labelling of sampled clean-paper flags; 30 random
  flags per tool from that tool's own flags, overlapping spans merged,
  shuffled, tool names hidden (`bench/sheet.py`, seed 1). Labels G
  genuine, O optional, F false, M markup (`labelling.md`). Strict =
  G/n, lenient = (G+O)/n, 95 % Wilson intervals. Non-genuine flags per 1k
  = flag rate x (1 - lenient).
- Agreement: Cohen's kappa on 4 labels and on G+O vs F+M.
- Voting: union of k runs' flags, keeping a flag if overlapping flags occur
  in at least m runs.
- Stability: Jaccard overlap of clean-paper flag sets between runs.

## 7. Results index (provisional where labels are involved)

| finding | numbers | entry |
|---|---|---|
| Recall rises as batches shrink | b16 0.72-0.78, b8 0.80, b4 0.86-0.89, b1 0.93; LTeX+ 0.76, Harper 0.42 | R1, R1b, S1, V2 |
| flagcheck's edge is agreement | b4 45/55 vs LTeX+ 12/55; LTeX+ better on a/an (25 vs 18) | R1b, S1 |
| Clean-paper flag rate | b16 ~4, b4 6.7, b1 8.2 per 1k; LTeX+ 10.4 tuned / 22.7 default; Harper 16 / 29 | R1, S1 |
| Single-run precision is low for every tool | flagcheck lenient 0.03-0.23; LTeX+ 0.30-0.33; Harper 0.10-0.17 (n=30 each) | L1 |
| Flags are unstable between runs | Jaccard 0.105 (b16), 0.158 (b4) | R1, V2 |
| Voting removes most false flags | b4 2-of-3: recall 0.88, 3.61 flags/1k; 3-of-3: 0.79, 0.95 | V1, V2, V3 |
| Unknown markup | flagcheck 7.6 flags/1k (recall 0.78); LTeX+ 42-178, Harper 63-172, mostly at markup | E6a |
| Mask matters little on LaTeX | no-mask b4: recall 0.84, 6.55 flags/1k vs 0.89, 6.8 | A1 |
| Labeller agreement (two Claude labellers) | kappa 0.77 (4 labels), 0.82 (binary), 79 items | L1 |
| Editor latency | 1.6-3.2 s per check without thinking; 4-9 s with | P2 |
| Typing replay (LSP, real time) | keystroke to underline median 2.17 s, p90 2.46 s (0.67/0.96 s past debounce); 336 requests/h, $0.083/h as built (chained re-runs skip debounce), ~94-105/h, ~$0.025/h debounce only; open check $0.008-0.021, all underlines 7-14 s | E5 |
| Suggest-then-diff beats flag-only | sg-b4 3 runs: recall 0.91-0.93, 0.51-0.62 clean flags/1k; 2-of-3: 0.928, 0.51; fc-b4 0.86-0.89, 6.6-6.8; flag-only better on agreement (45 vs 41/54) | A2, A2b |
| Rewrites are repeatable | clean-flag Jaccard sg 0.57 vs fc 0.16 | A2b |
| Hybrid: rewrite + flag-only voting | sg 2-of-3 + fc 3-of-3: 0.957, 1.26/1k (6 calls) | A2b |
| Suggest-then-diff on unknown markup | 0.874, 0.40/1k (fc 0.787, 7.58); one rewrite deleted markup | E6b |
| Flag-only prompt variants do not close the gap | base-rate 0.856, 3.77/1k; fix-check 0.809, 5.15/1k; sg 0.91-0.93, 0.51-0.62 | A4 |
| Real learner errors (W&I dev) | sg 0.485 recall, 5.9 flags/1k; fc 0.294, 16.0; GECToR (in-domain) 0.604, 15.9 / bea 0.466, 7.7; Harper 0.28, 23.5; LTeX+ 0.21, 19.0 | E3 |
| Document context lowers false flags, not recall | paragraph-only: fc 0.892, 8.93/1k; sg 0.910, 0.79/1k | A3 |
| LanguageTool n-grams add nothing | ltex-ngram-tuned 0.758, 11.35/1k vs ltex-tuned 0.758, 10.44; invented 0.791, 42.6 vs 41.8 | B1 |
| GECToR: strong on agreement, weak on spelling | default 0.523, 17.99/1k (invented 0.505, 6.51); bea 0.401, 2.57; agreement 47/54, spelling 40/147 | B2 |
| Cost | full corpus pass (clean + injected): b16 $0.16, b4 $0.35, b1 $1.03 | S1 |

## 8. Threats to validity (so far)

- Injected errors are synthetic and mostly easy; 1 of 55 agreement
  injections was valid English (excluded); the validity check was settled
  by discussion, not two blind labellers. c2: 6 of 187 invalid, judged by
  one Claude labeller only (no human, no second labeller).
- c2 Markdown/Typst are pandoc conversions; the Typst files do not compile,
  and 3 Typst injections sit inside pandoc's heading labels, not prose.
- 10 papers, one domain (cs), LaTeX only.
- Precision labels are from LLM labellers judging an LLM tool; no human
  labels yet (owner declined, D1). n = 30 per tool gives wide intervals.
- Suggest-then-diff rewrites can damage markup (escape slips repaired before diffing; one deleted markup run on the invented format); paragraph-only and invented-format runs are single runs.
- One model (Haiku 5.5); single runs for b8, b1, no-mask, invented.
- Injection placement uses flagcheck's mask.
- The model will retire; raw responses are kept for re-scoring
  (`--log` files under `bench/runs/*/*/logs/`).
- Clean papers contain real errors; flags on them are not all false
  (handled by labelling, not assumed).

## 9. Reproduce

```sh
cargo build --release
python3 -I bench/corpus.py --n 10          # papers + manifest
python3 -I bench/inject.py                 # injected copies + gold
python3 -I bench/invent.py                 # invented-markup copies
export ANTHROPIC_API_KEY=...
python3 -I bench/run.py r1 --only harper
python3 -I bench/ltex.py r1
python3 -I bench/run.py r1 --only flagcheck --repeats 3                       # b16
python3 -I bench/run.py r1 --only flagcheck --repeats 3 --tag fc-b4 --settings '{"batch":4}'
python3 -I bench/run.py r1 --only flagcheck --repeats 1 --tag fc-b8 --settings '{"batch":8}'
python3 -I bench/run.py r1 --only flagcheck --repeats 1 --tag fc-b1 --settings '{"batch":1}'
python3 -I bench/run.py r1 --only flagcheck --repeats 1 --tag fc-b4-nomask --settings '{"batch":4}' --format unknown
python3 -I bench/run.py r2-invented --corpus invented --only harper
python3 -I bench/ltex.py r2-invented
python3 -I bench/run.py r2-invented --only flagcheck --repeats 1 --tag fc-b4 --settings '{"batch":4}'
python3 -I bench/score.py r1; python3 -I bench/score.py r2-invented
python3 -I bench/sheet.py r1 --per-tool 30
python3 -I bench/precision.py r1 bench/runs/r1/labels-claude-a.csv bench/runs/r1/labels-claude-b.csv
```

Each run directory's `meta.json` records the commit, tool versions,
settings, token usage and cost.

## 10. Pending

- Human precision check (D1): the owner will not label. Find one person
  with strong English to label at least the 79-item subset (labelling
  page, or export `sheet.csv`); else add a different-model judge and state
  the limitation. Main claims rest on label-free measures.
- Optional: blind second labeller for the 55 injections.
