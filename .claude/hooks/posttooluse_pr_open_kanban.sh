#!/usr/bin/env bash
# PostToolUse hook -- deterministic backstop for the "PR opened -> In Review"
# kanban move. Fires after a Bash "gh pr create" that produced a real PR URL,
# resolves the card whose branch matches the current git branch, links the PR,
# and moves it to on_pr_open (In Review). This removes the reliance on an agent
# remembering the kanban step of /pr-open. Idempotent with that step: link-pr
# dedupes the URL and the move is skipped once the card is already at/after
# In Review. Keyed on a real .../pull/<n> URL, so an aborted PR flow never
# triggers a move. Always exits 0 (non-fatal); emits a short notice to stderr.
#
# All logic lives in the python block (run directly, not in a command
# substitution) to avoid the heredoc-in-$( ) parsing pitfall -- same pattern as
# pretooluse_guard_live_send.sh.
set -u

input="$(cat)"
repo_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
[ -z "$repo_root" ] && exit 0

PDS_HOOK_JSON="$input" PDS_REPO_ROOT="$repo_root" python3 <<'PY'
import json
import os
import re
import shutil
import subprocess
import sys

try:
    data = json.loads(os.environ.get("PDS_HOOK_JSON", ""))
except json.JSONDecodeError:
    sys.exit(0)

if data.get("tool_name") != "Bash":
    sys.exit(0)

command = (data.get("tool_input") or {}).get("command") or ""
if "gh pr create" not in command:
    sys.exit(0)

# gh pr create prints the PR URL to stdout; scan the whole tool response.
response = data.get("tool_response")
if isinstance(response, dict):
    haystack = " ".join(str(v) for v in response.values())
else:
    haystack = str(response or "")

match = re.search(r"https://github\.com/[^\s\"']+/pull/[0-9]+", haystack)
if not match:
    # No PR URL -> create failed or was aborted. Nothing to move.
    sys.exit(0)
url = match.group(0)

repo_root = os.environ.get("PDS_REPO_ROOT") or "."
branch = subprocess.run(
    ["git", "-C", repo_root, "branch", "--show-current"],
    capture_output=True,
    text=True,
).stdout.strip()
if not branch:
    sys.exit(0)

# Resolve the globally-installed `kanban` binary robustly: the hook's PATH may be
# minimal, and `uv tool install` puts the binary in ~/.local/bin, which is on the
# interactive PATH but not guaranteed here.
kanban_bin = shutil.which("kanban") or os.path.expanduser("~/.local/bin/kanban")
result = subprocess.run(
    [kanban_bin, "pr-opened", url, "--branch", branch],
    cwd=repo_root,
    capture_output=True,
    text=True,
)
if result.returncode == 0:
    sys.stderr.write(f"kanban: card for branch {branch} handled after PR open ({url}).\n")
else:
    sys.stderr.write(
        f"kanban: could not auto-move a card to In Review for branch {branch} "
        f"after opening {url}.\n{result.stdout}{result.stderr}"
        'Move it manually: kanban move <ref> "In Review"\n'
    )
PY
exit 0
