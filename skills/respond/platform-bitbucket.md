# Bitbucket Platform Support

Reference for `/respond` when the detected platform is Bitbucket Cloud. The workflow is identical to GitHub. The API surface differs and Bitbucket lacks a first-party CLI, so all interactions go through `curl` or `bb`, a community CLI.

## Status

Bitbucket support is light. The lack of a first-party CLI means all interactions go through `curl`, and some workflow steps require manual confirmation. The skill detects Bitbucket, switches to REST mode, and surfaces the limitations to the user. Comment resolution is supported and is used the same way as on GitHub.

## Detection

| Remote URL pattern | Platform |
|--------------------|----------|
| `bitbucket.org`, `*.bitbucket.org`, `git@bitbucket.org:` | Bitbucket Cloud |
| Self-hosted Bitbucket Server (Data Center) | Out of scope for this skill |

## Authentication

Bitbucket Cloud uses app passwords or workspace access tokens. The skill expects either `BITBUCKET_TOKEN` or `BITBUCKET_APP_PASSWORD` plus `BITBUCKET_USERNAME` to be set in the environment.

App-password form:

```bash
curl -u "$BITBUCKET_USERNAME:$BITBUCKET_APP_PASSWORD" "https://api.bitbucket.org/2.0/..."
```

Token form, preferred for fine-grained scopes:

```bash
curl -H "Authorization: Bearer $BITBUCKET_TOKEN" "https://api.bitbucket.org/2.0/..."
```

The skill never invents credentials. If neither auth pair is present, it stops Phase 1 with an error pointing the user to `bitbucket.org/account/settings/app-passwords` or to the workspace token settings.

## REST API Surface

| Concern | Endpoint |
|---------|----------|
| Find PR for current branch | `GET /2.0/repositories/{workspace}/{repo}/pullrequests?q=source.branch.name="<branch>"` |
| Get PR detail | `GET /2.0/repositories/{workspace}/{repo}/pullrequests/{id}` |
| List all comments, inline and PR-level | `GET /2.0/repositories/{workspace}/{repo}/pullrequests/{id}/comments` |
| Get one comment | `GET /2.0/repositories/{workspace}/{repo}/pullrequests/{id}/comments/{cid}` |
| Reply to an inline comment | `POST /2.0/repositories/{workspace}/{repo}/pullrequests/{id}/comments` with `parent.id` set |
| PR-level comment | Banned. A POST without `parent.id` is never sent. See [`../../rules/pr-comment-discipline.md`](../../rules/pr-comment-discipline.md) |
| Resolve a comment | `POST /2.0/repositories/{workspace}/{repo}/pullrequests/{id}/comments/{cid}/resolve` |
| Unresolve a comment | `DELETE /2.0/repositories/{workspace}/{repo}/pullrequests/{id}/comments/{cid}/resolve` |
| List commit comments | `GET /2.0/repositories/{workspace}/{repo}/commit/{sha}/comments` |
| Re-request review | `PUT /2.0/repositories/{workspace}/{repo}/pullrequests/{id}` with the `reviewers` array |

## Phase 2 Fetch on Bitbucket

```bash
curl -s -u "$BITBUCKET_USERNAME:$BITBUCKET_APP_PASSWORD" \
  "https://api.bitbucket.org/2.0/repositories/<workspace>/<repo>/pullrequests/<id>/comments?pagelen=100" \
  > <scratchpad>/respond-fetch-<id>.json
```

The response paginates via `next` URL. The skill follows pagination and concatenates pages until exhausted.

The `/comments` endpoint returns both inline and PR-level comments. A comment with an `inline` object is inline; a comment without one is PR-level. Both are in scope for reading. Only an inline comment from a person is replied to; a PR-level comment is answered by the code change and closed with the resolve endpoint, which Bitbucket offers for both kinds.

Filter rules:

- Drop comments where `deleted == true`.
- Drop comments where `resolution` is non-null. Those are resolved.
- Drop comments where `pending == true`. Those are unpublished drafts, not yet visible to anyone else.
- Keep comments with no `inline` object. Their absence marks them as PR-level, not as handled.
- Group by `inline.path` and `inline.to` line to reconstruct thread structure. Bitbucket does not return explicit thread IDs; replies use `parent.id`.
- Apply the `--humans-only` filter by checking `user.account_id` against any known bot accounts in the workspace. Bitbucket does not surface a `type` field per user.

