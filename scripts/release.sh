#!/usr/bin/env bash
# release.sh - cut a release from `staging` into `main`.
#
# Run this LOCALLY from the repo root, after the release's PRs have merged into
# `staging`. It merges staging into main, runs the checks that would
# otherwise only be caught in production, lets commitizen compute the SemVer
# version, and pushes the bump commit and its tag.
#
#     ./scripts/release.sh --dry-run
#     ./scripts/release.sh
#     ./scripts/release.sh --yes
#     ./scripts/release.sh --no-merge
#
# Deploying is a separate, explicit step - this script prints the command.
# (No deploy script: production is a plain `docker compose pull`.)
#
# Pipeline:
#   1. Guards: clean tree, on main, main == origin/main (with --no-merge: main
#      already contains both origin/main and origin/staging). Without --yes it also
#      needs a terminal to confirm in, and fails here - before merging - otherwise.
#   2. Merge origin/staging into main (--no-ff), unless --no-merge.
#   3. Checks: ruff lint, ruff format, uv.lock in sync, unit tests.
#   4. `cz bump --dry-run` -> confirm -> `cz bump` (version + CHANGELOG + annotated tag).
#   5. Re-lock if the bump dirtied uv.lock, amend it into the bump commit.
#   6. Push main, push the tag by name, verify the tag is on origin, fast-forward
#      staging, then print the deploy command.
#
# Any exit between the merge and the bump - a failure, an abort, Ctrl-C, a kill -
# resets main to origin/main, so the script undoes its own merge and can simply be
# re-run. A bump that fails after tagging also drops that local, unpushed tag.
#
# --dry-run does steps 2-4 in a throwaway detached worktree and removes it, so the
# version it previews and the check results it shows are the real ones, and your
# checkout is left exactly as it was.
#
# Flags:
#   --no-merge   Skip step 2 (main already contains everything to release).
#   --dry-run    Merge and check in a throwaway worktree, show the next version.
#   --yes        Do not prompt before bumping. Required without a terminal.
#   -h | --help  Show this help.

set -euo pipefail

SOURCE_BRANCH="${PDS_SOURCE_BRANCH:-staging}"
RELEASE_BRANCH="${PDS_RELEASE_BRANCH:-main}"

DO_MERGE=1
DRY_RUN=0
ASSUME_YES=0

# 1 while main carries a merge this script made and has not bumped yet. Any exit in
# that window - die(), an unguarded failure under set -e, Ctrl-C, a kill - resets
# main to origin/main (see on_exit), so a re-run starts from a clean slate.
MERGED=0
# The tag `cz bump` is creating, while the bump is in flight and the tag did not
# exist before it. A failed bump deletes it: the tag is pushed only in step 6.
BUMP_TAG=""
SCRATCH=""
REPO_ROOT=""

log()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m  ok\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m  !!\033[0m %s\n' "$*" >&2; }
die() {
    printf '\033[1;31merror:\033[0m %s\n' "$*" >&2
    exit 1
}

usage() { sed -n '2,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//; $d'; exit 0; }

remove_scratch() {
    [[ -n "$SCRATCH" ]] || return 0
    git -C "$REPO_ROOT" worktree remove --force "$SCRATCH/tree" >/dev/null 2>&1 || true
    rm -rf "$SCRATCH"
    git -C "$REPO_ROOT" worktree prune
}

# Runs on every exit. INT and TERM are routed through `exit` so they land here too.
on_exit() {
    local status=$?
    set +e
    if [[ -n "$BUMP_TAG" ]] \
        && git -C "$REPO_ROOT" rev-parse --quiet --verify "refs/tags/$BUMP_TAG" >/staging/null; then
        git -C "$REPO_ROOT" tag -d "$BUMP_TAG" >/dev/null
        printf '       deleted the local tag %s that the failed bump left behind (it was never pushed)\n' \
            "$BUMP_TAG" >&2
    fi
    if [[ $MERGED -eq 1 ]]; then
        git -C "$REPO_ROOT" reset --quiet --hard "origin/$RELEASE_BRANCH"
        printf '       reset %s to origin/%s: the local merge is undone, nothing was pushed\n' \
            "$RELEASE_BRANCH" "$RELEASE_BRANCH" >&2
    fi
    remove_scratch
    exit "$status"
}
trap on_exit EXIT
trap 'printf "\ninterrupted\n" >&2; exit 130' INT
trap 'printf "terminated\n" >&2; exit 143' TERM

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-merge) DO_MERGE=0; shift ;;
        --dry-run)  DRY_RUN=1; shift ;;
        --yes|-y)   ASSUME_YES=1; shift ;;
        -h|--help)  usage ;;
        *)          die "unknown flag: $1 (try --help)" ;;
    esac
