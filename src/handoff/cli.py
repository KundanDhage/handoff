"""CLI: handoff save | load | list — portable across Claude / Codex / any LLM."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from handoff import __version__
from handoff.discover import list_transcripts as list_claude_transcripts
from handoff.distill import format_bundle_for_load, save_current
from handoff.sources.codex import list_codex_transcripts
from handoff.store import default_store_dir, handoff_root, list_bundles, load_bundle


def _add_store_dir(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--dir",
        type=Path,
        default=None,
        help=f"bundle store directory (default: {default_store_dir()})",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="handoff",
        description=(
            "Distill a coding-agent session into a portable resume baton "
            "(Claude Code ↔ Codex ↔ any LLM)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"handoff {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    save_p = sub.add_parser("save", help="Distill a transcript into a handoff bundle")
    src = save_p.add_mutually_exclusive_group()
    src.add_argument("--transcript", "-t", type=Path, help="path to session JSONL")
    src.add_argument("--session", "-s", help="session id (or prefix)")
    save_p.add_argument(
        "--source",
        choices=["auto", "claude", "codex"],
        default="auto",
        help="which agent transcripts to read (default: auto)",
    )
    save_p.add_argument(
        "--cwd",
        default=None,
        help="project cwd used to locate transcripts (default: process cwd)",
    )
    save_p.add_argument(
        "--recent",
        type=int,
        default=8,
        help="how many recent conversational messages to keep (default: 8)",
    )
    save_p.add_argument(
        "--llm",
        action="store_true",
        help="v1: ask an LLM for narrative fields (not implemented yet)",
    )
    save_p.add_argument(
        "--no-llm",
        action="store_true",
        help="skip LLM narrative (default; kept for forward compatibility)",
    )
    save_p.add_argument(
        "--stdout",
        action="store_true",
        help="also print the resume prompt to stdout",
    )
    _add_store_dir(save_p)

    load_p = sub.add_parser(
        "load",
        help="Print a handoff for injection (resume protocol by default)",
    )
    load_p.add_argument(
        "id",
        nargs="?",
        default=None,
        help="menu number, id / prefix, 'latest', or path to .md/.json",
    )
    load_p.add_argument(
        "--format",
        choices=["resume", "raw"],
        default="resume",
        help="resume = smooth cross-LLM prompt (default); raw = baton only",
    )
    load_p.add_argument(
        "--target",
        choices=["any", "claude", "codex", "cursor"],
        default="any",
        help="tune resume wording for the receiving agent (default: any)",
    )
    _add_store_dir(load_p)

    list_p = sub.add_parser("list", help="List saved bundles (or available transcripts)")
    list_p.add_argument(
        "--transcripts",
        action="store_true",
        help="list on-disk transcripts instead of saved bundles",
    )
    list_p.add_argument(
        "--source",
        choices=["auto", "claude", "codex"],
        default="auto",
        help="with --transcripts, which agent store to list",
    )
    list_p.add_argument(
        "--all-projects",
        action="store_true",
        help="with Claude transcripts, search every ~/.claude/projects dir",
    )
    list_p.add_argument("--cwd", default=None, help="cwd for transcript discovery")
    list_p.add_argument(
        "--plain",
        action="store_true",
        help="one-liner format (default is a numbered menu for /load)",
    )
    _add_store_dir(list_p)

    return parser


def cmd_save(args: argparse.Namespace) -> int:
    use_llm = bool(args.llm) and not bool(args.no_llm)
    try:
        bundle = save_current(
            source=args.source,
            transcript=args.transcript,
            session=args.session,
            cwd=args.cwd or os.getcwd(),
            store_dir=args.dir,
            recent_n=args.recent,
            use_llm=use_llm,
        )
    except NotImplementedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"error: failed to distill: {exc}", file=sys.stderr)
        return 1

    store = args.dir or default_store_dir()
    print(f"saved {bundle.id}")
    print(f"  source   {bundle.facts.source_agent}")
    print(f"  session  {bundle.facts.session_id}")
    print(f"  title    {bundle.facts.title or '—'}")
    print(f"  files    {len(bundle.facts.files_edited)}")
    print(f"  cmds     {len(bundle.facts.commands)}")
    print(f"  path     {store / (bundle.id + '.md')}")
    print(f"  resume   {store / (bundle.id + '.resume.md')}")
    if (args.dir is None) or (Path(args.dir).resolve() == default_store_dir().resolve()):
        print(f"  latest   {handoff_root() / 'LATEST.resume.md'}")
    if args.stdout:
        print()
        sys.stdout.write(
            format_bundle_for_load(bundle, fmt="resume", target="any")
        )
        if not bundle.markdown.endswith("\n"):
            print()
    return 0


def cmd_load(args: argparse.Namespace) -> int:
    try:
        bundle = load_bundle(args.id, store_dir=args.dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    # stderr breadcrumb so the receiving agent/user sees which baton loaded
    print(
        f"loading {bundle.id}  [{bundle.facts.source_agent}]  {bundle.facts.title or '—'}",
        file=sys.stderr,
    )
    text = format_bundle_for_load(bundle, fmt=args.format, target=args.target)
    sys.stdout.write(text)
    if not text.endswith("\n"):
        sys.stdout.write("\n")
    return 0


def _format_bundle_row(i: int, b: dict) -> str:
    facts = b.get("facts") or {}
    title = facts.get("title") or "untitled"
    sid = (facts.get("session_id") or "")[:8] or "????????"
    agent = facts.get("source_agent") or (b.get("meta") or {}).get("source_agent") or "?"
    cwd = facts.get("cwd") or "—"
    created = (b.get("created_at") or "")[:19].replace("T", " ")
    files = len(facts.get("files_edited") or [])
    return (
        f"{i:2d}. [{agent}] {title}\n"
        f"    id={b.get('id')}  session={sid}  files={files}\n"
        f"    cwd={cwd}  saved={created or '—'}"
    )


def cmd_list(args: argparse.Namespace) -> int:
    if args.transcripts:
        source = args.source
        printed = False
        if source in ("auto", "claude"):
            refs = list_claude_transcripts(cwd=args.cwd, all_projects=args.all_projects)
            if refs:
                print("Claude transcripts (newest first):")
                for i, r in enumerate(refs[:40], 1):
                    print(f"{i:2d}. {r.session_id}  {r.size:8d}B  {r.path}")
                printed = True
        if source in ("auto", "codex"):
            refs = list_codex_transcripts(cwd=args.cwd)
            if not refs and source == "codex":
                refs = list_codex_transcripts(cwd=None)
            if refs:
                if printed:
                    print()
                print("Codex transcripts (newest first):")
                for i, r in enumerate(refs[:40], 1):
                    print(f"{i:2d}. {r.session_id}  {r.size:8d}B  {r.path}")
                printed = True
        if not printed:
            print("no transcripts found")
        return 0

    bundles = list_bundles(args.dir)
    if not bundles:
        print(f"no handoffs yet in {args.dir or default_store_dir()}")
        print("tip: run `handoff save` (or /share in Claude) after some real work")
        return 0

    if args.plain:
        for b in bundles:
            facts = b.get("facts") or {}
            title = facts.get("title") or "—"
            sid = (facts.get("session_id") or "")[:8]
            agent = facts.get("source_agent") or "?"
            print(f"{b.get('id')}  [{agent}] session={sid}  {title}")
        return 0

    print(f"Available handoffs ({len(bundles)}) — pick one with: handoff load <n>")
    print(f"Default (just shared): handoff load latest")
    print(f"Stable pointer: {handoff_root() / 'LATEST.resume.md'}")
    print()
    for i, b in enumerate(bundles, 1):
        row = _format_bundle_row(i, b)
        if i == 1:
            # mark newest as the share→load default
            row = row.replace(f"{i:2d}. ", f"{i:2d}. ★ LATEST  ", 1)
        print(row)
        print()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "save":
        return cmd_save(args)
    if args.command == "load":
        return cmd_load(args)
    if args.command == "list":
        return cmd_list(args)
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
