# Methodology

## Goals

1. Build a corpus of open-source Pine Scripts (≥1000 unique).
2. Tag each with its trading hypothesis, signal logic, and backtestability risks.
3. Aggregate into a small set of distilled alpha ideas suitable as backtest inputs
   on BTC/ETH historical data.

The downstream consumer is a separate backtest project. Output is **Markdown only**.
No JSON strategy specs, no auto-generated Python.

## Collection

### GitHub
Several complementary queries against `GET /search/code` (see `tva/collectors/github.py`):

- `extension:pine` + declaration substrings (`indicator(`, `strategy(`, `study(`)
- Pine version pragmas as exact strings (`"//@version=5"`)
- Crypto-flavored variants pulling in `.txt`/`.md` files that hold Pine code

Each query is capped by GitHub at 1000 results (10 pages × 100). Cross-query
dedup is by file `html_url`. Authenticated requests use `GITHUB_TOKEN`.

For each hit:
1. Fetch the file via `repos/:owner/:repo/contents/:path` (base64-decoded).
2. Sanity-check it contains Pine signatures.
3. Resolve and cache the repo's SPDX license.
4. Persist with content-addressed storage (SHA-256 of UTF-8 bytes).

### TradingView
Out of scope for v0. The site has no public API and the SPA requires either
headless rendering or careful XHR replay. We will return to this only if the
GitHub corpus is too small or too monoculture.

### Dedup
Two layers:
- **URL-level**: `source_url` is `UNIQUE` in the DB. The same blob URL is
  ignored on re-collection.
- **Content-level**: raw files are stored under `data/raw/<sha>.pine`. Two
  different URLs pointing to identical content share one raw file. Analysis
  runs once per unique content_sha.

## Static parse stage

Pure regex (`tva/parser.py`). Extracts:
- Pine version from `//@version=N`.
- Declaration kind: `indicator`, `strategy`, `study` (normalized to `indicator`),
  `library`.
- Title from declaration's first string argument.
- Tags for ~25 common indicators (RSI, MACD, ATR, Ichimoku, ...).
- `has_entry`, `has_exit`, `has_alert` flags.

Skip rules (set `analysis_status='skipped'`):
- `library` declarations — utility code with no standalone alpha.
- < 15 lines — too short to encode a strategy.
- Drawing-only indicators — no comparisons, no alerts, no built-in indicators.
- No declaration found at all.

The parser is cheap and may misclassify; the LLM stage is the source of truth.

## Deep analysis stage (Claude Code subagent)

For every parsed-non-skipped script, the orchestrator dispatches a `general-purpose`
subagent with the prompt from `prompts/analyze_script.md`. The subagent:

1. Reads the raw `.pine` file.
2. Produces a Markdown analysis with a fixed section schema (Provenance,
   Hypothesis, Signal logic, Entry, Exit, Parameters, Market assumptions,
   Backtestability notes, Categorization, Alpha quality, Open questions).
3. Tags the script with one primary category from a controlled vocabulary plus
   any number of secondary tags.

Subagent output is saved to `data/analyses/<content_sha>.md`. Failed or
malformed responses are not saved; the row is flipped to `analysis_status='failed'`
and retried in a later batch.

### Controlled vocabulary

Primary categories (extend with discretion — every addition fragments synthesis):

- `trend_following`
- `mean_reversion`
- `breakout`
- `momentum`
- `volatility_regime`
- `volume_flow`
- `market_structure` (SMC, ICT, order blocks, liquidity)
- `statistical_arb`
- `pattern_recognition`
- `machine_learning`
- `multi_timeframe`
- `session_based`
- `composite`

Secondary tags are free-form and emerge bottom-up.

## Category synthesis stage

After per-script analyses are written, a synthesis pass per category produces
`docs/categories/<category>.md`. Inputs: all analyses tagged with that primary
category. Output schema is in `prompts/synthesize_category.md`.

For categories with > 50 analyses we batch into groups of ~30 and run a final
consolidation pass.

## Master catalog stage

A final subagent ingests the category synthesis docs and produces
`docs/alpha_catalog.md` — the index the user takes into the backtest project.

## Quality risks we explicitly track

- **Repaint**: scripts that retroactively change historical signal values once
  new bars arrive. Detected from `request.security` w/ `lookahead=barmerge.lookahead_on`,
  `barstate.isconfirmed` misuse, and unconfirmed-bar logic.
- **Look-ahead**: future-bar references via security functions on higher TFs.
- **Survivorship**: categories overfitted to a single popular asset (often BTC).
- **Metric inflation**: scripts that report Sharpe / win-rate from in-sample
  optimization. We don't trust author-reported metrics.
- **Translation gap**: Pine functions that don't have a 1:1 backtester equivalent
  (e.g., `ta.valuewhen`, complex fill behavior in `strategy.entry`).

Every per-script analysis must address these in its "Backtestability notes"
section.

## Reproducibility

- All raw scripts are content-addressed → re-running collection is idempotent.
- Static parse can be re-run; it overwrites version/decl_kind but preserves
  analysis state.
- Subagent analyses are non-deterministic. We snapshot them in `data/analyses/`
  and treat them as authoritative once written; a re-run goes into a sibling
  file, never overwriting.
