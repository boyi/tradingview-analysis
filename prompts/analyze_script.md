# Subagent prompt template — analyze a single Pine Script

Use this template to dispatch a `general-purpose` subagent for one script. The
orchestrator (Claude Code main session) is responsible for filling placeholders
and saving the agent's response to `data/analyses/<content_sha>.md`. Mark the row
analyzed via `python -m tva mark-analyzed --id <ID> --analysis-path <PATH>`.

The subagent reads the raw Pine code and returns a Markdown analysis with a
fixed section structure so synthesis can aggregate across many scripts later.

---

## Prompt to send to the subagent

```
You are analyzing one open-source Pine Script to extract its trading alpha for a
research catalog. You MUST read the file at PATH and produce a Markdown analysis
in the exact structure given below. Do not invent behavior — if the script does
something you cannot identify, say so explicitly. Crypto context: this catalog
seeds backtests on BTC and ETH spot/perp.

PATH: <ABSOLUTE_PATH_TO_RAW_PINE>
SOURCE_URL: <HTML_URL>
REPO: <OWNER/REPO>
AUTHOR: <AUTHOR>
LICENSE: <SPDX_OR_UNKNOWN>
PINE_VERSION: <v3|v4|v5|v6|unknown>
DECLARATION: <indicator|strategy|library>

Output Markdown with these sections, in this order, no extras:

# <Title — copy from Pine indicator()/strategy() title arg if present, else filename>

## Provenance
- Source: <SOURCE_URL>
- Repo: <REPO>
- Author: <AUTHOR>
- License: <LICENSE>
- Pine version: <PINE_VERSION>
- Declaration: <DECLARATION>

## One-line summary
<= 25 words. The trading idea in plain English. No jargon-only phrasing.

## Hypothesis
2–4 sentences on the *market belief* the script encodes. (e.g., "Mean reversion
in overbought/oversold RSI works on lower timeframes after volatility expansion
because order flow exhausts.") Distinguish the hypothesis from the implementation.

## Signal logic
Describe what generates a long signal and what generates a short signal. Use
bullet points referencing the actual Pine variable/function names. If the script
only fires alerts (no orders), describe the alert condition.

- Long: <...>
- Short: <...>
- Neutral / no-trade: <...>

## Entry rules
- Trigger: <e.g., crossover of fast/slow EMA on close of bar>
- Bar timing: <on close | intrabar | next open>
- Filters: <regime, volume, ADX, time-of-day, session — list each>

## Exit rules
- Stop loss: <fixed pips? ATR-based? swing high/low?>
- Take profit: <fixed R? indicator flip? trailing?>
- Time stop: <if any>

## Parameters
| Name | Default | Range used | What it controls |
|------|---------|-----------|------------------|
| ...  | ...     | ...       | ...              |

List every `input.*` definition. Note defaults and any sensible ranges the
author hints at.

## Market assumptions
- Timeframe(s) the author targets (from comments / defaults / `timeframe.period`):
- Asset class implied by the script (crypto, FX, equities, futures):
- Required market structure (trending? ranging? high-vol?):
- Look-ahead or repaint risks: <call out `request.security` w/ lookahead_on,
  `barstate.isconfirmed` use, `security` of higher TF, etc.>

## Backtestability notes
Be honest. Things that block clean backtesting:
- Repaint risk: <yes/no/unknown — explain>
- Look-ahead bias: <yes/no/unknown — explain>
- Uses non-price data unavailable historically (e.g., social sentiment, on-chain): <yes/no>
- Order types not native to standard backtesters (e.g., trailing stop with custom logic): <list>
- Survivorship/selection bias considerations:

## Categorization
Choose 1 primary tag and any number of secondary tags from this controlled
vocabulary. If nothing fits, propose a NEW tag and justify it in one line.

Primary categories:
- trend_following
- mean_reversion
- breakout
- momentum
- volatility_regime
- volume_flow
- market_structure  (SMC, order blocks, liquidity)
- statistical_arb
- pattern_recognition
- machine_learning
- multi_timeframe
- session_based
- composite  (combines two or more of the above as a gating system)

Secondary tags (free-form, e.g., "atr-stops", "session-london", "rsi-divergence",
"orderblock-mitigation", "kalman-filter").

## Alpha quality assessment
A short, opinionated take. 3–6 sentences. Cover:
- Is the idea novel or a reimplementation of textbook material?
- Does the implementation match the stated hypothesis?
- Likely failure modes on BTC/ETH specifically (e.g., "depends on intraday mean
  reversion, will struggle in trending altseason regimes").
- Backtest priority on a 1–5 scale, with reasoning.

## Open questions / things a backtester needs to decide
Bullets. Things the Pine doesn't pin down that a backtest researcher must
choose: position sizing, fees, slippage assumptions, which exchange's BTC/ETH
candles, etc.

---

End of analysis. Do not output anything outside this Markdown structure.
```

---

## Orchestrator notes

- Run multiple analyses in parallel by sending several Agent calls in one message.
- Each script is independent — no shared context needed between agents.
- After the subagent returns, save the Markdown to `data/analyses/<sha>.md` and
  call `tva mark-analyzed`.
- If a subagent returns a degenerate result (e.g., it could not read the file or
  it produced sections out of order), do not save it; flip `analysis_status` to
  `'failed'` and try again with a fresh subagent.
