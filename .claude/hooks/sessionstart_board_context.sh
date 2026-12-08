#!/usr/bin/env bash
# SessionStart hook — print two lines of PDS board state so a session knows
# what is queued (Todo) and what is merged into dev but unreleased (In Review)
# without asking. Everything is derived from `kanban list` at run time, never
# hardcoded. Fails open and silent: no `kanban` on PATH, no board, or an
# unreadable board means the session starts without the extra context. Never
# writes.
#
# Kill switch: PDS_BOARD_HOOK_DISABLE=1.
set -u

cat >/dev/null 2>&1

[ "${PDS_BOARD_HOOK_DISABLE:-}" = "1" ] && exit 0
command -v kanban >/dev/null 2>&1 || exit 0

card_refs() {
  kanban list --status "$1" 2>/dev/null | grep -oE '^PDS-[0-9]+' || true
}

todo="$(card_refs Todo)"
review="$(card_refs "In Review")"
# Both empty is indistinguishable from a board that could not be read.
[ -z "$todo" ] && [ -z "$review" ] && exit 0

todo_n="$(printf '%s' "$todo" | grep -c . || true)"
review_n="$(printf '%s' "$review" | grep -c . || true)"

printf 'Board: %s todo, %s in-review - run `kanban list --status Todo` for titles\n' "$todo_n" "$review_n"
if [ -n "$review" ]; then
  printf 'In Review (merged to staging, awaiting a release): %s\n' "$(printf '%s' "$review" | tr '\n' ' ')"
fi
exit 0
