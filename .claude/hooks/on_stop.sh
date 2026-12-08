#!/usr/bin/env bash
# Stop hook — when a session changed tracked repo files, nudge the agent ONCE
# to fold any durable learning back into AGENTS.md / .claude/rules/*.
#
# Stays silent when: the kill switch is set, this is a re-entrant stop (loop
# guard), the working tree has no tracked changes, or it already nudged this
# session. Kill switch: export PDS_STOP_HOOK_DISABLE=1
set -u

[ "${PDS_STOP_HOOK_DISABLE:-0}" = "1" ] && exit 0

input="$(cat)"

# Read a single key from the hook JSON on stdin (stdlib python only).
parse() {
  printf '%s' "$input" | python3 -c '
import json, sys
key, default = sys.argv[1], sys.argv[2]
d = {}
try:
    d = json.load(sys.stdin)
except Exception:
    pass
print(d.get(key, default))
' "$1" "$2"
}

stop_active="$(parse stop_hook_active False)"
session_id="$(parse session_id unknown)"

# Loop guard: if we are here because a prior stop hook blocked, do not block again.
case "$stop_active" in
  True|true) exit 0 ;;
esac

# Only nudge when tracked files differ from HEAD (best-effort proxy for
# "the session changed repo files"). Clean tree -> silent.
if git diff --quiet HEAD 2>/dev/null; then
  exit 0
fi

# One nudge per session.
marker="${TMPDIR:-/tmp}/pds_stop_hook_${session_id}"
[ -f "$marker" ] && exit 0
: > "$marker" 2>/dev/null || true

cat <<'JSON'
{"decision":"block","reason":"This session changed tracked repo files. Before stopping, consider whether anything you learned should be folded into AGENTS.md or .claude/rules/* — a new gotcha, a corrected convention, a missing pointer. Propose at most ONE concrete delta (or reply 'no rule changes needed'), then stop. Silence this nudge with PDS_STOP_HOOK_DISABLE=1."}
JSON
exit 0
