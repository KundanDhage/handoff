from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

SCHEMA_VERSION = "1.0.0"


@dataclass
class ToolCall:
    name: str
    input: dict[str, Any]
    timestamp: str | None = None
    uuid: str | None = None


@dataclass
class Message:
    role: str  # user | assistant
    text: str
    timestamp: str | None = None
    uuid: str | None = None
    is_meta: bool = False


@dataclass
class SessionFacts:
    """Hard facts extracted from a session transcript (agent-agnostic)."""

    session_id: str
    source_path: str
    title: str | None = None
    cwd: str | None = None
    git_branch: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    version: str | None = None
    files_edited: list[str] = field(default_factory=list)
    commands: list[dict[str, str]] = field(default_factory=list)
    # earliest non-meta user texts — stand-in for goals without an LLM
    goals: list[str] = field(default_factory=list)
    recent_messages: list[Message] = field(default_factory=list)
    message_count: int = 0
    tool_counts: dict[str, int] = field(default_factory=dict)
    # claude | codex | cursor | unknown
    source_agent: str = "unknown"
    schema_version: str = SCHEMA_VERSION


@dataclass
class Bundle:
    """A saved handoff baton (portable across LLMs)."""

    id: str
    created_at: datetime
    facts: SessionFacts
    markdown: str
    meta: dict[str, Any] = field(default_factory=dict)
