# Git Workflow

## Commit Format

```
<type>(<scope>): <subject>

<body>

<footer>
```

**Types:** `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`

**Subject Rules:**

- Imperative mood: "add" not "added" or "adds"
- No caps at start, no period at end
- Max 50 characters, counting the type and scope prefix
- The scope is optional and is usually what overruns the limit. `fix(barcode):` spends 13 of the 50 before the sentence starts, so drop the scope whenever the subject already names the area. Write the subject first, then add a scope only if it still fits
- Budget roughly 35 characters for the phrase itself. A subject that needs more than that is carrying detail the body should hold
- Measure before committing, never by eye. Count the subject in its own call, then pass the same text to `git commit` as a literal. The `conventional-commits.py` hook reads the `-m` argument as written, so a subject passed through a variable such as `-m "$subject"` is rejected as malformed:

  ```bash
  s='fix(f5): name failed cache stores'; echo "${#s}"
  git commit -m 'fix(f5): name failed cache stores' -m 'Body text.'
  ```

**Body:** Wrap at 72 characters. Explain WHAT and WHY, not HOW.

**Footer:**

- `BREAKING CHANGE:` for breaking changes, or `!` after type/scope
- `Fixes #123`, `Closes #456`, `Refs #789`
- **NEVER** add `Co-authored-by` lines referencing any AI
- **NEVER** include AI workflow language: phase-N markers, references to a planning doc, project planning-folder paths, canvas-region mappings, casual ADR-NNN references, or hyperbole tells like "state-of-the-art" or "100% faithful". See `~/.claude/rules/no-ai-process-leak.md` and the `ai-process-leak-blocker.py` hook.

## Commit Scope

`git commit` records the whole index, not the paths the same command staged. A file staged by an earlier call, by a validation run that needs tracked files, or by a commit a hook rejected lands in the next commit under a message that does not describe it, and every gate stays green.

- Stage a commit's paths in the same command as the commit: `git add a.py b.py && git commit -m '...'`.
- Unstage anything else first: `git restore --staged <path>`.
- Read `git show --stat HEAD` after each commit and before pushing; an unpushed commit with extra files is redone with `git reset --soft HEAD~1`.

[`hooks/staged-scope-guard.py`](../hooks/staged-scope-guard.py) blocks a commit whose command names paths in `git add` while the index already holds other staged paths. It stays silent for `git add -A`, `git add .`, `git commit -a`, and a commit with no `git add`, whose scope is the index itself.

## Decision Trailers (Optional)

Commit messages may include trailers that record decision context. These are optional but must follow the correct format when present. The `conventional-commits.py` hook validates format.

```
refactor(auth): replace session store with JWT

Switched from server-side sessions to short-lived JWTs with refresh
token rotation. Session store was a single point of failure.

Rejected: Redis session store | added infrastructure dependency for a stateless service
Constraint: tokens must be revocable within 15 minutes per compliance policy
Risk: refresh token rotation adds complexity to the mobile client
```

| Trailer | Format | Purpose |
|---------|--------|---------|
| `Rejected` | `Rejected: <alternative> \| <reason>` | Documents an approach that was considered and discarded. The pipe separates what from why. Prevents future engineers from re-exploring dead ends |
| `Constraint` | `Constraint: <description>` | Records a constraint that shaped the decision. External requirements, compliance rules, performance budgets |
| `Risk` | `Risk: <description>` | Flags a known risk introduced by the change. Future engineers know what to watch for |

Rules:

- Trailers go in the footer section, after the body
- Each trailer is one line
- `Rejected` must include the pipe separator between alternative and reason
- Multiple trailers of the same type are allowed
- Do not add trailers to trivial commits such as typos, formatting, or config tweaks

## Branch Naming

```
<type>/<ticket-id>-<description>
```

Types: `feature/`, `bugfix/`, `hotfix/`, `release/`, `chore/`

## Local Quality Gate (MANDATORY)

Before every `git commit`, run steps 1 to 3 and the tests covering the change. Before the `git push`, run steps 4 and 5 once, on the exact tree being pushed. The goal is to catch problems locally instead of waiting for CI pipeline feedback.