done

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

# ---------------------------------------------------------------------------
# 1. Guards
# ---------------------------------------------------------------------------

if [[ $DRY_RUN -eq 0 && $ASSUME_YES -eq 0 && ! -t 0 ]]; then
    die "no terminal to confirm the release in (stdin is not a tty).
Nothing was merged: re-run with --yes, or from a terminal."
fi

if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
    die "working tree is dirty; commit or discard first:
$(git status --short --untracked-files=no)"
fi

log "fetching origin"
git fetch --quiet origin --tags --prune

current_branch="$(git branch --show-current)"
if [[ "$current_branch" != "$RELEASE_BRANCH" ]]; then
    die "on '$current_branch'; releases are cut from '$RELEASE_BRANCH'. Run: git switch $RELEASE_BRANCH"
fi

if [[ $DO_MERGE -eq 1 ]]; then
    if [[ "$(git rev-parse HEAD)" != "$(git rev-parse "origin/$RELEASE_BRANCH")" ]]; then
        die "$RELEASE_BRANCH has diverged from origin/$RELEASE_BRANCH. Run: git pull --ff-only
If you merged $SOURCE_BRANCH by hand, re-run with --no-merge instead."
    fi
    ok "on $RELEASE_BRANCH, clean, in sync with origin"
else
    git merge-base --is-ancestor "origin/$RELEASE_BRANCH" HEAD || die \
        "--no-merge: origin/$RELEASE_BRANCH is not an ancestor of $RELEASE_BRANCH. Run: git pull --ff-only"
    git merge-base --is-ancestor "origin/$SOURCE_BRANCH" HEAD || die \
        "--no-merge: origin/$SOURCE_BRANCH is not merged into $RELEASE_BRANCH. Merge it first, or drop --no-merge."
    ok "on $RELEASE_BRANCH, clean, contains origin/$RELEASE_BRANCH and origin/$SOURCE_BRANCH"
fi

# The dry run works on a detached copy of HEAD, so nothing below touches this
# checkout: not the branch, not uv.lock, not the index.
if [[ $DRY_RUN -eq 1 ]]; then
    SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/pds-release-dry-run.XXXXXX")"
    git worktree add --quiet --detach "$SCRATCH/tree" HEAD
    cd "$SCRATCH/tree"
    log "dry run: merging and checking in a throwaway worktree ($SCRATCH/tree)"
fi

# ---------------------------------------------------------------------------
# 2. Merge the source branch
# ---------------------------------------------------------------------------

if [[ $DO_MERGE -eq 1 ]]; then
    if git merge-base --is-ancestor "origin/$SOURCE_BRANCH" HEAD; then
        ok "origin/$SOURCE_BRANCH is already merged into $RELEASE_BRANCH"
    else
        log "merging origin/$SOURCE_BRANCH into $RELEASE_BRANCH ($(git rev-list --count HEAD.."origin/$SOURCE_BRANCH") commits):"
        git log --oneline HEAD.."origin/$SOURCE_BRANCH" | sed 's/^/      /'
        if [[ $DRY_RUN -eq 1 ]]; then
            git merge --quiet --no-ff --no-edit "origin/$SOURCE_BRANCH" || die \
                "origin/$SOURCE_BRANCH does not merge cleanly - the real run would stop here too"
        else
            git merge --quiet --no-ff --no-edit "origin/$SOURCE_BRANCH" \
                || die "merge conflict - resolve it, commit, then re-run with --no-merge"
            MERGED=1
        fi
        ok "merged"
    fi
else
    log "skipping the merge (--no-merge)"
fi

# ---------------------------------------------------------------------------
# 3. Checks
# ---------------------------------------------------------------------------

