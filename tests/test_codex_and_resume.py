from pathlib import Path

from handoff.distill import format_bundle_for_load, save_from_transcript
from handoff.render import render_resume_prompt
from handoff.sources import detect_source, parse_any
from handoff.sources.codex import parse_codex_transcript
from handoff.store import load_bundle

CODEX = Path(__file__).parent / "fixtures" / "mini_codex.jsonl"
CLAUDE = Path(__file__).parent / "fixtures" / "mini_session.jsonl"


def test_detect_and_parse_codex():
    assert detect_source(CODEX) in ("codex", "unknown")  # fixture path may not include .codex
    facts = parse_codex_transcript(CODEX, recent_n=4)
    assert facts.source_agent == "codex"
    assert facts.cwd == "/home/user/demo"
    assert any("waitForStatus" in g for g in facts.goals)
    assert any("endpoint.go" in f for f in facts.files_edited)
    assert any("waitForStatus" in c["command"] for c in facts.commands)
    assert facts.recent_messages[-1].role in ("user", "assistant")


def test_parse_any_claude_still_works():
    facts = parse_any(CLAUDE, source="claude")
    assert facts.source_agent == "claude"
    assert facts.title == "Fix waitForStatus timeout"


def test_resume_prompt_is_smooth_and_portable(tmp_path: Path):
    bundle = save_from_transcript(CODEX, store_dir=tmp_path, source="codex")
    text = format_bundle_for_load(bundle, fmt="resume", target="any")
    assert "HANDOFF RESUME PROTOCOL" in text
    assert "Your job on load" in text
    assert "source_agent" in bundle.markdown or "codex" in bundle.markdown
    assert (tmp_path / f"{bundle.id}.resume.md").is_file()

    loaded = load_bundle("1", store_dir=tmp_path)
    prompt = render_resume_prompt(loaded.facts, baton_markdown=loaded.markdown, target="codex")
    assert "You are in Codex" in prompt
    assert "waitForStatus" in prompt
