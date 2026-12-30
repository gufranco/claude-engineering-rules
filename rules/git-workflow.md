# Git Workflow

Conventional commits, a local quality gate before every commit and the full one before the push, one push per task, and CI watched until green with zero annotations.

- A commit records the whole index: it carries only the paths its own `git add` names, and `git show --stat HEAD` is read before pushing.
- Commit format `<type>(<scope>): <subject>`. Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`.
- Subject: imperative, lowercase start, no period, max 50 characters including type and scope. Drop the scope when it does not fit. Measure the length in a call before `git commit`, never by eye, and pass the subject to `-m` as a literal.
- Body wraps at 72 and explains what and why. Footer: `BREAKING CHANGE:`, `Fixes #123`. Optional trailers `Rejected: <alt> | <reason>`, `Constraint:`, `Risk:`.
- Never add AI attribution or `Co-authored-by` lines for any AI. Never write phase-N markers, plan or spec paths, or process narration.
- Branches: `<type>/<ticket-id>-<description>`.
- Before each commit: format, lint, type check, and the tests covering the change. Before the push: full test suite and build, once, on the exact tree being pushed. Show output.
- Commits on a throwaway `spike/*` branch that is never merged skip the test and coverage gate.
- Lint does not imply format: run `prettier --check` separately, over the whole project as CI does: `prettier --write .` then `prettier --check .`.
- Schema changes: push to dev and test DBs, `prisma generate`, full suite. Env var changes update `.env.example`, `.env.test`, CI, and Compose.
- Push once, at the end of the task, after all gates pass. Batch CI fixes into one push. Subagents never push.
- One task, one pull request per repository. A follow-up from the same delivery is cherry-picked onto the open pull request's branch, its title and body updated to name every tracker key; an extra pull request is closed without a comment.
- CI jobs run on the newest GA Ubuntu LTS label, never a `-latest` label; a job that needs macOS, such as a Homebrew tap, an Xcode build, or a macOS-only project, uses a pinned macOS label; `step-security/harden-runner` comes first; every action, `actions/*` included, on a full SHA with the version in a trailing comment; a `push` or `pull_request` workflow cancels superseded runs, and a release lives in its own workflow with `cancel-in-progress: false`; CI calls the local gate's Makefile targets.
- After push: cancel superseded runs, follow the latest to completion, fix every annotation and deprecation warning. Check `gh api rate_limit` before polling; poll a one-shot `gh run view <id>` at multi-minute intervals.
- If CI does not start, check `gh pr view --json mergeable,mergeableState`; `dirty` means conflicts.
- Run `actionlint`, `yamllint`, and `shellcheck` before committing CI files.
- Never hard-wrap PR, issue, or review-reply bodies. One line per paragraph; 72-column wrap applies only to commit bodies.
- PR description: What, How, Evidence as a before and after, with high-resolution `Before:` and `After:` screenshots attached for any visible change, Merge Danger naming a one-way or two-way door and the blast radius, Breaking changes. Identify the base branch from git; rebase a never-pushed branch before opening, and merge the base into a pushed one only on conflict.
- Never use `--delete-branch` on the first merge of a dual-base PR.
- Pushing to `main`, `master`, or `develop` is blocked. Solo repos listed in the machine-local `solo-repos.txt`, copied from [`solo-repos.example.txt`](../solo-repos.example.txt), are exempt. Never list a repo with reviewers.
- Before rebasing, and before believing any divergence or a push 403, run `git rev-parse --is-shallow-repository`; if `true`, `git fetch --unshallow`. Never trust `git merge-base` on a shallow clone.
- Never force push or amend pushed commits; roll back with `git revert`.
- A script that runs git passes the inherited environment, never one without `HOME`, and never pushes; every push is a plain Bash `git push`, so the identity guard checks each commit's author, committer and signature.
- Your migrations must carry the latest timestamps, rechecked after rebase, and be idempotent with `IF NOT EXISTS` and `IF EXISTS`.
- Never commit `dist/`, `build/`, `.next/`, `out/`, `coverage/`, `node_modules/`. Audit with `git -c core.excludesFile=/dev/null status --porcelain -uall`.
- Before pushing new files, list `git status --porcelain --ignored -- <source dirs>`; a source file marked `!!` was dropped by an ignore rule, often the global one. Rename it or add a negation, then gate on a `git clone` of the commit, never a copy of the working tree.

Full rule, examples, and rationale: [`standards/git-workflow.md`](../standards/git-workflow.md). Read it before writing a commit or PR, diagnosing CI, resolving conflicts, or writing a CHANGELOG.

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
Enforced by: [`hooks/workflow-guard.py`](../hooks/workflow-guard.py).
Enforced by: [`hooks/pr-comment-discipline.py`](../hooks/pr-comment-discipline.py).
Enforced by: [`hooks/dirty-tree-push-guard.py`](../hooks/dirty-tree-push-guard.py).
Enforced by: [`hooks/staged-scope-guard.py`](../hooks/staged-scope-guard.py).