**Required checks, in order:**

1. **Format**: run the project's formatter. Code that fails formatting is not ready to commit.
2. **Lint**: run the project's linter. Zero warnings, zero errors.
3. **Type check**: if the project has a type checker, run it. Zero errors.
4. **Test**: run the full test suite. All tests pass.
5. **Build**: run the build command. Clean build, zero warnings, zero errors.

Detect the correct commands from the project's package manager, lockfile, and scripts. Common patterns:

| Tool area | Detection |
|-----------|-----------|
| Formatter | `prettier`, `black`, `gofmt`, `rustfmt` in scripts or devDependencies |
| Linter | `eslint`, `ruff`, `golangci-lint`, `clippy` in scripts or devDependencies |
| Type check | `tsc --noEmit`, `mypy`, `pyright` in scripts or devDependencies |
| Test | `test` or `test:unit` script, `pytest`, `go test`, `cargo test` |
| Build | `build` script, `go build`, `cargo build` |

**Rules:**

- If a check fails, fix the issue before committing. Do not skip checks.
- If the project lacks a specific tool, skip that step. Do not invent checks that do not exist.
- Show the output of each check. Silent success is not evidence.
- The per-commit checks apply to every commit; the full suite and build apply to the tree being pushed. If the code changed after the full run, run it again before the push. A check that passed is never rerun on an unchanged tree.
- Commits on a throwaway `spike/*` branch that is never merged skip the test and coverage gate. Formatting and secret checks still apply.
- **Formatter and linter are not always the same tool.** Many projects have a `lint` script that runs ESLint, or equivalent without invoking Prettier. Running `pnpm lint` in that case does not satisfy step 1. Always check whether the lint script includes the formatter. If it does not, run `prettier --check`, or the equivalent check-mode command as a separate explicit step. A Prettier failure caught only by CI forces an extra commit and an extra pipeline run.
- **Run the formatter over the same scope CI runs it over.** CI formats the whole project. Passing an explicit list of the files just edited proves nothing about the files CI will also check, and it passes locally while CI fails. Two ways the gap opens: a file that another tool rewrote as a side effect, such as an ESLint suppressions manifest regenerated by `--prune-suppressions`, and a newly tracked file that was ignored when the earlier pass ran. Both are invisible to a file-list run and both fail CI. Run `prettier --write .` followed by `prettier --check .`, or the project equivalent, and read the check output before committing.
- **When a format check fails for `package.json` and the project uses `prettier-plugin-packagejson`**, do not guess the field order manually. The plugin applies its own schema-based ordering that is not alphabetical. Run `prettier --write package.json` locally with the project's exact plugin version installed and read the result. One local run gives the correct format. Repeated manual attempts without running the formatter do not.

## Schema and Environment Sync (MANDATORY)

When a commit changes the database schema or environment variable configuration, these additional steps are required before committing.

**Database schema changes, Prisma, migrations:**

1. Push to the dev database: `pnpm exec prisma db push`
2. Push to the test database using the connection string from `.env.test`, not a manually constructed URL
3. Regenerate the Prisma client: `pnpm exec prisma generate`
4. Run the full test suite to verify no regressions
5. Add new models to the test cleanup order in `test/setup.ts`

**Environment variable changes, add, remove, rename, change default:**

1. Update `.env.example` with the new variable and a placeholder value
2. Update `.env.test` to provide a test-appropriate value
3. Update `.env.local` if it exists
4. Grep all CI workflow files for references to the changed variable
5. Grep all Docker Compose files for references
6. Run the full test suite. Env schema mismatches cause mass test failures that look like code bugs

**Running containers are not updated by file changes.** If you change `docker-compose.yml` or `docker-compose.test.yml`, the running containers still use the old configuration. Either restart the containers or keep the change backward-compatible with running instances.

## CI/CD Monitoring (MANDATORY)

After ANY push:

