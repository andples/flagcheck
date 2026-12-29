# Handoff 2026-12-07: local model size sweep (experiment M1)

For an agent running on the owner's Mac (M2, 16 GB) that drives the RTX
5090 machine over ssh. Self-contained; read this, then the last entries of
`docs/experiments/LOG.md` (A2 to E3) for context.

## Goal

Run one open-weight model family at 4-6 sizes (about 1B to 30B
parameters) through both checking methods, to answer: how small can a
local model be and still beat the rule-based checkers, and does the
rewrite method (suggest-then-diff) beat flag-only for models other than
Claude Haiku? Also: a second model family for the paper, so the result is
not a Claude quirk.

## Background in one paragraph

flagcheck underlines spelling/grammar errors in LaTeX/Markdown/Typst
source. Two methods, same prompts and settings:
- flag-only (`flagcheck check`, via `bench/run.py`): the model returns
  error spans.
- suggest-then-diff (`bench/suggest.py`): the model returns each
  paragraph minimally corrected; a word diff turns changes into flags.
  Corrections are never shown to the user.
With Claude Haiku 5.5 on 10 arXiv papers with 277 injected errors:
rewrite recall 0.91-0.93 with 0.5-0.6 flags per 1k words on clean papers;
flag-only 0.86-0.89 with 6.6-6.8; LTeX+ (LanguageTool) 0.76 with 10.4;
GECToR 0.52 with 18. On real learner errors (W&I dev): rewrite 0.485 /
5.9, flag-only 0.294 / 16.0, LTeX+ 0.21 / 19.0, Harper 0.28 / 23.5.

## Rules

- No Anthropic API calls (no key on these machines). Everything here is
  local and free.
- The owner writes the paper; you build and run. Do not change prompts,
  `PROMPT_VERSION`, defaults or scoring. Bug fixes are fine if logged.
- Log the experiment in `docs/experiments/LOG.md` as entry M1 (date, who,
  commit, machine, model files with exact names and quantisation,
  llama.cpp commit, server flags, settings, results, timings, problems).
  Add a row to `docs/experiments/RECORD.md` section 7. Copy each run's
  `scores.json` and `meta.json` to `bench/results/<run>/`. Commit after
  each step with explicit paths (`git commit <paths>`), no Co-Authored-By
  line, no session links.
- Never commit `bench/data/` or `bench/runs/`. The W&I data is licensed
  for non-commercial research by the owner only: keep it on the owner's
  machines, commit scores only, delete it from the 5090 when done.
- Downloads: state the total size to the owner before fetching model
  files (expect 20-40 GB for the whole family). Throttle large downloads
  (e.g. `curl --limit-rate 5M`, or `huggingface-cli download` with
  `HF_HUB_ENABLE_HF_TRANSFER=0`) and run them in the background.
- Long jobs on the 5090 run inside tmux with a named session (`tmux new
  -d -s sweep ...`) so a dropped ssh does not kill them. Never kill a tmux
  server or sessions you did not create.
- Succinct check-ins to the owner: numbers, no filler.

## Setup on the 5090 machine

1. Repo: `git clone https://github.com/andples/flagcheck` (public), check
   out `main` at commit 45312ac or later. Install Rust with rustup;
   `cargo build --release`; `cargo test --release` (39 tests). Python 3.11+
   (standard library only for bench scripts).
2. Data (not in git): copy `andples-oma:~/Projects/flagcheck/bench/data/
   bundle-2026-12-29.tar.gz` (7.3M, sha256 starts f4474c35b91791f9; rebuilt after the Typst fix, LOG C5) and
   unpack it inside `bench/data/`. It holds the 10-paper corpus
   (`papers`, `injected`), `invented`, W&I (`wi/original`, `wi/clean`,
   `wi-packed`) and the 40-paper `c2/*` corpora (not needed now).
3. llama.cpp: build `llama-server` with CUDA from source
   (`cmake -B build -DGGML_CUDA=ON && cmake --build build -j --target
   llama-server`). Record its commit.
4. Model family: pick the newest instruction-tuned open family that has
   at least 4 sizes between ~1B and ~32B with official or widely used GGUF
   files (Qwen-style families are the usual choice; Gemma-style is the
   alternative). Use Q4_K_M for every size (what a consumer would run);
   note any size where Q4_K_M is unavailable. Tell the owner the choice,
   sizes and total download before fetching.

