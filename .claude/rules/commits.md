# Commit Rules

Use Conventional Commits for the subject line.

Subject line requirements:
- Format: `<type>(<scope>): <concise summary>` — this repo uses scopes consistently (`feat(ui):`, `fix(backend):`, `build(uv):`).
- Allowed types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `perf`, `build`, `ci`
- Keep the subject specific enough to identify the main change quickly in `git log`

## Versioning / releases

Versions follow **SemVer**, computed by **commitizen** from the commit history. Never hand-pick the number, and never hand-edit `CHANGELOG.md` or `project.version` — `uv run cz bump` rewrites both, commits `bump: version X → Y`, and tags.

`[tool.commitizen]` in `pyproject.toml` is the single source of truth:
- `version_provider = "pep621"` → the version lives in `project.version`
- `tag_format = "$version"` → tags are **bare**: `4.4.0`, **not** `v4.4.0`
- `update_changelog_on_bump = true`

Bump map:

| Commit type | Bump |
|-------------|------|
| `fix:` | PATCH |
| `feat:` | MINOR |
| breaking — `feat!:` / `BREAKING CHANGE:` footer | MAJOR |
| `refactor:`, `perf:` | PATCH |
| `chore:`, `docs:`, `test:`, `ci:`, `build:` | no release bump on their own |

This project is past 1.0 (currently 4.x), so `major_version_zero` does not apply — a breaking change really does bump MAJOR. Think before adding a `!`.

Useful:
```bash
uv run cz bump --dry-run   # preview the next version
uv run cz commit           # guided conventional commit
```

## Body requirements

- Non-trivial commits must use a multiline body.
- Use the body as the primary handoff record for future threads.
- Keep it concise and easy to scan — short paragraphs or flat bullets.
- Explain behavior, interfaces, and decisions, not just the files touched.

Non-trivial includes:
- behavior changes
- operational/deployment changes (docker, cron schedule, env vars)
- refactors whose intent would be hard to recover from the diff alone

Required body structure for non-trivial commits:
- `What changed:` key behavior or subsystem changes
- `Why:` reason for the change or bug being fixed
- `Impact:` switch-state, data-flow, or operational effects
- `Verification:` tests, checks, or manual validation that were run. Per [testing.md](testing.md), TDD is mandatory — name the test(s) added or extended by file and test name. "All tests pass" alone is not sufficient when new behavior shipped.

Good commit bodies:
- mention major subsystems instead of dumping file inventories
- capture decisions, migration implications, and follow-up work that would otherwise be lost between threads
- mention important constraints or known limitations when they matter
- make it possible for a future thread to reconstruct recent context from `git log` without a separate summary file

Avoid:
- one-line non-trivial commits with no body
- vague subjects like `fix stuff`
- long changelog-style file lists with no explanation
- `Verification:` sections that do not name the new or extended test for a behavior change

## Pull requests

**Open a PR only when explicitly asked by the user.** Committing and pushing a branch is fine to do autonomously; `gh pr create` is not.

When the user does ask for a PR, run the `/pr-open` slash command rather than invoking `gh pr create` directly. It walks the PR-body checklist and moves the kanban card from `In Progress` → `In Review`.

**PRs target `staging`.** `main` is the production branch; work reaches it via a release merge, not directly.

PR descriptions follow the same `What changed / Why / Impact / Verification` structure as non-trivial commits. Both are required — the commit body is the durable record in `git log`, the PR description is review context. If the branch has a single meaningful commit, the PR description may mirror the commit body.
