---
name: pds-kanban
description: Conventions and procedures for the Price Driven Switch kanban — one frontmatter note per card in ~/mainvault/05_Kanban/pds_cards/, rendered by Obsidian Bases. Use when finding, creating, moving, or annotating kanban cards. Prefer the pds-kanban MCP tools (list_cards, get_card, search_cards, create_card, move_card, update_card, append_card_note) or the `kanban` CLI over manual edits.
---

# Price Driven Switch kanban — frontmatter-first cards

Every card is **one markdown note** in `~/mainvault/05_Kanban/pds_cards/` (Obsidian-synced; always the `~/mainvault/...` path, never `/Users/<name>/...`, since the username differs between machines). The YAML frontmatter is the **source of truth**; there is no flat board file. `~/mainvault/05_Kanban/Price Driven Switch.base` renders the board (kanban view grouped by `status` via the kanban-bases-view plugin) and the tables — it is a *view*, treat it as config and do not hand-edit it casually. Column semantics live in `.claude/rules/tooling.md` "Task source and lifecycle".

## Tools first

The MCP server `pds-kanban` (the standalone `kanban-mcp` binary, wired via `.mcp.json`) exposes:
`list_cards` (filter by status/tag) · `get_card` (full note by ref) · `search_cards` (fragment over ref/title/alias/filename) · `create_card` · `move_card` · `update_card` (priority/tags/pr/branch) · `append_card_note`.

The same core is scriptable from the repo root: `kanban <cmd>` — subcommands `list|show|create|move|priority|label|link-pr|pr-opened|branch|branch-name|append|search|sync|release|next-ref|doctor|retag|migrate-statuses|backfill|migrate|commands`. Config comes from `kanban.toml` at the repo root (or `$KANBAN_CONFIG`).

## Card frontmatter schema

```yaml
---
ref: PDS-042              # stable id, never changes; filename is "PDS-042 <short title>.md"
title: <full title>       # the board/table display title
status: In Progress       # Backlog | Todo | In Progress | In Review | Done | Canceled | Duplicate
tags: ["🔴 bug", "🔵 data"]  # pass bare words (bug, data) — the core prepends the colored-circle marker from kanban.toml [tags.markers]; unmapped tags get the default ⚪
priority: 3               # 1=urgent 2=high 3=normal 4=low (stored numeric so tables sort correctly)
created: 2026-07-30 09:11
updated: 2026-07-30 14:02 # bumped by every CLI/MCP mutation; NOT bumped by drag on the board — don't over-trust it
branch: pds-42-drop-unexpected-axs-columns   # written by /start-card
pr:                       # list — stacked PRs get several entries
  - https://github.com/pavelapekhtin/price-driven-switch/pull/5
links: ['[[Related Note]]']
aliases: [<old slug>]
---
```

Address cards by **ref** (`PDS-042`), never by filename. The title part of a filename may be renamed freely; the ref anchors identity.

Tag vocabulary for this project (from `kanban.toml` `[tags.markers]`): type — `bug`, `feature`, `improvement`, `refactor`, `chore`, `task`, `docs`, `test`, `major`, `design`; area — `backend`, `frontend`, `docker`, `tooling`.

## Session lifecycle

1. **Start a card** — `/start-card` (no argument → interactive picker over Todo/Backlog; or pass a ref/title fragment). It syncs released cards, moves the card to **In Progress**, writes `branch:`, and creates the `pds-<n>-<kebab-title>` branch.
2. **During work** — findings and decisions go in the card note's `## Update log` section (`append_card_note` with date-prefixed entries `### 2026-07-30 — short label`).
3. **PR opened** — **always** via `/pr-open` (never bare `gh pr create`). It appends the PR URL to `pr:`, records `branch:`, and sets status **In Review**. PRs target `staging`. A PostToolUse hook (`.claude/hooks/posttooluse_pr_open_kanban.sh`) is a deterministic backstop: after any `gh pr create` that returns a PR URL it links the PR and moves the matching-branch card to In Review (idempotent with `/pr-open`).
4. **Done** — a card is Done only when its work has reached `main` (production). `/release` promotes the In Review cards whose `pr:`/`branch:` match a tag range; `kanban sync` promotes any In Review card already on the latest prod tag. Tags here are **bare versions** (`4.4.0`), not `v`-prefixed — pass them to `/release` in that form.
5. **Canceled / Duplicate** — terminal states set manually (`move_card` / `kanban move`), never by the PR/release automation. For a duplicate, `move_card(ref, "Duplicate")` and append a "Duplicate of PDS-###" note so the canonical card is recorded.

## Note body

- Opens with `# <title>`; headings `##`, never deeper than `###`.
- Section structure by card type:

  | Card type | Sections |
  | --- | --- |
  | `feature` | `## Context` / `## Goal` / `## Approach` / `## Open questions` / `## Verification` |
  | `bug`, `security` | `## Symptom` / `## Repro` / `## Root cause` / `## Fix` / `## Verification` |
  | `refactor`, `improvement` | `## Motivation` / `## Scope` / `## Approach` / `## Risks` / `## Verification` |
  | `research` | `## Question` / `## Findings` / `## Sources` / `## Implications` |
  | `chore`, `docs`, `tooling` | `## Context` / `## Scope` / `## Notes` |
  | other | propose a structure inline |

- Long-form deliverables (research, traces, design notes) belong in the card note, not in repo docs, unless the card explicitly asks for one.

## Manual fallback (MCP/CLI unavailable)

The cards are plain markdown — edit the frontmatter directly:

1. Find: `grep -rn -i "<fragment>" ~/mainvault/05_Kanban/pds_cards/` or `ls ~/mainvault/05_Kanban/pds_cards/ | grep -i pds-042`.
2. Move: change the `status:` value to one of the seven statuses (exact spelling above) and update `updated:`.
3. Create: next ref = highest existing number + 1 (`ls ... | sort | tail`); filename `PDS-<n> <short title>.md` (stem ≤ 70 chars, no `/\:*?"<>|#^[]`); write the full frontmatter schema plus `# <title>` and the type sections.

Keep frontmatter within the supported subset — plain `key: value` scalars and `- item` block lists only (no nested maps, no inline `[a, b]` lists except empty `[]`). The tooling refuses to touch notes outside this subset rather than corrupt them.

## Housekeeping

- `kanban doctor` reports duplicate refs, unknown statuses, bad priorities, and unparseable cards — run it if anything looks off.
- `kanban commands sync --into .claude/commands --check` exits non-zero when the upstream slash-command templates have moved on; re-run with `--apply` to update.
- Other `05_Kanban` boards still use the old flat format and the shared `card_notes/` folder; this tooling only touches `pds_cards/`.