### AI Bot Detection on Bitbucket

Bitbucket has no convention like GitHub's `[bot]` suffix. The skill keeps two per-workspace lists of account UUIDs in `~/.config/respond/bitbucket-bots.json`: `bots` and `humans`. An author on `bots` is a bot and an author on `humans` is a person. Any other author, including every author when the file is absent, is classified `unknown`: the skill drafts no reply, lists the comment and the account to the user, and asks whether the account is a person or a bot before acting on it. The answer is added to the matching list.

## Resolve Concept

Bitbucket Cloud supports comment resolution. The comment object carries a `resolution` field, non-null once resolved, and the API exposes a resolve and unresolve pair on the same path.

Resolve:

```bash
curl -s -X POST -H "Authorization: Bearer $BITBUCKET_TOKEN" \
  "https://api.bitbucket.org/2.0/repositories/<workspace>/<repo>/pullrequests/<id>/comments/<cid>/resolve"
```

Unresolve:

```bash
curl -s -X DELETE -H "Authorization: Bearer $BITBUCKET_TOKEN" \
  "https://api.bitbucket.org/2.0/repositories/<workspace>/<repo>/pullrequests/<id>/comments/<cid>/resolve"
```

Resolution applies to both inline and PR-level comments, since both live on the same `/comments` endpoint. Bitbucket is the easiest of the three platforms here: every comment can be closed without publishing anything. Reply in a person's inline thread, resolve everything else.

Never delete the original comment. Deletion is not resolution and it destroys the review record.

## Phase 6 Step 5 Reply on Bitbucket

```bash
cat <<'PAYLOAD' > <scratchpad>/respond-reply-<comment-id>.json
{
  "content": {
    "raw": "<draft reply body, includes the fix SHA>"
  },
  "parent": { "id": <parent-comment-id> }
}
PAYLOAD

curl -s -u "$BITBUCKET_USERNAME:$BITBUCKET_APP_PASSWORD" \
  -X POST \
  -H "Content-Type: application/json" \
  --data @<scratchpad>/respond-reply-<comment-id>.json \
  "https://api.bitbucket.org/2.0/repositories/<workspace>/<repo>/pullrequests/<id>/comments"
```

## Phase 6 Step 7 Re-request Review on Bitbucket

```bash
cat <<'PAYLOAD' > <scratchpad>/respond-reviewers.json
{
  "reviewers": [
    { "uuid": "{<reviewer-uuid-1>}" },
    { "uuid": "{<reviewer-uuid-2>}" }
  ]
}
PAYLOAD

curl -s -u "$BITBUCKET_USERNAME:$BITBUCKET_APP_PASSWORD" \
  -X PUT \
  -H "Content-Type: application/json" \
  --data @<scratchpad>/respond-reviewers.json \
  "https://api.bitbucket.org/2.0/repositories/<workspace>/<repo>/pullrequests/<id>"
```

The `reviewers` array replaces the entire reviewer list. The skill fetches the current list, adds the requested users if missing, and PUTs the union.

## Differences from GitHub to Document in the Reply

| GitHub term | Bitbucket term |
|-------------|----------------|
| Pull Request | Pull Request |
| Review thread | Comment thread reconstructed from `parent.id` |
| Review comment | Inline comment, carries an `inline` object |
| Reply chain | Comments with `parent.id` |
| `resolve thread` | `POST .../comments/{cid}/resolve`, state in the `resolution` field |
| `re-request review` | PUT the PR with the reviewers array |
| `dismiss review` | No equivalent |

## Limitations vs GitHub

| Concern | Bitbucket limitation |
|---------|---------------------|
| Thread IDs | No explicit thread ID. Structure is reconstructed from `parent.id` |
| Bot detection | No `[bot]` suffix convention. Per-workspace allowlist required |
| Pending review batching | No native concept. Comments post one at a time |
| Suggestion blocks | Bitbucket renders fenced code blocks but has no native "apply suggestion" button |
| First-party CLI | None. The skill uses `curl` with the REST API |

## Recommendation

For projects where Bitbucket usage is regular, consider migrating PR review workflows to GitHub or GitLab if feasible. Bitbucket's review API is older, has no first-party CLI, and exposes no thread IDs or bot-account convention, which makes it the weakest of the three platforms for this kind of structured workflow. `/respond` supports Bitbucket but cannot deliver the same level of automation.
