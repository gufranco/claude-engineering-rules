# Disk Hygiene

Sessions create worktrees, clones, scratch files and test folders all day. Each one left behind is invisible to the owner until the disk fills, and nothing on the machine says what made it. This standard gives every kind of leftover one place and one deletion step, and names the hooks that enforce both.

## Worktrees

Every linked worktree sits beside the main working tree, named after it:

| Main repository | Worktree for branch `feat/login` |
|---|---|
| `~/work/shop` | `~/work/shop-feat-login` |
| `~/work/@ Team/api` | `~/work/@ Team/api-feat-login` |

The name is the branch, or the name Claude Code gives the worktree, with every character other than a letter, a digit, `_` or `-` replaced by `-`:

```bash
git worktree add -b fix/crash ../shop-fix-crash origin/main
```

The path is written literally, never built from `$(...)` or a variable, so the guard can check it before the command runs.

Never place a worktree under the repository, such as `.claude/worktrees`, `.work`, `.worktrees`, `build` or `docs`; under `~/.cache`; or under a temp folder or the session scratchpad. A worktree inside its repository is also refused when Claude Code resumes a session in it.

### Built-in worktrees

Claude Code creates worktrees for `claude --worktree`, the EnterWorktree tool and subagents started with `isolation: "worktree"`. The `WorktreeCreate` hook replaces its default `.claude/worktrees/<name>` location:

- Path: `<repo>/../<repo>-<name>`, where `<repo>` is the main working tree, also when the session runs inside another worktree.
- Branch: `worktree-<name>`, created with `--no-track`; an existing branch of that name is checked out instead.
- Base: the default branch of `origin`, fetched first, which matches the default `worktree.baseRef` of `fresh`. With `"baseRef": "head"`, the base is the current `HEAD`. A repository without `origin/HEAD` starts from `HEAD`.
- Setup: Claude Code skips its own setup when a create hook runs, so the hook links each folder in `worktree.symlinkDirectories` from the main working tree itself.
- Settings: `worktree` is read from `~/.claude/settings.json`, then the main working tree's `.claude/settings.json`, then its `.claude/settings.local.json`, each key overriding the one before.

The `WorktreeRemove` hook runs `git worktree remove`, then `git branch -d` on the worktree's branch, then `git worktree prune`. It never forces: a worktree with uncommitted changes is kept and the removal reports why, and `git branch -d` keeps a branch that holds unmerged commits.

### Removing a worktree

```bash
git worktree remove ../shop-feat-login
git branch -d feat/login
```

Deleting the folder with `rm -rf` leaves its metadata in the repository, listed as `prunable` by `git worktree list`. `git worktree prune` clears it; the temp sweeper runs that for the session's repository at every session start.

## Temp files and clones

| What | Where | Deleted by |
|---|---|---|
| Scratch files, logs, captures | The session scratchpad | The temp sweeper, 7 days after the session ends |
| A throwaway clone or build | `S=$(mktemp -d)`, or the scratchpad | `trap 'rm -rf "$S"' EXIT` in the same command |
| An external repository to read | `mktemp -d -t repo-analysis-XXXXXX` | `rm -rf` when the analysis ends; the sweeper after 3 days |
| A folder Docker mounts under Colima | `mktemp -d "$HOME/.cache/claude-tmp/<name>-XXXXXX"` | `trap` in the same command; the sweeper after 3 days |

Colima shares only the home directory with its VM, so a mount from `/tmp` or `$TMPDIR` arrives empty. Mountable temp folders therefore live in `$HOME/.cache/claude-tmp`, the one folder under the home directory the sweeper owns:

```bash
mkdir -p "$HOME/.cache/claude-tmp" && S=$(mktemp -d "$HOME/.cache/claude-tmp/build-XXXXXX") && trap 'rm -rf "$S"' EXIT && docker run --rm -v "$S":/out image
```

Never use `~/.cache`, the home directory or a project folder as scratch space. Other programs keep their own caches there, so nothing can tell a forgotten clone from a cache that is still in use.

macOS does not clean `$TMPDIR` on any schedule a session can rely on: folders from weeks earlier stay there. Delete what you create.

## Tests and scripts

A test that creates a temp folder removes it whether it passes or fails: `tmp_path` or `tempfile.TemporaryDirectory()` in pytest, `t.after()` or a `before` and `after` pair with `rm(..., { recursive: true, force: true })` in `node:test`, `trap` in shell. A suite run must leave the temp folder as it found it.

## The temp sweeper

[`hooks/temp-sweeper.py`](../hooks/temp-sweeper.py) runs at session start. It prunes worktree metadata for the session's repository every time, and at most once a day it starts a detached sweep that deletes:

| Entry | Age |
|---|---|
| `$TMPDIR/repo-analysis-XXXXXX` | 3 days |
| `$HOME/.cache/claude-tmp/*` | 3 days |
| `$TMPDIR/tmpXXXXXXXX`, Python's default temp name | 7 days |
| `/tmp/claude-<uid>/<project>/<session-id>`, a session's task output | 7 days |
| `/tmp/claude-<uid>/s/<id>`, a session scratchpad | 7 days |

Age is the newest modification time of the entry and of everything up to two levels below it. A live session's folders are never deleted: the sweep reads the live sessions from `~/.claude/sessions`, and their scratchpad ids from their transcripts. When a live session's scratchpad cannot be identified, the sweep skips every scratchpad that run.

The sweep writes what it removed and what it could not remove to `~/.claude/cache/temp-sweeper.log`. Set `TEMP_SWEEPER_DISABLE=1` to turn it off.

The sweeper never touches loose files in `/tmp`, other folders in `~/.cache`, or existing worktrees: other programs own files there, or the folder may hold uncommitted work.
