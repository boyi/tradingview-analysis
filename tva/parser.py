"""Static Pine Script parser — cheap regex-based extraction used for filtering.

We deliberately keep this dumb. Goals:

1. Detect Pine version (`//@version=N`) — drives version-aware analysis prompts.
2. Detect declaration kind: `indicator(...)`, `strategy(...)`, `study(...)`, `library(...)`.
   Only `strategy` definitively trades; `indicator/study` produce signals that may or
   may not be tradable.
3. Extract a rough vocabulary of built-in indicator references (`ta.rsi`, `ta.ema`,
   `ta.atr`, ...) for coarse pre-categorization.
4. Detect "drawing-only" scripts (no `plot*` of a series tied to logic, just
   visual sugar) so they can be skipped at analysis time.

This file does NOT understand semantics. Anything subtle (regime detection, the
*alpha* of the script) is left to the LLM stage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Set


VERSION_RE = re.compile(r"//\s*@version\s*=\s*(\d+)", re.IGNORECASE)
DECL_RE = re.compile(
    r"^\s*(indicator|strategy|study|library)\s*\(",
    re.MULTILINE,
)
TITLE_RE = re.compile(
    r"""(?:indicator|strategy|study|library)\s*\(\s*(?:title\s*=\s*)?["']([^"']+)["']""",
    re.IGNORECASE,
)

# Common Pine built-ins worth tagging. This list is intentionally small — anything
# obscure becomes "other" and gets handled at the LLM stage.
BUILTIN_TAGS = [
    ("rsi",            re.compile(r"\bta\.rsi\b|\brsi\s*\(")),
    ("macd",           re.compile(r"\bta\.macd\b|\bmacd\s*\(")),
    ("ema",            re.compile(r"\bta\.ema\b|\bema\s*\(")),
    ("sma",            re.compile(r"\bta\.sma\b|\bsma\s*\(")),
    ("wma",            re.compile(r"\bta\.wma\b|\bwma\s*\(")),
    ("vwap",           re.compile(r"\bta\.vwap\b|\bvwap\s*\(")),
    ("bbands",         re.compile(r"\bta\.bb\b|\bbollinger|\bta\.bbw\b")),
    ("atr",            re.compile(r"\bta\.atr\b|\batr\s*\(")),
    ("adx",            re.compile(r"\bta\.adx\b|\badx\s*\(|\bta\.dmi\b")),
    ("stoch",          re.compile(r"\bta\.stoch\b|\bstoch\s*\(")),
    ("supertrend",     re.compile(r"supertrend|super_?trend", re.IGNORECASE)),
    ("ichimoku",       re.compile(r"ichimoku|tenkan|kijun|senkou", re.IGNORECASE)),
    ("kdj",            re.compile(r"\bkdj\b", re.IGNORECASE)),
    ("cci",            re.compile(r"\bta\.cci\b|\bcci\s*\(")),
    ("obv",            re.compile(r"\bta\.obv\b|\bobv\s*\(")),
    ("mfi",            re.compile(r"\bta\.mfi\b|\bmfi\s*\(")),
    ("psar",           re.compile(r"\bta\.psar\b|parabolic.?sar", re.IGNORECASE)),
    ("donchian",       re.compile(r"donchian", re.IGNORECASE)),
    ("keltner",        re.compile(r"keltner", re.IGNORECASE)),
    ("hma",            re.compile(r"\bta\.hma\b|\bhma\s*\(")),
    ("pivots",         re.compile(r"\bta\.pivot|pivothigh|pivotlow", re.IGNORECASE)),
    ("regression",     re.compile(r"\bta\.linreg\b|linear.?regress", re.IGNORECASE)),
    ("zigzag",         re.compile(r"\bzigzag\b", re.IGNORECASE)),
    ("orderblock",     re.compile(r"order.?block", re.IGNORECASE)),
    ("smc",            re.compile(r"\bSMC\b|smart.?money", re.IGNORECASE)),
    ("liquidity",      re.compile(r"liquidity\s+(sweep|grab|pool)", re.IGNORECASE)),
    ("volumeprofile",  re.compile(r"volume.?profile|VPVR", re.IGNORECASE)),
    ("ml",             re.compile(r"\bk-?nn\b|knn|machine.?learning|neural", re.IGNORECASE)),
]

ENTRY_HINTS = [
    re.compile(r"\bstrategy\.entry\b"),
    re.compile(r"\bstrategy\.order\b"),
    re.compile(r"\bstrategy\.long\b"),
    re.compile(r"\bstrategy\.short\b"),
]
EXIT_HINTS = [
    re.compile(r"\bstrategy\.exit\b"),
    re.compile(r"\bstrategy\.close\b"),
]
ALERT_HINTS = [
    re.compile(r"\balertcondition\s*\("),
    re.compile(r"\balert\s*\("),
]


@dataclass
class StaticAnalysis:
    pine_version: Optional[str] = None
    decl_kind: Optional[str] = None  # indicator | strategy | study | library | unknown
    title: Optional[str] = None
    indicator_tags: Set[str] = field(default_factory=set)
    has_entry: bool = False
    has_exit: bool = False
    has_alert: bool = False
    line_count: int = 0
    skip_reason: Optional[str] = None  # set if we recommend skipping at LLM stage


def parse(text: str) -> StaticAnalysis:
    out = StaticAnalysis()
    out.line_count = text.count("\n") + 1

    m = VERSION_RE.search(text)
    if m:
        out.pine_version = f"v{m.group(1)}"

    m = DECL_RE.search(text)
    if m:
        kind = m.group(1).lower()
        # Pine v3/v4 used `study()`; v5+ renamed to `indicator()`. Normalize.
        out.decl_kind = "indicator" if kind == "study" else kind
    else:
        out.decl_kind = "unknown"

    m = TITLE_RE.search(text)
    if m:
        out.title = m.group(1).strip()

    for tag, pat in BUILTIN_TAGS:
        if pat.search(text):
            out.indicator_tags.add(tag)

    out.has_entry = any(p.search(text) for p in ENTRY_HINTS)
    out.has_exit = any(p.search(text) for p in EXIT_HINTS)
    out.has_alert = any(p.search(text) for p in ALERT_HINTS)

    out.skip_reason = _decide_skip(out, text)
    return out


def _decide_skip(a: StaticAnalysis, text: str) -> Optional[str]:
    """Heuristic: should this script be skipped at LLM analysis time?"""
    if a.decl_kind == "library":
        return "library: utility code, no standalone alpha"
    if a.decl_kind == "unknown":
        return "no indicator/strategy/study declaration found"
    if a.line_count < 15:
        return "too short to encode a meaningful strategy"
    # Drawing-only: indicator with no logic-bearing comparisons.
    if (
        a.decl_kind == "indicator"
        and not a.has_alert
        and not a.indicator_tags
        and " > " not in text
        and " < " not in text
        and "crossover" not in text.lower()
        and "crossunder" not in text.lower()
    ):
        return "drawing-only: no signals or comparisons"
    return None