1. **Cancel superseded runs.** List all in-progress and queued runs on the branch. Cancel every run except the one triggered by the latest push. Older runs test stale code and waste runner minutes.
2. Check `gh api rate_limit`, then poll a one-shot `gh run view <id> --json status,conclusion` every 60 seconds, at most 20 times, and every 3 minutes while the run is `queued`; GitLab: `glab ci status -F json` on the same schedule. Never `gh run watch` or `gh pr checks --watch`, which poll every 3 seconds
3. Wait for ALL checks
4. Review CI annotations and warnings. Deprecation notices, version warnings, and non-fatal alerts require a fix in the same task
5. If failed: `gh run view <id> --log-failed`
6. Before fixing: search for an existing fix in source branch, open PRs, and remote branches
7. If no existing fix: Fix, push, repeat until green

**Never** mark task complete with failing/running pipeline or unresolved warnings.

**Batch fixes before pushing.** When CI fails with multiple issues, fix all of them locally before pushing again. One push with all fixes, not one push per fix. Each push triggers a full pipeline run across all platforms.

**Rate limit awareness.** `gh run watch` and `gh pr checks --watch` poll every 3 seconds, around 1200 requests per hour, and the watch blocker hook always blocks them. Check quota with `gh api rate_limit` first. Then poll a one-shot `gh run view <id> --json status,conclusion` every 60 seconds, at most 20 times, and every 3 minutes while the run is `queued`. Never run two polls concurrently. If remaining quota is below 500, stop polling and take a single `gh run view <id>` once the run should have finished.

**Queued is not running.** A run reports `queued` while no runner has picked it up. That wait is bounded by runner availability rather than by the length of the build, so it can outlast any polling loop the tool layer permits. Read the per-job status before choosing an interval:

```bash
gh run view <id> --json status,jobs --jq '.status, (.jobs[] | "\(.status) \(.name)")'
```

Jobs finishing one at a time while the rest sit `queued` means the workflow is draining against scarce runners, not stalling on a defect. Poll a queued run at multi-minute intervals, or schedule a wake-up and report the wait, rather than re-entering a tight loop that expires. Reserve short intervals for a run already `in_progress`. Confirm an outage before assuming one: `curl -s https://www.githubstatus.com/api/v2/summary.json` names any degraded component.

## CI File Validation

Before committing changes to CI workflow files, run the relevant linters locally to avoid fix-push-fail cycles:

| File type | Tool | Command |
|-----------|------|---------|
| `.github/workflows/*.yml` | actionlint | `actionlint` |
| Any `.yml` / `.yaml` | yamllint | `yamllint -d "{extends: default, rules: {line-length: disable}}" <file>` |
| Shell scripts referenced by CI | shellcheck | `shellcheck <file>` |

If a tool is not installed locally, ask before installing it. Do not skip the check and hope CI catches it.

## PR/MR Creation

**Title:** Clear, specific summary of what the PR accomplishes. Describe the outcome, not the process.
- Good: `feat(auth): add SSO login with Google and GitHub providers`
- Bad: `update auth`, `fix stuff`, `changes`

When a ticket ID exists, prefix it: `<TICKET-ID>: <description>`

**Description structure:**

