# Experiment log

Every experiment, in order, including failures and bugs found by them.
Each entry: date, who ran it, code commit, data, settings, result, cost,
where the raw outputs are. Raw outputs under `bench/runs/` are kept locally
(not committed) until the data release is decided.

Labelling so far is by Claude, not blind, one labeller. Treat P-entries as
pilots that shaped the tool, not as results.

---

## V1 - Pipeline checks without a model (2026-11-15, Claude)

- Commit c8facd2. Mock backend; fake local endpoint returning
  Messages-API-shaped replies.
- LSP over stdio: UTF-16 positions correct on a line with an emoji; flags
  carried over while editing; "Ignore" / "Add to word list" work.
- Fake Anthropic reply: a leaked correction (`should be "receive"`) was cut
  to "misspelled"; a flag inside `\cite{}` dropped (mask); an invented quote
  dropped (anchoring).
- Engineering checks only; no numbers for the paper.

## P1 - First real Haiku run, owner's notes (2026-11-18, owner, Mac)

- Commit 34d55dc. Prompt v1. Haiku 5.5, effort low, adaptive thinking (then
  the default), document context, batches of 16.
- Data: owner's DeepRL reading notes, Typst, 54 lines, British spelling,
  maths and RL acronyms. Not committed (owner's text). Gold: 19 errors
  (15 misspellings, 4 grammar), 2 optional (lowercase proper nouns),
  labelled by Claude.
- Result: 18 flags, 14 genuine, 4 false (78 % precision), 14/19 found.
  False: `optimisers` (British), `million` ("unclear wording", category
  other), `flickering`, `Stable` (word choice).
- 3 requests, 1.8-3.0 s each; thinking tokens 0 on all three. Prompt cache:
  first request wrote 2,420 tokens, the next two read them.
- Led to prompt v2 (7c8c47e): both spelling varieties correct, word choice
  only for clearly wrong words, category `other` removed.

## P2 - Live editing in Zed (2026-11-18, owner, Mac)

- Commits 590b516 / 363b202 / 57c0149. Prompt v2, effort low, adaptive
  thinking. Same notes file plus 6-8 repeated junk test lines.
- Before 363b202: a misspelling repeated across identical lines was
  dropped as "quote ambiguous" (8 drops in one check). Fixed: misspellings
  flag every occurrence; other categories every occurrence with the same
  preceding words.
- Latency by thinking tokens (one request each, 1-16 paragraphs):

  | thinking tokens | latency |
  |---|---|
  | 0 | 1.6-3.2 s |
  | 505-1,107 | 4.0-8.8 s |

  Haiku chose to think on some requests and not others at effort low.
  Owner's impression: "at least 5 seconds" from typing to underline
  (1.5 s debounce + request).
- Opening the file sent three batches in parallel: all three show
  `cached 0`, i.e. each wrote the cache. Fixed in 57c0149 (first batch per
  context window runs alone).
- Led to: thinking off by default (57c0149).

## P3 - Harper 3.2.0 on the same notes (2026-11-18, Claude)

- harper-cli 3.2.0 (GitHub release binary), `lint --format compact`,
  empty user dictionary.
- Configurations and results (same gold, same labeller):

  | config | flags | genuine | optional | false | recall |
  |---|---|---|---|---|---|
  | default (US) | 40 | 14 | 2 | 24 | 14/19 |
  | British | 37 | 14 | 2 | 21 | 14/19 |
  | British + 8-word dictionary | 18 | 14 | 2 | 2 | 14/19 |

  Dictionary: DeepRL, DQN, DRQN, NN, POMDP, MDP, RMSPROP, ADADELTA.
- Harper false flags: acronyms (19 of 21 in the British run) and two
  style rules (long sentence, lowercase list item). Nothing in Typst maths.
- Harper found 0 of 4 grammar errors; P1 found 2. Harper found 3
  misspellings P1 missed; P1 found `updatind`, which Harper missed.
- Takeaway for the paper: precision advantage disappears against a tuned
  baseline; the defensible claim is no-setup precision close to tuned
  baselines plus grammar coverage. E1 must report default and tuned.

## P4 - Prompt v2 configuration sweep (2026-11-18, Claude)

- Commit 7c8c47e..ada4ea5 binary (prompt v2, before the shape filters).
  Same notes file (lines 1-54, no junk lines). 3 runs per config, CLI
  `flagcheck check --json`, scored with `score_pilot.py` (overlap with
  gold token on the same line).

  | config | found | false | precision |
  |---|---|---|---|
  | low, thinking off | 17 / 17 / 16 | 7 / 7 / 7 | ~70 % |
  | low, adaptive thinking | 10 / 11 / 16 | 1 / 1 / 4 | 76-92 % |
  | medium, thinking off | 16 / 16 / 17 | 8 / 4 / 6 | 67-81 % |

- Adaptive thinking: in 2 of 3 runs the last batch (11 paragraphs) came
  back with no flags or one empty placeholder, with 0 thinking tokens.
  Recall therefore swings from 10 to 16. Kept off.
- Offline simulations on the saved outputs:
  - 2-of-3 vote over the low runs: 17 found, 5 false (74-78 %).
  - Shape filters (spelling quote with more than one word; reason
    mentions spelling variety; quote over 6 words): low 73-81 %,
    medium 76-89 %, at most one genuine flag lost per run.
- Recurring false flags with thinking off: "Frame stacking" as spelling
  (every run), `randomises` / `generalise` as "spelling variant
  inconsistent" (the v2 rule did not stop it), whole-sentence quotes.
- Never found in any run: `agents` for `agents'`.
- Led to: shape filters (67548e8), default effort medium (0f35fb8).
- Cost: about 2 cents for 15 runs.

## P5 - New default, real runs (2026-11-18, Claude)

- Commit 0f35fb8. Medium, thinking off, shape filters. 2 runs.

  | run | found | optional | false | precision |
  |---|---|---|---|---|
  | 1 | 15 | 2 | 6 | 65-74 % |
  | 2 | 15 | 1 | 4 | 71-76 % |

- Worse than the P4 simulation: the model quoted `Frame` alone, and
  several false flags had a category contradicting the reason
  ("spelling: wrong word choice", "spelling: unnecessary colon").
- Conclusion: run-to-run spread on one file (about 65-80 % precision,
  15-17 found) is as large as differences between configurations. Stop
  tuning on this file.
- Raw outputs for P3-P5: `bench/runs/pilot-2026-11-18/` (local).

## C1 - Benchmark corpus, first 10 papers (2026-11-18, Claude)

- Commit ff7ec89. `bench/corpus.py`. arXiv OAI-PMH listing, set cs,
  datestamps 2026-10-01 to 2026-10-02 (records updated in that window).
- Eligibility: primary category cs.*, licence CC BY 4.0, CC BY-SA 4.0 or
  CC0, first submitted July 2026 or later, version 1 source under 5 MB,
  main .tex flattened (`\input`, `\include`), 2,000-15,000 prose words
  (counted outside flagcheck's mask).
- Bug found: the OAI `created` field is not the version-1 date (a 2017
  paper showed created 2026-09-29), so two January 2026 papers
  (2601.16294, 2601.08710) first passed. Fixed by reading the month from
  the identifier; both rejected. Eligible pool: 463 papers.
- Rejected while filling: 2609.39666 (16,666 words), 2609.38340 (7.0 MB
  source).
- Selected: 10 papers, 68,201 prose words, 9 CC BY 4.0 and 1 CC BY-SA 4.0,
  all first submitted 2026-08 or 2026-09. List, hashes and licences in
  `bench/corpus/manifest.json`.
- Note: all LaTeX. arXiv does not accept Typst sources; Typst and Markdown
  need another source.
- Download: about 19 MB.

## C2 - Error injection, version 2 (2026-11-18, Claude)

- `bench/inject.py`, VERSION 2. Rule-based, no LLM. Prose only (outside
  flagcheck's mask), sites at least 40 words apart, one error per ~250
  prose words, RNG seeded per paper.
- Operators: spell-swap, spell-drop, spell-double (non-words only, checked
  against Harper 3.2.0's 138k-word list), agreement (is/are, was/were,
  has/have, does/do), article (a/an), repetition (short function word),
  homophone (its/it's, than->then, their->there).
- Version 1 picked a site first and then an operator: 90 % of errors were
  misspellings because grammar operators rarely matched the site. Version
  2 picks the operator first, then a matching site.
- Result: 278 errors in 10 papers. spell-swap 59, spell-drop 58,
  spell-double 30, agreement 55, homophone 26, article 25, repetition 25.
- Known validity problem: some agreement swaps stay acceptable (collective
  nouns, e.g. "The egregious set were constructed"; "a population of
  players are"). Needs a validity check; report the invalid rate and
  exclude invalid items from recall.
- Uses flagcheck's own mask to place errors. Bias: errors are never placed
  where flagcheck thinks there is markup. Same for every tool scored.

## R1 - First benchmark run: flagcheck x3 and Harper on 10 papers (2026-11-18, Claude)

- Commit 02b600a (server unchanged since 8f700af). Corpus C1 (10 papers,
  68,201 prose words), injection C2 (278 errors). Outputs:
  `bench/runs/r1/` (local), scores in `bench/runs/r1/scores.json`.
- flagcheck: defaults (Haiku 5.5, prompt v2, effort medium, thinking off,
  shape filters, document context, batches of 16), 3 independent runs, each
  on the clean and the injected copy of every paper. 564 requests,
  1.45M input + 16.7M cache-read + 0.55M cache-write + 0.20M output
  tokens, 0 thinking tokens. Cost $0.48. Wall time 9 min (4 papers in
  parallel).
- Harper 3.2.0: `harper-us` = defaults; `harper-tuned` = dialect with fewer
  lints on the clean paper (British for 2 papers) plus a per-paper
  dictionary of every word Harper flags as a misspelling at least twice in
  the clean paper (1-73 words per paper). Harper reads .tex as plain text
  (no LaTeX support).
- "masked" = the shared markup filter: a flag is removed when all its
  letters and digits are inside flagcheck's mask. Applied to every tool.

  E2 recall (injected errors found, any overlapping flag):

  | tool | recall | agreement | article | homophone | repetition | spelling (all) |
  |---|---|---|---|---|---|---|
  | flagcheck r1 / r2 / r3 | 0.72 / 0.78 / 0.75 | 30-36 /55 | 13-17 /25 | 18-22 /26 | 15-19 /25 | 119-128 /147 |
  | harper-us | 0.42 | 8/55 | 16/25 | 7/26 | 10/25 | 76/147 |
  | harper-tuned | 0.42 | 8/55 | 16/25 | 7/26 | 10/25 | 76/147 |

  E1 flags per 1,000 prose words on the clean papers (not yet labelled):

  | tool | raw | masked |
  |---|---|---|
  | flagcheck (mean of 3) | 3.9 | 3.9 |
  | harper-tuned | 22.0 | 16.0 |
  | harper-us | 40.5 | 29.1 |

- Harper stops partway on 4 papers (last lint at 0 %, 40 %, 60 %, 89 % of
  the file); 54 of the 278 injected errors lie after that point. Example:
  2609.39222, nothing after line 19 of 898, where author lines contain
  `\texorpdfstring{$^{1*}$}{}`. Cause not confirmed (likely an unbalanced
  `$` read as maths). Restricted to the text Harper checks, its recall is
  about 117/224 = 0.52. Report both.
- Run-to-run stability of flagcheck on the clean papers is low: mean
  Jaccard overlap of flag sets between runs 0.105; per paper, runs share
  2 of 10, 9 of 19-27, 4 of 22-29, 16 of 42-46 flags. Recall varies less
  (0.72-0.78). Unchanged paragraphs are cached in the editor, so users see
  stable flags; the benchmark sees the variance. Motivates voting (E4).
- flagcheck raised fewer non-gold flags on the injected copies
  (115-165) than on the clean copies (230-290). Not explained yet.
- Labelling sheet: `bench/runs/r1/sheet.csv`, 176 items (60 sampled per
  tool from masked clean flags, overlapping spans merged, shuffled,
  seed 1). Pool sizes: flagcheck 794 (3 runs), harper-tuned 1,089,
  harper-us 1,983. Key in `sheet_key.json` (labeller must not open).

## R1b - LTeX+ added to R1 (2026-11-18, Claude)

- Commit 8345871. ltex-ls-plus 18.7.0 (bundled Java), driven through its
  language server (`bench/ltex.py`) for exact ranges; the CLI prints only
  start positions. Check: language-server diagnostic counts match the CLI.
- `ltex-default` = en-US, no dictionary. `ltex-tuned` = en-US or en-GB,
  whichever gives fewer diagnostics on the clean paper (en-GB for 2
  papers, the same 2 as Harper), plus a dictionary of words flagged as
  misspellings at least twice in the clean paper (8-37 words). Cost $0.

  | tool | recall | clean flags / 1k words (masked) |
  |---|---|---|
  | flagcheck r1 / r2 / r3 | 0.72 / 0.78 / 0.75 | 4.2 / 3.4 / 4.0 |
  | ltex-default | 0.76 | 22.7 |
  | ltex-tuned | 0.76 | 10.4 |
  | harper-tuned | 0.42 | 16.0 |
  | harper-us | 0.42 | 29.1 |

  Recall by type, flagcheck (3 runs) vs LTeX+:

  | type | flagcheck | LTeX+ |
  |---|---|---|
  | agreement | 29-36 /55 | 12/55 |
  | homophone | 18-22 /26 | 16/26 |
  | article | 13-17 /25 | 25/25 |
  | repetition | 15-19 /25 | 22/25 |
  | spelling (3 operators) | 119-128 /147 | 135/147 |

- Overall recall is the same as LTeX+. LTeX+ wins on mechanical errors
  (a/an, doubled words, non-words); flagcheck wins on agreement. The tools
  miss different errors, so a union would beat both (not yet computed).
- flagcheck missing a/an errors that a rule catches 25/25 is unexpected;
  inspect the misses before the next run.
- The recall advantage over rule-based checking shown against Harper does
  not hold against LTeX+, the proper LaTeX baseline. What remains to test:
  precision on clean text (sheet), and setup cost (default vs tuned).
- Sheet rebuilt with LTeX+: `bench/runs/r1/sheet.csv`, 239 items, 50
  sampled per tool (flagcheck pooled over 3 runs), seed 1. Pool sizes:
  flagcheck 794, ltex-tuned 712, harper-tuned 1,089, ltex-default 1,548,
  harper-us 1,983.
- a/an misses (flagcheck r1, 12 of 25): genuine misses, not anchoring
  failures. No flag near 10 of them ("a explicit", "an code-hosting",
  "an policy model"); for 2 the model flagged the next word instead
  (`single`, `fair outcome`), which the overlap rule counts as a miss.
  Hypothesis: 16 paragraphs per request makes the model skim. Test batch
  size in E4; consider a lenient "adjacent token" match as a secondary
  score.

## S1 - Batch-size sweep (2026-11-18, Claude)

- Commit efe8d12 (CLI now sends a file's batches in parallel after the
  first per context; same requests and settings otherwise, checked
  identical output with the mock backend). Defaults except `batch`. One
  run each. Batch 16 = R1 (3 runs). Batch 1 on the injected copies only,
  to limit cost.

  | paragraphs per request | recall | clean flags / 1k | non-gold flags on injected | requests | cost |
  |---|---|---|---|---|---|
  | 16 (R1, 3 runs) | 0.72-0.78 | 3.4-4.2 | 115-165 | 564 (3 runs) | $0.48 (3 runs) |
  | 8 | 0.80 | 5.2 | 190 | 366 | $0.27 |
  | 4 | 0.89 | 6.8 | 288 | 722 | $0.32 |
  | 1 (injected only) | 0.93 | - | 439 | 1,423 | $0.50 |
  | LTeX+ tuned, for reference | 0.76 | 10.4 | 708 | - | - |

  Recall by type:

  | type | b16 (3 runs) | b8 | b4 | b1 | LTeX+ |
  |---|---|---|---|---|---|
  | agreement | 29-36 | 40 | 45 | 48 | 12 /55 |
  | article | 13-17 | 13 | 18 | 20 | 25 /25 |
  | homophone | 18-22 | 17 | 20 | 22 | 16 /26 |
  | repetition | 15-19 | 19 | 23 | 25 | 22 /25 |
  | spelling | 119-128 | 133 | 140 | 144 | 135 /147 |

- Hypothesis from R1b confirmed: with many paragraphs per request the
  model skims. Recall rises steadily as batches shrink; at 4 or fewer it is
  well above LTeX+ overall and on agreement (45-48 vs 12), level or close
  on everything else except a/an (18-20 vs 25).
- The cost: more flags. Non-gold flags on the injected copies rise from
  ~130 to 439; clean flags from ~4 to 6.8 per 1k words at batch 4. Whether
  the extra flags are genuine is unknown until labelled.
- Cache writes were 0 for b4 and b1 because the previous run had just
  warmed the same prefixes; a cold run costs slightly more.
- Live editing already sends only the changed paragraph (batch 1); only a
  file's first check uses batch 16. So editor behaviour is closer to b1
  than to the R1 default.
- Single runs; R1's run-to-run spread at b16 was 0.72-0.78, far smaller
  than the trend.
- Batch 1 on the clean copies, run afterwards (same commit): 560 flags,
  8.2 per 1k words; 1,423 requests, $0.53 (both batch-1 runs together
  $1.03). Full row: batch 1 = recall 0.93, 8.2 clean flags per 1k words,
  against LTeX+ tuned 0.76 and 10.4. Clean flag rate by batch size:
  16: 3.4-4.2, 8: 5.2, 4: 6.8, 1: 8.2.

## E6a - Invented markup format (2026-11-18, Claude)

- Commits 6ffc2c5 (`bench/invent.py`), 2c7948c (runner). Run
  `bench/runs/r2-invented/`, corpus `invented`.
- The 10 papers (clean and injected) rewritten mechanically into a markup
  no model has seen: every LaTeX command name becomes a fixed nonsense
  word (`\cite` -> `◆vutor`, `\section` -> `◆rimelka`, `\emph` ->
  `◆wimgu`), braces -> `⟨⟩`, option brackets -> `⟦⟧`, `$` -> `¤`, `&` ->
  `¦`, `%` -> `;;`. Prose bytes unchanged; all 278 gold spans mapped and
  verified byte-for-byte.
- flagcheck: new `unknown` format (paragraphs at blank lines, no mask,
  format named "unknown-format" in the prompt), batch 4, otherwise
  defaults, 1 run. $0.47 (680 requests incl. cache writes). Harper and
  LTeX+ in plain-text mode (Harper: "could not detect language ID; falling
  back to PlainEnglish"; LTeX+: languageId plaintext), default and tuned
  as in R1.

  | tool | corpus | recall | clean flags / 1k words | clean flags at markup |
  |---|---|---|---|---|
  | flagcheck b4 | LaTeX (mask) | 0.89 | 6.8 | - |
  | flagcheck b4 | invented (no mask) | 0.78 | 7.6 | 15 % |
  | LTeX+ tuned | LaTeX | 0.76 | 10.4 (masked) | - |
  | LTeX+ tuned | invented | 0.79 | 41.8 | 65 % |
  | LTeX+ default | invented | 0.79 | 178.2 | 81 % |
  | Harper tuned | invented | 0.83 | 63.4 | 58 % |
  | Harper default | invented | 0.83 | 171.6 | 65 % |

  "At markup" = an invented-markup character within 3 bytes of the span
  (a proxy for markup artefacts until labelled).

- On a format nobody has a parser for, rule-based checkers flag the markup:
  LTeX+ goes from 10 to 42-178 flags per 1k words, Harper to 63-172, most
  of them at markup. flagcheck goes from 6.8 to 7.6, 15 % at markup.
- flagcheck's recall drops from 0.89 to 0.78 (agreement 45 -> 36, a/an
  18 -> 14, spelling 140 -> 126 of 147). Baseline recall rises (Harper
  0.42 -> 0.83) because in plain-text mode they check every line,
  including the parts Harper skipped in LaTeX; their findings are buried
  in 4-17x more flags.
- Single runs.

## A1 - Mask ablation on LaTeX (2026-11-18, Claude)

- Commit 2c7948c. flagcheck batch 4 on the real LaTeX corpus with
  `--format unknown` (no scanner, no mask), 1 run, $0.39. Run
  `bench/runs/r1/fc-b4-nomask-r1`.

  | flagcheck b4 on LaTeX | recall | clean flags / 1k (raw) | after applying the mask |
  |---|---|---|---|
  | with scanner and mask | 0.89 | 6.8 | 6.8 |
  | no scanner, no mask | 0.84 | 6.55 | 6.1 |

- The mask removes only about 0.45 flags per 1k words: the model itself
  ignores LaTeX markup almost entirely. Most of flagcheck's markup
  robustness comes from the model, not the hand-written scanner.
- Recall falls 0.89 -> 0.84 without the scanner, probably because
  paragraphs are then split only at blank lines (headings, list items,
  environments merge into bigger units). Not tested further.
- Together with E6a: on LaTeX the model alone loses 5 points of recall; on
  an unseen format, 11 points, while flag volume stays flat.

## L1 - Provisional precision labels from blind Claude labellers (2026-11-18, Claude)

- Commit c6673d4. Sheet `bench/runs/r1/sheet.csv` rebuilt with 30 random
  clean-paper flags per tool (9 tools: flagcheck b16 pooled over 3 runs,
  b8, b4, b1, b4 no-mask, LTeX+ default/tuned, Harper default/tuned),
  merged where spans overlap: 265 items. Guidelines:
  `docs/experiments/labelling.md`.
- Labeller A: a Claude subagent (Claude Code, subscription, not the API
  key) that read only the guidelines and the sheet, labelled all 265.
  Labeller B: a second, independent subagent, same rules, labelled a
  random 79-item subset (seed 7). Neither saw tool names. Cost $0 API.
- Agreement A vs B on 79 items: raw 0.89, Cohen's kappa 0.77 (four
  labels), 0.82 (G+O vs F+M).
- Precision per tool from its own 30-flag sample (labeller A):

  | tool | G | O | F | M | strict | lenient |
  |---|---|---|---|---|---|---|
  | flagcheck b16 (3 runs) | 0 | 1 | 25 | 4 | 0.00 | 0.03 |
  | flagcheck b8 | 1 | 4 | 24 | 1 | 0.03 | 0.17 |
  | flagcheck b4 | 1 | 2 | 26 | 1 | 0.03 | 0.10 |
  | flagcheck b1 | 1 | 6 | 22 | 1 | 0.03 | 0.23 |
  | flagcheck b4 no mask | 3 | 1 | 24 | 2 | 0.10 | 0.13 |
  | LTeX+ tuned | 1 | 9 | 14 | 6 | 0.03 | 0.33 |
  | LTeX+ default | 0 | 9 | 17 | 4 | 0.00 | 0.30 |
  | Harper tuned | 0 | 3 | 9 | 18 | 0.00 | 0.10 |
  | Harper default | 0 | 5 | 14 | 11 | 0.00 | 0.17 |

  95 % Wilson intervals are wide (n = 30; e.g. 0.10 -> 0.03-0.26). Full
  output: `bench/runs/r1/precision-labels-claude-a.json`.
- Audit (Claude, not blind, 14 flagcheck items labelled F): the labels
  hold. Typical false flags are correct sentences: "which obtains",
  "it increases", "correctly identify", "decouples". This is LLM
  over-correction appearing in detection.
- Clean published papers contain few real errors, so precision is low for
  every tool; the comparable number is non-genuine flags per 1k words
  (rate x (1 - lenient)): flagcheck b16 ~3.8, b4 ~6.1, b1 ~6.3;
  LTeX+ tuned ~7.0; Harper tuned ~14.4.
- Caveat: LLM labellers judging an LLM tool; to be checked against the
  owner's labels on the same sheet.

## V1 - Voting, simulated on R1's three batch-16 runs (2026-11-18, Claude)

- No new API calls. A flag is kept if overlapping flags appear in at
  least k of the 3 runs (mask filter applied to clean flags).

  | k of 3 | recall | clean flags / 1k | labelled flagcheck sample kept |
  |---|---|---|---|
  | 1 (union) | 0.88 | 9.7 | 30/30 (25 F, 4 M, 1 O) |
  | 2 | 0.80 | 1.55 | 4/30 (3 F, 1 O) |
  | 3 | 0.58 | 0.38 | 0/30 |

- 2-of-3 voting keeps recall (0.80, above every single run's 0.72-0.78)
  while cutting clean flags by about 60 % and removing 26 of the 30
  labelled flags, nearly all false. False flags are mostly one-off; real
  errors are flagged consistently (matches the R1 Jaccard of 0.105).
- Next: batch 4 with 3 runs, to measure voting where single-run recall is
  highest.

## V2 - Batch 4, three runs, voting (2026-11-18, Claude)

- Commit 2c7948c (defaults for .tex unchanged since efe8d12), batch 4,
  runs r2 and r3 added to S1's r1. Cost of the two new runs $0.71 (all
  three: $1.04, 2,166 requests). Voting output:
  `bench/runs/r1/voting-fc-b4.json`.
- Single runs: recall 0.885 / 0.874 / 0.856, clean flags 6.6-6.8 per 1k,
  clean-flag Jaccard between runs 0.158.

  | rule | recall | clean flags / 1k | labelled b4 sample kept (of 30) |
  |---|---|---|---|
  | any single run | 0.86-0.89 | 6.6-6.8 | 30 (26 F, 1 M, 2 O, 1 G) |
  | 1 of 3 (union) | 0.92 | 15.3 | 30 |
  | 2 of 3 | 0.88 | 3.65 | 13 (10 F, 1 M, 1 O, 1 G) |
  | 3 of 3 | 0.79 | 0.98 | 3 (1 F, 1 O, 1 G) |

  2 of 3 by type: agreement 45/55, a/an 18/25, homophone 21/26,
  repetition 22/25, spelling 139/147.

- 2-of-3 keeps single-run recall and halves clean flags; the 17 labelled
  flags it drops are all F or M. 3-of-3 still beats LTeX+ tuned on recall
  (0.79 vs 0.76) with about a tenth of its clean flags (0.98 vs 10.4 per
  1k).
- Estimated non-genuine flags per 1k (rate x share of kept sample not G/O):
  2-of-3 ~3.1, 3-of-3 ~0.3; LTeX+ tuned ~7.0. The surviving samples are
  small (13 and 3), so these are rough.
- Cost in the editor: 3 requests per check instead of 1.

## T1 - Owner labelling set up (2026-12-02, Claude)

- Commit ec18663: `bench/label_server.py`, a local page (localhost:7385)
  for blind labelling. Flags task: the 265-item sheet from L1, the 79
  items labelled by Claude labeller B shown first, keys G/O/F/M, writes
  `bench/runs/r1/labels-owner.csv` after every key. Injections task: the
  55 agreement injections (shows the change, e.g. "is -> are"), keys
  E (still an error) / C (correct English), writes `injection-owner.csv`
  keyed `paper:byte_offset`. The page receives only id, paper, context
  (and the change for injections), never tool names.
- Result summaries committed to `bench/results/` (8f54bb2).
- `docs/experiments/RECORD.md` added: the paper-oriented record (methods,
  metrics, results index, threats, reproduction).

## L2a - Injection validity check (2026-12-02, owner, then discussion)

- Owner labelled all 55 agreement injections on the labelling page
  (`injection-owner.csv`): 46 still an error, 9 correct English.
- Owner then asked Claude whether it agreed (the injection task is
  separate from the blind flags comparison, so this does not affect L1/L2).
  Claude's view: 8 of the 9 are still errors, all of the same kind,
  agreement attraction ("the average number of judge calls per case are
  lower", "a substantial fraction of the variance are distributed",
  "values X and Y ... has the same distribution", checked in full
  context). One is acceptable English: "if a population of players are
  sufficiently prosocial" (notional agreement with a collective noun).
  Owner accepted this: final 54 errors, 1 invalid
  (`injection-final.csv`, which keeps the owner's original label per
  item).
- Not a blind two-labeller adjudication: the final labels come from
  discussion. A blind second labeller on the 55 items was offered and not
  yet run.
- `bench/corpus/injection-invalid.json` lists the invalid item;
  `score.py` now leaves it out of recall for every corpus copy. Effect:
  277 gold errors; recall changes by at most 0.003 (b4 0.885 -> 0.888,
  LTeX+ tuned 0.755 -> 0.758); agreement denominators 54. Voting numbers
  in V1/V2 were computed before the exclusion (shift of the same size).
- Invalid rate of the agreement operator: 1/55 (about 2 %); other
  operators not checked (a/an, doubling, non-words, than/then, its/it's,
  their/there are errors by construction).
- 2026-12-02: owner asked whether spaces around the highlighted span
  count. They were display padding added by `sheet.py` (one space each
  side of the span). Page fixed to drop the padding (saved labels
  unaffected); guideline added: flags only about source whitespace are F,
  since LaTeX collapses spaces. Owner had labelled 3 flag items before
  the fix.

## D1 - Decision on human labelling (2026-12-04, owner)

- Owner will not label the flags sheet: not confident in their grammar
  judgement (the L2a discussion showed agreement-attraction cases where
  they differed from a copy editor). Their 3 flag labels are kept in
  `labels-owner.csv` but not used.
- Plan agreed: the paper's main claims rest on label-free measures
  (recall on injected errors, flags per 1k words on clean published papers
  as an upper bound on false flags, invented-format results measured
  automatically, voting and stability). Precision labels: preferably one
  person with strong English labels at least the 79-item subset (labelling
  page or exported sheet) to validate the Claude labellers; otherwise
  Claude labellers plus a different-model judge, with the limitation
  stated.

## A2 - Flag-only vs suggest-then-diff, run 1 (2026-12-04, Claude)

- Commit 1a0e8de, `bench/suggest.py` (bench only; calls the API directly so
  the server and CLI can never produce corrections). Same model and settings
  as fc-b4: Haiku 5.5, batch 4, effort medium, thinking off, max_tokens
  8000, whole document as cached context, first batch per paper alone then
  4 at a time. Prompt: flagcheck's prompt v2 scope rules word for word, task
  changed to "return every listed paragraph with only its spelling and
  grammar errors corrected; change nothing else" (JSON: paragraph, text).
  flag-only prompt untouched (PROMPT_VERSION 2).
- Flags: word-level `difflib` diff (whitespace tokens) of each rewrite
  against the paragraph source; each changed region flags the original
  tokens, a pure insertion flags the token before it. No anchoring or shape
  filters; shared markup filter in score.py.
- Pilot on 2608.17029 injected: 11/11, 2 other edits, $0.013.
- Run sg-b4-r1, both variants: 722 requests, 0 errors, 0 missing
  paragraphs, $0.58 (output 503k tokens vs ~105k per flag-only pass).
- Results (masked; 277 gold):

  | config | recall | clean flags / 1k | injected flags off gold |
  |---|---|---|---|
  | fc-b4 single runs | 0.859-0.888 | 6.57-6.8 | 288-309 |
  | fc-b4 2-of-3 voting | 0.884 | 3.61 | - |
  | fc-b4 3-of-3 voting | 0.791 | 0.95 | - |
  | sg-b4-r1 (one run) | 0.910 | 0.66 | 32 |
  | LTeX+ tuned | 0.758 | 10.44 | 708 |

  By type, sg vs fc-b4-r1: agreement 39/54 vs 45/54, a/an 21/25 vs 18,
  homophone 26/26 vs 20, repetition 24/25 vs 23, spelling 142/147 vs 140.
- Edit rate (`summary-sg-b4.json`): clean 34/1423 paragraphs changed,
  55 changed words (0.81 per 1k); injected 256 paragraphs changed, 28 of
  them with a change outside any injected error; 290 changed words (4.25
  per 1k). No region fell entirely inside markup.
- Clean-paper edits read by Claude (not blind, all 45): several look like
  real errors ("boarder" -> border, "principle" -> principal, "under
  performs", "participants review", a -> an); others are over-correction
  ("wherein" -> "in which", "it" -> "they", dataset -> datasets).
- Bug class unique to rewriting: 4 paragraphs had `\ref` returned as a
  carriage return + "ef" (JSON escape slip), producing 3 flags on correct
  markup; also curly apostrophe -> straight. Rewrites can damage markup;
  spans do not.
- Finding: contrary to the hypothesis, asking for a minimal rewrite and
  diffing gave higher recall AND about a tenth of the clean flags of
  flag-only from one call, beating flag-only even with 2-of-3 voting.
  Only flag-only's agreement recall is higher. One run; needs repeats
  before any claim.
- Outputs: `bench/runs/r1/sg-b4-r1/` (flags, logs, rewrites);
  `bench/results/r1/summary-sg-b4.json`, `scores.json`.

## V3 - fc-b4 voting recomputed with the exclusion (2026-12-04, Claude)

- `bench/vote.py` (committed; V1/V2 used an uncommitted script). 2-of-3:
  recall 0.884, 3.61 clean flags/1k (was 0.881, 3.65); 3-of-3: 0.791,
  0.95. `bench/results/r1/voting-fc-b4-excl.json`. The older
  `voting-fc-b4.json` keeps the labelled-sample counts.

## A2b - Suggest-then-diff: escape repair, runs 2-3, voting, hybrids (2026-12-06, Claude)

- Commit b5ddaa1: `suggest.py` repairs JSON escape slips before diffing (a
  control character + letters where the original has backslash + that
  escape letter + the same letters, e.g. CR+"ef" -> `\ref`), reads the
  format from `flagcheck segment`, adds `--context paragraph` and
  `--rediff` (re-diff saved rewrites, no API). Run 1 re-diffed: 6 repairs,
  clean flags 0.66 -> 0.62 per 1k, recall unchanged 0.910.
- Runs sg-b4-r2, r3 (same settings): $1.11 (all three $1.69, 2,166
  requests), 0 errors, 0 missing paragraphs.
- Results (masked, 277 gold):

  | config | recall | clean flags / 1k |
  |---|---|---|
  | sg-b4 single runs | 0.910 / 0.931 / 0.931 | 0.62 / 0.51 / 0.51 |
  | sg-b4 1 of 3 (union) | 0.942 | 0.73 |
  | sg-b4 2 of 3 | 0.928 | 0.51 |
  | sg-b4 3 of 3 | 0.903 | 0.40 |
  | fc-b4 single runs | 0.859-0.888 | 6.57-6.8 |
  | fc-b4 2 of 3 | 0.884 | 3.61 |

  Clean-flag Jaccard between runs: sg 0.572, fc-b4 0.158. Rewrites are far
  more repeatable than flag lists, so voting adds little.
  sg 2-of-3 by type: agreement 41/54, a/an 23/25, homophone 26/26,
  repetition 24/25, spelling 143/147.
- Edit rate per run: clean 29-32 paragraphs changed, 0.59-0.72 changed
  words per 1k; injected 26-27 paragraphs with a change outside any
  injected error; no change region entirely in markup.
- Hybrids (`bench/hybrid.py`, no API; union = sg flags plus flag-only flags
  not overlapping them):

  | combination | calls per check | recall | clean / 1k | agreement |
  |---|---|---|---|---|
  | sg 2-of-3 | 3 | 0.928 | 0.51 | 41/54 |
  | sg 2-of-3 + fc 3-of-3 agreement only | 6 | 0.939 | 0.65 | 44/54 |
  | sg 2-of-3 + fc 3-of-3 | 6 | 0.957 | 1.26 | 46/54 |
  | sg 2-of-3 + fc 2-of-3 | 6 | 0.964 | 3.86 | 48/54 |
  | sg-r1 + fc-b4-r1 | 2 | 0.953 | 7.11 | 46/54 |

  Flag-only adds recall mostly on agreement, at a cost in clean flags.
  `bench/results/r1/hybrid.json`, `voting-sg-b4-excl.json`.

## E6b - Suggest-then-diff on the invented markup (2026-12-06, Claude)

- Run r2-invented, tag sg-b4, one run, format from file (unknown-format),
  same settings as A2. $0.77 (680 requests), 0 errors.
- Recall 0.874, 0.40 clean flags/1k (fc-b4 0.787 / 7.58; LTeX+ tuned
  0.791 / 41.8; Harper tuned 0.830 / 63.4). By type vs fc-b4: agreement
  36/54 vs 36, a/an 23 vs 14, homophone 24 vs 22, repetition 23 vs 20,
  spelling 136/147 vs 126.
- 20 of 1,346 clean paragraphs changed (0.70 words/1k). Of the 27 clean
  edits, at least 6 are real misspellings in the published papers
  ("surfgace", "gaurdrails", "intervuew", "avaialble", "piepeline",
  "sytles"). One rewrite deleted a markup run with a citation
  ("◆bashazo DiT-XL~◆vutor⟨...⟩" -> nothing): rewriting can destroy
  unknown markup; the diff turns it into one flag, the source is untouched.
- `bench/results/r2-invented/`.

## A3 - Context ablation: document vs paragraph only (2026-12-06, Claude)

- Same settings, `context: paragraph` (no document block, so no cache).
  fc-b4-para-r1 (run.py): $0.18, 722 requests. sg-b4-para-r1
  (suggest.py --context paragraph): $0.35; 8 paragraphs missing from
  replies in 3 papers (treated as unchanged).
- Results (one run each, masked):

  | config | recall | clean / 1k | cost per pass |
  |---|---|---|---|
  | fc-b4 document (3 runs) | 0.859-0.888 | 6.57-6.8 | ~$0.35 |
  | fc-b4 paragraph | 0.892 | 8.93 | $0.18 |
  | sg-b4 document (3 runs) | 0.910-0.931 | 0.51-0.62 | ~$0.56 |
  | sg-b4 paragraph | 0.910 | 0.79 | $0.35 |

  fc paragraph by type: agreement 48/54, a/an 14/25, homophone 19/26.
- Document context does not raise recall; it lowers clean flags (fc +31 %,
  sg +40 % without it), consistent with the prompt's use of the document to
  learn terms and names. On the 10 papers it about doubles cost; in the
  editor the cached read is cheap. One run per paragraph config.

Batch cost (A2b, E6b, A3): $2.41 (estimate given $2.10). Total spent so far
about $6.70.

## C3 - Larger corpus "c2" in LaTeX, Markdown, Typst (2026-12-06, Claude subagent)

- Commits 2f42add..9d29e42: `bench/c2.py` (select, build), Lua filter
  `bench/c2-abstract.lua`, CORPORA entries c2-latex / c2-markdown /
  c2-typst in score.py, ltex.py reads .md/.typ. No API calls. pandoc 3.14
  static (`~/.local/opt/pandoc-3.14`). Details: `docs/experiments/C2-notes.md`.
- 40 papers (the original 10 + 30 new, same rules and hash order):
  LaTeX 40 papers / 285,343 prose words / 1,161 injected errors; Markdown
  39 / 287,481 / 1,064; Typst 39 / 270,523 / 1,077. 2609.38411 fails in
  pandoc (Markdown, Typst). 1,062 errors are the same in all three formats
  (LaTeX injected with inject.py v2, then converted; changes mapped by word
  diff and verified).
- Checked by Claude: every gold range in all three formats holds the
  injected text (3,302/3,302); r1 scores re-computed byte-identical.
- Limits: Markdown/Typst are pandoc conversions, not native documents
  (pandoc-style markup, Typst compile not tested); the 187 agreement
  injections in the 30 new papers are not validity-checked; prose counts
  depend on the current flagcheck scanners. Named "c2" in code; C2 in
  RECORD section 3 is the injection method.

## D2 - Decision on rewrite mode (2026-12-06, owner)

- Owner: test suggest-then-diff alongside flag-only. If shipped, both
  are a user setting with an estimated cost each; whether letting the
  model write hidden corrections is acceptable is the user's choice.
- Before the big c2 runs the owner wants the direction confirmed: prior
  work on detection via correction, and whether LTeX+ is the right/only
  rule-based baseline (candidates: LanguageTool with its n-gram data,
  GECToR as a non-LLM neural baseline, LanguageTool Premium).

## D3 - Real-error dataset: W&I+LOCNESS v2.1 (2026-12-06, Claude, owner OK)

- AESW 2016 (scientific writing, best domain match): no working access
  route found (original site's certificate expired; TIB DOI record 404).
  Would need the organisers by email.
- BEA-2019 W&I+LOCNESS v2.1 downloaded (6.1 MB, direct link, no form) to
  `bench/data/wi/` (gitignored). Dev: 4,384 sentences, ABCN gold M2.
- Licence terms that bind us: non-commercial research only; cite
  Yannakoudakis et al. 2018 (W&I) and credit CECL Louvain (LOCNESS) and
  send them a copy of any publication; no redistribution; excerpts under
  100 words only. So: never commit the data or raw model outputs on it;
  publish scores and short excerpts only.
- Learner English, dense errors: a different regime from expert papers;
  scored at span level (ERRANT-style detection) as planned in E3.

## A4 - Flag-only prompt variants (2026-12-06, Claude)

- Why: the literature check (`~/Projects/reports/flagcheck detection via
  correction.md`, risk 1) says one prompt per contract lets a reviewer
  call the flag-only prompt weak. Commit 97a8376 adds an experiment-only
  `prompt_variant` setting: the v2 prompt plus one paragraph (text in
  `server/src/prompt.rs` VARIANTS; default unchanged, PROMPT_VERSION 2).
  - base-rate: most paragraphs have no errors; empty list expected;
    report only when certain.
  - fix-check: silently work out the smallest fix; report only if it is a
    single unambiguous correction; never include it.
- Run r1-a4 (separate dir), batch 4, otherwise fc-b4 settings, one run
  each: $0.37 + $0.38, 722 requests each.

  | config | recall | clean flags / 1k | injected flags off gold |
  |---|---|---|---|
  | fc-b4 default (3 runs) | 0.859-0.888 | 6.57-6.8 | 288-309 |
  | fc-b4 base-rate | 0.856 | 3.77 | 183 |
  | fc-b4 fix-check | 0.809 | 5.15 | 195 |
  | sg-b4 (3 runs) | 0.910-0.931 | 0.51-0.62 | 29-32 |

  Agreement: base-rate 38/54, fix-check 39/54 (default 45/54).
- Telling the model errors are rare halves clean flags but costs recall,
  mostly agreement; asking it to think of the fix makes it worse. Neither
  comes near suggest-then-diff: the gap is not a weak flag-only prompt
  (two variants, one run each).

## B1 - LTeX+ with LanguageTool's English n-gram data (2026-12-06, Claude subagent)

- Commit f91ea0f: `bench/ltex.py RUN --ngrams DIR` adds ltex-ngram-default
  and ltex-ngram-tuned: ltex-default / ltex-tuned plus
  `ltex.additionalRules.languageModel` (setting name checked in the
  ltex-ls-plus 18.7.0 jar; the server log shows LanguageTool reinitialised
  with it). Tuned language and dictionary picked by the same procedure with
  the n-grams on; they came out identical to ltex-tuned on all 20 papers.
  Existing ltex-* outputs not rerun or changed.
- Download: `ngrams-en-20150817.zip`, 8.96 GB (curl --limit-rate 3M,
  ~48 min), unpacked 15.4 GB in `~/.local/opt/lt-ngrams/en`. Check: on a
  toy text the n-gram tools add CONFUSION_RULE_SEA_SEE and
  CONFUSION_RULE_THROUGH_THREW flags that plain LTeX+ misses.
- Runtime: r1 17 min, r2-invented 22 min (4 LTeX+ passes per paper).
- Results (masked, 277 gold):

  | run | tool | recall | clean / 1k | injected flags off gold |
  |---|---|---|---|---|
  | r1 | ltex-tuned | 0.758 | 10.44 | 708 |
  | r1 | ltex-ngram-tuned | 0.758 | 11.35 | 771 |
  | r1 | ltex-ngram-default | 0.758 | 23.64 | 1,608 |
  | r2-invented | ltex-tuned | 0.791 | 41.8 | 2,852 |
  | r2-invented | ltex-ngram-tuned | 0.791 | 42.57 | 2,905 |
  | r2-invented | ltex-ngram-default | 0.791 | 178.97 | 12,206 |

  Recall by type identical to the plain tools (agreement 12/54 on r1).
- The n-gram rules find nothing new and add ~60 clean flags on r1, mostly
  false: CONFUSION_RULE_THINK_THIN 17, OURS_HOURS 3, POOLING_PULLING 3.
  Of 36 n-gram flags on the injected papers, 1 overlaps an injected error
  (already found by another rule). The homophone injections (its/it's,
  than/then, their/there) are caught or missed by pattern rules either way.
  `meta.json` "confusion_rule_flags" also counts COMMA_PERIOD_CONFUSION
  (not an n-gram rule; 2 flags).
- Conclusion: LanguageTool's n-gram data does not change the rule-based
  baseline here; plain LTeX+ stays the representative.

## B2 - GECToR, a non-LLM neural corrector (2026-12-06, Claude subagent)

- Commit 3f5c7d7: `bench/gector.py`, run with
  `~/.local/opt/gector-env/bin/python -I bench/gector.py RUN [--config bea]`.
  Implementation gotutiyan/gector a4a342e (MIT; weights non-commercial),
  checkpoint `gotutiyan/gector-roberta-large-5k` revision 21257fa (largest
  that fits the RTX 2060; 1.44 GB), torch 2.14.1+cu130, transformers
  5.19.0, Python 3.12 venv (uv).
- Input: every `flagcheck segment` paragraph as raw source (markup kept,
  like the LLM sees it); sentence split after . ! ? (not before a lower-case
  word or after e.g./i.e./et al./Fig. etc.); GEC-style tokens (punctuation
  and clitics split off); sentences over the 80-subword window cut into
  chunks so nothing is truncated. Corrections diffed against the input
  tokens with suggest.py's `regions` and mapped back to byte spans
  (`repair` not needed: no JSON). A detexed variant was not run.
- Configs: default (implementation defaults: keep_confidence 0,
  min_error_prob 0, 5 iterations) and bea (the author's published
  BEA-2019-dev thresholds for this checkpoint: 0.0 / 0.6). The second is
  tuned on external learner data, not on our clean papers.
- Workarounds: GECToR.__init__ downloads the base encoder's weights
  (another 1.4 GB, then overwritten by the checkpoint); patched to build
  roberta-large from its config only (config/tokenizer files, revision
  722cf37). transformers 5 drops `max_length` from the config; restored
  (80). The script shares its name with the package, so it imports the
  package with bench/ hidden from sys.path.
- Downloads: model 1.44 GB (curl --limit-rate 3M), roberta-large
  config/tokenizer and verb-form vocab ~7 MB, wheels not already in the uv
  cache 16 MB (torch and CUDA libraries reused from the cache). ~1.5 GB.
- Runtime on GPU: ~2.5 min per config per run (both variants, 10 papers).
- Results (masked, 277 gold):

  | run | tool | recall | clean / 1k | injected flags off gold |
  |---|---|---|---|---|
  | r1 | gector default | 0.523 | 17.99 | 1,218 |
  | r1 | gector bea | 0.401 | 2.57 | 195 |
  | r2-invented | gector default | 0.505 | 6.51 | 443 |
  | r2-invented | gector bea | 0.401 | 2.16 | 147 |

  By type, r1 default vs bea: agreement 47/54 vs 39, a/an 23/25 vs 20,
  homophone 24/26 vs 17, repetition 11/25 vs 8, spelling 40/147 vs 27.
- GECToR is the best tool so far on agreement (47/54; fc-b4 45, sg 39-42,
  LTeX+ 12) and weak on spelling (its edit vocabulary is 5k tags; the
  original system relied on a separate spellchecker) and, surprisingly, on
  repetition ("with with" survives even in isolation). Many default-config
  clean flags are deletions of markup tokens (`\`, `{`, `\citep{`); on the
  invented markup fewer flags (6.51/1k) because the markup there is less
  tokenized into punctuation. Raw = masked on r2-invented (no mask).
- Not done: a detexed input variant (would favour GECToR); a spellchecker
  in front of it.

## E3 - Real errors: W&I+LOCNESS dev (2026-12-06, Claude)

- Corpus `wi` (`bench/wi.py`, commit f3688e7): 350 dev essays (A 130, B
  100, C 70, native N 50), 77,175 words, 7,792 human-annotated edits (171
  edits without a correction skipped). Gold = edit span in the original
  essay; insertions span the neighbouring tokens. "Clean" = the essay with
  all edits applied (flags there are on corrected text). Format: plain
  text (flagcheck unknown format, no mask). Type = CEFR level.
- LLM runs per essay, same settings as fc-b4 / sg-b4 (batch 4, document
  context = the essay): fc-b4 $0.29, sg-b4 $0.28, 810 requests each, no
  errors. Local baselines on a per-level packed copy (`wi-packed`, 4 files)
  mapped back with `bench/unpack.py`: LTeX+ starts a JVM per file (350
  files ~10 h) and harper-cli 3.2.0 prints debug lines ("gerund_form: ...")
  before its JSON on some texts (run.py now skips them; r1 scores
  re-computed byte-identical). GECToR per essay. Tuned baselines pick
  dialect and dictionary per level file.
- Results (one run each):

  | tool | recall | flags / 1k on corrected essays | flags off gold |
  |---|---|---|---|
  | sg-b4 (rewrite) | 0.485 | 5.86 | 618 |
  | fc-b4 (flag-only) | 0.294 | 15.99 | 684 |
  | GECToR default | 0.604 | 15.86 | 1,207 |
  | GECToR bea thresholds | 0.466 | 7.70 | 669 |
  | Harper tuned | 0.281 | 23.53 | 1,209 |
  | LTeX+ tuned | 0.211 | 18.96 | 1,047 |

  Recall by level, sg / fc / GECToR default: A 0.60/0.32/0.66, B
  0.48/0.28/0.59, C 0.31/0.25/0.56, N 0.34/0.30/0.52.
- Recall is low for every tool because W&I gold includes fluency and
  word-choice rewrites, not only clear errors (as expected; RECORD threats).
- GECToR is trained on BEA-2019 training data, which includes W&I train:
  it is in-domain here and its BEA thresholds were tuned on this dev set.
  Even so, sg beats GECToR-bea on both recall and flags; GECToR default has
  higher recall at ~2.7x the flags.
- Rewrite beats flag-only by a wide margin on real learner errors (0.485
  vs 0.294, with a third of the flags), and both LLM modes beat the
  rule-based tools on recall; flag-only is weak here.
- Licence: scores only are committed (`bench/results/wi1/`); no essay
  text or raw outputs.

## M0 - Local model support and handoff for the size sweep (2026-12-07, Claude)

- Owner: a size sweep of one open model family (instead of Kimi, whose
  open models are 1-2.8T parameters), run by an agent on the owner's Mac
  that drives the RTX 5090 over ssh; latency also on the Mac (16 GB) and
  the RTX 2060 server. Handoff: `docs/handoffs/2026-12-07-local-sweep.md`.
- Commit 45312ac: `extra_body` setting merged into OpenAI-compatible
  requests (to switch off thinking on local servers); `suggest.py
  --backend openai --model --extra --concurrency`; run.py needs no
  Anthropic key for local runs. Not yet tested against a real local
  server: building llama.cpp on andples-oma was blocked by the session's
  permission rules, so the smoke test is the first step of the handoff.
- Data bundle for the 5090: `bench/data/bundle-2026-12-07.tar.gz`
  (gitignored, 7.6 MB).
- W&I note: a harper-cli crash dump (219 MB core file) from the first
  per-essay attempt was found in the repo root and deleted.

## D4 - Owner decisions (2026-12-07, owner)

- Framing: the motivation stays flag-only; that the best results come from
  letting the model rewrite internally (never shown) is a discussion point,
  probably in the conclusion. Rewrite mode is not built into the editor for
  now (DESIGN.md marks it as a possible later option).
- Defaults change: batch 4 (done, commit after 7e18924). Voting stays off
  by default (votes 1).
- No human labeller for now: the paper states the limitation; a journal
  submission would need one.
- Approved: S2 statistics, unmatched-output rate, L3 labels of rewrite
  flags, C4 c2 checks, repeats of E3 and E6b (~$2.6), E5 typing replay
  (~$0.5), local smoke test on the RTX 2060 (llama.cpp build blocked by the
  session's permission rules, needs the owner to allow it). Second API
  model (Sonnet) on hold.

## S2 - Confidence intervals and paired tests, r1 (2026-12-07, Claude)

- `bench/stats.py` (new): recall with Wilson 95 % intervals; clean flags
  per 1k with paper-level bootstrap intervals (10,000 draws); paired
  McNemar exact test on found/missed per gold error; paired bootstrap of
  the clean-flag difference; output reliability from the logs.
  `bench/results/r1/stats.json`.
- Recall (95 % CI): sg-b4 0.910 (0.870-0.938), 0.931 (0.895-0.956) x2;
  fc-b4 0.888 (0.846-0.920), 0.874 (0.829-0.908), 0.859 (0.813-0.895);
  LTeX+ tuned 0.758 (0.704-0.805); Harper tuned 0.422 (0.366-0.481);
  GECToR bea 0.401 (0.345-0.459).
- Clean flags per 1k (95 % CI over papers): sg 0.51-0.62 (0.10-1.47);
  fc 6.57-6.80 (5.36-8.23); LTeX+ tuned 10.44 (6.45-16.19); Harper tuned
  15.97 (11.12-20.78); GECToR bea 2.57 (1.67-3.39).
- Paired sg vs fc, run i vs run i: recall +0.022 (p = 0.36), +0.058
  (p = 0.011), +0.072 (p = 0.002); clean flags -6.2, -6.1, -6.1 per 1k,
  all CIs well below 0. So the clean-flag gap is solid; the recall gap is
  significant in 2 of 3 pairings.
- Against LTeX+ tuned: sg recall +0.152 (p < 0.001), clean -9.8 (CI -15.8
  to -5.3); fc recall +0.130 (p < 0.001), but clean -3.6 with CI -9.9 to
  +1.5: on 10 papers, single-run flag-only does not beat LTeX+ on clean
  flags with confidence.
- Output reliability: flag-only returned ~1,460 quotes per run; 3.7-4.1 %
  could not be found in the paragraph (quoted text that is not there);
  in total ~26 % of returned quotes are dropped before display (mostly
  "quote too long" ~13 %, "multi-word spelling" ~6 %, "spelling variety"
  ~6 %). Rewrite: 0 request errors, 0 missing paragraphs in all three runs.
- Note: sg-b4-r2 and r3 returned word-for-word identical replies on 5 of
  10 papers (separate requests; r3 even read r2's cache), and identical
  totals: the rewrite contract is close to deterministic.

## L3 - Blind labels of rewrite flags on clean papers (2026-12-07, Claude)

- Why: E6b showed some rewrite flags on "clean" papers are real typos, so
  flags per 1k overstates its false flags. Sheet `bench/runs/r1-l3`
  (`sheet.py --per-tool 50 --seed 3`) pools three anonymous tools: all 50
  rewrite flags (sg-b4 union of 3 runs, `vote.py --write 1`), 50 sampled
  from flag-only 2-of-3 (246), 50 sampled from LTeX+ tuned (712); 144
  items after merging. Two blind Claude labellers (A forwards, B
  backwards), guidelines `labelling.md`, key not opened.
- Agreement: raw 0.85, kappa 0.77 (4 labels), 0.92 (G+O vs F+M).
- Labeller A:

  | tool | n | G | O | F | M | strict (95 % CI) | lenient (95 % CI) |
  |---|---|---|---|---|---|---|---|
  | rewrite (sg union) | 50 | 31 | 5 | 4 | 10 | 0.62 (0.48-0.74) | 0.72 (0.58-0.83) |
  | flag-only 2-of-3 | 50 | 7 | 6 | 37 | 0 | 0.14 (0.07-0.26) | 0.26 (0.16-0.40) |
  | LTeX+ tuned | 50 | 0 | 16 | 25 | 9 | 0.00 (0.00-0.07) | 0.32 (0.21-0.46) |

- Non-genuine flags per 1k (rate x (1 - lenient)): rewrite union ~0.20
  (0.73 x 0.28), flag-only 2-of-3 ~2.7, LTeX+ tuned ~7.1.
- Rewrite's 10 M items: flags on markup (escape slips and markup changes
  that the shared filter does not catch). Most rewrite flags on published
  papers are real errors the authors left in.
- Limits: Claude labellers judging Claude output; n = 50 per tool; labels
  on clean papers only. `bench/results/r1-l3/`.

## C4 - c2 validity checks (2026-12-07, Claude subagent)

- Agreement injections in the 30 new c2 papers (the c1 ten were judged in
  L2a): all 187 in the LaTeX gold, each read in its full sentence in the
  injected paper, labelled E (still an error) or C (acceptable English as
  injected), strict about C. Result: 181 E, 6 C. Agreement attraction
  ("the differences between 9B and 27B is", "post-training quantization
  of the ... states have") counted as errors, as in L2a.
- The 6 C (paper, latex_index): 2608.20671 #12 "whose qualifying data are
  a digest" (data plural); 2609.38194 #22 "which are further analyzed"
  (antecedent "techniques"); 2609.38392 #24 caption "Closest to ground
  truth within each model are shown in bold" (elided plural subject);
  2609.38995 #18 "since $p_j$ are fixed" (indexed family, math style);
  2609.38995 #19 "The direction field, null-cline, contour ... and the
  diagonal are shown" (compound subject; the paper's "is" was the error);
  2609.39422 #18 "machine slots or power is unavailable" (with "or" the
  verb agrees with the nearer subject). Borderline but kept E: "the KV
  residing in the page is accessed", "Here, $\Pi$ are programs in Python",
  "what remains are the available maneuvering margin".
- `bench/corpus/c2/injection-invalid.json`: the 6 added next to the c1
  item (7 in all; 2609.38392 #24 is LaTeX only, so 6 apply to Markdown and
  Typst). Checked with score.py's own `corpus_papers`/`load` and its
  (paper, latex_index) key: gold after exclusion LaTeX 1,154 / Markdown
  1,058 / Typst 1,071; agreement denominators 235 / 217 / 220. score.py's
  `excluded_invalid` field prints the list length (7) for every format.
- Typst compile: official static typst 0.15.1 (x86_64-unknown-linux-musl,
  17.5 MB, sha256 a6d077d0...118c, matches the GitHub release digest) in
  `~/.local/opt/typst-0.15.1/`. `typst compile` on every c2 .typ: clean
  0/39, injected 0/39. First error: missing figure file for 36 papers
  (images are not in the data dirs; pandoc keeps the paths), a missing
  label for the other 3. Diagnostic copies only (data untouched): with
  `image` stubbed, all still fail except 2609.39442; errors are references
  pandoc's body-only output cannot resolve: citations with no bibliography
  (`@key`, `#cite`), `@label` refs to unnumbered headings/equations/text,
  `#link(<label>)` to labels pandoc dropped, duplicate labels. With
  `image`, `cite` and `ref` also stubbed, 32/39 compile; the other 7 fail
  on `#link(<label>)` targets that do not exist or duplicate labels. So
  the files are fine as text for linting, not as compilable documents.
  Injected vs clean give the same errors except 2609.38762, where an
  injection lands inside a label and breaks it ("unclosed label").
- Side finding: 3 Typst gold items sit inside pandoc's auto heading labels
  (`<...>` lines), not in prose: 2609.38392 #25 "realsm", 2609.38762 #16
  "mising" and #25 "a a". flagcheck's Typst scanner treats label text as
  prose. Not fixed here. Markdown `{#id}` attributes: none touched.
- Files: `bench/runs/c2-validity/agreement-claude.csv` (187 rows: paper,
  latex_index, original, injected, sentence, label, note),
  `typst-results.txt`, `typst-pdf/` (per-file .err), `typst-diag/` (stub
  passes). All gitignored.
- Limits: a Claude judgement, not human, one labeller, not blind to the
  originals (the gold shows them). Borderline calls could go either way;
  the effect on recall is at most a few items in 1,000+.

## C5 - Typst label fix, c2 Typst rebuilt (2026-12-07, Claude)

- C4 found 3 Typst gold errors inside pandoc's heading labels (e.g.
  `<conflict-scores-and-mising-evidence.>`): the Typst scanner's label
  check stopped at `.`, so such labels counted as prose. This was also a
  tool bug (the editor could underline label text). Fix: labels may
  contain letters, digits, `_ - : .` (`server/src/markup/typst.rs`, new
  test; 39 tests pass).
- `c2.py build` rerun: LaTeX and Markdown files and gold unchanged; Typst
  injected 1,077 -> 1,074 (the 3 label items gone), prose words unchanged,
  all 1,074 gold spans verified, none on a label line. No runs used c2 yet.
- score.py: `excluded_invalid` now counts the gold lines actually
  excluded in that corpus (was the length of the list); r1 scores
  re-computed byte-identical.

## E3b, E6c - Repeats of the W&I and invented-markup runs (2026-12-07, Claude)

- Same settings as E3 and E6b. W&I: fc-b4-r2/r3 $0.58, sg-b4-r2/r3 $0.56
  (810 requests each, no errors; sg-b4-r1 had 3 missing paragraphs).
  Invented: sg-b4-r2/r3 $1.45. Total $2.59.
- W&I (3 runs each; Wilson CIs per run in `bench/results/wi1/stats.json`,
  too narrow because errors within an essay are not independent):

  | tool | recall | flags / 1k on corrected essays |
  |---|---|---|
  | sg-b4 | 0.485 / 0.467 / 0.468 | 5.86 / 5.43 / 5.48 |
  | fc-b4 | 0.294 / 0.298 / 0.304 | 15.99 / 17.08 / 16.82 |
  | GECToR bea (in-domain) | 0.466 | 7.70 |

  sg vs fc, paired by run: recall +0.16 to +0.19 (McNemar p < 0.001),
  flags -10.1 to -11.7 per 1k (bootstrap CIs all below -9). sg vs GECToR
  bea: recall +0.019 (r1, p = 0.006) and +0.001 (r2): about equal recall;
  flags -1.8 per 1k (CI -2.7 to -0.9). Correction to E3: "sg beats
  GECToR-bea on both" holds for flags; recall is a tie across runs.
  Jaccard of flags on corrected essays between runs: sg 0.84, fc 0.43.
  fc quotes not found in the essay: ~1 %.
- Invented markup, sg-b4 3 runs: recall 0.874 / 0.874 / 0.866, clean
  0.40 / 0.44 / 0.43 per 1k, Jaccard 0.55; each vs fc-b4-r1 (one run):
  recall +0.08 to +0.09 (p <= 0.002), clean -7.1 per 1k (CI about -9.1
  to -5.9). fc quotes not found: 6.1 % (vs ~4 % on LaTeX).
- Results: `bench/results/{wi1,r2-invented}/{scores,stats}.json`.

## E5 - Typing replay (2026-12-07, Claude subagent)

- `bench/replay.py` (new, stdlib only) drives the real server over LSP
  stdio. Binary `target/release/flagcheck` built 19:51 from the tree of
  0cd8492 (LaTeX path as 4e1f27a). Default settings: Haiku 5.5, effort
  medium, thinking off, batch 4, votes 1, debounce 1500 ms, document
  context, concurrency 4. Incremental sync (the server advertises
  INCREMENTAL), one character per didChange, UTF-16 positions.
- Method: 3 clean papers (2608.17029 42k chars, 2609.39300 53k,
  2609.39442 80k). Per paper two fresh server processes (empty in-memory
  cache): `open` = didOpen of the whole paper; `replay` = didOpen of the
  paper with 2-3 prose paragraphs removed (300-900 chars, no command
  lines, chosen with seed 1), wait until the open check is done, then
  re-type them at their places in real time. Replay checks that the final
  text equals the paper.
- Typing model (assumptions): a key every U(0.15, 0.45) s (40 wpm at 5
  chars/word); U(2, 8) s after a sentence end; U(1, 3) s hesitation at 5 %
  of word boundaries; U(20, 60) s after each paragraph. No typos, no
  deletions, no cursor moves; the writer waits for the open check before
  typing. 26.8 min of typing in total, 4,035 keystrokes (7 paragraphs),
  ~30 wpm including pauses. Papers run one after another, not in parallel.
- Measurement: client-side monotonic clock. Request start = arrival of
  the server's INFO logMessage minus `latency_ms` from the JSONL log
  (joined in order, checked by the latency value). Delay = last keystroke
  -> the publishDiagnostics after the last request that started in the
  pause, counted only if it arrived before the next keystroke.
- Server finding (not fixed, no server change): after a check, `run()`
  calls itself at once if paragraphs changed while the request was in
  flight (server.rs "Paragraphs edited while we waited ... go again"). This
  skips the debounce: once typing resumes during a request, requests run
  back to back (~0.8 s apart) for as long as the writer keeps typing, until
  one finishes with no keystroke during it. 108 of 150 typing requests
  were such chained re-runs, started 0-0.4 s after a keystroke on
  half-typed text. Fix idea: after the loop, `schedule()` (debounced)
  instead of recursing.
- Results, typing (all 3 replays):

  | measure | as built | debounce-fired requests only |
  |---|---|---|
  | requests per hour of typing | 336 (150) | 94 (42) |
  | cost per hour | $0.083 | $0.024 |
  | cost per request | $0.00025 | |

  Each check was one request of one paragraph. Pauses over 1.5 s: 47
  (105/h); with a fixed server one check per pause is ~105 requests/h,
  ~$0.026/h. Cost share while typing: cache reads 84 %, output 10 %,
  input 6 %, cache writes 0 % (no snapshot rewrite in 8-10 min per paper;
  pauses are well inside the 5 min cache TTL).
- Delay from last keystroke to underlines (39 pauses with a finished
  check): median 2.17 s, p90 2.46 s, max 3.56 s; without the 1.5 s
  debounce median 0.67 s, p90 0.96 s. Request latency median 755 ms, p90
  1,254 ms, max 2,885 ms (P2 had 1.6-3.2 s at effort low, batch up to 16).
  6 pauses (short sentence pauses) ended before the check returned; 2 had
  no request (probably a pause after a space: the paragraph text was
  already cached).
- Results, open (fresh server, whole paper; trimmed in replay within 5 %):

  | paper | chars | requests | first diagnostics | all diagnostics | cost |
  |---|---|---|---|---|---|
  | 2608.17029 | 42k | 18 | 1.2 s | 6.9 s | $0.0077 |
  | 2609.39300 | 53k | 27 | 0.8 s | 9.0 s | $0.0117 |
  | 2609.39442 | 80k | 45 | 1.5 s | 14.3 s | $0.0206 |

  Share: cache reads 38-57 %, cache writes 16-28 %, input 13-17 %,
  output 13-17 %. About $0.25 per 1M chars of paper. The full check runs
  once per document per server start (the flag cache is in memory only),
  i.e. every editor restart costs one open check per file opened.
- Cost: pilot (2 min) $0.0075, full run $0.1155, total $0.123 (budget
  $0.75; pilot estimate was ~$0.1).
- Doubts: one seed, 7 paragraphs, 3 papers; no typos or deletions, so the
  chain bug and partial-word checks may behave differently for real
  writers; flags on half-typed words (shown mid-sentence) were not
  measured. Results `bench/results/e5/summary.json`; raw
  `bench/runs/e5/` (gitignored).

## E5b - Debounce bug fixed and re-measured (2026-12-07, Claude)

- E5 found that `run()` in `server/src/server.rs` re-ran itself at once
  when a paragraph changed during a request, skipping the debounce: with
  continuous typing, requests ran back to back on half-typed text (108 of
  150 typing requests). Fix: no immediate re-run; each edit's own
  debounced check covers it (in-flight paragraphs are tracked per
  paragraph, so nothing is lost). 39 tests pass.
- Re-measured with `replay.py` on 2608.17029 (seed 1, 11.6 min, 3
  paragraphs, 1,748 characters): 93 requests per hour (was 336 overall in
  E5), every request fired by the debounce; $0.020 per hour of writing
  (was $0.083); cost 78 % cache reads, 15 % output, 6 % input, no cache
  writes. Delay from last keystroke to underlines: median 2.65 s, p90
  2.97 s (1.15 / 1.47 s after the 1.5 s debounce); request latency median
  1.12 s. 5 of 19 pauses: typing resumed before the check returned.
  Cost of this run ~$0.02. `bench/results/e5/summary-fixed.json`.
- One paper, one seed: the per-hour numbers are indicative.
