"""GitHub collector for open-source Pine Scripts.

Strategy:
- Use GitHub Code Search REST API to find files matching Pine Script signatures
  across multiple targeted queries. Each query is capped by GitHub at 1000 results
  (10 pages * 100 per page). We run several complementary queries and dedup by
  blob URL, so the effective ceiling is well above 1000 unique scripts.
- For each hit, fetch the raw file via the contents API to get the full text and
  detected license, then hand off to storage for content-addressed save + dedup.

Code search requires authentication. Set GITHUB_TOKEN. Without it the collector
falls back to a curated list of known Pine Script repos and walks their trees.

References:
- https://docs.github.com/en/rest/search/search#search-code
- https://docs.github.com/en/rest/repos/contents#get-repository-content
- https://docs.github.com/en/rest/git/trees#get-a-tree

Pagination: GitHub returns at most 1000 results per query. To cover more we vary
the query — by extension, by signature substring, by language tag, by
crypto-related keywords.
"""

from __future__ import annotations

import base64
import logging
import time
from datetime import datetime, timezone
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

import requests

from tva.config import github_token, github_user_agent
from tva.storage import ScriptRecord, connect, insert_script


LOG = logging.getLogger(__name__)

API = "https://api.github.com"
PER_PAGE = 100
MAX_PAGES = 10  # GitHub caps code search at 1000 results

# Default queries. Order matters slightly — we run them in this order and dedup
# by HTML URL across all hits, so earlier queries "claim" their hits first.
DEFAULT_QUERIES: List[str] = [
    # Pine v5/v6 indicator declarations in .pine files.
    'indicator( extension:pine',
    'strategy( extension:pine',
    # Older Pine v3/v4 declarations.
    'study( extension:pine',
    # Pine version pragma — extremely high specificity.
    '"//@version=5" extension:pine',
    '"//@version=6" extension:pine',
    '"//@version=4" extension:pine',
    # Some authors store as .pinescript or .ps.
    'indicator( extension:pinescript',
    'strategy( extension:pinescript',
    # Crypto-flavored: catch Pine code stored as .txt or .md too.
    '"//@version=5" "BTC" language:Pine\\ Script',
    '"//@version=5" "ETH" language:Pine\\ Script',
]

