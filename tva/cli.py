"""CLI: `python -m tva <command>`."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from tva import config
from tva import parser as static_parser
from tva.collectors import github as gh_collector
from tva.storage import connect, init_db, raw_path, stats, update_parse


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def cmd_init(args: argparse.Namespace) -> int:
    config.ensure_dirs()
    init_db()
    print(f"initialized at {config.PROJECT_ROOT}")
    print(f"  data: {config.DATA_DIR}")
    print(f"  db:   {config.DB_PATH}")
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    init_db()
    if args.source == "github":
        new_rows, examined = gh_collector.collect(target=args.limit)
        print(f"github: examined={examined} new={new_rows}")
    elif args.source == "tradingview":
        from tva.collectors import tradingview as tv

        tv.collect(target=args.limit)
    else:
        print(f"unknown source: {args.source}", file=sys.stderr)
        return 2
    return 0


def cmd_parse(args: argparse.Namespace) -> int:
    init_db()
    parsed = 0
    failed = 0
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, content_sha FROM scripts WHERE parse_status = 'pending'"
        ).fetchall()
        for row in rows:
            p: Path = raw_path(row["content_sha"])
            if not p.exists():
                update_parse(conn, row["id"], pine_version=None, decl_kind=None, status="failed")
                failed += 1
                continue
            try:
                analysis = static_parser.parse(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                update_parse(conn, row["id"], pine_version=None, decl_kind=None, status="failed")
                failed += 1
                continue
            update_parse(
                conn,
                row["id"],
                pine_version=analysis.pine_version,
                decl_kind=analysis.decl_kind,
                status="parsed",
            )
            if analysis.skip_reason:
                conn.execute(
                    "UPDATE scripts SET analysis_status = 'skipped', skip_reason = ? WHERE id = ?",
                    (analysis.skip_reason, row["id"]),
                )
            parsed += 1
        print(f"parsed={parsed} failed={failed}")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    init_db()
    with connect() as conn:
        s = stats(conn)
    print(json.dumps(s, indent=2, ensure_ascii=False))
    return 0


def cmd_list_pending(args: argparse.Namespace) -> int:
    """Emit a worklist of script IDs ready for LLM analysis. Subagent dispatcher
    consumes this — one record per script with everything needed for the prompt."""
    init_db()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, content_sha, source_url, repo, path, author, license, title,
                   pine_version, decl_kind
            FROM scripts
            WHERE parse_status = 'parsed'
              AND analysis_status = 'pending'
            ORDER BY id
            LIMIT ?
            """,
            (args.limit,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["raw_path"] = str(raw_path(r["content_sha"]))
            out.append(d)
        print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def cmd_mark_analyzed(args: argparse.Namespace) -> int:
    init_db()
    with connect() as conn:
        conn.execute(
            "UPDATE scripts SET analysis_status = 'analyzed', analysis_path = ? WHERE id = ?",
            (args.analysis_path, args.id),
        )
    print(f"marked id={args.id} analyzed -> {args.analysis_path}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tva", description="tradingview Pine Script alpha pipeline")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("init", help="create dirs and DB")
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("collect", help="fetch scripts from a source")
    sp.add_argument("source", choices=["github", "tradingview"])
    sp.add_argument("--limit", type=int, default=200)
    sp.set_defaults(func=cmd_collect)

    sp = sub.add_parser("parse", help="run static parser on pending scripts")
    sp.set_defaults(func=cmd_parse)

    sp = sub.add_parser("stats", help="print corpus statistics")
    sp.set_defaults(func=cmd_stats)

    sp = sub.add_parser("list-pending", help="emit JSON worklist for subagent analysis")
    sp.add_argument("--limit", type=int, default=50)
    sp.set_defaults(func=cmd_list_pending)

    sp = sub.add_parser("mark-analyzed", help="record that a script has been analyzed")
    sp.add_argument("--id", type=int, required=True)
    sp.add_argument("--analysis-path", required=True)
    sp.set_defaults(func=cmd_mark_analyzed)

    args = p.parse_args(argv)
    _setup_logging(args.verbose)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
