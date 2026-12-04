---
name: share
description: "Share this Claude session as a portable handoff baton (works in Codex/any LLM). Usage: /share"
argument-hint: "[optional note]"
allowed-tools: Bash(handoff:*), Bash(which:*), Bash(echo:*), Bash(export:*)
---

# /share — save a portable handoff baton

Distill **this** Claude Code chat into a compact baton. Another Claude, Codex, or any LLM can `/load` it.

Optional user note: `$ARGUMENTS`

## Run now (do not invent a summary)

```bash
export PATH="$HOME/.local/bin:$PATH"
command -v handoff >/dev/null || H="$HOME/.local/bin/handoff"
${H:-handoff} save --source claude
```

## Then tell the user (short)

- bundle **id** + **title** + `source=claude`
- resume here with `/load` or `/load 1`
- resume in Codex with `$handoff-load` or `handoff load --target codex`
- stable file: `~/.handoff/LATEST.resume.md`

If save fails with "no transcripts", ask them to do a bit of real work in this chat first, then `/share` again.
