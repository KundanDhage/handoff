"""Persist and load handoff bundles on disk."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from handoff.models import SCHEMA_VERSION, Bundle, Message, SessionFacts
from handoff.render import render_markdown, render_resume_prompt


def default_store_dir() -> Path:
    return Path.home() / ".handoff" / "bundles"


def handoff_root() -> Path:
    return Path.home() / ".handoff"


def _slug(text: str | None, fallback: str) -> str:
    base = (text or fallback).lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    return (base[:48] or fallback)[:48]


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_bundle(
    facts: SessionFacts,
    *,
    store_dir: Path | None = None,
    markdown: str | None = None,
) -> Bundle:
    store = ensure_dir(store_dir or default_store_dir())
    created = datetime.now(timezone.utc)
    short = uuid.uuid4().hex[:8]
    slug = _slug(facts.title, facts.session_id[:8])
    bundle_id = f"{created.strftime('%Y%m%d-%H%M%S')}-{slug}-{short}"

    md = markdown if markdown is not None else render_markdown(facts)
    resume = render_resume_prompt(facts, baton_markdown=md)
    md_path = store / f"{bundle_id}.md"
    resume_path = store / f"{bundle_id}.resume.md"
    meta_path = store / f"{bundle_id}.json"

    bundle = Bundle(
        id=bundle_id,
        created_at=created,
        facts=facts,
        markdown=md,
        meta={
            "version": "0.2.0",
            "schema_version": SCHEMA_VERSION,
            "mode": "rule-based",
            "source_agent": facts.source_agent,
            "portable": True,
        },
    )

    md_path.write_text(md, encoding="utf-8")
    resume_path.write_text(resume, encoding="utf-8")
    meta_path.write_text(
        json.dumps(_bundle_to_json(bundle), indent=2, default=str),
        encoding="utf-8",
    )

    # Stable pointers so any agent can `cat ~/.handoff/LATEST.resume.md`
    _write_latest_pointers(bundle, md=md, resume=resume, store=store)
    return bundle


def _write_latest_pointers(
    bundle: Bundle, *, md: str, resume: str, store: Path
) -> None:
    # Default store → ~/.handoff/LATEST*; custom --dir → LATEST* inside that dir.
    if store.resolve() == default_store_dir().resolve():
        root = handoff_root()
    else:
        root = store
    ensure_dir(root)
    (root / "LATEST.md").write_text(md, encoding="utf-8")
    (root / "LATEST.resume.md").write_text(resume, encoding="utf-8")
    (root / "LATEST.json").write_text(
        json.dumps(
            {
                "id": bundle.id,
                "source_agent": bundle.facts.source_agent,
                "title": bundle.facts.title,
                "bundle_dir": str(store),
                "markdown_file": f"{bundle.id}.md",
                "resume_file": f"{bundle.id}.resume.md",
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def _bundle_to_json(bundle: Bundle) -> dict:
    facts = asdict(bundle.facts)
    return {
        "id": bundle.id,
        "created_at": bundle.created_at.isoformat(),
        "meta": bundle.meta,
        "facts": facts,
        "markdown_file": f"{bundle.id}.md",
        "resume_file": f"{bundle.id}.resume.md",
        "schema_version": SCHEMA_VERSION,
    }


def list_bundles(store_dir: Path | None = None) -> list[dict]:
    store = store_dir or default_store_dir()
    if not store.is_dir():
        return []
    rows: list[dict] = []
    for meta_path in sorted(store.glob("*.json"), reverse=True):
        # skip LATEST.json if someone put it in bundles/
        if meta_path.name == "LATEST.json":
            continue
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if "facts" not in data and "id" not in data:
            continue
        data["_meta_path"] = str(meta_path)
        data["_md_path"] = str(meta_path.with_suffix(".md"))
        data["_resume_path"] = str(store / f"{data.get('id', meta_path.stem)}.resume.md")
        rows.append(data)
    return rows


def resolve_bundle_meta(id_or_path: str | None = None, *, store_dir: Path | None = None) -> dict:
    """Resolve a bundle meta dict by number, id prefix, exact id, or path."""
    store = store_dir or default_store_dir()
    bundles = list_bundles(store)

    if id_or_path is None:
        if not bundles:
            raise FileNotFoundError(f"no bundles in {store}")
        return bundles[0]

    key = id_or_path.strip()
    if key.lower() in ("latest", "last", "@latest"):
        latest = handoff_root() / "LATEST.json"
        if latest.is_file():
            try:
                pointer = json.loads(latest.read_text(encoding="utf-8"))
                bid = pointer.get("id")
                if bid:
                    return resolve_bundle_meta(bid, store_dir=store_dir)
            except (OSError, json.JSONDecodeError):
                pass
        if not bundles:
            raise FileNotFoundError("no LATEST handoff")
        return bundles[0]

    # 1-based menu index from `handoff list`
    if key.isdigit():
        idx = int(key)
        if idx < 1 or idx > len(bundles):
            raise FileNotFoundError(
                f"bundle #{idx} out of range (have {len(bundles)}; run: handoff list)"
            )
        return bundles[idx - 1]

    path = Path(key).expanduser()
    if path.exists() and path.is_file():
        if path.suffix == ".md":
            # .resume.md → strip .resume
            stem = path.name[: -len(".resume.md")] if path.name.endswith(".resume.md") else path.stem
            meta_path = path.with_name(stem + ".json") if path.name.endswith(".resume.md") else path.with_suffix(".json")
            meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"id": stem}
            meta["_md_path"] = str(path.with_name(stem + ".md")) if path.name.endswith(".resume.md") else str(path)
            meta["_resume_path"] = str(path) if path.name.endswith(".resume.md") else str(path.with_name(stem + ".resume.md"))
            meta["_meta_path"] = str(meta_path)
            return meta
        if path.suffix == ".json":
            meta = json.loads(path.read_text(encoding="utf-8"))
            meta["_meta_path"] = str(path)
            meta["_md_path"] = str(path.with_suffix(".md"))
            meta["_resume_path"] = str(path.with_name(path.stem + ".resume.md"))
            return meta

    matches = [
        b
        for b in bundles
        if b.get("id") == key or str(b.get("id", "")).startswith(key)
    ]
    if not matches:
        raise FileNotFoundError(f"bundle not found: {key}")
    return matches[0]


def load_bundle(id_or_path: str | None = None, *, store_dir: Path | None = None) -> Bundle:
    """Load by menu number, bundle id prefix, exact id, latest, or filesystem path."""
    meta = resolve_bundle_meta(id_or_path, store_dir=store_dir)
    store = store_dir or default_store_dir()
    md_path = Path(meta.get("_md_path") or (store / f"{meta['id']}.md"))
    md = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
    if not md.strip():
        # fall back to resume file body without protocol if raw md missing
        resume_path = Path(meta.get("_resume_path") or "")
        if resume_path.is_file():
            md = resume_path.read_text(encoding="utf-8")
    bundle = _bundle_from_parts(meta, md, fallback_id=str(meta.get("id") or md_path.stem))
    _validate_bundle(bundle)
    return bundle


def _validate_bundle(bundle: Bundle) -> None:
    """Soft validation — raise only on empty/corrupt batons that would break load."""
    if not bundle.id:
        raise ValueError("corrupt handoff: missing id")
    if not bundle.markdown.strip() and not bundle.facts.goals and not bundle.facts.recent_messages:
        raise ValueError(
            f"corrupt/empty handoff {bundle.id}: nothing to resume (re-run handoff save)"
        )


def _bundle_from_parts(meta: dict, markdown: str, *, fallback_id: str) -> Bundle:
    facts_raw = meta.get("facts") or {}
    recent = []
    for m in facts_raw.get("recent_messages") or []:
        if isinstance(m, dict):
            # tolerate older bundles missing fields
            recent.append(
                Message(
                    role=str(m.get("role") or "user"),
                    text=str(m.get("text") or ""),
                    timestamp=m.get("timestamp"),
                    uuid=m.get("uuid"),
                    is_meta=bool(m.get("is_meta")),
                )
            )
    facts = SessionFacts(
        session_id=facts_raw.get("session_id") or "unknown",
        source_path=facts_raw.get("source_path") or "",
        title=facts_raw.get("title"),
        cwd=facts_raw.get("cwd"),
        git_branch=facts_raw.get("git_branch"),
        started_at=facts_raw.get("started_at"),
        ended_at=facts_raw.get("ended_at"),
        version=facts_raw.get("version"),
        files_edited=list(facts_raw.get("files_edited") or []),
        commands=list(facts_raw.get("commands") or []),
        goals=list(facts_raw.get("goals") or []),
        recent_messages=recent,
        message_count=int(facts_raw.get("message_count") or 0),
        tool_counts=dict(facts_raw.get("tool_counts") or {}),
        source_agent=str(
            facts_raw.get("source_agent")
            or (meta.get("meta") or {}).get("source_agent")
            or "unknown"
        ),
        schema_version=str(
            facts_raw.get("schema_version")
            or meta.get("schema_version")
            or SCHEMA_VERSION
        ),
    )
    created_raw = meta.get("created_at")
    if isinstance(created_raw, str):
        try:
            created = datetime.fromisoformat(created_raw)
        except ValueError:
            created = datetime.now(timezone.utc)
    else:
        created = datetime.now(timezone.utc)

    return Bundle(
        id=str(meta.get("id") or fallback_id),
        created_at=created,
        facts=facts,
        markdown=markdown,
        meta=dict(meta.get("meta") or {}),
    )
