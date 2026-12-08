# CLAUDE.md (Claude Code overlay)

**The canonical handoff brief is [`AGENTS.md`](AGENTS.md)**, imported below together with [`.rules`](.rules). This file holds only what is specific to running this repo under Claude Code.

@AGENTS.md
@.rules

## Branches

`staging` is the integration branch and the base of every feature PR. `main` is production and moves only through `scripts/release.sh` (see `docs/runbooks/release.md`).

## Hooks (`.claude/hooks/`)

Wired in committed `.claude/settings.json`; all fail open and are anchored on `"$CLAUDE_PROJECT_DIR"`.

| Hook | Event | What it does |
|---|---|---|
| `pretooluse_block_stash.sh` | PreToolUse (Bash) | Blocks `git stash` in linked worktrees. |
| `posttooluse_pr_open_kanban.sh` | PostToolUse (Bash) | After `gh pr create` prints a PR URL, links it to the card and moves it to In Review. |
| `sessionstart_board_context.sh` | SessionStart | Two lines of board state. Kill switch: `PDS_BOARD_HOOK_DISABLE=1`. |
| `on_stop.sh` | Stop | Once per session, when tracked files changed, nudges for one durable learning. Kill switch: `PDS_STOP_HOOK_DISABLE=1`. |

## Skills and commands

`/add-card`, `/start-card`, `/pr-open`, `/pr-refresh`, `/upgrade-board` and `/conduct` are rendered from the kanban-vault templates by `kanban commands sync --into .claude/commands --agents-into .claude/agents --skills-into .claude/skills` — never hand-edit them, change `kanban.toml` and re-sync. `/release` is PDS-owned. Conventions: `.claude/skills/pds-kanban/SKILL.md`.
