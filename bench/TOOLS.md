# External tools

What the benchmark used, where it lives on andples-oma, and how to set it
up again. Versions are the ones in the logged runs (`docs/experiments/
LOG.md`); a different version can change results. Large downloads:
throttle them (e.g. `curl --limit-rate 3M -C -`).

| Tool | Version | Path | Used by | Source |
|---|---|---|---|---|
| Harper CLI | 3.2.0 | `~/.local/opt/harper-cli-3.2.0/harper-cli` | `run.py --only harper` | GitHub `Automattic/harper` releases, harper-cli Linux x86_64 build |
| LTeX+ language server | 18.7.0 | `~/.local/opt/ltex-ls-plus-18.7.0/` | `ltex.py` | GitHub `ltex-plus/ltex-ls-plus` releases (bundles LanguageTool and a JRE) |
| LanguageTool English n-grams | 2015-08-17 | `~/.local/opt/lt-ngrams/en` (15.4 GB unpacked) | `ltex.py --ngrams ~/.local/opt/lt-ngrams` | `https://languagetool.org/download/ngram-data/ngrams-en-20150817.zip` (8.96 GB) |
| GECToR | gotutiyan/gector a4a342e; checkpoint `gotutiyan/gector-roberta-large-5k` rev 21257fa | `~/.local/opt/gector-src`, `gector-models`, venv `gector-env` | `gector.py` | see below |
| pandoc | 3.14 static | `~/.local/opt/pandoc-3.14/bin/pandoc` (or `PANDOC=`) | `c2.py build` | `https://github.com/jgm/pandoc/releases/download/3.14/pandoc-3.14-linux-amd64.tar.gz` |
| Typst | 0.15.1 (musl) | `~/.local/opt/typst-0.15.1/` | compile check only (LOG C4) | GitHub `typst/typst` releases |
| llama.cpp | source at `~/.local/opt/llama.cpp-src` (not built here) | | local models (M1) | `https://github.com/ggml-org/llama.cpp`; build with CMake, `-DGGML_CUDA=ON` on NVIDIA |

## GECToR setup (B2)

```sh
cd ~/.local/opt
git clone https://github.com/gotutiyan/gector gector-src && git -C gector-src checkout a4a342e
uv venv --python 3.12 gector-env
VIRTUAL_ENV=~/.local/opt/gector-env uv pip install -e gector-src torch transformers
# checkpoint (1.44 GB; throttle) into gector-models/, revision 21257fa:
#   huggingface.co/gotutiyan/gector-roberta-large-5k
~/.local/opt/gector-env/bin/python -I bench/gector.py r1            # default
~/.local/opt/gector-env/bin/python -I bench/gector.py r1 --config bea
```

`gector.py` builds the roberta-large encoder from its config only (avoids
a second 1.4 GB download), restores `max_length` 80 for transformers 5,
and hides `bench/` from the import path (the script shares the package's
name). Logged versions: torch 2.14.1+cu130, transformers 5.19.0. The
GECToR weights are licensed for non-commercial use.

## Data that is downloaded, not committed

- arXiv sources: `corpus.py`, `c2.py select` (cached under `data/`).
- W&I+LOCNESS v2.1: `https://www.cl.cam.ac.uk/research/nl/bea2019st/data/wi+locness_v2.1.bea19.tar.gz`
  (6.1 MB) into `data/wi/`, then `wi.py`. Non-commercial research only; do
  not redistribute the data or model outputs on it.
