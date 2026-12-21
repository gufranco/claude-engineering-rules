# Agent Operating Limits

## Core Rule

Every limit placed on an agent run, a turn ceiling, a per-run change cap, a tool allowlist, a context injection, is a decision with a cost. State the measurement that set it, or state that none was taken. A number chosen because it sounded safe is a guess wearing the shape of a budget.

Two limits behave in opposite ways, and confusing them is the common failure:

| Kind | Behavior when hit | How to set it |
|---|---|---|
| Backstop | Aborts the run and returns nothing | Above the observed ceiling, with headroom |
| Budget | Degrades gracefully, returns partial work | At the point where marginal value stops |

A backstop set at a budget's value converts a slow run into a total loss. A budget set at a backstop's value never binds.

## Setting a Backstop

A turn ceiling, a timeout, and a hard iteration cap are backstops. Tripping one costs the entire run: the work is discarded, nothing is reported, and the cost already spent buys nothing.

The number therefore goes **above** the observed ceiling, never at the expected value.

```
Measurement: 68 turns observed as the maximum across 60 sampled runs.
Wasted turns from denied tool calls account for roughly 8 of those.
The denials are not fixed yet, so the uncorrected maximum of 68 still binds.
Ceiling set to 85, 25 percent headroom above 68.
After the denial fix lands, re-measure; a corrected maximum near 60 supports a ceiling near 75.
```

Four obligations:

- **Sample before setting.** A ceiling with no observed distribution behind it is arbitrary in both directions.
- **Subtract known waste.** A ceiling measured against runs that burned turns on denied calls is measuring the waste, not the work. Fix the waste, then re-measure.
- **Record the measurement beside the number.** The next person to tighten it needs the distribution, not the conclusion.
- **Budget for the wait, not only the work.** A ceiling sized against observed run time is consumed by anything that stalls before the work starts, such as a provider outage or a queue with no free runner. Either poll for the work to begin and start the count there, or size the ceiling to cover both.

## Setting a Cap

A per-run change cap is a budget. It bounds blast radius and keeps a run reviewable. Hitting it is a normal outcome, not a failure.

The rule that makes a cap work: **overflow is reported, never dropped.** Findings past the cap go into the run's output as a list for the next pass. A cap that silently truncates reads as "covered everything" when it did not, which is the failure named in [`verification.md`](verification.md) under "Partial Completion": never round up.

Caps worth setting on any long autonomous run:

| Cap | Why |
|---|---|
| Files changed per run | Bounds review surface, per [`surgical-edits.md`](../rules/surgical-edits.md) |
| Findings acted on per pass | Keeps a review round convergent, per [`ai-review-convergence.md`](../rules/ai-review-convergence.md) |
| Items serviced per run, oldest first | Makes progress deterministic and fair across runs |
| Iterations before declaring no progress | Prevents a loop that finds nothing from running forever |

## The Cost of a Denied Call

A tool call that is refused still costs a full turn. It consumes context, produces no result, and on a run with a turn ceiling it consumes budget that the actual work needed.

This makes some habits expensive in a way that is invisible without measuring:

- **Compound shell commands** where the harness allows one command per call. Each blocked attempt is a wasted turn, and retrying the same shape wastes another.
- **Reaching for a tool or skill that is not available in this context.** Repeated attempts cost a turn each and never succeed.
- **Unprojected API and query results.** A response returned whole is re-read on every subsequent turn for the rest of the run. Project to the fields actually needed at the point of the call, never after.
- **Reading a large reference set to find one fact.** See the anti-read discipline in [`../standards/agent-instruction-files.md`](agent-instruction-files.md).

When a call is denied, the correct response is to change the shape of the request, not to retry it. A denial repeated three times is a signal that the capability is absent, per the escalation rule in [`../CLAUDE.md`](../CLAUDE.md).

## The Unconditional Injection Tax

Context injected on every turn, through an always-firing prompt hook or an always-loaded instruction, is paid on every turn for the whole session. That is acceptable when it fires correctly. It is a compounding loss when it fires in a context its author did not anticipate.

