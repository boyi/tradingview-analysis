# tradingview_analysis

A research pipeline that mines alpha ideas from open-source crypto Pine Scripts
and produces Markdown research documents intended as input for a separate BTC/ETH
backtest project.

## Pipeline

```
collect -> static parse + filter -> subagent deep analysis -> per-category synthesis -> master catalog
```

| Stage | Implementation | Output |
|-------|----------------|--------|
| Collect | `tva collect github` (Python) | `data/raw/<sha>.pine`, rows in `data/metadata.db` |
| Static parse | `tva parse` (Python, regex) | populates `pine_version`, `decl_kind`, marks library/drawing-only as `skipped` |
| Deep analysis | Claude Code subagent dispatch (orchestrator + `prompts/analyze_script.md`) | `data/analyses/<sha>.md` per script |
| Category synthesis | Subagent + `prompts/synthesize_category.md` | `docs/categories/<category>.md` |
| Master catalog | Subagent + `prompts/build_catalog.md` | `docs/alpha_catalog.md` |

Analysis is deliberately performed via Claude Code subagents from the orchestrator
(this Claude Code session), not via a Python module that calls the Anthropic SDK.
The Python project is responsible for collection, storage, parsing, and reporting.

## Layout

```
tva/                   Python package
  collectors/github.py GitHub Code Search + curated-repo collector
  collectors/tradingview.py  STUB — see file
  parser.py            Static regex extraction
  storage.py           SQLite metadata + content-addressed raw storage
  cli.py               `python -m tva` entry point
data/
  raw/<sha>.pine       Raw scripts, content-addressed
  analyses/<sha>.md    Subagent analyses (one per unique script)
  metadata.db          SQLite
docs/
  methodology.md       How we collect, filter, analyze
  categories/          Category synthesis docs
  alpha_catalog.md     Master catalog (final deliverable)
prompts/
  analyze_script.md    Per-script analysis prompt
  synthesize_category.md  Category synthesis prompt
  build_catalog.md     Master catalog prompt
```

## Setup

```bash
pip install -e .
cp .env.example .env
# Add a GitHub PAT to .env. Without it the collector falls back to a small list
# of curated repos and will not exceed ~200 scripts.

python -m tva init
```

## Usage

```bash
# 1. Collect from GitHub (run multiple times — different queries hit ceiling)
python -m tva collect github --limit 500

# 2. Static parse + filter
python -m tva parse

# 3. Inspect corpus
python -m tva stats

# 4. Get the next batch to analyze (subagent dispatcher consumes this JSON)
python -m tva list-pending --limit 25

# 5. After a subagent writes data/analyses/<sha>.md, mark it analyzed
python -m tva mark-analyzed --id 137 --analysis-path data/analyses/abc123.md
```

The orchestrator (Claude Code session) reads `list-pending`, dispatches one
subagent per script using `prompts/analyze_script.md`, saves each result, and
records completion via `mark-analyzed`.

## Sources

- **GitHub** — Code Search API, multiple complementary queries on Pine declarations,
  plus a curated fallback list. Implemented.
- **TradingView public scripts** — Stubbed. The site has no public scripts API and
  requires careful scraping; out of scope until the GitHub-only corpus is exhausted.

## Non-goals

- Generating Python strategy code from scripts. Output is Markdown research.
- Running backtests. That happens in a separate project the user owns.
- Re-implementing Pine Script semantics. Static parsing is intentionally regex-only;
  semantic understanding lives in the subagent stage.

## License notes

Each script we ingest carries the license of its source repo (where detectable).
We persist the SPDX identifier with the metadata. Final deliverables (Markdown
analyses, category synthesis, catalog) attribute every cited script with author
and source URL.
