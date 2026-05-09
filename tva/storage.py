"""SQLite metadata + filesystem storage for Pine Script corpus.

We store raw script bytes on disk under `data/raw/<sha>.pine` (content-addressed)
and keep one row per discovered URL in SQLite. The same script content discovered
from multiple URLs collapses into one raw file but multiple metadata rows, so
provenance is preserved while analysis runs once per unique content.
"""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

from tva.config import DB_PATH, RAW_DIR, ensure_dirs


SCHEMA = """
CREATE TABLE IF NOT EXISTS scripts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source          TEXT NOT NULL,           -- 'github' | 'tradingview'
    source_url      TEXT NOT NULL UNIQUE,    -- canonical URL of the file/page
    repo            TEXT,                    -- owner/repo for github; author handle for tv
    path            TEXT,                    -- path inside repo, or tv slug
    author          TEXT,
    license         TEXT,
    title           TEXT,
    discovered_at   TEXT NOT NULL,
    content_sha     TEXT NOT NULL,           -- sha256 of normalized content
    bytes           INTEGER NOT NULL,
    pine_version    TEXT,                    -- v3/v4/v5/v6 if detectable
    decl_kind       TEXT,                    -- 'study'/'indicator'/'strategy'/'library'/'unknown'
    parse_status    TEXT NOT NULL DEFAULT 'pending',     -- 'pending'/'parsed'/'failed'
    analysis_status TEXT NOT NULL DEFAULT 'pending',     -- 'pending'/'analyzed'/'skipped'/'failed'
    analysis_path   TEXT,                    -- path under data/analyses/ when analyzed
    skip_reason     TEXT
);

CREATE INDEX IF NOT EXISTS idx_scripts_sha          ON scripts(content_sha);
CREATE INDEX IF NOT EXISTS idx_scripts_source       ON scripts(source);
CREATE INDEX IF NOT EXISTS idx_scripts_parse        ON scripts(parse_status);
CREATE INDEX IF NOT EXISTS idx_scripts_analysis     ON scripts(analysis_status);
CREATE INDEX IF NOT EXISTS idx_scripts_decl_kind    ON scripts(decl_kind);
"""


@dataclass
class ScriptRecord:
    source: str
    source_url: str
    repo: Optional[str]
    path: Optional[str]
    author: Optional[str]
    license: Optional[str]
    title: Optional[str]
    content: str

    @property
    def content_sha(self) -> str:
        return sha256(self.content)

    @property
    def bytes(self) -> int:
        return len(self.content.encode("utf-8"))


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def init_db() -> None:
    ensure_dirs()
    with connect() as conn:
        conn.executescript(SCHEMA)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def raw_path(content_sha: str) -> Path:
    return RAW_DIR / f"{content_sha}.pine"


def write_raw(content_sha: str, content: str) -> Path:
    p = raw_path(content_sha)
    if not p.exists():
        p.write_text(content, encoding="utf-8")
    return p


def insert_script(conn: sqlite3.Connection, rec: ScriptRecord, discovered_at: str) -> bool:
    """Insert one script record. Returns True if newly inserted, False if URL already known."""
    write_raw(rec.content_sha, rec.content)
    try:
        conn.execute(
            """
            INSERT INTO scripts (source, source_url, repo, path, author, license, title,
                                 discovered_at, content_sha, bytes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec.source,
                rec.source_url,
                rec.repo,
                rec.path,
                rec.author,
                rec.license,
                rec.title,
                discovered_at,
                rec.content_sha,
                rec.bytes,
            ),
        )
        return True
    except sqlite3.IntegrityError:
        return False


def iter_pending_parse(conn: sqlite3.Connection) -> Iterable[sqlite3.Row]:
    cur = conn.execute("SELECT * FROM scripts WHERE parse_status = 'pending'")
    return cur.fetchall()


def update_parse(
    conn: sqlite3.Connection,
    script_id: int,
    *,
    pine_version: Optional[str],
    decl_kind: Optional[str],
    status: str = "parsed",
) -> None:
    conn.execute(
        "UPDATE scripts SET pine_version = ?, decl_kind = ?, parse_status = ? WHERE id = ?",
        (pine_version, decl_kind, status, script_id),
    )


def stats(conn: sqlite3.Connection) -> dict:
    out: dict = {}
    out["total_rows"] = conn.execute("SELECT COUNT(*) FROM scripts").fetchone()[0]
    out["unique_content"] = conn.execute("SELECT COUNT(DISTINCT content_sha) FROM scripts").fetchone()[0]
    by_source = conn.execute("SELECT source, COUNT(*) FROM scripts GROUP BY source").fetchall()
    out["by_source"] = {r[0]: r[1] for r in by_source}
    by_decl = conn.execute(
        "SELECT COALESCE(decl_kind, 'unparsed'), COUNT(*) FROM scripts GROUP BY decl_kind"
    ).fetchall()
    out["by_decl_kind"] = {r[0]: r[1] for r in by_decl}
    by_version = conn.execute(
        "SELECT COALESCE(pine_version, 'unparsed'), COUNT(*) FROM scripts GROUP BY pine_version"
    ).fetchall()
    out["by_pine_version"] = {r[0]: r[1] for r in by_version}
    by_analysis = conn.execute(
        "SELECT analysis_status, COUNT(*) FROM scripts GROUP BY analysis_status"
    ).fetchall()
    out["by_analysis_status"] = {r[0]: r[1] for r in by_analysis}
    return out
