# handoff

Local-first **portable baton** — distill one coding-agent session into a compact
bundle another session (same or different LLM) can resume from.

```
Terminal A:  /share  (or handoff save)
Terminal B:  /load   (defaults to ★ LATEST — what was just shared)
```

Works **Claude → Claude**, **Claude → Codex**, **Codex → Claude**, or any LLM
via `~/.handoff/LATEST.resume.md`.

## Why

Fact-memory tools keep durable facts. Summarizers shrink tokens. **handoff**
fills the explicit baton-pass gap: a one-shot, resume-oriented snapshot that is
**agent-agnostic**.

## Install

```bash
cd /path/to/handoff
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

# CLI on PATH (Claude Bash uses this too)
mkdir -p ~/.local/bin
# ensure ~/.local/bin is on PATH
export PATH="$HOME/.local/bin:$PATH"
handoff --version   # expect 0.2.0+
```

Claude integration (already set up on this machine):

| Piece | Location |
|-------|----------|
| Slash commands | `~/.claude/commands/{share,load}.md` (+ project `.claude/commands/`) |
| Skill | `~/.claude/skills/handoff/SKILL.md` |
| PATH for Claude Bash | `~/.claude/settings.json` → `env.PATH` includes `~/.local/bin` |

Restart Claude after changing commands so `/share` and `/load` reload.

## Quick test (two terminals)

1. **Claude A** — do some real work, then: `/share`
2. **Claude B** — run: `/load`

   → loads **★ LATEST** (no picker). Resume protocol runs automatically.
3. To browse older batons: `/load list` then `/load 2`

Empty “greeting-only” shares are valid but thin — share again after real edits/commands.

## Inside Claude Code

```
/share              # save THIS chat → ~/.handoff/bundles + LATEST.*
/load               # resume LATEST (what was just shared) — default
/load latest        # same as /load
/load list          # numbered menu; #1 is ★ LATEST
/load 1             # pick by number
/load <id>          # pick by id prefix
```

`/load` prints a **HANDOFF RESUME PROTOCOL**: acknowledge → 3–5 bullets →
re-read files → continue (not a raw dump).

## Inside Codex

```
$handoff-share      # handoff save --source codex
$handoff-load       # handoff load latest --target codex
```

Skills: `~/.codex/skills/handoff-share/SKILL.md`, `handoff-load/SKILL.md`.

## Shell CLI

```bash
export PATH="$HOME/.local/bin:$PATH"

handoff save --source auto          # Claude or Codex for cwd
handoff save --source claude
handoff save --source codex

handoff list                        # menu; #1 marked ★ LATEST
handoff load                        # = latest (smooth resume prompt)
handoff load latest
handoff load 1 --target codex       # wording tuned for Codex
handoff load 1 --format raw         # baton only, no protocol wrapper

cat ~/.handoff/LATEST.resume.md     # stable pointer after every save
```

Bundles live in `~/.handoff/bundles/`. Every save also writes:

- `~/.handoff/LATEST.md` — raw baton  
- `~/.handoff/LATEST.resume.md` — smooth inject prompt  
- `~/.handoff/LATEST.json` — id / source_agent pointer

## What gets compacted

| Kept | Dropped |
|------|---------|
| Title, cwd, branch, source agent | Thinking / encrypted reasoning |
| Files touched, commands run | Raw tool-result blobs |
| First goals + last ~8 messages (truncated) | Middle-of-session chatter |

Typical: hundreds of KB of transcript → a few KB baton.

## Sources

| Agent | Transcript location |
|-------|---------------------|
| Claude Code | `~/.claude/projects/<cwd-encoded>/<session>.jsonl` |
| Codex | `~/.codex/sessions/YYYY/MM/DD/rollout-*-<id>.jsonl` |

`--source auto\|claude\|codex` selects the adapter. The baton schema is shared
(`schema_version` 1.0.0) so load never cares which agent produced it.

## Build order

- **v0**: Claude parse + rule-based markdown + `/share` `/load`
- **v0.2**: Codex adapter + portable resume protocol + `LATEST` pointers + `/load` defaults to latest
- **v1**: optional LLM narrative + token reporting
