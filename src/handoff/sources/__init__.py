"""Transcript source adapters (Claude Code, Codex, …)."""

from __future__ import annotations

from pathlib import Path

from handoff.discover import TranscriptRef, find_transcript as find_claude_transcript
from handoff.models import SessionFacts
from handoff.parser import parse_transcript as parse_claude
from handoff.sources.codex import find_codex_transcript, parse_codex_transcript


def detect_source(path: str | Path) -> str:
    """Guess source agent from path / first JSONL lines."""
    path = Path(path)
    text_head = ""
    try:
        with path.open(encoding="utf-8") as fh:
            text_head = "".join(next(fh) for _ in range(3))
    except (OSError, StopIteration):
        pass

    s = str(path)
    if "/.claude/projects/" in s or '"type":"ai-title"' in text_head or '"type": "ai-title"' in text_head:
        return "claude"
    if "/.codex/sessions/" in s or "rollout-" in path.name or '"type":"session_meta"' in text_head:
        return "codex"
    if '"type":"session_meta"' in text_head or '"type": "session_meta"' in text_head:
        return "codex"
    if '"type":"user"' in text_head or '"type": "user"' in text_head:
        return "claude"
    return "unknown"


def parse_any(
    path: str | Path,
    *,
    source: str | None = None,
    recent_n: int = 8,
) -> SessionFacts:
    path = Path(path)
    src = (source or detect_source(path) or "claude").lower()
    if src in ("auto", "unknown"):
        src = detect_source(path)
    if src == "codex":
        return parse_codex_transcript(path, recent_n=recent_n)
    # default / claude
    facts = parse_claude(path, recent_n=recent_n)
    facts.source_agent = "claude"
    return facts


def find_any(
    *,
    source: str = "auto",
    transcript: str | Path | None = None,
    session: str | None = None,
    cwd: str | Path | None = None,
) -> tuple[TranscriptRef, str]:
    """Resolve a transcript and return (ref, detected_source)."""
    src = (source or "auto").lower()

    if transcript:
        path = Path(transcript).expanduser().resolve()
        detected = detect_source(path) if src in ("auto", "unknown") else src
        st = path.stat()
        return (
            TranscriptRef(
                path=path,
                session_id=path.stem,
                mtime=st.st_mtime,
                size=st.st_size,
            ),
            detected if detected != "unknown" else "claude",
        )

    if src == "codex":
        return find_codex_transcript(session=session, cwd=cwd), "codex"
    if src == "claude":
        return find_claude_transcript(transcript=None, session=session, cwd=cwd), "claude"

    # auto: prefer live Claude for cwd, else Codex, else Claude disk
    errors: list[str] = []
    try:
        return find_claude_transcript(transcript=None, session=session, cwd=cwd), "claude"
    except FileNotFoundError as exc:
        errors.append(str(exc))
    try:
        return find_codex_transcript(session=session, cwd=cwd), "codex"
    except FileNotFoundError as exc:
        errors.append(str(exc))
    raise FileNotFoundError("; ".join(errors) or "no transcripts found")