- **What**: One paragraph explaining what changed and why. A reviewer reading only this paragraph should understand the full picture.
- **How**: Key implementation decisions, trade-offs, and anything non-obvious. Skip trivial details the diff already shows.
- **Evidence**: A before and an after. The exact test that failed before the change and passes now, or the command output that changed. A visible change on any surface, web, mobile, desktop, or terminal, attaches high-resolution screenshots labeled `Before:` and `After:` through `gh pr create --attach`, per [`frontend-render-gate.md`](frontend-render-gate.md#visual-evidence-in-published-text). "Tests are green" on its own is a claim, not evidence.
- **Merge Danger**: Two lines, **Door** and **Blast Radius**. A two-way door is cheap to walk back; a one-way door is not. Blast radius names what breaks if the change is wrong: API consumers, layout on mobile, a scheduled job, a partner integration.
- **Breaking changes**: If any, list them with migration steps.

These changes are always one-way doors, whatever the diff size:

- A migration that drops or rewrites data
- An outbound send to users or partners: email, SMS, push, webhook
- A deletion of records, files, or resources
- Removal of a public API, route, field, or event

The author grading their own change is the weakest judge of reversibility, so treat a "two-way, small blast radius" call with the most suspicion. A revert does not unsend an email, and a flagged rollout stays two-way only until the first write lands in the new format. The door call turns "is this safe to merge" into a claim a reviewer can dispute, and it tells them where to read slowly.

The body describes the change, never how it was produced: no AI process language, per [`no-ai-process-leak.md`](../rules/no-ai-process-leak.md). Open questions go to the conversation with the requester, never into the PR body.

**Never hard-wrap the description body.** GitHub and GitLab render a single newline inside a paragraph as a literal line break, so wrapping prose at 72 columns produces a jagged, broken-looking description. The "wrap at 72" convention applies to commit-message bodies only, never to PR/MR/issue descriptions. Write each paragraph as one long line and let the platform soft-wrap it. The only newlines in a description body are blank lines between blocks and one newline per list item. Same rule for `gh issue create` and for a reply inside a review thread, which is the only comment surface [`pr-comment-discipline.md`](../rules/pr-comment-discipline.md) permits.

Before opening:

1. Identify the base branch from git, never hardcode it
2. Fetch, then rebase only a branch that has never been pushed: `git fetch origin && git rebase origin/<base>`. A branch already on the remote is never rebased; merge the base only when it conflicts, per Conflict Resolution below.
3. Resolve conflicts if any, run tests locally

Prefer CLI over web UI:

```bash
gh pr create --title "<desc>" --body-file pr.md
gh pr create --draft --title "<TICKET-ID>: WIP"
gh pr merge <number> --squash --delete-branch
```

**One task, one pull request per repository.** A follow-up change that belongs to the same delivery, such as the schema sync a new page depends on, goes onto the open pull request's branch, never into a second pull request. When a second one was already opened:

1. Cherry-pick its commits onto the first pull request's branch: `git cherry-pick <sha>...`.
2. Update the first pull request's title and body so they describe both changes, and list every tracker key the delivery carries, such as `ENG-3060` and `ENG-3071`.
3. Close the extra pull request without a comment: `gh pr close <number>`.

[`../hooks/pr-comment-discipline.py`](../hooks/pr-comment-discipline.py) asks for confirmation before `gh pr create` in a repository where the same session already opened one, from a per-session ledger that [`../hooks/ai-review-request.py`](../hooks/ai-review-request.py) records.

**Dual-base PRs, same change targeting two branches:** never use `--delete-branch` on the first merge. GitHub auto-closes any other open PR whose head is the deleted branch. Use separate branches like `fix/foo-develop` and `fix/foo-main` from the start, or omit `--delete-branch` until both PRs are merged.

## Shallow Clone Detection

Before running `git rebase` on a repo that may be a shallow clone, like repos in `/tmp/`, CI workspaces, or repos cloned with `--depth`:

1. Check: `git rev-parse --is-shallow-repository`
2. If `true`: run `git fetch --unshallow` before rebasing.

Symptom when missed: `error: update-ref requires a fully qualified refname e.g. refs/heads/grafted`.

A second symptom is worse, because the error names the wrong system. A shallow clone has no merge base with the remote branch, so `git pull --ff-only` aborts reporting divergence that does not exist. A push computed from that tip is then a genuine non-fast-forward, and a branch protected by a ruleset rejects it with **HTTP 403**. That reads as a permissions problem, and the next hour goes into tokens, scopes, and app installations while the cause is the clone depth. Before believing any divergence verdict or any 403 on push, check `git rev-parse --is-shallow-repository` and unshallow. Real divergence is only real after unshallowing.

The same shallow history silently corrupts `git merge-base`. With a depth-limited clone and a depth-limited fetch of the base branch, `git merge-base origin/<base> HEAD` can return a commit that sits on the feature branch itself, and `git diff <that>..HEAD` then reports hunks that do not match what the platform shows. Nothing errors and nothing looks wrong. When a locally computed diff feeds anything consequential, such as review-comment line anchors or a changed-file list a gate depends on, either run `git fetch --unshallow` first or take the diff from the platform API instead of computing it.

## CI Not Triggering After Push

Before diagnosing a CI pipeline failure, check branch mergeability:

```bash
GH_TOKEN=... gh pr view <number> --repo <owner/repo> --json mergeable,mergeableState
```

If `mergeableState` is `dirty`, the branch has merge conflicts. GitHub Actions `pull_request.synchronize` will not start new runs on a conflicted branch. Resolve conflicts and push first, then diagnose CI.

## Conflict Resolution

A pushed branch is never rewritten, so its conflicts are resolved with a merge. A rebase is only for a local branch that has never been pushed.

1. Fetch and merge the base:

   ```bash
   git fetch origin && git merge origin/<base>
   ```

2. Resolve the conflicts manually, then stage and conclude the merge:

   ```bash
   git add <file> && git commit --no-edit
   ```

3. Test locally, then push without force:

   ```bash
   git push
   ```

## Push Strategy

Every `git push` triggers a CI pipeline run. Pipeline runs consume paid runner minutes. Minimize pushes.

**Rules:**

- Commit locally as often as needed. Small, atomic commits are good.
- Do NOT push after every commit. Accumulate local commits until the task is complete and all local quality gates pass.
- Push once at the end of the task, after format + lint + typecheck + test + build all pass locally.
- If the task spans multiple sessions, push at the end of the last session, not at the end of each session.
- When a task requires a PR, push once to create the PR. Do not push work-in-progress.
- After push, monitor CI as described in "CI/CD Monitoring."

**Exceptions where intermediate pushes are acceptable:**

- The user explicitly asks to push.
- A PR review is needed before continuing, push to get feedback.
- The branch needs to be shared with another developer.

**Batch CI fixes.** When CI fails with multiple issues, fix all of them locally before pushing. One push with all fixes, not one push per fix.

**Agent push prohibition.** Subagents must never push to remote. Only the main orchestrator pushes, once, at the end of all work. Agent prompts must explicitly state: "Do not push." If an agent needs to verify CI, the orchestrator handles the push and monitoring after all agent work is collected and verified locally.

## Rollback Strategy

If a change causes problems:

1. `git revert <commit>`, then push
2. Analyze what went wrong
3. Fix properly in new commit

**Never** force push or amend pushed commits.

## Protected Branches

Pushing straight to `main`, `master`, or `develop` is blocked. Use a feature branch and open a PR.

Solo repositories are the exception: a repository with no reviewers has no PR workflow to protect. List those in `solo-repos.txt`, one absolute path or fnmatch glob per line, and the block lifts for that repository only. The listing is machine-local and never committed, since it names directories on one workstation; copy [`solo-repos.example.txt`](../solo-repos.example.txt) to create it. A missing listing is an empty allowlist, so every protected branch stays protected. Add an entry the first time the repository comes up rather than setting `ALLOW_PROTECTED_BRANCH_PUSH=1` on every push; a bypass repeated per-command is a missing config entry.

Never add a repository with reviewers to that file.

## Migration Ordering

When a project uses sequential migrations, Prisma, Flyway, Knex, etc., migrations for the current task must always have the latest timestamps. Other team members may merge migrations while you work.

Before every commit, push, rebase, or PR:

1. List existing migrations: `ls <migrations_dir> | sort | tail -5`
2. If your migrations are not last, rename them with newer timestamps
3. Verify ordering again after rebase. Rebasing can interleave with newly merged migrations

## Migration Idempotency

Every migration must be safe to run more than once. Assume the migration might be applied to a database where the objects already exist.

- Use `IF NOT EXISTS` for `CREATE TABLE`, `CREATE INDEX`, `CREATE EXTENSION`
- Use `DO $$ IF NOT EXISTS ... END $$` for statements that lack native `IF NOT EXISTS` support (e.g., `CREATE MATERIALIZED VIEW` in PostgreSQL)
- Use `IF EXISTS` for `DROP` statements
- Never assume a clean slate. Another migration, manual intervention, or partial deploy might have created the object already

## CHANGELOG Writing

When a project has a CHANGELOG.md:

- Write for users, not contributors. Lead with what the user can now DO
- Internal refactors and contributor-facing changes go in a separate "Internal" section
- Each entry should make someone think "I want to try that"
- Start each entry with a present-tense verb naming what the user can now do: "Create", "Filter", "Export". Prefix fix entries with "Fixed:"
- Group by the sections in [`changelog.md`](changelog.md): What's New, Improvements, Fixes, Breaking Changes, Deprecated, Internal
- Never list commit hashes or PR numbers as the primary content

## Ignored Artifacts

Build output directories must never be committed:

- `dist/`, `build/`, `.next/`, `out/`, `coverage/`, `node_modules/`
- Verify these are in [`.gitignore`](../.gitignore) when setting up or reviewing a project

The repository's own ignore file must cover every ignorable path on its own. A machine-global ignore file, configured through `core.excludesFile`, does not travel with a clone, so a path protected only there is exposed in every other checkout and in CI. The gap is invisible during normal work because the local `git status` stays clean.

Audit the repository's coverage by disabling the global file for one command:

```bash
git -c core.excludesFile=/dev/null status --porcelain -uall
```

Every line it prints is either a file to commit or a pattern missing from that file. Runtime state, daemon and job directories, caches, and local session data belong to the second group. Run the audit before making a repository public, and when adding any tool that writes state into the working tree.

Machine-local configuration stays untracked when it names paths, hosts, or accounts that exist on one workstation. Commit a `<name>.example.<ext>` beside it carrying the format and placeholder entries, and point the documentation at the example rather than at the real file. The code that reads it must treat a missing file as the safe default: an empty allowlist, never an open one.

### Source Files an Ignore Rule Swallowed

The opposite failure: a file the build needs matches an ignore pattern, so `git add` skips it without a word and `git status` stays clean. The machine-global ignore file is the usual source, because its patterns were written for artifacts and match ordinary names. On this machine `*.patch` hid a pnpm patch and a vendored patch queue, and `*.log.*` hid a C++ header named `card_failure.log.h` under a `name.type.h` convention. Each time, a build or test run from the working tree passed, because the file was on disk, and the clean CI checkout failed.

Before pushing a change that adds files, list what ignore rules hold back in the source directories:

```bash
git status --porcelain --ignored -- src tests examples tools
```

Every `!!` line that is not build output or a cache is a missing file. `git check-ignore -v <path>` names the rule. Fix it with a rename when a convention allows one, or with a `!pattern` negation in the project's own ignore file, then confirm `git check-ignore -q <path>` exits 1.

Run the gates on a clone of the commit, never on a copy of the working tree: `S=$(mktemp -d) && trap 'rm -rf "$S"' EXIT && git clone -q . "$S/repo"`, then the build and tests there in the same command. A tar or rsync of the working tree carries the ignored file along and hides the gap.

## Enforcement

Enforced by: [`hooks/bulk-resolve-blocker.py`](../hooks/bulk-resolve-blocker.py).
Enforced by: [`hooks/conventional-commits.py`](../hooks/conventional-commits.py).
Enforced by: [`hooks/doc-sync-guard.py`](../hooks/doc-sync-guard.py).
Enforced by: [`hooks/force-push-during-review.py`](../hooks/force-push-during-review.py).
Enforced by: [`hooks/gh-run-watch-blocker.py`](../hooks/gh-run-watch-blocker.py).
Enforced by: [`hooks/gh-short-sha-guard.py`](../hooks/gh-short-sha-guard.py).
Enforced by: [`hooks/git-author-guard.py`](../hooks/git-author-guard.py).
Enforced by: [`hooks/large-file-blocker.py`](../hooks/large-file-blocker.py).
Enforced by: [`hooks/review-state-guard.py`](../hooks/review-state-guard.py).
Enforced by: [`hooks/staged-scope-guard.py`](../hooks/staged-scope-guard.py).
