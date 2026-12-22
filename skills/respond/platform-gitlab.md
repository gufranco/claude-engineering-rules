# GitLab Platform Support

Reference for `/respond` when the detected platform is GitLab. The workflow is identical to GitHub. Only the API surface differs.

## Detection

Platform is detected from the remote URL during Phase 1.

| Remote URL pattern | Platform |
|--------------------|----------|
| `github.com`, `*.github.com`, `git@github.com:` | GitHub |
| `gitlab.com`, `*.gitlab.com`, `git@gitlab.com:`, self-hosted GitLab via remote URL | GitLab |

The skill switches the CLI tool and the API endpoints accordingly. Account safety follows [`../../standards/multi-account-cli.md`](../../standards/multi-account-cli.md). For GitLab, the equivalent of `GH_TOKEN` is `GITLAB_TOKEN`, set via `GITLAB_TOKEN=$(glab config get token --host gitlab.com)`.

## glab CLI Surface

| Concern | Command |
|---------|---------|
| Find MR for current branch | `glab mr view -F json`, then read `web_url`, `iid`, `state`, `source_branch`, `target_branch`, `author` |
| List discussions and notes | `glab api projects/:id/merge_requests/:iid/discussions` |
| Add an MR-level comment | Banned. See [`../../rules/pr-comment-discipline.md`](../../rules/pr-comment-discipline.md) |
| Reply to a discussion | `glab api projects/:id/merge_requests/:iid/discussions/<discussion_id>/notes -X POST --field body=...` |
| Resolve a discussion | `glab api projects/:id/merge_requests/:iid/discussions/<discussion_id> -X PUT --field resolved=true` |
| Unresolve a discussion | `glab api projects/:id/merge_requests/:iid/discussions/<discussion_id> -X PUT --field resolved=false` |
| Re-request review | `glab api projects/:id/merge_requests/:iid -X PUT --field reviewer_ids=...` |

GitLab does not need a GraphQL query for thread state. The REST endpoint returns `resolved` and `resolvable` on each discussion node, and the per-note `system: true` flag distinguishes bot-generated system notes from human comments.

## Phase 2 Fetch on GitLab

Replace the GraphQL block from SKILL.md Phase 2 with the REST equivalent.

```bash
PROJECT_PATH=$(printf '%s' '<group>/<project>' | python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.stdin.read(), safe=""))')
GITLAB_TOKEN=$(glab config get token --host <host>) glab api \
  "projects/$PROJECT_PATH/merge_requests/<iid>/discussions" \
  --paginate
```

Commit discussions live on a separate endpoint and are not returned by the MR discussions endpoint. Fetch them too when the MR has commit-level feedback:

```bash
GITLAB_TOKEN=$(glab config get token --host <host>) glab api \
  "projects/<encoded-project-path>/repository/commits/<sha>/discussions"
```

Filter rules:

- Drop discussions where every note has `resolved == true`.
- Drop discussions where every note has `system == true`. System notes are auto-generated activity entries, not review comments.
- **Never drop on `resolvable == false`.** That flag is true for system notes, which the rule above already drops, and it is equally true for individual notes, which are actionable MR-level comments posted on the overview page. Dropping on `resolvable` silently discards every top-level comment on the MR.
- Keep discussions where `individual_note == true`. These are standalone MR-level comments. They carry no `resolved` field, so any filter keyed on resolution state must treat their absence as unresolved, never as handled.
- Apply the `--humans-only` filter by checking each first note's `author.username` against the AI bot allowlist below.

### AI Bot Allowlist on GitLab

| Tool | Common login pattern |
|------|---------------------|
| GitLab Duo | `gitlab-duo` or the project's configured Duo username |
| CodeRabbit on GitLab | `coderabbit` or `coderabbitai` |
| Sourcery | `sourcery-bot` |
| Greptile | `greptile-app` |

Auxiliary bots: `ggshield-bot`, `gitlab-dependabot`, `gitlab-renovate`, `pipeline-bot`. Skip these in `/respond` by default.

## Phase 6 Step 5 Reply on GitLab

For inline replies in a discussion thread:

```bash
cat <<'PAYLOAD' > <scratchpad>/respond-reply-<discussion-id>.json
{
  "body": "<draft reply body, includes the fix SHA>"
}
PAYLOAD

GITLAB_TOKEN=$(glab config get token --host <host>) glab api \
  "projects/<encoded-project-path>/merge_requests/<iid>/discussions/<discussion-id>/notes" \
  -X POST \
  --input <scratchpad>/respond-reply-<discussion-id>.json
```

