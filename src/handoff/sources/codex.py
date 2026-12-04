"""Codex (OpenAI) rollout JSONL adapter.

Observed layout (Codex ~0.172, Dec 2026):
  ~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<sessionId>.jsonl
  ~/.codex/session_index.jsonl  → {id, thread_name, updated_at}

Event envelope: {type, timestamp, ordinal, payload}
  session_meta → cwd, session_id, cli_version
  response_item.payload:
    message (role user|assistant|developer) with content blocks input_text/output_text
    custom_tool_call name=exec  (JS that calls tools.exec_command / apply_patch)
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from handoff.discover import TranscriptRef
from handoff.models import Message, SessionFacts

_ENV_CTX_RE = re.compile(r"<environment_context>.*?</environment_context>", re.DOTALL | re.IGNORECASE)
_CMD_RE = re.compile(r"""exec_command\(\s*\{\s*cmd\s*:\s*(["'`]{1,3})(?P<cmd>.*?)(?<!\\)\1""", re.DOTALL)
_CMD_RE2 = re.compile(r"""cmd\s*:\s*"((?:\\.|[^"\\])*)""" )
_PATCH_FILE_RE = re.compile(
    r"\*\*\*\s+(?:Update|Add|Delete)\s+File:\s+([^\n]+)",
    re.IGNORECASE,
)


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))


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


def _text_from_blocks(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for b in content:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t in ("input_text", "output_text", "text"):
            txt = b.get("text")
            if isinstance(txt, str) and txt.strip():
                parts.append(txt)
    return "\n".join(parts).strip()


def _clean_user_text(text: str) -> str:
    text = _ENV_CTX_RE.sub("", text).strip()
    return text


def _thread_name(session_id: str) -> str | None:
    idx = codex_home() / "session_index.jsonl"
    if not idx.is_file():
        return None
    try:
        with idx.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("id") == session_id:
                    name = row.get("thread_name")
                    if isinstance(name, str) and name.strip():
                        return name.strip()
    except OSError:
        return None
    return None


def _extract_commands(tool_input: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for m in _CMD_RE.finditer(tool_input):
        cmd = m.group("cmd")
        cmd = bytes(cmd, "utf-8").decode("unicode_escape") if "\\" in cmd else cmd
        if cmd.strip():
            out.append({"command": cmd.strip(), "description": "codex exec_command"})
    if not out:
        for m in _CMD_RE2.finditer(tool_input):
            cmd = m.group(1)
            try:
                cmd = bytes(cmd, "utf-8").decode("unicode_escape")
            except Exception:  # noqa: BLE001
                pass
            if cmd.strip() and len(cmd) < 4000:
                out.append({"command": cmd.strip(), "description": "codex exec_command"})
    return out


def _extract_files(tool_input: str) -> list[str]:
    files: list[str] = []
    for m in _PATCH_FILE_RE.finditer(tool_input):
        fp = m.group(1).strip()
        if fp and fp not in files:
            files.append(fp)
    return files


def parse_codex_transcript(
    path: str | Path,
    *,
    recent_n: int = 8,
    max_goal_chars: int = 500,
    max_goals: int = 3,
) -> SessionFacts:
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)

    # session id often embedded in filename: rollout-...-<uuid>.jsonl
    session_id = path.stem
    if "rollout-" in session_id:
        parts = session_id.split("-")
        # last 5 chunks of ulid-ish id
        if len(parts) >= 6:
            session_id = "-".join(parts[-5:])

    title: str | None = None
    cwd: str | None = None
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
        ts = event.get("timestamp") if isinstance(event.get("timestamp"), str) else None
        if isinstance(ts, str):
            started_at = started_at or ts
            ended_at = ts
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}

        if etype == "session_meta":
            sid = payload.get("session_id") or payload.get("id")
            if isinstance(sid, str) and sid:
                session_id = sid
            if payload.get("cwd"):
                cwd = payload["cwd"]
            if payload.get("cli_version"):
                version = str(payload["cli_version"])
            title = title or _thread_name(session_id)
            continue

        if etype == "turn_context" and payload.get("cwd"):
            cwd = cwd or payload["cwd"]
            continue

        if etype != "response_item":
            continue

        ptype = payload.get("type")
        if ptype == "custom_tool_call" or ptype == "function_call":
            name = payload.get("name") or "tool"
            tool_counts[name] += 1
            raw_in = payload.get("input")
            if isinstance(raw_in, str):
                for fp in _extract_files(raw_in):
                    if fp not in files_seen:
                        files_seen.add(fp)
                        files.append(fp)
                if name in ("exec", "shell", "bash"):
                    commands.extend(_extract_commands(raw_in))
            elif isinstance(raw_in, dict):
                cmd = raw_in.get("cmd") or raw_in.get("command")
                if isinstance(cmd, str) and cmd.strip():
                    commands.append({"command": cmd.strip()})
                fp = raw_in.get("path") or raw_in.get("file_path")
                if isinstance(fp, str) and fp and fp not in files_seen:
                    files_seen.add(fp)
                    files.append(fp)
            continue

        if ptype != "message":
            continue

        role = payload.get("role")
        if role not in ("user", "assistant"):
            continue
        text = _text_from_blocks(payload.get("content"))
        if role == "user":
            text = _clean_user_text(text)
        if not text:
            continue

        message_count += 1
        msg = Message(
            role=str(role),
            text=text,
            timestamp=ts,
            uuid=payload.get("id") if isinstance(payload.get("id"), str) else None,
        )
        recent.append(msg)
        if role == "user" and len(goals) < max_goals:
            snippet = text.strip()
            if len(snippet) > max_goal_chars:
                snippet = snippet[: max_goal_chars - 1].rstrip() + "…"
            goals.append(snippet)

    if not title:
        title = _thread_name(session_id)

    if recent_n >= 0:
        recent = recent[-recent_n:]

    return SessionFacts(
        session_id=session_id,
        source_path=str(path),
        title=title,
        cwd=cwd,
        git_branch=None,
        started_at=started_at,
        ended_at=ended_at,
        version=version,
        files_edited=files,
        commands=commands,
        goals=goals,
        recent_messages=recent,
        message_count=message_count,
        tool_counts=dict(tool_counts),
        source_agent="codex",
    )


def list_codex_transcripts(cwd: str | Path | None = None) -> list[TranscriptRef]:
    root = codex_home() / "sessions"
    if not root.is_dir():
        return []
    target = str(Path(cwd or os.getcwd()).resolve()) if cwd is not None else None
    refs: list[TranscriptRef] = []
    for path in root.rglob("rollout-*.jsonl"):
        try:
            st = path.stat()
        except OSError:
            continue
        if st.st_size <= 0:
            continue
        session_cwd = None
        session_id = path.stem
        # cheap: read first session_meta only
        try:
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    o = json.loads(line)
                    if o.get("type") == "session_meta":
                        p = o.get("payload") or {}
                        session_cwd = p.get("cwd")
                        session_id = p.get("session_id") or p.get("id") or session_id
                        break
                    # only scan early lines
                    if o.get("ordinal", 0) > 5:
                        break
        except (OSError, json.JSONDecodeError):
            pass
        if target and session_cwd and Path(session_cwd).resolve() != Path(target):
            continue
        refs.append(
            TranscriptRef(
                path=path,
                session_id=str(session_id),
                cwd=session_cwd,
                mtime=st.st_mtime,
                size=st.st_size,
            )
        )
    refs.sort(key=lambda r: r.mtime, reverse=True)
    return refs


def find_codex_transcript(
    *,
    session: str | None = None,
    cwd: str | Path | None = None,
) -> TranscriptRef:
    refs = list_codex_transcripts(cwd=cwd if not session else None)
    if session:
        # search all if filtering by id
        all_refs = list_codex_transcripts(cwd=None) if cwd is None else refs
        if cwd is not None and not any(r.session_id.startswith(session) for r in refs):
            all_refs = list_codex_transcripts(cwd=None)
        matches = [
            r
            for r in all_refs
            if r.session_id == session or r.session_id.startswith(session) or session in r.path.name
        ]
        if not matches:
            raise FileNotFoundError(f"codex session not found: {session}")
        matches.sort(key=lambda r: r.mtime, reverse=True)
        return matches[0]
    if not refs:
        # broaden: any recent codex transcript
        refs = list_codex_transcripts(cwd=None)
    if not refs:
        raise FileNotFoundError(f"no Codex transcripts under {codex_home() / 'sessions'}")
    # prefer matching cwd when available
    if cwd is not None:
        target = str(Path(cwd).resolve())
        for r in refs:
            if r.cwd and Path(r.cwd).resolve() == Path(target):
                return r
    return refs[0]
