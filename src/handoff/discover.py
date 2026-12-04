"""Locate Claude Code transcript JSONL files."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


def claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_HOME", Path.home() / ".claude"))


def encode_project_dir(cwd: str | Path) -> str:
    """Map an absolute cwd to Claude's projects/ directory name.

    Observed: `/home/user/foo` → `-home-user-foo`
    """
    path = Path(cwd).resolve()
    return str(path).replace("/", "-")


def project_dir_for_cwd(cwd: str | Path | None = None) -> Path:
    root = claude_home() / "projects"
    cwd = Path(cwd or os.getcwd()).resolve()
    return root / encode_project_dir(cwd)


@dataclass
class TranscriptRef:
    path: Path
    session_id: str
    cwd: str | None = None
    mtime: float = 0.0
    size: int = 0


def list_transcripts(
    cwd: str | Path | None = None,
    *,
    all_projects: bool = False,
) -> list[TranscriptRef]:
    """List session transcripts, newest first."""
    projects = claude_home() / "projects"
    if not projects.is_dir():
        return []

    dirs: list[Path]
    if all_projects:
        dirs = [p for p in projects.iterdir() if p.is_dir()]
    else:
        d = project_dir_for_cwd(cwd)
        dirs = [d] if d.is_dir() else []

    refs: list[TranscriptRef] = []
    for d in dirs:
        for path in d.glob("*.jsonl"):
            # skip non-session sidecar-ish names if any appear later
            session_id = path.stem
            if len(session_id) < 8:
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            refs.append(
                TranscriptRef(
                    path=path,
                    session_id=session_id,
                    cwd=str(Path(cwd).resolve()) if cwd else None,
                    mtime=st.st_mtime,
                    size=st.st_size,
                )
            )
    refs.sort(key=lambda r: r.mtime, reverse=True)
    return refs


def find_transcript(
    *,
    transcript: str | Path | None = None,
    session: str | None = None,
    cwd: str | Path | None = None,
) -> TranscriptRef:
    """Resolve a transcript path from explicit path, session id, or latest for cwd."""
    if transcript:
        path = Path(transcript).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"transcript not found: {path}")
        st = path.stat()
        return TranscriptRef(
            path=path,
            session_id=path.stem,
            mtime=st.st_mtime,
            size=st.st_size,
        )

    if session:
        # search all projects for this session id
        matches = [
            r
            for r in list_transcripts(cwd=cwd, all_projects=True)
            if r.session_id == session or r.session_id.startswith(session)
        ]
        if not matches:
            # also try direct path under cwd project
            candidate = project_dir_for_cwd(cwd) / f"{session}.jsonl"
            if candidate.is_file():
                st = candidate.stat()
                return TranscriptRef(
                    path=candidate,
                    session_id=session,
                    mtime=st.st_mtime,
                    size=st.st_size,
                )
            raise FileNotFoundError(f"session not found: {session}")
        matches.sort(key=lambda r: r.mtime, reverse=True)
        return matches[0]

    # Prefer a live Claude Code session for this cwd (what /share means),
    # then fall back to newest transcript on disk.
    live = live_sessions_for_cwd(cwd)
    for s in live:
        sid = s.get("sessionId")
        if not sid:
            continue
        path = project_dir_for_cwd(s.get("cwd") or cwd) / f"{sid}.jsonl"
        if path.is_file() and path.stat().st_size > 0:
            st = path.stat()
            return TranscriptRef(
                path=path,
                session_id=sid,
                cwd=s.get("cwd"),
                mtime=st.st_mtime,
                size=st.st_size,
            )

    refs = list_transcripts(cwd=cwd)
    if refs:
        return refs[0]

    proj = project_dir_for_cwd(cwd)
    raise FileNotFoundError(
        f"no transcripts under {proj} (cwd={Path(cwd or os.getcwd()).resolve()})"
    )


def live_sessions_for_cwd(cwd: str | Path | None = None) -> list[dict]:
    """Read ~/.claude/sessions/*.json entries matching cwd (best-effort)."""
    sessions_dir = claude_home() / "sessions"
    if not sessions_dir.is_dir():
        return []
    target = str(Path(cwd or os.getcwd()).resolve())
    out: list[dict] = []
    for path in sessions_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("cwd") and Path(data["cwd"]).resolve() == Path(target):
            out.append(data)
    out.sort(key=lambda d: d.get("updatedAt") or d.get("startedAt") or 0, reverse=True)
    return out
