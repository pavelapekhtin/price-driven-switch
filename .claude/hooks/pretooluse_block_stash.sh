#!/usr/bin/env bash
# PreToolUse hook — deterministically block `git stash` inside a linked
# worktree. refs/stash lives in the shared .git dir, so a stash created here
# is visible and poppable from ANY worktree of the repo; a stray `git stash
# pop` can apply an unrelated stash onto a different checkout (see
# .claude/rules/tooling.md). Read-only `git stash list` / `git stash show`
# stay allowed. Exit 2 blocks the tool call.
set -u

input="$(cat)"

# Only guard when this checkout is a linked worktree (git-dir differs from
# the shared common dir). A plain clone is unaffected.
git_dir="$(git rev-parse --git-dir 2>/dev/null || true)"
git_common="$(git rev-parse --git-common-dir 2>/dev/null || true)"
[ -z "$git_dir" ] && exit 0
[ "$git_dir" = "$git_common" ] && exit 0

PDS_HOOK_JSON="$input" python3 <<'PY'
import json
import os
import re
import sys

try:
    data = json.loads(os.environ.get("PDS_HOOK_JSON", ""))
except Exception:
    sys.exit(0)

if data.get("tool_name") != "Bash":
    sys.exit(0)

command = (data.get("tool_input") or {}).get("command") or ""

if not re.search(r"\bgit\b[^|;&]*\bstash\b", command):
    sys.exit(0)
if re.search(r"\bstash\s+(list|show)\b", command):
    sys.exit(0)

sys.stderr.write(
    "BLOCKED: git stash is banned in linked worktrees - refs/stash lives in "
    "the shared .git dir, so a later `git stash pop` can apply this (or an "
    "unrelated, pre-existing) stash onto a different worktree. Use `git diff` / "
    "`git status` plus targeted `git checkout -- <file>` for throwaway "
    "check-and-restore, or `git worktree add --detach /tmp/pds-base <sha>` to "
    "compare against a base commit. See .claude/rules/tooling.md.\n"
)
sys.exit(2)
PY
exit $?