The specific hazard: an unconditional injection that instructs the agent to reach for a capability that is unavailable in some contexts costs a denied turn in each of those contexts, forever, with no signal that it is happening.

Obligations for anything that injects unconditionally:

- **Prefer a condition.** A matcher, a path scope, or a keyword trigger turns a fixed tax into a targeted one.
- **State what happens where the injection is wrong.** If the answer is "a wasted turn", the injection needs a condition.
- **Never instruct toward a capability without confirming it exists in that context.** Naming a tool, skill, or command that may be absent converts the injection into a denial generator.
- **Audit periodically.** An injection added for a workflow that no longer exists is pure cost.

## Fail Closed

A verification tool that fails to run is a failed check, never a skipped one.

| Situation | Correct interpretation |
|---|---|
| A classifier exits non-zero | Treat every item as the most restrictive class |
| A capability or state file is missing | Treat every capability as not granted |
| A gate's output cannot be parsed | The gate did not pass |
| A check errored rather than reporting | The check failed |
| A permission state cannot be read | Assume the narrower permission |

The reason is asymmetry. Failing closed costs a false stop, which is visible and cheap to clear. Failing open costs an unverified change that looks verified, which is invisible and expensive.

Two mechanics that make fail-closed real rather than nominal:

- **Gate on the exit code, never on grepping output.** A `grep` for a success string matches inside an error message, inside a warning, and inside the tool's own help text. Substring matching makes a gate report false success, which is not gating.
- **Read the stream the tool actually writes to.** Diagnostics commonly go to `stderr`, so a pipeline that discards `stderr` reads an empty stream and the loop over it runs zero times while appearing to succeed. Confirm which stream carries the payload before depending on it.

## Identity Is An Operating Parameter

An agent acting through an account changes what its actions mean, not only who is credited.

- **Know which identity you post as** before commenting, reviewing, or resolving anything. Prior output from that identity is your own, and recognizing it is what lets you skip, supersede, or resolve correctly rather than duplicating.
- **An action can change a record's class.** Replying in a thread as a human-typed identity can convert an automated thread into a human one, changing which automation will touch it afterward. Check what class the target is in before acting on it.
- **Dismiss or supersede your own prior output** rather than stacking a new result beside a stale one. Two live verdicts from the same identity is an ambiguous state.
- **Generate a summary fresh each run.** Carrying findings forward from a previous run's summary accumulates issues that no longer exist.

Identity at the account level is governed by [`../standards/multi-account-cli.md`](multi-account-cli.md) and the git-author rule in [`git-workflow.md`](../rules/git-workflow.md). This section covers the layer above: what the identity makes an action mean.

### Another Session's Tree

Several Claude Code sessions run at once on this machine, and each records its working directory in `~/.claude/sessions/<pid>.json`. A session's Bash tool attributes every file that changes in its directory while one of its commands runs to that command, so a write from a second session appears in the first as a change it made, and the first may revert it or build on it as its own.

- Write only inside this session's own working tree.
- A change that belongs in another live session's directory is handed off: give the user a prompt to paste into that session, which adds the work to its queue. Never write there, and never route the write through Bash or another tool.
- When two sessions share one directory, the session that started first owns it, read from `startedAt` in each record; the later one hands off.

The handoff prompt carries everything the other session needs with no other context:

1. The directory and session it is for.
2. Each change as a numbered item, with the files it touches and the behavior or test it needs.
3. What already landed in that directory, listed for the other session to verify only.
4. The verification commands to run and show.
5. What the final reply must list, such as every file changed.

[`../hooks/foreign-session-guard.py`](../hooks/foreign-session-guard.py) denies a Write, Edit, MultiEdit or NotebookEdit that lands inside another live session's directory and tells the agent to write the handoff prompt instead. A session whose directory contains this session's own, such as one started in a workspace parent, is ignored, and the deepest matching session is named. A write inside the knowledge vault named by `SECOND_BRAIN_VAULT` always passes, because every session reads and writes it and its notes go through their own guard. Without the guard, a write landing in another session's directory shows up in that session as a change made by its own last command.

## A Sandbox Holds Copies, Never Links

