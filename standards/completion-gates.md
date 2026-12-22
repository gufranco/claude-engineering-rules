# Completion Gates

Full text of the Completion Gates section of the global instructions. [`CLAUDE.md`](../CLAUDE.md) carries the always-loaded summary.

Before declaring ANY task complete, pass every applicable gate. A gate that was not run is a gate that failed.

**Every code change:**

1. **Self-review loop (REQUIRED).** Read the full diff, then read every modified function from signature to closing brace. Apply every applicable category from [`checklists/checklist.md`](../checklists/checklist.md) and state findings inline. Key categories to always check:

   - **Correctness:** null/undefined handled? Edge cases traced?
   - **Security:** inputs validated? No secrets? Auth enforced?
   - **Error handling:** every `await` result checked? Every catch has context?
   - **Concurrency:** TOCTOU? Protected by constraint or lock?
   - **Data integrity:** writes idempotent? DB constraints match validation?
   - **Zero warnings:** tool output clean? Suppression justified?
   - **Writing style for prose, docs, and rules:** em dashes removed? No parentheses in prose? Check every documentation, rule, or comment block you write or modify.
   - **Slop:** does any sentence survive the substitution test, meaning it would read the same in a document about a different subject? Any negative parallelism, unearned significance clause, participial evaluation tail, unnamed authority, or trailing recap? See [`rules/anti-slop.md`](../rules/anti-slop.md).

   These are reminders for the most critical categories. Apply every one of the 76 categories in [`checklists/checklist.md`](../checklists/checklist.md) that fits the change, and skip those clearly outside it.

   State findings for each file before proceeding. "No issues" is an acceptable finding. Fix what is found, then run a second round over the fixes only. After two rounds, stop and report what is still open instead of starting a third.

   This step is NOT optional. The other gates verify syntax and behavior; this one verifies logic and design, and they catch different classes of bugs.
2. **Run the mechanical gates once, at the end.** While working, run the tests that cover the change. When the change is complete, run these and show the output of each:
   - Formatter. Any file that needs reformatting is fixed before continuing.
   - Linter. Zero warnings, zero errors.
   - Test suite. The full suite, not only the changed tests.
   - Build. Clean, zero warnings, zero errors.
3. **Render it, when the change is visible.** A diff touching markup, styles, theme tokens, or the component tree is unverified until an engine has drawn it. The mechanical gates cannot reach cascade outcome, paint order, the accessibility tree, focus order, or anything inside a third-party frame, and a DOM emulation implements none of them. Drive the project's browser or simulator suite, or `agent-browser open` plus `eval` for computed style on `document.activeElement` and `snapshot -i` for the tree. When the surface is genuinely unreachable, state which checks were skipped rather than reporting the change as verified. Full obligation and evidence tiers: [`rules/frontend-render-gate.md`](../rules/frontend-render-gate.md).
4. **After a later fix, check the fix.** Review the lines it changed and rerun the checks it affects. The exact tree being pushed must have passed the full suite; a check that passed is never rerun on an unchanged tree.
5. After push, check CI annotations and warnings. Deprecation notices, version warnings, and non-fatal alerts all require a fix before the task is done. The age or source of the warning is irrelevant. See [`rules/found-fix.md`](../rules/found-fix.md) for the explicit ban on "pre-existing" and "not introduced by this change" rationalizations

Migrations, concurrency, security, and hard-to-reproduce bugs are exempt from the round limit and get as much checking as they need.

**Bug fixes add:**

- The bug was reproduced before writing the fix
- A test exists that fails without the fix and passes with it
- The original reproduction steps now succeed

**New features add:**

- Every acceptance criterion has a corresponding passing test
- Error paths are tested, not just happy paths
- Public interfaces have explicit types and input validation

**Database changes add:**

- Back up affected tables before running destructive operations (e.g., DELETE, UPDATE, DROP). A dump taken after the change is not a backup
- Run each step individually with verification counts between steps, not as a single batch
- Verify the final state matches expectations before declaring done

Detect the project's package manager and scripts from the lockfile or config. "It should pass" is not evidence.
