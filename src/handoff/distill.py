"""Hybrid distill orchestrator — multi-source, portable baton."""

from __future__ import annotations

from pathlib import Path

from handoff.models import Bundle, SessionFacts
from handoff.render import render_markdown, render_resume_prompt
from handoff.sources import find_any, parse_any
from handoff.store import save_bundle


def distill_file(
    transcript: str | Path,
    *,
    source: str | None = None,
    recent_n: int = 8,
    use_llm: bool = False,
) -> SessionFacts:
    facts = parse_any(transcript, source=source, recent_n=recent_n)
    if use_llm:
        raise NotImplementedError(
            "LLM narrative is v1; omit --llm / use the default rule-based path"
        )
    return facts


def save_from_transcript(
    transcript: str | Path,
    *,
    store_dir: Path | None = None,
    source: str | None = None,
    recent_n: int = 8,
    use_llm: bool = False,
) -> Bundle:
    facts = distill_file(
        transcript, source=source, recent_n=recent_n, use_llm=use_llm
    )
    md = render_markdown(facts)
    return save_bundle(facts, store_dir=store_dir, markdown=md)


def save_current(
    *,
    source: str = "auto",
    transcript: str | Path | None = None,
    session: str | None = None,
    cwd: str | Path | None = None,
    store_dir: Path | None = None,
    recent_n: int = 8,
    use_llm: bool = False,
) -> Bundle:
    ref, detected = find_any(
        source=source, transcript=transcript, session=session, cwd=cwd
    )
    return save_from_transcript(
        ref.path,
        store_dir=store_dir,
        source=detected,
        recent_n=recent_n,
        use_llm=use_llm,
    )


def format_bundle_for_load(
    bundle: Bundle,
    *,
    fmt: str = "resume",
    target: str = "any",
) -> str:
    """Stable load output — resume prompt by default for smooth cross-LLM inject."""
    fmt = (fmt or "resume").lower()
    if fmt == "raw":
        return bundle.markdown
    return render_resume_prompt(
        bundle.facts,
        baton_markdown=bundle.markdown,
        target=target,
    )