A sandbox that reaches a real directory through a link is not a sandbox. A fake `HOME` that links `.dotfiles` to the real repository passes every write through: an installer that links `$HOME/.gnupg` to `$DOTFILES/gnupg`, then writes `$HOME/.gnupg/gpg-agent.conf`, replaces the real agent config with a link into the temp dir. When the temp dir is deleted, that link dangles, the real tool loses its settings, and nothing reports it: the file is ignored by git, so `git status` stays clean, and the sandbox run itself passes. Stubbing `brew`, `git`, `sudo` or `gpg` changes nothing, because `ln`, `mv`, `cp` and shell redirection still run.

1. Build the sandbox from copies. A repository goes in with `git clone`; anything else with `cp -R`. A worktree never goes in a sandbox, since worktrees live beside their repository per [`disk-hygiene.md`](disk-hygiene.md). Never `ln` a real repository or a path under the real home into a temp dir, and never hard-link a real file there, since a write through a hard link changes the real file.
2. Before running an installer, a migration, or any script that links, moves or deletes, list the sandbox's symlinks and fail if one resolves outside it. The line prints each escaping target and exits 1 when there is one:
   ```bash
   ! find "$S" -type l -exec realpath {} + | grep -v "^$(realpath "$S")/"
   ```
3. After the run, prove the real tree is unchanged. Touch a marker before the run, then list everything newer, ignored and untracked files included, and search for links into the temp dir:
   ```bash
   find "$REAL" -newer "$MARKER" -not -path '*/.git/*'
   find "$REAL" "$HOME" -maxdepth 3 -type l -lname "$S*"
   ```

[`../hooks/sandbox-link-guard.py`](../hooks/sandbox-link-guard.py) blocks an `ln`, symbolic or hard, whose link lands under `/tmp`, `/private/tmp` or `$TMPDIR` and whose source is under the real home or inside a git work tree. It expands variables assigned earlier in the same command, treats `$(mktemp ...)` as a temp dir, follows `cd`, and resolves a relative symlink source from the link's folder. A link between two temp paths, a link inside a dir the command just made with `mktemp`, and a stub pointing at a system binary pass.

[`../hooks/sandbox-link-audit.py`](../hooks/sandbox-link-audit.py) runs when a turn ends. It walks the session's repository, ignored files included, plus the entries of the home directory and of `~/.config` two levels deep, and blocks the stop once when a link there points into a temp dir, naming each one, so it is repaired while the temp dir still exists. A second stop only warns. The bypass for both is `SANDBOX_LINK_DISABLE=1`.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| A turn ceiling, timeout, or iteration cap with no recorded measurement | Arbitrary in both directions, and un-tightenable later |
| Setting a backstop at the expected value | Converts a slow run into a total loss |
| A cap that silently truncates its overflow | Reads as full coverage when it is partial |
| Retrying a denied call in the same shape | Each attempt costs a turn and none will succeed |
| Returning whole API or query responses when a projection exists | Re-read on every subsequent turn for the rest of the run |
| An unconditional injection naming a capability that may be absent | Generates a denied turn per run, silently, forever |
| Treating a check that errored as a check that was skipped | Fails open on the exact case most likely to hide a defect |
| Gating on a grep of output rather than on the exit code | Matches inside errors and help text, so the gate reports false success |
| Acting on a thread or record without knowing which identity you act as | The action can silently change what the record is |
| Linking a real repository or home path into a sandbox | Every write through the link lands in the real tree, and the link dangles once the temp dir is deleted |

## Interaction With Other Rules

[`verification.md`](../rules/verification.md) defines what evidence is. This rule defines the cost of gathering it and what to do when the gathering mechanism itself fails.

[`writing-precision.md`](../rules/writing-precision.md) section 7b requires every decision to carry its evidence. An operating limit is a decision, so it carries its measurement.

[`ai-review-convergence.md`](../rules/ai-review-convergence.md) bounds the review loop specifically; the per-pass cap here is the general form.

[`../standards/agent-instruction-files.md`](agent-instruction-files.md) covers anti-read directives and context routing, which are the largest lever on run cost.
