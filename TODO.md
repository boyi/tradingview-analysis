# TODO — handoff for server continuation

State as of initial commit: skeleton + collector + parser + CLI in place, no
data collected yet. The list below is ordered; each step is a concrete command
or a clearly bounded subagent task.

## 0. One-time server setup

```bash
git clone https://github.com/boyi/tradingview-analysis.git
cd tradingview-analysis
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env
# Edit .env: paste a fine-grained GitHub PAT with public_repo read scope.
# Without a token the collector falls back to ~6 curated repos and won't
# reach the 1000-script target.
python -m tva init
```

## 1. Collect (GitHub)

```bash
python -m tva -v collect github --limit 1000
python -m tva stats
```

Notes:
- The collector runs ~10 complementary search queries; each capped by GitHub
  at 1000 hits, dedup by file URL across queries. Expect a few hundred unique
  scripts on the first pass.
- Re-running `collect` is idempotent (URL-unique constraint). Run again after
  adding more queries to `DEFAULT_QUERIES` in `tva/collectors/github.py` to
  expand coverage.
- Rate-limit handling is built in (sleeps until `X-RateLimit-Reset`). A full
  1000-fetch pass takes ~10–20 minutes.

If the corpus is below target, expand by editing `DEFAULT_QUERIES`. Useful
additions to consider:
- Searching by language tag: `language:"Pine Script"` (GitHub may or may not
  have this indexed depending on detection).
- Repo-scoped queries: `repo:LucF/Pine-Script-Library extension:pine`.
- Topic-scoped: append `topic:pine-script`, `topic:tradingview`.

## 2. Static parse + filter

```bash
python -m tva parse
python -m tva stats
```

Confirms `pine_version` / `decl_kind` populate, and `analysis_status` flips to
`skipped` for libraries / drawing-only / too-short scripts.

If the parser misclassifies in obvious ways, edit regexes in `tva/parser.py`
and re-run `python -m tva parse` (it only touches `parse_status='pending'` rows
— to re-parse all, run `UPDATE scripts SET parse_status='pending'` in sqlite3
first).

## 3. Deep analysis (subagent dispatch)

This is NOT a Python step — it's done by Claude Code in a session, dispatching
`general-purpose` subagents one per script using `prompts/analyze_script.md`.

Workflow per batch:
```
python -m tva list-pending --limit 25  # JSON worklist
```

For each entry, the orchestrator:
1. Reads `raw_path`.
2. Sends a subagent with the prompt from `prompts/analyze_script.md`,
   filling placeholders (PATH, SOURCE_URL, REPO, AUTHOR, LICENSE, PINE_VERSION,
   DECLARATION).
3. Saves the response to `data/analyses/<content_sha>.md`.
4. Records completion: `python -m tva mark-analyzed --id <ID> --analysis-path data/analyses/<content_sha>.md`.

Run subagents in parallel (5–10 at a time) by sending multiple Agent calls
in one message.

Re-running `list-pending` always returns the next unanalyzed batch — safe to
resume after interruption.

### Continuing in a fresh Claude Code session

To resume work on the server in a new session, paste roughly:

> Continue the tradingview_analysis pipeline. Read `TODO.md` and
> `docs/methodology.md`. Dispatch subagents using `prompts/analyze_script.md`
> on the next 25 pending scripts from `python -m tva list-pending`. Save
> each result to `data/analyses/<content_sha>.md` and call `tva mark-analyzed`.

The orchestrator should NOT call the Anthropic SDK directly — analysis is
done via Claude Code subagents. (Project memory captures this preference.)

## 4. Category synthesis

After ≥ 30 analyses are written for a category (check via `tva stats` once
extended, or `ls data/analyses/ | wc -l` plus a tag query), run synthesis:

For each primary category present:
1. Gather analyses tagged with that category (the per-script analysis records
   its primary category in the "Categorization" section).
2. Dispatch a subagent with `prompts/synthesize_category.md`, passing all
   relevant file paths.
3. Save output to `docs/categories/<category>.md`.

A `tva categorize` command does not exist yet — building it requires parsing
the analysis Markdown to extract the chosen category. Lightweight option:
grep for `^- Primary: ` (or whatever pattern the prompt converges on) across
`data/analyses/*.md` and group. Add a CLI command for this when convenient.

## 5. Master catalog

After all category synthesis docs exist, dispatch one subagent with
`prompts/build_catalog.md`. Save to `docs/alpha_catalog.md`. This is the
final deliverable — the document the user takes into the BTC/ETH backtest
project.

## Open work items / improvements

These are not blockers, but worth doing if the pipeline survives the first
end-to-end run:

- [ ] **Add a `categorize` CLI command** that reads each analysis Markdown,
      extracts the primary category, and stores it in a new `category` column
      on `scripts`. Removes the grep-and-glue step in stage 4.
- [ ] **Implement TradingView collector** (`tva/collectors/tradingview.py`).
      Currently raises `NotImplementedError`. Approach: enumerate scripts via
      the public listing pages, fetch open-source bodies via the page-level
      JSON. Respect robots.txt and rate-limit aggressively. Only worth doing
      after GitHub corpus is exhausted or shown to be a monoculture.
- [ ] **Multi-license filtering**. We persist SPDX but don't filter on it.
      Decide whether to exclude GPL / unknown licenses from the catalog.
- [ ] **Repaint detection in the static parser**. Add regex flags for
      `lookahead_on`, suspicious `request.security` use. Push these into the
      analysis prompt as pre-flagged risks so the subagent doesn't have to
      rediscover them.
- [ ] **Crypto-relevance scoring**. Add a simple keyword + author heuristic
      (BTC/ETH/USDT/binance/coinbase/perp in title, comments, repo name)
      stored as a `crypto_score` column. Use it to prioritize the analysis
      queue.
- [ ] **Re-analysis policy**. Right now a re-run goes into a sibling file
      and never overwrites — formalize this with `data/analyses/<sha>__v2.md`
      naming and a `version` column.
- [ ] **Tests**. None yet. Worth a tiny pytest suite around `tva.parser`
      with a handful of representative Pine snippets, since regex changes
      are likely.

## Useful one-liners

```bash
# How many scripts are pending vs analyzed
python -m tva stats | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["by_analysis_status"])'

# Inspect a raw script by sha
ls data/raw/ | head
less data/raw/<sha>.pine

# Reset analysis state for a script (force re-analysis)
sqlite3 data/metadata.db "UPDATE scripts SET analysis_status='pending', analysis_path=NULL WHERE id=<ID>"

# Dump all unique titles + categories (after analyses written)
grep -h '^# ' data/analyses/*.md | sort -u
```

## Cost / time expectations

Rough estimates for the 1000-script target:
- Collection: 15–30 min, dominated by GitHub rate limits.
- Static parse: < 30 sec.
- Subagent analysis: dominant cost. Each per-script analysis is one subagent
  call reading a few KB of Pine + producing ~1–2 KB of Markdown. With 5–10
  subagents in parallel, expect 1–2 hours of orchestration time per 100
  scripts. Iterate in batches of 25–50 with checkpointing via the DB.
- Category synthesis + master catalog: ~30 min total.