There is no MR-level reply. An individual note, a non-diff discussion opened by a bot, and a commit discussion are all answered by the code change and closed by resolving where the endpoint allows it. GitLab has no minimize action, so an individual note that cannot be resolved stays open and is reported as such.

## Phase 6 Step 6 Resolve on GitLab

```bash
GITLAB_TOKEN=$(glab config get token --host <host>) glab api \
  "projects/<encoded-project-path>/merge_requests/<iid>/discussions/<discussion-id>" \
  -X PUT \
  --field resolved=true
```

GitLab discussions support resolve and unresolve via the same endpoint with `resolved=false`. The `bulk-resolve-blocker.py` hook recognizes the GitLab pattern too: any loop iterating over discussion IDs with `resolved=true` in a `glab api ... -X PUT` is flagged.

## Phase 6 Step 7 Re-request Review on GitLab

GitLab uses `reviewer_ids` rather than reviewer usernames. The skill resolves usernames to IDs first.

```bash
# Step 1: resolve usernames to IDs
for user in alice bob; do
  GITLAB_TOKEN=$(glab config get token --host <host>) glab api "users?username=$user" | jq '.[0].id'
done

# Step 2: PUT the MR with the resolved IDs
GITLAB_TOKEN=$(glab config get token --host <host>) glab api \
  "projects/<encoded-project-path>/merge_requests/<iid>" \
  -X PUT \
  --field reviewer_ids[]=<id1> --field reviewer_ids[]=<id2>
```

The re-request is the whole signal, same convention as GitHub. What changed since the last round goes in the MR description.

## Differences from GitHub to Document in the Reply

| GitHub term | GitLab term |
|-------------|-------------|
| Pull Request | Merge Request |
| Review thread | Discussion |
| Review comment | Note |
| `outdated` flag | `resolvable` flag on the discussion, plus `position.line_range` change-tracking |
| `request review` | `set reviewers` via `reviewer_ids` |
| `dismiss review` | No exact equivalent; an Approval can be revoked via the API |

When `/respond` drafts a reply for a GitLab discussion, the reply text avoids GitHub-specific vocabulary like "PR" and uses "MR" when speaking to the reviewer. The intent taxonomy from Conventional Comments is identical across platforms.

## Resolved Concept on GitLab

GitLab distinguishes `resolvable` from `resolved`:

- `resolvable == true`: the discussion can be resolved or unresolved. True for both diff discussions and non-diff discussions on the MR overview.
- `resolvable == false`: the discussion has no resolve UI. This covers system notes AND individual notes, which are two very different things.
- `resolved == true`: the discussion is in the resolved state.

`resolvable` is not a scope filter. An individual note is `resolvable == false` because GitLab gives it no resolve button, not because it has been handled. Treating `resolvable == false` as out of scope discards every top-level MR comment, which is the GitLab form of the inline-only bug this workflow exists to prevent.

Scope is decided by `system`, not by `resolvable`:

| Note shape | `resolvable` | In scope |
|-----------|--------------|----------|
| Diff discussion, unresolved | true | Yes |
| Non-diff discussion on the overview, unresolved | true | Yes |
| Individual note, MR-level comment | false | Yes. Answered by the code change; it has no resolve button, so it stays open and is reported |
| System note, automated activity | false | No |

Non-diff discussions are resolvable on GitLab, contrary to a common assumption. Do not skip resolving them just because they carry no `position`.

## Project Path Encoding

GitLab API endpoints require the project path to be URL-encoded. The skill encodes the path once per invocation and reuses the encoded string. Example:

```bash
PROJECT_PATH=$(printf '%s' 'group/subgroup/project' | python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.stdin.read(), safe=""))')
```

Self-hosted GitLab instances need an explicit `--hostname` flag on every `glab` invocation. The skill detects the hostname from the remote URL during Phase 1.

## Limitations vs GitHub

| Concern | GitLab limitation |
|---------|------------------|
| Per-comment severity labels | Not native. The skill applies the Conventional Comments prefix in the body text instead |
| Pending review batching | GitLab does not have GitHub's "pending review" concept. The skill posts each reply as a discrete note |
| `dismiss review` | Approvals can be revoked but the API path differs per instance configuration. The skill never dismisses approvals |
| `re-request specific reviewer` | The `reviewer_ids` PUT replaces the entire reviewer list. The skill fetches the current list, adds the requested users if missing, and PUTs the union |
