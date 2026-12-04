---
name: load
description: "Resume the latest shared handoff (or pick one). Usage: /load | /load latest | /load 1 | /load list"
argument-hint: "[latest | n | id | list]"
allowed-tools: Bash(handoff:*), Bash(which:*), AskUserQuestion, Read
---

# /load — smooth portable resume

Arguments: `$ARGUMENTS`

```bash
export PATH="$HOME/.local/bin:$PATH"
H="handoff"
command -v handoff >/dev/null || H="$HOME/.local/bin/handoff"
```

## Default (no args, or `latest`) — THIS IS THE NORMAL SHARE→LOAD PATH

When the user just ran `/share` in another terminal, load that baton immediately:

```bash
$H load latest --target claude
```

Do **not** open a picker first. Resume from that output.

## Explicit menu (`/load list` or user asks to choose)

```bash
$H list
```

Show the numbered menu. **#1 is newest / usually what was just shared.** Mark it as recommended.
Ask which `N`, then:

```bash
$H load N --target claude
```

## Specific id / number (`/load 1`, `/load <id>`)

```bash
$H load $ARGUMENTS --target claude
```

## Resume smoothly (required)

Follow **HANDOFF RESUME PROTOCOL** in the output:
1. One-sentence acknowledge (title + source agent)
2. 3–5 bullets: objective + current state
3. Re-read listed files before editing
4. Continue — do not restart
5. At most one clarifying question if blocked

If the baton is nearly empty (greeting-only / 0 files), say so briefly and ask what work to continue — do not pretend there is deep prior context.
If the store is empty, tell them to `/share` in the other chat first.
