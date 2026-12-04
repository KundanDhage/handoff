"""Parse Claude Code session transcripts (JSONL).

Confirmed shape (Claude Code ~2.1.x, Dec 2026) — one JSON object per line:

Top-level `type` values we care about:
  - user / assistant  — conversation turns
  - ai-title          — {aiTitle, sessionId}
  - system            — meta / local commands (usually skipped for narrative)
  - cost-state, tools-used, file-history-*, api-request* — ignored for v0

user / assistant events carry:
  cwd, gitBranch, sessionId, timestamp, uuid, message: {role, content, ...}

message.content is either:
  - a plain string (common for user prompts), or
  - a list of blocks:
      {type: text, text: "..."}
      {type: thinking, thinking: "..."}   # skipped
      {type: tool_use, id, name, input}   # Write/Edit/Bash/...
      {type: tool_result, ...}            # usually on user rows
      {type: image, ...}                  # skipped

Tool input keys observed:
  Write → file_path, content
  Edit  → file_path, old_string, new_string, replace_all?
  Bash  → command, description?
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from handoff.models import Message, SessionFacts

# Claude Code closes pastes as </pasted_content id="..."> (attrs on the close tag).
_PASTE_RE = re.compile(
    r"<pasted_content\b[^>]*>\s*(.*?)\s*</pasted_content\b[^>]*>",
    re.DOTALL | re.IGNORECASE,
)

# Tool names whose inputs yield hard resume facts
FILE_TOOLS = frozenset({"Write", "Edit"})
COMMAND_TOOLS = frozenset({"Bash"})


def _as_blocks(content: Any) -> list[dict[str, Any]]:
    if content is None:
        return []
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def _text_from_content(content: Any) -> str:
    parts: list[str] = []
    for block in _as_blocks(content):
        if block.get("type") == "text":
            t = block.get("text")
            if isinstance(t, str) and t.strip():
                parts.append(t)
    return _normalize_text("\n".join(parts).strip())


def _normalize_text(text: str) -> str:
    """Unwrap Claude Code paste wrappers; keep the inner payload."""
    if not text:
        return text
    if "<pasted_content" in text.lower():
        parts = [m.group(1).strip() for m in _PASTE_RE.finditer(text)]
        if parts:
            text = "\n\n".join(parts)
    return text.strip()


def _looks_like_harness_noise(text: str) -> bool:
    """Filter local-command wrappers / caveats that aren't real user intent."""
    t = text.strip()
    if not t:
        return True
    markers = (
        "<local-command-caveat>",
        "<command-name>",
        "<command-message>",
        "[Request interrupted by user for tool use]",
    )
    return any(m in t for m in markers)


def _iter_events(path: Path) -> Iterable[dict[str, Any]]:
    with path.open(encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
            if isinstance(obj, dict):
                yield obj


def parse_transcript(
    path: str | Path,
    *,
    recent_n: int = 8,
    max_goal_chars: int = 500,
    max_goals: int = 3,
) -> SessionFacts:
    """Extract hard facts from a Claude Code transcript JSONL."""
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)

    session_id = path.stem
    title: str | None = None
    cwd: str | None = None
    git_branch: str | None = None
    version: str | None = None
    started_at: str | None = None
    ended_at: str | None = None

    files: list[str] = []
    files_seen: set[str] = set()
    commands: list[dict[str, str]] = []
    goals: list[str] = []
    recent: list[Message] = []
    tool_counts: Counter[str] = Counter()
    message_count = 0

    for event in _iter_events(path):
        etype = event.get("type")

        if etype == "ai-title":
            t = event.get("aiTitle")
            if isinstance(t, str) and t.strip():
                title = t.strip()
            sid = event.get("sessionId")
            if isinstance(sid, str) and sid:
                session_id = sid
            continue

        if etype not in ("user", "assistant"):
            # still harvest cwd/branch from early system rows if needed
            if etype == "system":
                cwd = cwd or event.get("cwd")
                git_branch = git_branch or event.get("gitBranch")
                version = version or event.get("version")
                ts = event.get("timestamp")
                if isinstance(ts, str):
                    started_at = started_at or ts
                    ended_at = ts
            continue

        # Refresh session meta from conversation rows (authoritative)
        if event.get("sessionId"):
            session_id = event["sessionId"]
        if event.get("cwd"):
            cwd = event["cwd"]
        if event.get("gitBranch"):
            git_branch = event["gitBranch"]
        if event.get("version"):
            version = event["version"]
        ts = event.get("timestamp")
        if isinstance(ts, str):
            started_at = started_at or ts
            ended_at = ts

        message = event.get("message") or {}
        if not isinstance(message, dict):
            continue
        role = message.get("role") or etype
        content = message.get("content")
        is_meta = bool(event.get("isMeta"))

        # Tool uses (assistant)
        if etype == "assistant":
            for block in _as_blocks(content):
                if block.get("type") != "tool_use":
                    continue
                name = block.get("name") or ""
                tool_counts[name] += 1
                inp = block.get("input") if isinstance(block.get("input"), dict) else {}

                if name in FILE_TOOLS:
                    fp = inp.get("file_path") or inp.get("path")
                    if isinstance(fp, str) and fp and fp not in files_seen:
                        files_seen.add(fp)
                        files.append(fp)

                if name in COMMAND_TOOLS:
                    cmd = inp.get("command")
                    if isinstance(cmd, str) and cmd.strip():
                        entry = {"command": cmd.strip()}
                        desc = inp.get("description")
                        if isinstance(desc, str) and desc.strip():
                            entry["description"] = desc.strip()
                        commands.append(entry)

        text = _text_from_content(content)
        # Skip pure tool_result user rows (no text)
        if etype == "user" and not text and not is_meta:
            # tool_result-only — not a conversational message
            continue

        if text and not is_meta and not _looks_like_harness_noise(text):
            message_count += 1
            msg = Message(
                role=str(role),
                text=text,
                timestamp=ts if isinstance(ts, str) else None,
                uuid=event.get("uuid") if isinstance(event.get("uuid"), str) else None,
                is_meta=False,
            )
            recent.append(msg)
            if role == "user" and len(goals) < max_goals:
                snippet = text.strip()
                if len(snippet) > max_goal_chars:
                    snippet = snippet[: max_goal_chars - 1].rstrip() + "…"
                goals.append(snippet)

    # Keep only last N conversational messages
    if recent_n >= 0:
        recent = recent[-recent_n:]

    return SessionFacts(
        session_id=session_id,
        source_path=str(path),
        title=title,
        cwd=cwd,
        git_branch=git_branch,
        started_at=started_at,
        ended_at=ended_at,
        version=version,
        files_edited=files,
        commands=commands,
        goals=goals,
        recent_messages=recent,
        message_count=message_count,
        tool_counts=dict(tool_counts),
        source_agent="claude",
    )