# --frozen on every `uv run`: without it uv re-locks a stale uv.lock, which dirties
# the tree and makes the next run refuse to start.
log "ruff check"
uv run --frozen ruff check . || die "lint failures - fix them before releasing"

log "ruff format --check"
uv run --frozen ruff format --check . || die "formatting drift - run: uv run ruff format ."

log "uv lock --check"
uv lock --check || die "uv.lock is out of sync with pyproject.toml - run: uv lock"

log "pytest -m unit"
uv run --frozen pytest -m unit -q || die "unit tests failed - do not release"
ok "all checks green"

# ---------------------------------------------------------------------------
# 4. Bump
# ---------------------------------------------------------------------------

log "computing the next version"
# cz writes the preview to stdout and its own warnings to stderr; keep both visible
# but capture stdout so the version can be echoed back in the confirmation prompt.
bump_preview="$(uv run --frozen cz bump --dry-run)" || die "cz bump --dry-run failed
Nothing to bump usually means only no-release commit types (chore/docs/test/ci/build)
have landed since the last tag. Confirm that is intended before forcing a version."
echo "$bump_preview" | sed 's/^/      /'

next_version="$(echo "$bump_preview" | sed -n 's/^tag to create: //p' | head -1)"
[[ -n "$next_version" ]] || die "could not parse the next version out of cz output"

if [[ $DRY_RUN -eq 1 ]]; then
    log "dry run: would cut $next_version and push it - removing the worktree, stopping here"
    exit 0
fi

if [[ $ASSUME_YES -eq 0 ]]; then
    answer=""
    read -r -p "Cut ${next_version}? [y/N] " answer || true
    [[ "$answer" =~ ^[Yy]$ ]] || die "aborted at the confirmation prompt"
fi

log "cz bump"
git rev-parse --quiet --verify "refs/tags/$next_version" >/staging/null || BUMP_TAG="$next_version"
uv run --frozen cz bump || die "cz bump failed"
BUMP_TAG=""
MERGED=0

# ---------------------------------------------------------------------------
# 5. Re-lock
# ---------------------------------------------------------------------------

# cz rewrites project.version but never touches uv.lock, so the lock's own record
# of this package drifts by exactly one line on every bump. Fold the re-lock into
# the bump commit rather than leaving a dirty tree behind.
uv lock --quiet
if [[ -n "$(git status --porcelain -- uv.lock)" ]]; then
    git add uv.lock
    git commit --quiet --amend --no-edit
    # The amend moved the commit, so the tag cz just created points at the old
    # one. It is still local-only here, so recreating it is safe. Annotated, like
    # the one cz made (annotated_tag = true in pyproject.toml).
    git tag -d "$next_version" >/dev/null
    git tag -a "$next_version" -m "$next_version"
    ok "re-locked uv.lock into the bump commit"
fi

# ---------------------------------------------------------------------------
# 6. Push
# ---------------------------------------------------------------------------

log "pushing $RELEASE_BRANCH"
git push origin "$RELEASE_BRANCH"

# By name, not via --follow-tags: that skips lightweight tags without a word, and
# that is how 2.3.0 reached origin without its tag.
log "pushing tag $next_version"
git push origin "refs/tags/$next_version"

if [[ -z "$(git ls-remote --tags origin "refs/tags/$next_version")" ]]; then
    die "tag $next_version is not on origin after the push, so CI will not build the image.
Push it by hand: git push origin refs/tags/$next_version"
fi
ok "tag $next_version is on origin"

# Keep staging from drifting behind: it needs the bump commit too, otherwise
# the next release re-merges an ancestor and cz sees a stale version.
log "fast-forwarding $SOURCE_BRANCH onto the release"
if git push origin "$RELEASE_BRANCH:$SOURCE_BRANCH"; then
    git branch --force "$SOURCE_BRANCH" "$RELEASE_BRANCH" 2>/dev/null \
        || warn "origin/$SOURCE_BRANCH moved; update your local $SOURCE_BRANCH with: git pull"
else
    warn "could not fast-forward $SOURCE_BRANCH; merge $RELEASE_BRANCH into it by hand"
fi

ok "released $next_version"
echo
echo "CI now builds and pushes the Docker Hub images for $next_version."
echo "Once it is green, deploy on the production host (see docs/runbooks/release.md):"
echo "    docker compose pull && docker compose up -d"
