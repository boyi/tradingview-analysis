"""TradingView public-script collector — STUB.

TradingView's public scripts library at https://www.tradingview.com/scripts/ contains
many open-source Pine Scripts but provides no documented public API. The site is a
JavaScript SPA backed by an internal GraphQL/JSON API that:

1. Requires JS rendering or careful XHR replay (cookies, CSRF tokens, internal headers).
2. Sits in a gray area with respect to ToS — automated scraping is not explicitly
   permitted; we should respect robots.txt, rate-limit aggressively, and never bypass
   any access control.
3. Even when a script is "open source" on the site, the surrounding code +
   description is copyrighted by the author. We must preserve attribution.

Implementation plan (when this stub is fleshed out):

- Use the publicly observable script-list endpoints (visible in browser devtools on
  /scripts/?script_type=indicators&exchange=BINANCE) to enumerate IDs.
- Fetch each script's open-source body via the page-level JSON.
- Persist with `source='tradingview'`, `source_url=https://www.tradingview.com/script/<id>-<slug>/`,
  preserve `author`, and tag `license` based on the visible "Open-source script" badge
  + the author's stated license in the description (default to "Mozilla Public License
  2.0" only when explicitly declared).

For now this module raises NotImplementedError with guidance, so the rest of the
pipeline can be exercised against the GitHub corpus alone.
"""

from __future__ import annotations


def collect(*args, **kwargs):  # type: ignore[no-untyped-def]
    raise NotImplementedError(
        "TradingView collector is not implemented yet. "
        "The site has no public scripts API and requires careful scraping. "
        "Use the GitHub collector for now: `tva collect github`."
    )
