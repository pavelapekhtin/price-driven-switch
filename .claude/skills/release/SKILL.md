---
name: release
description: Cut a Price Driven Switch release — merge staging into main through scripts/release.sh, push the bare version tag (CI publishes the Docker images), and promote the released cards to Done. Use when the user asks to release or cut a version. Not for deploying to production (docs/runbooks/release.md, only on an explicit ask) and not for merging a feature PR into staging.
---

<!-- PDS-owned (kanban.toml [commands] exclude = ["release"]); `kanban commands sync` never writes here. -->

**`docs/runbooks/release.md` is authoritative**; this is the order of operations. A release produces a tag and never touches production.

0. **Confirm the user asked for a release.** It pushes `main` and a tag. Deploying to production is a separate ask.
1. **Dry run**, each command on its own line, no inline comments:
   ```
   git switch main
   git pull --ff-only
   ./scripts/release.sh --dry-run
   ```
   Check the previewed version against the bump map in `.claude/rules/commits.md`.
2. **Cut it.** With no terminal, pass `--yes`: `./scripts/release.sh --yes`. If auto mode refuses it, print the exact command for the operator to run in their own terminal, then verify with `git ls-remote --tags origin` and `git log origin/main -1`.
3. **Promote cards.** `kanban release <prev-tag>..<new-tag>` (bare versions, no `v`) moves In Review cards in that range to Done; `kanban sync` catches any left over.
4. **CI.** Watch the `Test and Publish` run for the tag (`gh run watch`); it pushes `pavelapekhtin/price-driven-switch:<tag>` + `:latest` and the nginx image.
5. **Stop.** Print the production deploy commands from the runbook for the operator; do not run them.