# Curated fallback repos used when no token is set. These are well-known
# open-source Pine Script collections; we walk their default-branch trees.
# Add to this list as new high-quality repos are discovered — keep entries with
# a permissive license only.
CURATED_REPOS: List[str] = [
    "LucF/Pine-Script-Library",
    "PineCoders/MagicNumbers",
    "PineCoders/Resources",
    "ChrisMoody/PineScripts",
    "kaigouthro/awesome-pinescript",
    "pinecoders/awesome-pinescript",
]


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, token: Optional[str] = None, user_agent: Optional[str] = None) -> None:
        self.token = token if token is not None else github_token()
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": user_agent or github_user_agent(),
            }
        )
        if self.token:
            self.session.headers["Authorization"] = f"Bearer {self.token}"

    def _get(self, url: str, params: Optional[Dict[str, str]] = None) -> requests.Response:
        # Retry on transient rate-limit / 5xx with exponential backoff anchored
        # on GitHub's reset header when present.
        for attempt in range(6):
            resp = self.session.get(url, params=params, timeout=30)
            if resp.status_code == 200:
                return resp
            if resp.status_code in (403, 429):
                reset = resp.headers.get("X-RateLimit-Reset")
                remaining = resp.headers.get("X-RateLimit-Remaining")
                if remaining == "0" and reset:
                    wait = max(1, int(reset) - int(time.time())) + 1
                    LOG.warning("rate limited, sleeping %ds (attempt %d)", wait, attempt + 1)
                    time.sleep(min(wait, 90))
                    continue
                # Secondary rate limit — generic backoff.
                time.sleep(2 ** attempt)
                continue
            if 500 <= resp.status_code < 600:
                time.sleep(2 ** attempt)
                continue
            raise GitHubError(f"GET {url} -> {resp.status_code}: {resp.text[:300]}")
        raise GitHubError(f"GET {url} exhausted retries")

    def search_code(self, query: str, max_results: int = 1000) -> Iterator[Dict]:
        max_pages = min(MAX_PAGES, (max_results + PER_PAGE - 1) // PER_PAGE)
        for page in range(1, max_pages + 1):
            resp = self._get(
                f"{API}/search/code",
                params={"q": query, "per_page": str(PER_PAGE), "page": str(page)},
            )
            data = resp.json()
            items = data.get("items", [])
            for item in items:
                yield item
            if len(items) < PER_PAGE:
                return

    def get_contents(self, owner: str, repo: str, path: str, ref: Optional[str] = None) -> Dict:
        params = {"ref": ref} if ref else None
        resp = self._get(f"{API}/repos/{owner}/{repo}/contents/{path}", params=params)
        return resp.json()

    def get_repo(self, owner: str, repo: str) -> Dict:
        return self._get(f"{API}/repos/{owner}/{repo}").json()

    def get_tree(self, owner: str, repo: str, sha: str) -> Dict:
        return self._get(
            f"{API}/repos/{owner}/{repo}/git/trees/{sha}", params={"recursive": "1"}
        ).json()

    def get_license(self, owner: str, repo: str) -> Optional[str]:
        try:
            data = self._get(f"{API}/repos/{owner}/{repo}/license").json()
            spdx = (data.get("license") or {}).get("spdx_id")
            return spdx
        except GitHubError:
            return None


def _decode_content(blob: Dict) -> Optional[str]:
    """Decode the base64 body of a contents-API response. Returns None if not text."""
    if blob.get("encoding") != "base64":
        return None
    try:
        raw = base64.b64decode(blob["content"])
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return None


def _is_pine_text(text: str) -> bool:
    head = text[:2000].lower()
    if "//@version=" in head:
        return True
    return any(token in head for token in ("indicator(", "strategy(", "study("))


def _record_from_search_item(item: Dict, content: str, license_spdx: Optional[str]) -> ScriptRecord:
    repo = item["repository"]
    return ScriptRecord(
        source="github",
        source_url=item["html_url"],
        repo=repo["full_name"],
        path=item["path"],
        author=repo.get("owner", {}).get("login"),
        license=license_spdx,
        title=item.get("name"),
        content=content,
    )


def _collect_via_search(client: GitHubClient, queries: List[str], target: int) -> Iterator[ScriptRecord]:
    seen_urls: set = set()
    license_cache: Dict[str, Optional[str]] = {}
    yielded = 0
    for q in queries:
        LOG.info("search query: %s", q)
        for item in client.search_code(q, max_results=1000):
            if yielded >= target:
                return
            url = item["html_url"]
            if url in seen_urls:
                continue
            seen_urls.add(url)
            repo_full = item["repository"]["full_name"]
            owner, repo = repo_full.split("/", 1)
            try:
                blob = client.get_contents(owner, repo, item["path"], ref=item.get("sha"))
            except GitHubError as e:
                LOG.warning("contents fetch failed %s: %s", url, e)
                continue
            content = _decode_content(blob) if isinstance(blob, dict) else None
            if not content or not _is_pine_text(content):
                continue
            if repo_full not in license_cache:
                license_cache[repo_full] = client.get_license(owner, repo)
            yield _record_from_search_item(item, content, license_cache[repo_full])
            yielded += 1


def _collect_curated(client: GitHubClient, repos: List[str], target: int) -> Iterator[ScriptRecord]:
    yielded = 0
    for repo_full in repos:
        if yielded >= target:
            return
        try:
            owner, repo = repo_full.split("/", 1)
            meta = client.get_repo(owner, repo)
            default_branch = meta.get("default_branch", "main")
            tree = client.get_tree(owner, repo, default_branch)
            license_spdx = (meta.get("license") or {}).get("spdx_id")
        except GitHubError as e:
            LOG.warning("curated repo %s failed: %s", repo_full, e)
            continue
        for entry in tree.get("tree", []):
            if yielded >= target:
                return
            if entry.get("type") != "blob":
                continue
            path = entry.get("path", "")
            if not path.lower().endswith((".pine", ".pinescript", ".ps")):
                continue
            try:
                blob = client.get_contents(owner, repo, path, ref=default_branch)
            except GitHubError as e:
                LOG.warning("blob fetch failed %s/%s: %s", repo_full, path, e)
                continue
            content = _decode_content(blob) if isinstance(blob, dict) else None
            if not content or not _is_pine_text(content):
                continue
            url = f"https://github.com/{repo_full}/blob/{default_branch}/{path}"
            yield ScriptRecord(
                source="github",
                source_url=url,
                repo=repo_full,
                path=path,
                author=owner,
                license=license_spdx,
                title=path.rsplit("/", 1)[-1],
                content=content,
            )
            yielded += 1


def collect(
    target: int = 1000,
    queries: Optional[List[str]] = None,
    curated_repos: Optional[List[str]] = None,
    use_search: Optional[bool] = None,
) -> Tuple[int, int]:
    """Run a collection pass. Returns (new_rows, examined)."""
    client = GitHubClient()
    if use_search is None:
        use_search = bool(client.token)

    queries = queries or DEFAULT_QUERIES
    curated_repos = curated_repos or CURATED_REPOS

    now = datetime.now(timezone.utc).isoformat()
    new_rows = 0
    examined = 0

    if use_search:
        gen: Iterable[ScriptRecord] = _collect_via_search(client, queries, target)
    else:
        LOG.warning("no GITHUB_TOKEN — falling back to curated repos only")
        gen = _collect_curated(client, curated_repos, target)

    with connect() as conn:
        for rec in gen:
            examined += 1
            if insert_script(conn, rec, discovered_at=now):
                new_rows += 1
            if examined % 25 == 0:
                LOG.info("progress: %d examined / %d new", examined, new_rows)
                conn.commit()
    return new_rows, examined
