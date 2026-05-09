# Subagent prompt — build the master alpha catalog

Final pass after all per-category synthesis docs exist under `docs/categories/`.
Produces `docs/alpha_catalog.md` — the index the user takes into the backtest
project.

---

## Prompt to send to the subagent

```
You are producing the master alpha catalog for a crypto research project. The
inputs are category synthesis docs at:

CATEGORY_DOCS:
- docs/categories/trend_following.md
- docs/categories/mean_reversion.md
- ...

Cross-reference and rank. Produce ONE Markdown document with:

# Alpha Catalog — Open-Source Pine Scripts for BTC/ETH Backtests

## How to read this
- One row = one alpha *idea*, not one script. If 10 scripts implement RSI mean
  reversion the same way, they collapse into one row with a representative
  reference.
- Backtest priority is a 1–5 score combining novelty, clean backtestability,
  and crypto-regime fit. 5 = run first.

## Top 20 ideas to backtest first
Ordered by backtest priority. Table:

| # | Idea (one phrase) | Category | Priority | Representative script | Why first | Key risks |
|---|-------------------|----------|----------|----------------------|-----------|-----------|
| 1 | RSI(14) on 4h with ADX<20 filter | mean_reversion | 5 | docs/.../X.md | clean signals, 50+ scripts converge | trend regimes |

## Idea dictionary
Group by category. For each idea (~5-15 per category):

### <Idea name>
- Summary: one sentence
- Hypothesis: one sentence
- Implementation pattern: 2-3 sentences
- Representative scripts: list of 1-3 paths under data/analyses/
- Recommended parameter sweep:
- Backtest pitfalls:
- Priority: 1-5

## Cross-cutting observations
1. Patterns that appear across categories.
2. Signal-construction tricks worth lifting (e.g., "use ATR for stops, not
   fixed pips" appears in 60% of strategy scripts).
3. Common mistakes / repaint patterns to avoid copying.

## Excluded / low-quality patterns
List patterns we observed and explicitly recommend NOT prioritizing, with
reason. (E.g., "scripts using `request.security(..., lookahead_on)` to peek
ahead — would inflate backtest results.")

## Glossary
Define any jargon used in the catalog (orderblock, BOS, CHOCH, ICT, FVG, etc.)
in one line each.

End of catalog.
```
