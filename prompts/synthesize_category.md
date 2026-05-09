# Subagent prompt — synthesize one category from many per-script analyses

After per-script analyses are written under `data/analyses/`, run a synthesis
pass per primary category (trend_following, mean_reversion, ...). Dispatch a
`general-purpose` subagent with the prompt below, scoped to one category at a
time so the agent's input fits comfortably in context.

The orchestrator gathers analyses tagged with the target primary category and
passes their paths into the prompt.

---

## Prompt to send to the subagent

```
You are synthesizing a category research note from a set of per-script alpha
analyses. Each analysis follows a fixed Markdown schema (Provenance, Hypothesis,
Signal logic, Entry, Exit, Parameters, Market assumptions, Backtestability,
Categorization, Alpha quality, Open questions).

CATEGORY: <e.g., mean_reversion>
ANALYSIS_FILES:
- <abs path 1>
- <abs path 2>
- ...
TOTAL: <N>

Read all listed files. Produce ONE Markdown document with this structure:

# Category: <CATEGORY>

## Scope
- N scripts in this category.
- Sub-tags observed (frequency-sorted): <tag1: count, tag2: count, ...>
- Pine versions: <v3: x, v4: x, v5: x, v6: x>
- Declaration kinds: indicator: x, strategy: x.

## Recurring hypotheses
List 3–8 distinct *market beliefs* you see encoded across the corpus, ordered
by how many scripts encode each. For each, give:
- The belief (1 sentence).
- How many scripts encode it.
- Representative implementation patterns (e.g., "RSI<30 + bullish engulfing").

## Implementation patterns
Aggregate signal logic. Group similar implementations and note variations.
Example:
> "RSI mean reversion (24 scripts) — most use RSI(14)<30 / RSI(14)>70. Variants
> add Bollinger %B (5), require ADX<20 to avoid trends (3), or use stochastic
> RSI for faster signals (4)."

## Parameter distributions
For the most common indicator, summarize parameter choices observed:
| Parameter | Min | Median | Max | Notes |
|-----------|-----|--------|-----|-------|
| RSI length| 7   | 14     | 50  | 14 dominates; 7 used for scalping; 50 for swing |
| ...       |     |        |     |       |

## Backtestability landscape
- How many scripts repaint? Pattern of repaint causes.
- How many use look-ahead via `request.security` w/ lookahead_on?
- How many depend on non-price data?
- Net: what fraction is backtestable cleanly on a standard OHLCV BTC/ETH dataset?

## Top alpha candidates for BTC/ETH
List the 5–15 highest-priority scripts to backtest. For each:

### <Script title> — <relative path under data/analyses/>
- One-sentence summary.
- Why it stands out for BTC/ETH (regime fit, novelty, clean backtestability).
- Key parameters to sweep.
- Specific concerns to validate during backtest.

## Failure modes specific to BTC/ETH
List regime-specific reasons this category may underperform on crypto:
- 24/7 markets break "session" assumptions
- Funding rate dynamics (perp) not modeled in the Pine logic
- Crypto vol clustering / trend persistence vs. textbook mean reversion
- ...

## Open research threads
Things the corpus suggests but does not test. Hypotheses for the user to chase.

End of synthesis. No content outside this structure.
```

---

## Orchestrator notes

- Synthesis input can be large. If a category has > 50 analyses, batch into
  groups of ~30, write partial syntheses to a temp dir, then run a final
  consolidation pass on those partials.
- Save the result to `docs/categories/<category>.md`.