## Server

One size at a time:

```sh
llama-server -m MODEL.gguf -ngl 99 --jinja -fa on \
  -c $((65536*P)) --parallel P -ctk q8_0 -ctv q8_0 --port 8080
```

Documents are up to ~60k tokens (flagcheck windows longer ones), so each
slot needs ~64k context. Start with P=4; lower P if it does not fit. If a
size cannot hold 64k context even at P=1, run it with paragraph context
(`"context":"paragraph"` for run.py, `--context paragraph` for
suggest.py) and say so in the log (A3: paragraph context gives similar
recall but more flags).

If the family has a thinking mode, turn it off (Haiku ran with thinking
off): pass `{"chat_template_kwargs":{"enable_thinking":false}}` as
`extra_body` / `--extra` (check the model card for the right switch), and
confirm the replies contain no reasoning text.

## Smoke test first (smallest size)

One paper, both methods, to catch format problems before long runs:

```sh
S='{"backend":"openai","base_url":"http://localhost:8080/v1","model":"local","batch":4,"concurrency":4,"extra_body":{"chat_template_kwargs":{"enable_thinking":false}}}'
./target/release/flagcheck check --json --verbose --settings "$S" bench/data/injected/2608.17029.tex | head
python3 -I bench/suggest.py smoke --backend openai --model local --corpus latex \
  --extra '{"chat_template_kwargs":{"enable_thinking":false}}' --tag sg-b4
```

(For the second command, temporarily limit to one paper or just watch the
first lines of output and stop it.) Check: flags parse, few "dropped"
lines, no `errors`/`missing_paragraphs` in suggest.py output. If small
models fail the JSON schema often, report it: that is a result too.

## Runs per size

Run names: `m1-<family>-<size>` (LaTeX, 10 papers) and `m1w-<family>-<size>`
(W&I). One run each; flag-only then rewrite (they write the same
`meta.json`, so run them one after the other, not in parallel).

```sh
X='{"chat_template_kwargs":{"enable_thinking":false}}'
S='{"backend":"openai","base_url":"http://localhost:8080/v1","model":"local","batch":4,"concurrency":4,"extra_body":'"$X"'}'
R=m1-FAMILY-SIZE
python3 -I bench/run.py $R --corpus latex --only flagcheck --repeats 1 --tag fc-b4 --settings "$S"
python3 -I bench/suggest.py $R --backend openai --model local --extra "$X" --tag sg-b4
python3 -I bench/score.py $R
python3 -I bench/suggest.py $R --summary --tag sg-b4
R=m1w-FAMILY-SIZE
python3 -I bench/run.py $R --corpus wi --only flagcheck --repeats 1 --tag fc-b4 --settings "$S"
python3 -I bench/suggest.py $R --backend openai --model local --extra "$X" --tag sg-b4
python3 -I bench/score.py $R
```

Use the `masked` rows of `score.py`. Record per size: recall (overall and
by type), clean flags per 1k, injected flags off gold, requests with
errors / missing paragraphs, escape repairs, wall time per run, and
generation speed (tokens/s from llama-server's log).

If time allows: the invented-markup corpus for the smallest and largest
size (`--corpus invented`, run names `m1i-...`).

## Latency on consumer machines (after the sweep)

For each size that fits the Mac (16 GB: up to ~8B at Q4_K_M), run
llama-server locally with Metal and time one typical check: flag-only and
rewrite on one paper with `"concurrency":1` and `--concurrency 1`;
report median seconds per request (flagcheck's `--log` file has
`latency_ms` per request; for suggest.py use wall time / requests). The
owner's RTX 2060 (6 GB) server can do the same for sizes up to ~4B later.

## Hand back

Push a branch `local-sweep` if the 5090 has GitHub credentials; otherwise
`git bundle create m1.bundle main..HEAD` plus a tarball of
`bench/results/m1*` and scp both to
`andples-oma:~/Projects/flagcheck/incoming/`. Write a dated handoff
`docs/handoffs/<date>-m1.md` (Goal / State / Decisions with why / Dead
ends / Next / Open questions) with the results table.

## Open questions for the owner (do not decide them yourself)

- Which family, if the obvious choice is unclear.
- Whether to add a second family or the 40-paper corpus locally.
