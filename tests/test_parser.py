from pathlib import Path

from handoff.parser import parse_transcript
from handoff.render import render_markdown

FIXTURE = Path(__file__).parent / "fixtures" / "mini_session.jsonl"


def test_parse_hard_facts():
    facts = parse_transcript(FIXTURE, recent_n=4)
    assert facts.session_id == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    assert facts.title == "Fix waitForStatus timeout"
    assert facts.cwd == "/home/user/demo"
    assert facts.git_branch == "feat/timeout"
    assert facts.files_edited == [
        "/home/user/demo/pkg/vpc/endpoint.go",
        "/home/user/demo/NOTES.md",
    ]
    assert len(facts.commands) == 1
    assert "waitForStatus" in facts.commands[0]["command"]
    assert facts.commands[0]["description"] == "Find waitForStatus call sites"
    assert facts.tool_counts["Bash"] == 1
    assert facts.tool_counts["Edit"] == 1
    assert facts.tool_counts["Write"] == 1
    assert any("waitForStatus poller" in g for g in facts.goals)
    # tool_result-only user row should not inflate conversational messages
    roles = [m.role for m in facts.recent_messages]
    assert "user" in roles and "assistant" in roles
    assert all("[Request interrupted" not in m.text for m in facts.recent_messages)


def test_render_contains_sections():
    md = render_markdown(parse_transcript(FIXTURE))
    assert md.startswith("# Handoff: Fix waitForStatus timeout")
    assert "## Files edited" in md
    assert "endpoint.go" in md
    assert "## Commands run" in md
    assert "## Recent messages" in md
