"""Project paths and configuration constants."""

from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
ANALYSES_DIR = DATA_DIR / "analyses"
CACHE_DIR = DATA_DIR / "cache"
DOCS_DIR = PROJECT_ROOT / "docs"
PROMPTS_DIR = PROJECT_ROOT / "prompts"
DB_PATH = DATA_DIR / "metadata.db"


def github_token() -> str:
    return os.environ.get("GITHUB_TOKEN", "").strip()


def github_user_agent() -> str:
    return os.environ.get("GITHUB_USER_AGENT", "tradingview-analysis/0.1").strip()


def ensure_dirs() -> None:
    for d in (DATA_DIR, RAW_DIR, ANALYSES_DIR, CACHE_DIR, DOCS_DIR, PROMPTS_DIR):
        d.mkdir(parents=True, exist_ok=True)
