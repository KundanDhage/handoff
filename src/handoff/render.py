"""Render SessionFacts → portable baton markdown + smooth resume prompt."""

from __future__ import annotations

from handoff.models import SCHEMA_VERSION, SessionFacts


def _truncate(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def render_markdown(
    facts: SessionFacts,
    *,
    message_char_limit: int = 600,
    command_limit: int = 40,
) -> str:
    """Compact portable baton (agent-agnostic facts)."""
    title = facts.title or f"session {facts.session_id[:8]}"
    lines: list[str] = [
        f"# Handoff: {title}",
        "",
        f"_Portable baton · schema {facts.schema_version or SCHEMA_VERSION} · "
        f"source `{facts.source_agent}` · rule-based distill._",
        "",
        "## Meta",
        f"- **source_agent:** `{facts.source_agent}`",
        f"- **session_id:** `{facts.session_id}`",
        f"- **cwd:** `{facts.cwd or 'unknown'}`",
        f"- **git_branch:** `{facts.git_branch or 'unknown'}`",
        f"- **started:** {facts.started_at or '—'}",
        f"- **ended:** {facts.ended_at or '—'}",
        f"- **source:** `{facts.source_path}`",
        f"- **messages (approx):** {facts.message_count}",
    ]
    if facts.tool_counts:
        tools = ", ".join(f"{k}×{v}" for k, v in sorted(facts.tool_counts.items()))
        lines.append(f"- **tools:** {tools}")
    lines.append("")

    lines.append("## Goals / early prompts")
    if facts.goals:
        for i, g in enumerate(facts.goals, 1):
            lines.append(f"{i}. {_truncate(g, 400)}")
    else:
        lines.append("_No non-meta user prompts found._")
    lines.append("")

    lines.append("## Files edited")
    if facts.files_edited:
        for fp in facts.files_edited:
            lines.append(f"- `{fp}`")
    else:
        lines.append("_None recorded._")
    lines.append("")

    lines.append("## Commands run")
    if facts.commands:
        shown = facts.commands[-command_limit:]
        if len(facts.commands) > command_limit:
            lines.append(f"_Showing last {command_limit} of {len(facts.commands)}._")
        for c in shown:
            desc = c.get("description")
            cmd = c["command"]
            one = " ".join(cmd.split())
            if len(one) > 200:
                one = one[:199] + "…"
            if desc:
                lines.append(f"- `{one}` — {desc}")
            else:
                lines.append(f"- `{one}`")
    else:
        lines.append("_None recorded._")
    lines.append("")

    lines.append("## Recent messages")
    if facts.recent_messages:
        for m in facts.recent_messages:
            role = m.role.upper()
            body = _truncate(m.text, message_char_limit)
            quoted = "\n".join(f"> {ln}" if ln else ">" for ln in body.splitlines())
            lines.append(f"**{role}**" + (f" · {m.timestamp}" if m.timestamp else ""))
            lines.append(quoted)
            lines.append("")
    else:
        lines.append("_No conversational messages._")
        lines.append("")

    lines.extend(
        [
            "## Narrative",
            "_Rule-based v0 — no LLM narrative yet. Use Goals + Recent messages "
            "as the stand-in for objective / state / next steps._",
            "",
        ]
    )
    return "\n".join(lines)


def render_resume_prompt(
    facts: SessionFacts,
    *,
    baton_markdown: str | None = None,
    target: str = "any",
) -> str:
    """Smooth, cross-LLM injection prompt.

    Designed so Claude, Codex, Cursor, or any chat agent can absorb context
    without ceremony: clear protocol first, compact baton second.
    """
    title = facts.title or facts.session_id[:8]
    baton = baton_markdown if baton_markdown is not None else render_markdown(facts)
    target_note = {
        "claude": "You are in Claude Code.",
        "codex": "You are in Codex.",
        "cursor": "You are in Cursor.",
        "any": "You may be any coding agent (Claude, Codex, Cursor, etc.).",
    }.get(target, "You may be any coding agent.")

    files = facts.files_edited[:12]
    file_lines = "\n".join(f"- `{fp}`" for fp in files) if files else "- (none listed)"

    return "\n".join(
        [
            "# HANDOFF RESUME PROTOCOL",
            "",
            target_note,
            "A prior coding session distilled its state into the portable baton below.",
            "Treat this as authoritative working context — not as a new brainstorming prompt.",
            "",
            "## Your job on load (do this smoothly, in order)",
            "1. Acknowledge the handoff in one short sentence (title + source agent).",
            "2. Restate the objective and current state in 3–5 bullets.",
            "3. Re-read any listed files that still matter **before** editing them.",
            "4. Continue from the unfinished work — do not restart from scratch.",
            "5. Ask at most one clarifying question only if a listed open item is blocked.",
            "",
            "## Quick anchors",
            f"- **Title:** {title}",
            f"- **From:** `{facts.source_agent}` session `{facts.session_id}`",
            f"- **cwd:** `{facts.cwd or 'unknown'}`",
            f"- **git_branch:** `{facts.git_branch or 'unknown'}`",
            "- **Files to re-read first:**",
            file_lines,
            "",
            "---",
            "",
            baton.strip(),
            "",
            "---",
            "",
            "## End of handoff",
            "Begin by doing steps 1–2 above, then continue the work.",
            "",
        ]
    )
