# Checklist

Single source of truth for what to verify. Shared by completion gates for self-review during implementation, `/review` for code review, and `/assessment` for architecture audit.

Each consumer applies the checklist differently:

- **Completion gates:** after writing code and before declaring done, read the full diff and run through every applicable category. Fix issues found, then check the fixes in one second round and report anything still open.
- **`/review`:** checks items against the **diff**. Issues become review comments with explanation, impact, and fix example.
- **`/assessment`:** checks items against the **full implementation**. Evaluates whether patterns are present, partial, or missing.

Not every category applies to every change. Skip categories clearly irrelevant to the scope. A CLI tool does not need caching. A single-service app does not need saga.

---

## Code Level

### 1. Correctness

- [ ] Every function does exactly what its name promises
- [ ] Traced logic with at least three inputs: normal case, edge case, invalid case
- [ ] No off-by-one errors in loops, slices, or array access
- [ ] Null, undefined, and empty values handled on every code path
- [ ] Boolean logic correct: no inverted conditions, missing negations, or wrong operator precedence
- [ ] Return values checked on every call that can fail
- [ ] No type coercion traps: strict equality, `===` where needed
- [ ] No unreachable code after early returns, throws, or breaks
- [ ] Switch statements have `break` and `default` where required
- [ ] Regex patterns correct, anchored, and safe from ReDoS
- [ ] Date/time handling timezone-aware with daylight saving edge cases considered
- [ ] Floating point comparisons use epsilon tolerance
- [ ] String handling encoding-safe with Unicode edge cases considered
- [ ] Recursive functions guaranteed to terminate with bounded stack depth

### 2. Security

- [ ] Full OWASP top 10 lens applied: injection, broken auth, sensitive data exposure, XXE, broken access control, misconfig, XSS, insecure deserialization, known vulnerable components, insufficient logging
- [ ] No secrets, tokens, or credentials in the diff
- [ ] Auth and authorization enforced on every new route. No IDOR
- [ ] Input validated and sanitized at every system boundary
- [ ] No sensitive data in responses, logs, or error messages
- [ ] No open redirects from user-controlled URLs
- [ ] No SSRF: server-side fetches validate destination against allowlist
- [ ] CSRF protection on state-changing endpoints

### 3. Error Handling

Error classification and typed error returns: [`standards/code-style.md`](../standards/code-style.md) covering Error Classification, Typed Error Returns. Retry parameters and HTTP status mapping: category 20.

- [ ] Every error path covered with context, not silently swallowed
- [ ] Error messages helpful for debugging without leaking internals
- [ ] Error propagation strategy consistent across modules
- [ ] No thrown exception that could crash a request handler unhandled
- [ ] Errors classified: transient, retry with backoff, permanent, fail immediately, or ambiguous such as retry with limit, or then fail
- [ ] Error handler self-protecting: logging failure inside handler falls back to stdout

### 4. Concurrency

- [ ] No shared mutable state without synchronization
- [ ] No missing `await` on async calls
- [ ] No fire-and-forget promises that should be awaited. If intentionally fire-and-forget, attach `.catch()` to prevent unhandled rejections
- [ ] No TOCTOU bugs: check-then-act sequences protected by database constraints, locks, or conditional writes
- [ ] No unhandled promise rejections
- [ ] Multi-command Redis operations use Lua scripts or `MULTI/EXEC`. Two sequential Redis commands (e.g., `INCRBY` then `EXPIRE`) are not atomic. See [`standards/redis.md`](../standards/redis.md)

#### Concurrent actor timeline (MANDATORY for write paths)

Do not check these items abstractly. For each write path, identify every actor that can trigger it and trace the interleaving.

- [ ] **All concurrent actors identified.** For every write path, list every source that can trigger it: user request, webhook delivery, webhook retry, cron job, queue consumer, another service. Two actors from the same source, two webhook deliveries with different timestamps count as distinct actors
- [ ] **Timeline drawn for 2+ concurrent actors.** Pick the two most likely concurrent actors and trace their execution step by step. At each step where one actor reads or writes shared state, ask: "what if the other actor just wrote to this same row/key/resource?" If any interleaving produces incorrect state, double bonus, orphaned token, lost update, the code needs a lock, transaction, or constraint
- [ ] **Every read-then-write in the same lock/transaction scope.** If a function reads a value, makes a decision, and writes based on that decision, the read and write must be inside the same transaction or protected by a row-level lock. An application-level check, `if exists, skip` without a database constraint or `FOR UPDATE` is a TOCTOU race
- [ ] **Multi-step mutations protected against interleaving.** If a function does void-then-create, delete-then-insert, or any sequence of writes that must happen together, verify a single actor cannot interleave between the steps. A per-entity mutex, Redis lock keyed on user ID or an interactive database transaction spanning all steps prevents interleaving
- [ ] **`Promise.all` with shared mutable state flagged.** Arrays, objects, or counters mutated from concurrent promises via `.push()`, `count++`, or property assignment are not safe. Use `Promise.allSettled` and classify results afterwards, or process sequentially when the item count is small
- [ ] **The guard is named, and it is a rung of the ladder.** For every write path, state which mechanism protects it: unique constraint, conditional write, row lock, version column, advisory lock, distributed lock with a fencing token, entity-keyed queue, or in-process mutex. "It is in a transaction" names a scope, not a guard. See [`standards/concurrency.md`](../standards/concurrency.md) Correctness Ladder
- [ ] **In-process coordination is not used in a scaled service.** A mutex, semaphore, or in-memory flag protects one process. With two replicas it protects half the traffic
- [ ] **Fan-out is bounded.** `Promise.all` over caller-supplied or query-supplied input has an explicit concurrency limit
- [ ] **Lock TTL exceeds the operation p99, and the caller timeout exceeds the lock TTL.** Inverted, the loser retries into a lock its own first attempt still holds. An expired lock without a fencing token checked at the write does not stop the stale writer
- [ ] **Raised isolation levels carry a retry loop.** Snapshot and serializable isolation raise serialization failures, `40001` in PostgreSQL, instead of blocking. Without the retry the error reaches the user

### 5. Data Integrity

- [ ] **Idempotent:** every write operation safe to execute twice with the same input. If not naturally idempotent, a guard prevents duplicate effects
- [ ] **Deduplicated:** natural dedup key identified with durable check-before-process. In-memory-only dedup is not acceptable
- [ ] **The dedup record and the business write share one transaction.** Committed separately, a crash between them either loses the work or repeats it. See [`standards/idempotency.md`](../standards/idempotency.md)
- [ ] **Atomic:** related writes wrapped in a transaction or conditional expression. No partial writes left to corrupt state
- [ ] Validation present at every system boundary, syntactic and semantic: positive amounts, valid date ranges, enum membership
- [ ] Database constraints match application-level validation: unique constraints, foreign keys, check constraints
- [ ] Async processors have DLQ, partial batch failure reporting, dedup by message ID, and monitoring

#### Schema verification (MANDATORY, do not skip)

- [ ] **Every application-level uniqueness check has a DB constraint.** For every `findFirst`/`findUnique` + `create` pattern, read the actual schema file, Prisma schema, migration SQL, or ORM model definition and verify a corresponding `@@unique`, `UNIQUE INDEX`, or `UNIQUE` constraint exists on the same columns. An application check without a DB constraint is a race condition. Never assume a constraint exists because the code checks for it
- [ ] **Every application-level NOT NULL check has a DB constraint.** If the code throws when a field is null, the column must be `NOT NULL` in the schema. An application check without a DB constraint allows corrupt data from other code paths such as migrations, manual SQL, or other services
- [ ] **Batch transactions use interactive mode for dependent writes.** `$transaction([...])`, batch array executes independent statements. If statement B depends on statement A succeeding (e.g., detach token then delete bonus), use `$transaction(async, tx => { ... })`, interactive so a failure in A prevents B from executing. Batch mode + dependent writes = partial corruption on failure

### 6. Algorithmic Performance

Data structure selection guide and anti-pattern catalog: [`standards/algorithmic-complexity.md`](../standards/algorithmic-complexity.md).

#### Complexity

- [ ] No O of n-squared or worse hidden in nested loops, repeated `.find()`, `.filter()` inside `.map()`
- [ ] No `.find()`, `.includes()`, or `.indexOf()` called inside a loop over another collection. Build a Map or Set first
- [ ] No string concatenation in loops. Collect in array, `.join()` at the end
- [ ] No `Array.shift()` in a while loop (O(n^2) from reindexing). Use a queue, pointer index, or reverse + pop
- [ ] No nested `.reduce()` with spread accumulator, which is O of n-squared from copying. Build the result in one pass with `Object.groupBy`, `Map.groupBy`, `Object.fromEntries`, or `new Map(entries)` instead of copying on every iteration
- [ ] No sorting when only min/max/k-th element is needed. Use a heap or selection algorithm
- [ ] No re-sorting after single insertions. Use binary search + insert or a sorted data structure
- [ ] Sorting only when necessary, using the right algorithm for the data size

#### Data structures

- [ ] Data structures match the dominant operation. See [`standards/algorithmic-complexity.md`](../standards/algorithmic-complexity.md) decision guide
- [ ] Set for membership checks, Map for key-value lookups. Not array scans
- [ ] Queue or deque for FIFO processing. Not array + `.shift()`
- [ ] Heap or priority queue for priority ordering. Not sorted array with re-sort

#### Resource management

- [ ] No unbounded data loaded into memory. Streams or pagination for large datasets
- [ ] No allocations inside hot loops such as object creation, string concatenation, or closures
- [ ] File handles, connections, and streams closed after use
- [ ] No synchronous I/O in async code paths
- [ ] No N+1 query patterns. Batch or join instead
- [ ] No blocking I/O in request handlers

#### Space complexity

- [ ] No unbounded caches. Every Map or object used as cache has a max size, TTL, or LRU eviction
- [ ] No closure leaks: closures in long-lived objects, event handlers, timers, singletons do not capture large scopes
- [ ] No event listener accumulation: listeners registered in loops or hot paths have cleanup
- [ ] Recursive functions have bounded depth or use iteration with explicit stack
- [ ] `.map()` / `.filter()` chains on large datasets use a single loop or generators to avoid intermediate array allocations

### 7. Frontend Performance

Skip if no frontend code changed. Full reference: [`standards/frontend.md`](../standards/frontend.md).

#### Rendering

- [ ] No unnecessary re-renders. Dependencies in `useEffect`/`useMemo`/`useCallback` correct
- [ ] Large lists virtualized, content-visibility or library when > 100 items
- [ ] No blocking operations on the main thread. CPU-intensive work offloaded to Web Workers
- [ ] Bundle size impact considered. No unnecessarily large dependencies added

#### Performance Budgets

- [ ] Total page weight < 1.5 MB
- [ ] JavaScript, compressed < 300 KB
- [ ] CSS, compressed < 100 KB
- [ ] Above-fold images < 500 KB total
- [ ] Fonts < 100 KB total. Self-hosted, not loaded from external CDNs

#### Core Web Vitals

- [ ] LCP under 2.0s, the budget below the 2.5s threshold. LCP element preloaded with `fetchpriority="high"` and `loading="eager"`. Critical CSS inlined, < 14 KB. No render-blocking JS in `<head>`
- [ ] INP under 150ms, the budget below the 200ms threshold. No tasks > 50ms on main thread. Event handlers complete in < 100ms. Heavy work deferred with `requestIdleCallback`. Visual feedback provided immediately on interaction
- [ ] CLS under 0.05, the budget below the 0.1 threshold. All images and videos have explicit `width`/`height` or `aspect-ratio`. Ads and embeds have `min-height` containers. Dynamic content inserted below viewport, not above. Fonts use `font-display: optional` or matched `size-adjust` metrics. Animations use `transform`/`opacity` only

#### Images

- [ ] Format selection: AVIF for photos, fallback WebP, then JPEG, PNG for transparency, SVG for icons and illustrations
- [ ] Responsive images use `<picture>` with multiple `srcset` breakpoints and `sizes` attribute
- [ ] Below-fold images use `loading="lazy"` and `decoding="async"`

#### Fonts

- [ ] `font-display: swap`, primary or `font-display: optional`. Non-critical
- [ ] Critical fonts preloaded: `<link rel="preload" href="font.woff2" as="font" type="font/woff2" crossorigin>`
- [ ] Variable fonts used when multiple weights are needed. One file instead of many

#### Third-Party Scripts

- [ ] Loaded with `async` or `defer`. No synchronous third-party scripts in critical path
- [ ] Non-essential scripts, analytics, chat widgets deferred until after interaction or DOMContentLoaded

#### SEO

Skip if the project is not a public-facing web application.

- [ ] Every page has a unique `<title>`, 50-60 chars with primary keyword near the beginning
- [ ] Every page has a unique `<meta name="description">`. 150-160 chars
- [ ] Single `<h1>` per page. Heading hierarchy follows logical order, no skipped levels
- [ ] Canonical URL set: `<link rel="canonical" href="...">`
- [ ] Images have descriptive `alt` text and keyword-relevant filenames
- [ ] Structured data, JSON-LD present for the content type such as Article, Product, FAQ, Organization, or BreadcrumbList
- [ ] `robots.txt` allows crawling of public pages, blocks `/admin/`, `/api/`, `/private/`
- [ ] XML sitemap exists, includes only canonical indexable URLs, submitted to Search Console

#### Accessibility (WCAG 2.2)

Full testing strategy: [`standards/accessibility-testing.md`](../standards/accessibility-testing.md). Design rules: [`standards/frontend.md`](../standards/frontend.md).

- [ ] All interactive targets meet the 44x44 CSS pixel minimum from [`rules/accessibility-defaults.md`](../rules/accessibility-defaults.md), 48x48 on Android, above the WCAG 2.5.8 floor of 24x24
- [ ] Focused element not entirely hidden by sticky headers, footers, or overlays, WCAG 2.4.11. `scroll-margin-top`/`scroll-margin-bottom` set to account for fixed bars
- [ ] Drag actions have single-pointer alternatives: buttons, inputs, or click-based interactions. WCAG 2.5.7
- [ ] Help mechanisms, contact, chat, FAQ appear in the same relative position across pages. WCAG 3.2.6
- [ ] Users not forced to re-enter information already provided in the same session. WCAG 3.3.7
- [ ] Login does not rely solely on cognitive function tests. Paste allowed in password fields. `autocomplete="current-password"` set. Alternative auth methods available. WCAG 3.3.8

### 8. Testing

Full testing philosophy, policies, and guidelines: [`standards/testing.md`](../standards/testing.md).

#### Coverage

- [ ] Every new function/method has tests
- [ ] Every code branch tested: success, each error case, each edge case
- [ ] Coverage at 100% on every changed and related file, with no exclusion directive or omit entry for hand-written code
- [ ] Tests never depend on the developer's machine: a test that creates a git repository sets its identity, a test that reads a dotfile points `HOME` at a temp directory, and each platform branch is covered on a platform CI runs
- [ ] No existing test file deleted to make the change pass; a deleted test names the removed behavior or the place the test moved
- [ ] Every user-facing entry point and requirement scenario has an end-to-end test
- [ ] Integration tests for database operations, not mocked unit tests

#### Test quality

- [ ] The only comments in a test are the three bare markers `Arrange`, `Act`, `Assert` in the language's comment syntax. Every other comment in a test is a defect. See [`standards/testing.md`](../standards/testing.md) Test Structure for the full policy
- [ ] Every test body is three blocks in the order Arrange, Act, Assert, each opened by its marker and separated by one blank line. Nothing follows a marker on its line
- [ ] Exactly one call to the unit under test per test, with its result bound to a name. Two calls means two behaviors and two tests
- [ ] No assertion inside the arrange block, no setup between the act and the assertions
- [ ] Expected-throw tests keep all three blocks: Act binds the pending promise or a thunk, or wraps the call in `pytest.raises`, and Assert checks the binding. Shared arrangement hoisted to `beforeEach` or a fixture leaves an Arrange block that binds what the act uses
- [ ] Test names describe behavior, not implementation. Prefer `"should reject expired token"` over `"test validateToken"`
- [ ] Assertions specific enough to catch regressions. Not just `toBeTruthy()` when a specific value matters
- [ ] No test-only backdoors in production code
- [ ] Tests independent: no shared mutable state between tests, no ordering dependency
- [ ] Tests verify the behavior they claim to test, not just that no error was thrown
- [ ] Negative tests present: invalid input, unauthorized access, missing resources
- [ ] Boundary value tests: empty arrays, zero, max int, empty string, null
- [ ] Test data uses fake data generator with deterministic seed. No hardcoded static values. See [`standards/testing.md`](../standards/testing.md) Test Data for the library table and seeding guidelines
- [ ] Contract tests at service boundaries: consumer expectations verified against provider responses
- [ ] Property-based tests for complex logic: invariants hold across randomized inputs, not just hand-picked examples
- [ ] Every new or modified write path has a concurrent-duplicate test: N parallel identical calls, N at 10 or more, asserting one effect and a defined outcome for the losers
- [ ] Every new or modified write path has a sequential-duplicate test: call twice, assert one effect and a replayed response. Restart the process between the calls when a dedup store is involved. See [`standards/testing.md`](../standards/testing.md) Write-Path Tests

#### Determinism

- [ ] No dependency on current time, unseeded random values, network calls, shared database state, execution order, timing delays, or file system state. See [`standards/testing.md`](../standards/testing.md) Deterministic Tests for the full flakiness table
- [ ] Each test owns its data: rows created in the test or `beforeEach`, never shared from `beforeAll`; identities from `randomUUID`, never from the seed; every read, delete, and update scoped to rows the test owns. See [`standards/testing.md`](../standards/testing.md) Data Ownership
- [ ] Code that reads or writes a whole table or a singleton row runs in a database of its own
- [ ] No retries, no fixed sleep waiting for a condition, no fake timers over `nextTick` or `setImmediate` while real I/O runs
- [ ] Each changed test passes alone, shuffled, twice on the same database, and beside its neighbours
- [ ] Snapshot tests strip non-deterministic values: timestamps, UUIDs, random tokens

#### Mock policy (STRICT, blocking issue)

See [`standards/testing.md`](../standards/testing.md) Mocks Policy for the full mock policy with rationale.

- [ ] Database, Redis, queues, and caches use real connections via docker-compose, with each test seeding and removing its own rows
- [ ] Own services and modules tested with real implementations, not mocks
- [ ] Only external third-party APIs, time, and randomness are mocked
- [ ] Any mock of internal infrastructure is a **blocking issue**

#### Snapshot policy

- [ ] Snapshots used only for serialized output, rendered component trees, or generated code. Not for business logic
- [ ] Snapshot updates reviewed in the diff, not blindly accepted
- [ ] Snapshots small and focused. No 500-line snapshots
- [ ] Non-deterministic values stripped or masked before comparing

#### Scenario planning and isolation

- [ ] Test scenario planning: each requirement mapped to test scenarios with P0/P1/P2 priority before implementation
- [ ] Test tagging for selective execution: `@unit`, `@integration`, `@e2e`, `@slow`, `@smoke`
- [ ] Test resource isolation: random ports, per-worker databases, OS temp directories, env var restore after each test
- [ ] Hidden effect tests for write operations: failed operations do not mutate data. Assert both the error AND that the database is unchanged
- [ ] Overdoing tests for targeted operations: control records remain untouched after operating on a different record

### 9. Code Quality and Design

- [ ] Functions under 30 lines. If not, decomposable
- [ ] Single responsibility: each function does one thing
- [ ] No code duplication. DRY respected without premature abstraction
- [ ] No magic numbers or hardcoded strings. Constants named and extracted
- [ ] No dead code, commented-out code, or leftover debug statements
- [ ] Dependencies flow inward. Business logic does not import framework-specific modules
- [ ] Composition over inheritance
- [ ] Side effects isolated and explicit
- [ ] No over-engineering: no unnecessary abstractions, factories, or patterns for a single use case
- [ ] No under-engineering: no inline SQL strings, no god functions, no 500-line files
- [ ] All loops and retries have explicit upper bounds
- [ ] No ignored return values. Every non-void result used or explicitly discarded with justification
- [ ] Preconditions asserted before irreversible operations and at trust boundaries
- [ ] Single export per file. One module, one responsibility, one export
- [ ] No module-level side effects: no I/O, network calls, global state mutations, or event listener registration at import time. Redis/database connections created at module scope are a common violation. If a module exports both pure functions and I/O functions, split or lazy-init
- [ ] Command-query separation: functions either change state or return data, never both
- [ ] No raw SQL when the project has an ORM or query builder
- [ ] Parse, don't validate: validation returns a typed value, not a boolean
- [ ] No deep nesting: max 3 levels of indentation. Guard clauses and early returns to flatten

### 10. Naming and Readability

- [ ] Variable names describe what the value IS, not how it was computed
- [ ] Function names describe what the function DOES, using verbs
- [ ] Boolean variables use `is`, `has`, `can`, `should` prefixes
- [ ] No single-letter variables outside of trivial loops such as `i`, or `j`
- [ ] No misleading names (e.g. `getUser` that also modifies state)
- [ ] Abbreviations avoided unless universally understood where `url`, `id`, `html` are fine; `usr`, `mgr`, `cfg` are not)
- [ ] File and module names consistent with the project's naming convention
- [ ] Code readable without comments. Every prose comment is a defect; the intent belongs in the name, the extracted function, or the type
- [ ] File ordering: main export first, then subcomponents, helpers, static content, types
- [ ] File naming follows domain convention: `name-of-content.type.ext`

### 11. Architecture and Patterns

- [ ] Change follows existing patterns in the codebase, except when existing patterns violate rules in `~/.claude/`. Rules always win over existing code style
- [ ] If a new pattern is introduced, it is justified and better than the existing one
- [ ] Coupling between modules appropriate. Changed code testable in isolation
- [ ] No circular dependencies introduced
- [ ] Configuration externalized. No environment-specific behavior hardcoded
- [ ] Decision reversibility considered: one-way doors, public API shape, database schema, data deletion get extra scrutiny
- [ ] Fan-out low: module depends only on abstractions it needs
- [ ] Law of Demeter: only call methods on direct dependencies, parameters, and objects you create
- [ ] Use-case functions for multi-step business flows: zero conditionals, zero loops, flat sequential calls to domain services
- [ ] No environment conditionals: never branch business logic on `NODE_ENV` or equivalent
- [ ] Domain exception boundary: domain logic throws domain-specific errors, not framework HTTP exceptions. Mapping happens at the boundary

### 12. Backward Compatibility

- [ ] Change does not break existing callers, consumers, or clients. Function signatures, API responses, event payloads, and configuration formats checked
- [ ] If a public function signature changed, all callers in the codebase are updated
- [ ] If an API response shape changed, frontend consumers and external integrations are updated
- [ ] If a database column was renamed, removed, or retyped, the migration follows the safe pattern such as add new, dual-write, migrate readers, or drop old
- [ ] If a message or event schema changed, existing consumers can still process old messages in flight
- [ ] If environment variables were renamed or removed, deployment configs, CI pipelines, and documentation are updated
- [ ] If a feature was removed, a deprecation path or migration guide exists

### 13. Dependencies

- [ ] New dependency justified. Could this be done with existing code or stdlib?
- [ ] Dependency actively maintained with recent commits and no known vulnerabilities
- [ ] Version pinned exactly in lockfile
- [ ] License compatible with the project such as no GPL in MIT projects, or no AGPL in SaaS without compliance
- [ ] Bundle size impact acceptable for frontend dependencies
- [ ] Dev dependencies correctly separated from production dependencies
- [ ] Transitive dependencies audited: no known vulnerabilities in the dependency tree
- [ ] No duplicate packages solving the same problem such as two HTTP clients, or two date libraries
- [ ] Type definitions available, native or via `@types/*`, for TypeScript projects
- [ ] License compatible with all project dependencies. No transitive GPL in MIT projects
- [ ] Bundle size delta measured for frontend dependencies. No single dependency adds more than 50KB gzipped without justification
- [ ] Installed with pnpm or uv against a committed `pnpm-lock.yaml` or `uv.lock`; no `package-lock.json`, `yarn.lock`, or bare `pip install` left in scripts, docs, or CI

### 14. Documentation

- [ ] README updated if setup, env vars, API, or architecture changed
- [ ] New env vars documented in `.env.example`
- [ ] Breaking changes documented with migration steps
- [ ] API documentation updated for new or changed endpoints, generated from decorators, types, or schemas rather than from doc comments
- [ ] Changelog entry added for user-facing changes
- [ ] Migration guide provided when upgrading dependencies with breaking changes
- [ ] Non-obvious decisions are recorded outside the code: an ADR, the PR description, or the commit body. Never an inline comment
- [ ] PR description explains what changed and why. Review mode only
- [ ] PR scope focused: one logical change, not a grab-bag of unrelated fixes. Review mode only
- [ ] Public API purpose and constraints are expressed in the types, not in JSDoc or doc comments
- [ ] No inline comments. Rationale for a non-obvious decision goes in the ADR, the PR description, or the commit body

### 15. Cross-File Consistency

Review the diff as a whole after per-file checks. Look for contradictions between files.

- [ ] Design assumptions consistent across files. No file assumes graceful degradation while another enforces a hard dependency on the same resource
- [ ] Module-level side effects traced. New imports do not trigger connections, env validation throws, or scheduled tasks that change startup behavior
- [ ] Configuration complete. Every new env var, dependency, or infrastructure requirement is also added to `.env.example`, Docker configs, CI pipelines, and documentation
- [ ] Contracts aligned across boundaries. Frontend sends data in the exact format backend expects: header names, field names, parameter types, and positions all match
- [ ] Error types flow correctly. Errors thrown in one module are caught and handled correctly by callers
- [ ] Symmetry maintained. Resources acquired are released on all paths. Features enabled can be disabled
- [ ] Shared types aligned. DTOs, enums, and interfaces used across module boundaries have a single definition, not copies
- [ ] Feature flag states consistent. If a flag guards behavior in one file, all related files respect the same flag
- [ ] Env var completeness. Every env var referenced in code exists in `.env.example`, Docker Compose, CI/CD, and Terraform with matching names
- [ ] Error type consistency. Domain error classes used across modules share a common base or discriminant, not ad-hoc strings
- [ ] Delivery path consistency. When the same data is served via REST, WebSocket, background job, or other paths, the business logic, pricing, permissions, formatting is identical across all paths. No path reimplements the calculation inline. See [`standards/code-style.md`](../standards/code-style.md) "Delivery Path Consistency"

### 16. Cascading Fix Analysis

For every issue found in all other categories, evaluate the downstream effects of the fix.

- [ ] Would the fix introduce a new dependency, env var, or startup requirement?
- [ ] Would the fix change a function signature or public interface, breaking callers not in this diff?
- [ ] Would the fix require coordinated changes in files not touched by this PR?
- [ ] Would the fix change error behavior that other code relies on?
- [ ] Would the fix need new tests that are not mentioned?

When any answer is yes, the fix must include a note about downstream effects. The goal: every issue and its cascading consequences are addressed in a single iteration.

### 17. Zero Warnings

Treat every warning as an error. A warning ignored today becomes a broken build after the next dependency update. Zero tolerance, no exceptions.

#### Strictness configuration

- [ ] Compiler, type checker, and linter configured at maximum strictness. See [`standards/code-style.md`](../standards/code-style.md) "Maximum Compiler and Checker Strictness" for per-language requirements
- [ ] No strictness flags intentionally disabled without a documented reason in the config file
- [ ] When joining an existing project with missing strictness flags, add them and fix resulting errors in the same PR

#### Tooling warnings

- [ ] Compiler and type checker output has zero warnings. `tsc`, `-Wall`, `mypy --strict`, `clippy`: all clean
- [ ] Linter output has zero warnings, not just zero errors. Warning-severity findings are findings
- [ ] Formatter reports zero changes needed. Run in check mode before committing
- [ ] Build output has zero warnings. Unused imports, implicit-any, deprecated API calls: all resolved
- [ ] Test runner output has zero warnings. Deprecation notices, experimental API notices, plugin compatibility warnings: all resolved
- [ ] CI pipeline output has zero non-fatal annotations. Deprecation notices, version warnings, action warnings: all resolved

#### Runtime warnings

- [ ] No `console.warn` calls from code under test or during development. If the code warns, either fix the cause or remove the warning if it is no longer relevant
- [ ] No framework or driver warnings during startup, test execution, or normal operation
- [ ] No deprecation warnings from dependencies used in the code being changed

#### Suppression policy

- [ ] No warning suppression without a documented justification. `// eslint-disable`, `@ts-ignore`, `#pragma warning disable`, `@SuppressWarnings`, `# type: ignore`: each carries the reason on the directive itself, in the trailing `-- reason` slot the tool provides
- [ ] Suppression justifications never say just "it works" or "not needed". State the specific reason
- [ ] When modifying a file with existing suppressions, verify each suppression is still necessary. Remove stale ones

#### Warning baseline

- [ ] Warning count in changed files is equal to or lower than before the change. Never increase it
- [ ] When modifying a file that already has warnings, fix the warnings in the code you touch. Existing warnings are not permission to add more
- [ ] After all tools run, scan the full output for: `warn`, `warning`, `deprecated`, `deprecation`, `notice`, `WARN`, `WARNING`. If any appear, the task is not done

---

## Architecture and Infrastructure

Only apply categories relevant to the system type. A CLI tool does not need caching. A single-service app does not need saga.

### 18. Idempotency and Deduplication

- [ ] Every write operation, API, event handler, database safe to execute twice with the same input?
- [ ] Guard mechanism identified per layer?
  - API: `Idempotency-Key` header with cached response
  - Event handler: dedup by message ID before processing
  - Database: upsert, `ON CONFLICT DO NOTHING`, or conditional expression
  - State machine: check current state before transitioning
- [ ] Natural deduplication key identified such as request ID, event ID, or user+action+date?
- [ ] Dedup state stored durably, database, not in-memory? Survives restarts?
- [ ] Dedup window, TTL exceeds maximum retry/redelivery time?
- [ ] POST endpoints that create resources support `Idempotency-Key` header?

#### Idempotency key trace-through (MANDATORY for webhooks, event handlers, and async processors)

Do not check these items by reading the code in isolation. Trace the key from source to storage to retry.

- [ ] **Key derivation traced.** What exact input produces the idempotency key? Write it down: `key = f of timestamp and body` or `key = header value`. If the key is derived from request metadata, timestamp, nonce, signature, it changes on every retry by the external system. This is a broken idempotency mechanism that only catches network-level duplicates, not application-level retries
- [ ] **Key stability across retries verified.** Simulate the external system retrying: does the retry produce the same key? If the external system re-signs with a new timestamp, the derived key changes. If the external system sends a stable idempotency header, verify the code uses it. If neither is guaranteed, the idempotency key must be derived from semantically stable fields, email + sorted promotion codes, user ID + action type + date not from transport metadata
- [ ] **Key-consumed-before-completion recovery verified.** If the idempotency key is stored in Redis/DB before the protected operation completes, trace what happens when the operation fails after key storage. Is the key deleted on transient failure so retries can proceed? Is the key preserved on permanent failure to prevent re-execution? If the external system retries with a different, transport-derived key, does the retry bypass the consumed key entirely?
- [ ] **Multi-step mutation atomicity verified.** If the idempotent operation has multiple steps, void old data, create new data, are all steps in a single transaction? If step 2 fails after step 1 succeeded, is the state recoverable? A consumed idempotency key + partially completed mutation = permanently corrupted state if retries are blocked
- [ ] **Concurrent delivery with different keys verified.** If two deliveries for the same logical event arrive with different idempotency keys, different timestamps, different request IDs, do they both pass the dedup check? If yes, is there a secondary guard, per-entity mutex, database constraint that prevents double-processing?

- [ ] **Concurrent same-key requests do not both execute.** The loser receives a 409 or waits for the winner's stored response. The claim is an insert against a primary key, never a read followed by an insert
- [ ] **A reused key with a different body is rejected.** The stored request fingerprint is compared, and a mismatch returns 422 rather than replaying a response for work that never ran
- [ ] **The stored record can reproduce the original response.** Status code and body, not only the resource ID
- [ ] **The TTL exceeds the caller's full retry window.** Payment webhooks commonly re-send for three days; a 24-hour window permits a duplicate on day two

Reference: [`standards/code-style.md`](../standards/code-style.md) covering Data Safety, [`standards/idempotency.md`](../standards/idempotency.md) covering key sourcing, fingerprints, storage, and replay, [`standards/resilience.md`](../standards/resilience.md) covering the overview

### 19. Atomicity and Transactions

- [ ] Related writes wrapped in a single transaction?
- [ ] Conditional writes used to prevent lost updates such as optimistic locking, or version field?
- [ ] Transaction scope kept short, with validation and I/O before, not inside?
- [ ] Explicit rollback on failure, not relying on implicit cleanup?
- [ ] NoSQL: `TransactWriteItems` or conditional expressions for multi-item atomicity?
- [ ] Conditional write failures classified: conflict, retry with fresh read vs duplicate, skip?
- [ ] Multi-step workflows handle partial failure with rollback or compensating actions?

Reference: [`standards/database.md`](../standards/database.md) covering Transactions and Atomic Writes, Conditional Writes

### 20. Error Classification and Retry

- [ ] Every `catch` classifies the error as transient or permanent?
- [ ] Transient errors, timeout, 429, 503, connection reset: logged as warn, retried with exponential backoff + jitter?
- [ ] Permanent errors, 400, 404, validation, auth: logged as error, failed immediately, never retried?
- [ ] Ambiguous errors, 500, unknown: retried up to 3 times, then treated as permanent?
- [ ] Classification propagated upstream so callers can make informed decisions?
- [ ] No bare catch blocks that log and rethrow without classification?
- [ ] Retry parameters explicit: base delay, 100-500ms, multiplier, 2x, jitter , 0 to 50 percent, max retries such as 3 sync, or 5 async?
- [ ] Max delay cap set, never exceeds 30s between retries?
- [ ] Total retry time fits within the caller's timeout budget?
- [ ] Caught errors include context: what operation failed, with what input, and why?
- [ ] Async errors handled? No unhandled promise rejections? No missing `await`?
- [ ] Error propagation consistent? Not mixing thrown exceptions with returned error codes in the same layer?
- [ ] HTTP status codes correct for each error type: 400, 401, 403, 404, 409, 422, or 500?
- [ ] Partial failure: if step 3 of 5 fails, are steps 1-2 rolled back or is the state consistent?
- [ ] Batch processing: individual item failures reported without aborting the batch?
- [ ] Errors in cleanup code, finally blocks, defer handled separately?

Reference: [`standards/code-style.md`](../standards/code-style.md) covering Error Classification, [`standards/resilience.md`](../standards/resilience.md) covering Error Classification, Retry Strategy

### 21. Caching

- [ ] Reads from slow or expensive sources: caching considered?
- [ ] Cache strategy chosen explicitly such as cache-aside, write-through, or read-through?
- [ ] Invalidation strategy explicit such as TTL, event-driven, or explicit on write?
- [ ] TTL set with jitter to prevent synchronized expiration?
- [ ] Popular keys protected from thundering herd such as lock-based recomputation, or stale-while-revalidate?
- [ ] Cache warming strategy for cold starts after deploy?
- [ ] Max memory limit set? Eviction policy chosen such as LRU, or LFU?
- [ ] Hit rate monitored?

Reference: [`standards/caching.md`](../standards/caching.md)

### 22. Consistency Model

- [ ] Consistency model chosen explicitly such as strong, eventual, read-your-writes, or causal?
- [ ] Weakest tolerable model used such as strong only for finance, auth, or inventory?
- [ ] Read-your-writes implemented where users mutate and immediately read their own data?
- [ ] Implementation of read-your-writes explicit such as read from primary after write, version token, or optimistic UI update?
- [ ] Eventual consistency communicated to consumers, not silently stale?

Reference: [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Consistency Models

### 23. Back Pressure and Load Management

- [ ] Every in-memory queue and channel has a max size?
- [ ] Behavior defined when queue is full such as reject, drop oldest, or block?
- [ ] Load shedding strategy: requests classified by priority, critical > important > deferrable?
- [ ] Overload responses use 503 with `Retry-After` header?
- [ ] Rate limiting on public endpoints?
- [ ] Plan for 10x traffic explicitly considered?

Reference: [`standards/resilience.md`](../standards/resilience.md) covering Back Pressure

### 24. Bulkhead Isolation

- [ ] Separate connection pool per external dependency?
- [ ] One slow dependency cannot exhaust the shared pool?
- [ ] Critical and non-critical workloads isolated such as separate processes, queues, or deployments?
- [ ] Per-tenant or per-priority queue isolation where applicable?

Reference: [`standards/resilience.md`](../standards/resilience.md) covering Bulkhead

### 25. Concurrency Control

- [ ] Fan-out operations bounded by semaphore or worker pool?
- [ ] No unbounded `Promise.all` over large arrays?
- [ ] Worker pool size configured, not left at defaults?
- [ ] Timeout set on each unit of work, stuck worker does not permanently reduce capacity?
- [ ] Queue depth, active workers, and rejection count instrumented?
- [ ] Shared mutable state protected by locks, mutexes, or atomic operations?
- [ ] No TOCTOU, time-of-check-to-time-of-use bugs? Check-then-act patterns use database constraints or CAS?
- [ ] Async operations awaited where the result matters? No fire-and-forget without error handler?
- [ ] No deadlock potential from acquiring multiple locks?

Reference: [`standards/resilience.md`](../standards/resilience.md) covering Concurrency Control

### 26. Saga and Cross-Service Coordination

- [ ] Multi-service transactions use the saga pattern, not distributed transactions or 2PC?
- [ ] Each saga step has an explicit compensating action?
- [ ] Compensating actions are idempotent?
- [ ] Saga state persisted durably, can resume after crash?
- [ ] Saga timeout defined, compensation triggered if exceeded?
- [ ] Database write + event publish uses outbox pattern, single transaction?
- [ ] Outbox delivery mechanism chosen such as polling, CDC, or log tailing?
- [ ] No dual writes, DB + message broker in separate operations?

Reference: [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Saga Pattern, Outbox Pattern

### 27. Event Ordering and Delivery Guarantees

- [ ] Delivery guarantee chosen explicitly such as at-most-once, at-least-once, or exactly-once?
- [ ] At-least-once delivery paired with idempotent consumers?
- [ ] Ordering scope chosen such as per-entity, global, causal, or none?
- [ ] Partition key set for per-entity ordering such as Kafka partition key, or SQS FIFO group ID?
- [ ] Out-of-order events handled such as version check, last-write-wins, or buffer and reorder?
- [ ] Consumers handle message redelivery without duplicate side effects?

Reference: [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Event Ordering and Delivery Guarantees

### 28. Distributed Locking

- [ ] Coordination required between instances such as scheduled jobs, leader election, or exclusive access?
- [ ] Lock implementation chosen, such as Redis, database advisory, ZooKeeper, or etcd?
- [ ] Lease expiry set so crashed holders release locks?
- [ ] Fencing tokens used to prevent stale writes after lease expiry?
- [ ] Every write includes the fencing token, storage rejects stale tokens?

Reference: [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Distributed Locking

### 29. Schema Evolution

- [ ] Events and messages include a `schemaVersion` field?
- [ ] All schema changes backward and forward compatible?
- [ ] No removed or renamed fields without migration plan?
- [ ] No changed field types, new field with new type added instead?
- [ ] Consumers handle at least current and previous schema version?

Reference: [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Schema Evolution

### 30. Immutability

- [ ] Functions do not mutate their arguments? Copy-in, copy-out?
- [ ] `const` by default, `let` only when reassignment needed?
- [ ] State transitions produce new state, never mutate previous?
- [ ] Derived values computed from state via selectors, not cached as mutable fields?
- [ ] Audit-sensitive data append-only such as versioned rows, or not in-place updates?
- [ ] Events stored as immutable facts in event-driven systems?

Reference: [`standards/code-style.md`](../standards/code-style.md) covering Immutability

### 31. Query Optimization

- [ ] No `SELECT *`, only needed columns fetched?
- [ ] No N+1 queries? Eager loading or joins used?
- [ ] Pagination on all list endpoints (default + max page size)?
- [ ] Indexes on WHERE, JOIN, ORDER BY columns?
- [ ] Filtering at database level, not in application code?
- [ ] Aggregation at database level, not fetching rows and aggregating in app?
- [ ] Time-range queries: timezone-aware? Not assuming UTC alignment for daily buckets?
- [ ] Time-range boundaries computed at query time from user's local timezone?
- [ ] NoSQL key design distributes writes evenly? No hot partitions?
- [ ] Connection pooling configured? No connection leak, opening without closing?
- [ ] Query plans reviewed with EXPLAIN for new or changed queries? No full table scans on large tables?
- [ ] Write amplification understood? Indexes add write cost proportional to their count.
- [ ] Read replicas used for read-heavy queries that tolerate slight staleness?

Reference: [`standards/database.md`](../standards/database.md) covering Query Optimization, Time-Range Queries

### 32. Observability

- [ ] Structured JSON logging with required fields such as level, message, timestamp, requestId, or service?
- [ ] Log levels correct such as error for failures, warn for handled-but-unexpected, or info for business events?
- [ ] Correlation ID, requestId propagated across all service calls via `X-Request-Id` header?
- [ ] No sensitive data logged, passwords, tokens, PII? Redaction patterns applied?
- [ ] No logging inside tight loops?
- [ ] Health check endpoints present: liveness, process alive, no deps + readiness, all deps reachable with latency?
- [ ] Metrics for request rate, error rate, latency at p50, p95, and p99, and saturation?
- [ ] Metric labels low-cardinality such as never user IDs, request IDs, or timestamps?
- [ ] Distributed tracing: W3C Trace Context headers, spans for inbound/outbound calls, DB queries, and queue ops?
- [ ] Alerts on symptoms, not causes? Tied to SLO violations? Runbook links on every alert?
- [ ] SLIs defined, availability, latency, error rate? SLOs set based on measured data, not guesses?
- [ ] Error budget tracked? Reliability prioritized over features when budget is spent?
- [ ] Every alert has a runbook with: what it means, how to diagnose, how to mitigate, and who to escalate to?
- [ ] Distributed debugging path documented? Given a requestId, can an engineer trace the full request across services?
- [ ] On-call handoff includes: known fragile areas, recent incidents, pending deployments, and alert context?
- [ ] Business metrics instrumented? Conversion rates, feature adoption, funnel drop-off tracked alongside technical metrics.
- [ ] A/B test observability? Experiment assignment logged, metrics split by variant, statistical significance tracked.
- [ ] Incident severity classification defined? SEV1-SEV4 with response time expectations and escalation paths.
- [ ] Communication protocol during incidents? Status page updates, stakeholder notifications, war room coordination.
- [ ] Blameless postmortem conducted within 48h of SEV1/SEV2? Timeline, root cause, contributing factors, action items with owners.

Reference: [`standards/observability.md`](../standards/observability.md)

### 33. Security and Access Control

#### Injection and input handling
- [ ] SQL injection: all queries parameterized or using ORM? No string concatenation in queries?
- [ ] XSS: all user input escaped before rendering? Framework auto-escaping not bypassed?
- [ ] Command injection: no user input passed to `exec`, `spawn`, or shell commands without sanitization?
- [ ] Path traversal: no user input used in file paths without validation? `../` sequences blocked?
- [ ] SSRF: no user-controlled URLs fetched without allowlist validation?
- [ ] Header injection: no user input in HTTP headers without sanitization?
- [ ] Template injection: no user input in template strings evaluated server-side?
- [ ] Input sanitization at all system boundaries such as user input, or external APIs?

#### Authentication and authorization
- [ ] Passwords hashed with bcrypt or argon2, never MD5 or SHA?
- [ ] Rate limiting on auth endpoints such as login, register, or password reset?
- [ ] Token expiration configured? Refresh token rotation?
- [ ] Tokens validated for expiration, signature, and audience?
- [ ] Session management: tokens rotated after auth state changes? Proper invalidation on logout?
- [ ] CSRF protection on state-changing endpoints such as SameSite cookies, CSRF tokens, or origin validation?
- [ ] Access control: default deny? Permissions explicitly granted, never explicitly denied?
- [ ] Per-resource authorization checked, not just per-role, IDOR prevention?
- [ ] Authorization logic centralized, not scattered across controllers?

#### Data protection
- [ ] Encryption in transit: TLS 1.2+ on all external connections?
- [ ] Encryption at rest for sensitive data, platform-managed keys?
- [ ] Constant-time comparison for secrets, no timing side-channel?
- [ ] No secrets, API keys, tokens, or credentials in code, comments, or config files?
- [ ] No sensitive data in logs, error messages, or stack traces?
- [ ] No PII leaked through API responses beyond what the caller needs?
- [ ] Error messages generic in production, no internal paths or query details?
- [ ] CORS configured correctly? Not using `*` with credentials?

#### Cryptography
- [ ] No custom crypto implementations? Using well-known libraries?
- [ ] No weak algorithms such as MD5, SHA1 for security purposes, or DES?
- [ ] Random values generated with cryptographically secure source?

#### Data privacy
- [ ] Data minimization: only collecting what's needed?
- [ ] Retention policy defined per data type? Automated deletion after retention period?
- [ ] Right to erasure: path to delete all of a user's personal data on request?
- [ ] Audit logging for sensitive actions such as login, password change, role change, record deletion, or PII access?

#### Supply chain
- [ ] Dependencies locked with exact versions? Lockfile committed? Audit in CI?

#### Webhook and external callback handlers
- [ ] Signing secrets validated at application startup with a loud failure, crash or block the route, not silently read at request time. A missing or empty secret that silently rejects all deliveries is a silent outage
- [ ] Timestamp validation rejects future timestamps, not just old ones. `Math.abs(now - timestamp)` allows pre-signed requests with future timestamps. Use directional check: `now - timestamp` must be >= 0 and <= window
- [ ] Signature comparison uses constant-time function, `timingSafeEqual`, `hmac.compare`. Length check before `timingSafeEqual` is acceptable only when the expected length is fixed and publicly known (e.g., HMAC-SHA256 always produces 64 hex chars)
- [ ] Input canonicalization applied before processing. Emails lowercased and trimmed. Promotion codes normalized. Case-sensitive database lookups with non-canonical input produce false negatives
- [ ] Rate limiting on webhook endpoints. An attacker with a compromised signing secret can generate valid requests at high volume. Without rate limiting, they can exhaust Redis memory, long TTL idempotency keys, DB connection pool, or downstream API quotas
- [ ] Webhook path exemptions from auth middleware use exact match or prefix match. Trailing slashes, query strings, and encoded path segments must not bypass the exemption such as fail closed is acceptable, or fail open is not
- [ ] Per-entity mutex for multi-step mutations triggered by external events. When a webhook voids old data and creates new data for the same user, a per-user lock, Redis lock keyed on user ID spanning the entire sequence prevents concurrent deliveries from interleaving
- [ ] Response codes designed for the external system's retry behavior. Return 200 for known non-errors, user not found, already processed to prevent unnecessary retries. Return 5xx only for genuinely transient failures. Document which conditions return which codes

#### Infrastructure security
- [ ] IAM follows least privilege? Service accounts scoped per service, no shared credentials across services.
- [ ] Secrets managed through a vault, HashiCorp Vault, AWS Secrets Manager, GCP Secret Manager? Rotated automatically on schedule.
- [ ] Network segmentation enforced? Services only reachable from expected sources. No flat network where everything can talk to everything.
- [ ] Zero trust applied? No implicit trust based on network location. Every request authenticated and authorized regardless of origin.
- [ ] Certificate management automated? TLS certificates rotated before expiry. No manual cert renewal in production.

Reference: [`standards/security.md`](../standards/security.md), [`standards/infrastructure.md`](../standards/infrastructure.md) covering Networking and Service Discovery

### 34. API Contract Design

- [ ] Resources are plural nouns, actions use HTTP methods, max 2 levels of nesting?
- [ ] Status codes correct: 201 for creates with Location header, 204 for no-content, 409 for conflicts, 422 for validation?
- [ ] Error response shape consistent: machine-readable code, human message, requestId, optional field details?
- [ ] No stack traces or internal paths exposed in production error responses?
- [ ] Request/response shapes consistent with existing endpoints?
- [ ] Pagination on all list endpoints? Strategy chosen such as cursor-based default, or offset-based for random access?
- [ ] Default and maximum page size set?
- [ ] Filtering and sorting on list endpoints?
- [ ] Versioning strategy: URL path (`/v1/...`), at most two major versions active?
- [ ] Deprecation lifecycle: `Deprecation` and `Sunset` headers, monitoring, documented migration path?
- [ ] Rate limiting headers on every response, `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`?
- [ ] `Retry-After` header on 429 responses?
- [ ] POST endpoints that create resources support `Idempotency-Key` header?
- [ ] Bulk operations return per-item results with individual status codes?
- [ ] ISO 8601 dates, UTC timestamps, `Content-Type` header set?
- [ ] Collections wrapped in `data` field? Consistent response envelope?
- [ ] Response includes only necessary data? No over-fetching?

Reference: [`standards/api-design.md`](../standards/api-design.md)

### 35. External Dependency Resilience

- [ ] Explicit timeout on every external call such as connect + read for HTTP, statement for DB, or visibility for queues?
- [ ] No reliance on framework defaults such as often 30-60s, or too generous?
- [ ] Circuit breakers for services that may be degraded such as closed, open, or half-open?
- [ ] Circuit breaker trips on sustained failure, not a single error?
- [ ] Connection pooling: separate pool per external dependency?
- [ ] Pool size based on expected concurrency, not defaults or guesses?
- [ ] Idle timeout configured to reclaim unused connections?
- [ ] For serverless: connection proxy, RDS Proxy, PgBouncer to prevent exhaustion from cold starts?
- [ ] Graceful degradation: fallback behavior defined when a dependency is unavailable?
- [ ] Non-critical Redis reads wrapped in try/catch with safe default? A price enhancement, view counter, or recommendation score must not crash the critical path if Redis is down. See [`standards/redis.md`](../standards/redis.md) "Non-Critical Redis Fallback"
- [ ] Health check readiness endpoint reflects dependency status?

Reference: [`standards/resilience.md`](../standards/resilience.md) covering Circuit Breakers, Timeouts, [`standards/database.md`](../standards/database.md) covering Connection Management, [`standards/redis.md`](../standards/redis.md) covering Non-Critical Redis Fallback

### 36. Async Processing Resilience

- [ ] Dead letter queue configured on every queue and event source mapping?
- [ ] `maxReceiveCount` set based on retry policy, typically 3-5?
- [ ] Partial batch failures reported: return individual failure IDs so successful messages are not redelivered?
- [ ] DLQ depth monitored with alerts? Messages in DLQ mean data is not being processed.
- [ ] Reprocessing path built: DLQ messages can be replayed after root cause fix?
- [ ] Consumer processes each item independently? One failure does not abort the batch?
- [ ] Per-item success/failure tracked and reported?
- [ ] State consistent after partial failure, compensating actions or rollback?
- [ ] Background jobs have execution timeout with cleanup?
- [ ] Message visibility timeout aligned with expected processing time?

Reference: [`standards/resilience.md`](../standards/resilience.md) covering Dead Letter Queues, Partial Failure, Timeouts

### 37. Deployment Readiness

- [ ] Backward compatibility: old and new versions coexist during rollout via rolling update, blue/green, or canary?
- [ ] Database migrations run before deployment? Old code works with new schema?
- [ ] Safe migration patterns used: nullable columns first, no renames or type changes in one step?
- [ ] Liveness probe: returns 200 if process is running, no dependency checks?
- [ ] Readiness probe: returns 200 only when all critical dependencies are reachable?
- [ ] Graceful shutdown: stop accepting new requests, finish in-flight within timeout, then exit?
- [ ] Feature flags for user-facing behavior changes that need gradual rollout?
- [ ] Rollback plan: can revert deployment without data loss or manual intervention?
- [ ] No hardcoded config: all environment-specific values from env vars or config service?
- [ ] Canary promotion criteria defined? Metrics checked before widening rollout such as error rate, latency, or business KPIs?
- [ ] Rollback tested, not just planned? The rollback path has been exercised at least once?
- [ ] Deployment frequency sustainable? Can the team ship this change independently without coordinating with other teams?

Reference: [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Zero-Downtime Deployments, [`standards/database.md`](../standards/database.md) covering Safe Migrations

### 38. Graceful Degradation

- [ ] Each external dependency has a defined fallback UX when unavailable?
- [ ] Core user flows work without non-critical dependencies such as recommendations, analytics, or notifications?
- [ ] Fallback responses identified per dependency: cached data, default values, or reduced functionality?
- [ ] Degraded state communicated to the user? No silent failures that look like empty data.
- [ ] Degraded paths tested? Chaos testing or dependency kill switches exercised?
- [ ] Blast radius analyzed? A single dependency failure does not cascade to unrelated features.
- [ ] Timeout-based degradation: if a dependency is slow but not down, the system switches to fallback before the user notices?
- [ ] RTO, Recovery Time Objective and RPO, Recovery Point Objective defined per service? How fast must it recover, and how much data loss is tolerable?
- [ ] Backup strategy validated? Backups tested with actual restore, not just "backups run nightly."
- [ ] Cross-region failover plan exists for critical services? Traffic can shift to a secondary region if the primary is unavailable.
- [ ] Chaos engineering practiced? Failure injection tested in non-production or controlled production environments.
- [ ] Game days scheduled? Team exercises simulating outages to validate runbooks, monitoring, and incident response.

Reference: [`standards/resilience.md`](../standards/resilience.md) covering Circuit Breakers, Timeouts

### 39. Data Modeling

- [ ] Aggregate boundaries defined? Each aggregate is the unit of consistency and transactional integrity.
- [ ] Entity vs value object distinction clear? Entities have identity, value objects are compared by attributes.
- [ ] Normalization level chosen deliberately? 3NF for write-heavy, denormalized for read-heavy, with documented trade-offs.
- [ ] Relationship ownership explicit? One side owns the FK, the other side queries through it.
- [ ] Domain events identified? State transitions that other parts of the system need to react to.
- [ ] Natural keys vs surrogate keys: chosen per table with justification? Natural keys where stable, surrogate where not.
- [ ] Schema designed for access patterns, not just data structure? Indexes, partitions, and key design serve the queries.
- [ ] Enums and status fields use explicit string values, not magic integers? Readable in raw queries and logs.
- [ ] Bounded contexts identified? Each context has its own model of shared concepts, no single "God object" used everywhere.
- [ ] Anti-corruption layer at context boundaries? Translation between external models and internal domain models happens at the edge, not throughout the codebase.
- [ ] Ubiquitous language consistent? The same term means the same thing in code, database, API, and conversation. No synonyms for the same concept.

Reference: [`standards/database.md`](../standards/database.md) covering Access Pattern Design, Schema Rules

### 40. Capacity Planning

- [ ] Storage growth rate estimated? Data volume projected for 1 year, 3 years.
- [ ] Read/write ratio understood? Informs caching strategy, replica topology, and index design.
- [ ] Bottleneck identified? CPU-bound, memory-bound, I/O-bound, or network-bound under expected load.
- [ ] Horizontal scaling path exists? No single-instance assumptions baked into the design, local file storage, in-memory state, sticky sessions.
- [ ] Hot spots identified? Uneven distribution of load across partitions, shards, or instances.
- [ ] Data retention and archival strategy defined? Old data moved to cold storage or deleted on schedule.
- [ ] Connection and thread pool limits sized for expected concurrency, with headroom for spikes?
- [ ] Cost of the current design at 10x scale estimated? No surprise bills from unbounded resources.
- [ ] Auto-scaling validated under load? Scale-up and scale-down behavior tested, not just configured.
- [ ] Storage IOPS and throughput sized for peak? Capacity and performance under concurrent access.

Reference: [`standards/database.md`](../standards/database.md) covering Connection Management, NoSQL Key Design, [`standards/resilience.md`](../standards/resilience.md) covering Back Pressure, [`standards/infrastructure.md`](../standards/infrastructure.md) covering Cloud Architecture

### 41. Testability

- [ ] Dependencies injected, not instantiated inline? Every external dependency replaceable in tests without mocking frameworks.
- [ ] Pure functions extracted from I/O? Business logic testable without databases, networks, or file systems.
- [ ] Functional core, imperative shell? Core domain logic is pure and tested exhaustively, I/O is thin and tested via integration.
- [ ] Contract tests at service boundaries? Consumer-driven contracts verify that provider changes do not break consumers.
- [ ] Load test coverage for critical paths? Performance regressions caught before production, not after.
- [ ] Feature flags testable? Both sides of every flag exercised in tests.
- [ ] Test data builders or factories used? No brittle test setup with hardcoded object literals duplicated across tests.
- [ ] Time and randomness injectable? Tests do not depend on the current clock or random output.

Reference: [`standards/testing.md`](../standards/testing.md) covering Philosophy, Mocks Policy, [`standards/code-style.md`](../standards/code-style.md) covering Immutability

### 42. Cost Awareness

- [ ] Query cost understood? Expensive queries identified and optimized or cached.
- [ ] Compute right-sized? Instance types, Lambda memory, and container resources match actual usage, not guesses.
- [ ] Storage tiers used appropriately? Hot data on fast storage, cold data on archive, S3 IA, Glacier, equivalent.
- [ ] Batch vs real-time chosen deliberately? Real-time processing only when the use case requires it.
- [ ] Egress costs considered? Cross-region and cross-AZ traffic minimized. CDN for static assets.
- [ ] Cache ROI positive? The cost of the cache infrastructure is less than the cost of hitting the origin.
- [ ] Unused resources cleaned up? No orphaned volumes, snapshots, or idle load balancers accumulating charges.
- [ ] Cost alerts configured? Budget thresholds with notifications before spending spirals.

Reference: [`standards/caching.md`](../standards/caching.md) covering When to Cache, [`standards/database.md`](../standards/database.md) covering Query Optimization

### 43. Multi-Tenancy

- [ ] Tenant data isolation enforced? Row-level, shared DB, tenant_id column, schema-level, tenant per schema, or instance-level, tenant per DB?
- [ ] Every query scoped to the tenant? No accidental cross-tenant data leakage through missing WHERE clauses or cache key collisions?
- [ ] Noisy neighbor prevention? One tenant's heavy usage cannot degrade performance for others, per-tenant rate limits, queue isolation, connection limits.
- [ ] Per-tenant resource limits defined? Storage quotas, API rate limits, concurrent connection caps.
- [ ] Tenant context propagated across service boundaries? Every downstream call carries the tenant identifier.
- [ ] Tenant-aware caching? Cache keys include tenant ID. Invalidation scoped to the affected tenant.
- [ ] Tenant onboarding and offboarding automated? Provisioning and deprovisioning do not require manual steps or code changes.
- [ ] Tenant-specific configuration supported? Feature flags, plan limits, and custom settings per tenant without code deploys.

Reference: [`standards/security.md`](../standards/security.md) covering Access Control, [`standards/database.md`](../standards/database.md) covering Access Pattern Design

### 44. Migration Strategy

- [ ] Migration approach chosen? Strangler fig, gradual replacement, parallel run, old + new simultaneously, or big bang, with rollback plan?
- [ ] Feature parity validated? Automated comparison between old and new system outputs for the same inputs.
- [ ] Data migration plan defined? Backfill strategy, data transformation, validation checksums, rollback path for data.
- [ ] Dark launching used for high-risk migrations? New path runs in shadow mode, results compared but not served to users.
- [ ] Cutover criteria explicit? What metrics must hold for the migration to be considered complete?
- [ ] Rollback during migration possible? Can traffic be routed back to the old system at any point without data loss?
- [ ] Migration progress observable? Percentage of traffic or data migrated, error rates on old vs new, latency comparison.
- [ ] Old system decommission planned? Timeline for shutting down the previous implementation after migration completes.

Reference: [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Zero-Downtime Deployments, [`standards/database.md`](../standards/database.md) covering Safe Migrations

### 45. Infrastructure as Code

- [ ] All infrastructure defined in code, Terraform, Pulumi, CloudFormation? No manually provisioned resources?
- [ ] Provisioning idempotent? Running the same code twice produces the same infrastructure with no orphaned resources.
- [ ] State managed remotely with locking? No local state files for shared infrastructure.
- [ ] State isolation: separate state per environment and per service? One blast radius per state file.
- [ ] Immutable infrastructure: dependencies baked into images, instances replaced not patched?
- [ ] Environment parity: dev, staging, production from the same templates with environment-specific variables?
- [ ] Drift detection automated? Scheduled `plan` runs alert on manual changes to infrastructure.
- [ ] Modules versioned and pinned? No unintentional module updates during apply.
- [ ] Secrets not stored in IaC state or templates? Sensitive values from a vault or secrets manager.
- [ ] Plan reviewed before apply? No blind applies in production.

Reference: [`standards/infrastructure.md`](../standards/infrastructure.md) covering Infrastructure as Code

### 46. Networking and Service Discovery

- [ ] Service discovery mechanism chosen? DNS-based, client-side, server-side LB, or service mesh?
- [ ] Load balancing algorithm appropriate? Round-robin for stateless, least-connections for variable duration, consistent hashing for stateful.
- [ ] DNS TTL configured for failover requirements? Low enough for fast failover, not so low it hammers DNS.
- [ ] mTLS between services? Service-to-service traffic encrypted, not relying on network trust.
- [ ] Network policies / security groups follow least privilege? Default deny, explicit allow only for required traffic.
- [ ] VPC / subnet design isolates tiers? Public, private, and data subnets. Databases never in public subnets.
- [ ] CDN configured for static assets and cacheable responses? Cache invalidation strategy defined.
- [ ] Ingress and egress controls defined? Known set of external endpoints. Unexpected egress investigated.

Reference: [`standards/infrastructure.md`](../standards/infrastructure.md) covering Networking and Service Discovery

### 47. Container Orchestration

- [ ] Resource requests and limits set on every container? Requests based on actual usage, limits with headroom for peaks.
- [ ] Horizontal pod autoscaling configured? Metric, CPU, custom chosen, min/max replicas set, cooldown tuned.
- [ ] Pod disruption budgets defined? Minimum available during voluntary disruptions, node drain, upgrade.
- [ ] Anti-affinity spreads replicas across nodes and availability zones? No single-point-of-failure co-location.
- [ ] Rolling update strategy tuned? maxUnavailable and maxSurge set for zero-downtime deploys.
- [ ] Health probes configured correctly? Liveness, restart on hang, readiness, remove from LB on unready, startup, slow-starting apps.
- [ ] Graceful shutdown: preStop hook, terminationGracePeriodSeconds long enough to drain connections?
- [ ] Resource quotas and limit ranges per namespace? One team cannot consume the entire cluster.
- [ ] Sidecar pattern used for cross-cutting concerns such as mesh proxy, log collector, or secrets injector?

Reference: [`standards/infrastructure.md`](../standards/infrastructure.md) covering Container Orchestration

### 48. CI/CD Pipeline Design

- [ ] Pipeline stages ordered by feedback speed? Lint and static analysis first, deploy last.
- [ ] Artifact built once and promoted through environments? No rebuilding for production.
- [ ] Artifacts tagged with git SHA? No `latest` as a deployment strategy.
- [ ] Artifacts signed and verified before deployment?
- [ ] Environment promotion strategy explicit? Push-based, GitOps, or manual promotion?
- [ ] Progressive delivery configured? Canary with auto-promote/rollback based on metrics, feature flags, or dark launching.
- [ ] Pipeline security: secrets injected at runtime, not in repo or build logs? Least-privilege credentials per stage.
- [ ] DORA metrics tracked? Deployment frequency, lead time, change failure rate, MTTR.
- [ ] Rollback automated or one-click? Not a multi-step manual process.
- [ ] Every job runs on the newest GA Ubuntu LTS label? No macOS runner and no `-latest` label.
- [ ] `step-security/harden-runner` is the first step of every job?
- [ ] `actions/*` and `github/*` pinned to a version tag, every third-party action to a full commit SHA with the version in a trailing comment?
- [ ] Every `push` or `pull_request` workflow has a top-level `concurrency` group with `cancel-in-progress: true`?
- [ ] CI calls the same Makefile or package-script targets as the local gate, and the local gate ran from a fresh clone of the commit with locked installs?

Reference: [`standards/infrastructure.md`](../standards/infrastructure.md) covering CI/CD Pipeline Design

### 49. Cloud Architecture

- [ ] Multi-region strategy chosen? Single, active-passive, or active-active? Trade-offs, cost, complexity, RTO understood.
- [ ] Blast radius contained at infrastructure level? Account/project isolation per environment and workload class.
- [ ] AZ-independent? Losing one availability zone does not degrade service. Resources spread across 2+ AZs.
- [ ] Cell-based architecture where appropriate? Independent cells by geography, customer segment, or shard.
- [ ] Service quotas known and monitored? Hitting a cloud provider limit in production is an outage.
- [ ] Auto-scaling validated? Scale-up and scale-down tested under load. Predictive scaling for known patterns.
- [ ] DDoS mitigation: WAF, rate limiting at edge, cloud-native shield on public load balancers?
- [ ] Data residency requirements met? Storage and processing regions comply with regulations, GDPR, LGPD.
- [ ] Cost allocation tags on all resources? Environment, team, service, cost center.
- [ ] Reserved capacity or savings plans for stable workloads? Spot/preemptible for fault-tolerant jobs.

Reference: [`standards/infrastructure.md`](../standards/infrastructure.md) covering Cloud Architecture

### 50. Clean Room Verification

Applies when any external project, codebase, article, or third-party source was consulted during planning or implementation, when the work rebuilds a vendor's API or protocol, or when it handles a ROM, BIOS, firmware, or other artifact the project does not own. If none applies, state that explicitly and skip this category.

Full process and similarity thresholds: [`standards/clean-room.md`](../standards/clean-room.md), sections Verification Checklist and Similarity Thresholds.

#### Structural independence (section A)

- [ ] File and module organization differs from the source
- [ ] Functions split and grouped differently from the source
- [ ] Class/module hierarchy independently designed
- [ ] Data flow and transformation sequence differs from the source
- [ ] Public interfaces, routes, exports, method signatures independently designed

#### Naming independence (section B)

- [ ] No variable or constant names copied from the source
- [ ] Function and method names independently chosen such as standard names like `get`, `set`, or `parse` exempt
- [ ] Type, interface, class, and enum names independently chosen
- [ ] File names independently chosen such as conventional names like `index.ts`, or `main.go` exempt
- [ ] Error messages, log messages, and user-facing text are original
- [ ] No comments copied or closely paraphrased from the source

#### Logic independence (section C)

- [ ] Algorithms expressed independently, even when the abstract algorithm is the same
- [ ] Control flow, branching, guards, loops differs from the source
- [ ] Error types, messages, and recovery strategies independently designed
- [ ] Edge cases handled based on own analysis, not copied from the source
- [ ] Validation logic derived from requirements, not copied
- [ ] State shape, transitions, and storage independently designed

#### Configuration and infrastructure independence (section D)

- [ ] Configuration files use own structure and key names
- [ ] Database schema, table names, column names, relationships independently designed
- [ ] Tests verify the same requirements but are structured independently

#### License and legal compliance (section E)

- [ ] Source license permits learning from it. No restriction on derivative works for ideas
- [ ] No copyleft contamination: if source is GPL/AGPL, implementation is structurally independent
- [ ] No patented algorithms reproduced such as check source README, LICENSE, or PATENTS files
- [ ] Source was publicly available, not accessed through NDA or restricted channel
- [ ] No function, class, or block of 4+ lines copied from the source
- [ ] A source with no licence file was used for facts only

#### Contract and observation (section H, compatibility mode)

- [ ] Every vendor account, trial, or developer edition used as a test oracle passed the contract and terms gate: restricting clauses quoted with agreement version and date, owner's risk acceptance recorded
- [ ] Observation touched only accounts the owner holds
- [ ] Observation notes hold no verbatim messages, credentials, tenant identifiers, or personal data
- [ ] Observer and implementer were separate sessions, or the policy says otherwise and no public text claims separation
- [ ] Every exact vendor message in code has a decision-log entry naming the client that compares it; text a person reads is original

#### Source records and distribution (section I)

- [ ] Every source consulted is recorded with its licence, what was taken, and how it was confirmed
- [ ] Contract operations and imported fixtures carry provenance that a test verifies
- [ ] No artifact image, partial dump, listing, or binary patch is tracked or released
- [ ] No tracked file or commit names where to obtain an artifact or a patch
- [ ] Every copied file keeps its notices and has a NOTICE entry

#### Names and public claims (section J)

- [ ] Marks appear only to describe compatibility, with the owner named and non-affiliation stated
- [ ] No vendor logo, artwork, template, or stylesheet is in the repository
- [ ] Every public statement about the process matches each covered project's policy
- [ ] No tracked file or commit message frames the work as unauthorized copying or defeating a protection

#### Remediation process (when a check fails)

A failing check does not mean delete the work. The functionality is correct; only the expression is too close to the source:

1. Identify the specific similarity: which names, structures, or patterns match
2. Redesign that specific aspect independently: different names, different decomposition, different data flow
3. Rewrite preserving the same functionality but with independent expression
4. Re-run the failing check to confirm it passes

Reference: [`standards/clean-room.md`](../standards/clean-room.md)

### 51. Deployment Verification

Apply after merging and deploying. Verify the deployed code works in production. Reference: `/deploy` skill.

- [ ] Health endpoint returns 200 after deployment
- [ ] Key user flows verified in production such as login, core feature, or checkout
- [ ] Error rate compared against pre-deploy baseline, no increase
- [ ] No new console errors or warnings in browser
- [ ] Performance metrics, response time, LCP within acceptable range vs baseline
- [ ] Rollback plan documented and verified such as revert commit identified, or rollback command ready
- [ ] Deployment logs clean, no warnings or deprecation notices
- [ ] Database migrations applied successfully. If applicable

### 52. Design Quality

Apply to frontend changes. Reference: `/review design` subcommand, [`standards/frontend.md`](../standards/frontend.md), [`standards/browser-testing.md`](../standards/browser-testing.md).

- [ ] Typography hierarchy consistent: max 3-4 distinct sizes per page, clear visual weight progression
- [ ] Color palette uses semantic tokens from the design system, no hardcoded hex values
- [ ] All color combinations pass WCAG AA contrast such as 4.5:1 normal text, or 3:1 large text
- [ ] Spacing follows the project's grid system, 4px or 8px scale, no arbitrary pixel values
- [ ] Every interactive element has visible focus state. 3:1 contrast minimum
- [ ] All async operations have loading states
- [ ] Empty states designed with guidance, not blank screens
- [ ] Error states are informative and actionable, not generic "Something went wrong"
- [ ] Component renders correctly at mobile, tablet, and desktop breakpoints
- [ ] Touch targets at least 44x44px on mobile viewports
- [ ] No AI-pattern defaults accepted without intentional customization such as generic fonts, stock layouts, or placeholder gradients

### 53. LLM Trust Boundary

Apply when code processes, stores, or acts on LLM-generated output. Reference: [`standards/code-style.md`](../standards/code-style.md) LLM Output Trust Boundary section.

- [ ] LLM-generated values validated for format and shape before database write
- [ ] LLM output sanitized before vector database insertion to prevent stored prompt injection
- [ ] LLM-generated URLs validated against allowlist before server-side fetch to prevent SSRF
- [ ] Tool output shape verified against expected schema before acting on results
- [ ] No raw LLM output stored in user-visible fields without sanitization
- [ ] Prompts listing tools match what is actually wired up, no stale references
- [ ] Word or token limits stated in prompts are consistent across all references

### 54. Performance Budget

Apply to frontend changes and API endpoints. Reference: [`standards/frontend.md`](../standards/frontend.md) Core Web Vitals section, [`standards/performance-budgets.md`](../standards/performance-budgets.md).

- [ ] LCP under 2.0s, INP under 150ms, CLS under 0.05
- [ ] JavaScript bundle under 300KB compressed
- [ ] All images, videos, and iframes have explicit `width` and `height` attributes
- [ ] LCP image has `fetchpriority="high"`
- [ ] No layout shifts from elements without dimensions
- [ ] No synchronous DOM manipulation in event handlers
- [ ] API endpoint latency within defined p95 target

### 55. Zero-Downtime Deployment

Apply to database migrations and deployment changes. Reference: [`standards/database.md`](../standards/database.md) Expand-Contract section, [`standards/zero-downtime-deployments.md`](../standards/zero-downtime-deployments.md).

- [ ] Database migrations use expand-contract pattern, never combining both in one deploy
- [ ] Schema changes are backward-compatible with the previous application version
- [ ] Canary verification performed after deployment
- [ ] Rollback plan documented with specific commands
- [ ] Progressive delivery uses feature flags for gradual rollout

### 56. Supply Chain Security

Apply when adding or updating dependencies. Reference: [`standards/security.md`](../standards/security.md) Supply Chain Security section.

- [ ] SBOM generated on CI build in SPDX or CycloneDX format
- [ ] Build artifacts signed for provenance verification
- [ ] Lockfile committed with integrity checking enabled
- [ ] `pnpm install --frozen-lockfile` and `uv sync --locked` used in CI, never npm, pip, or an unlocked install
- [ ] Package names double-checked for typosquatting
- [ ] Scoped registries configured for private packages to prevent dependency confusion
- [ ] SLSA compliance level documented for the service

### 57. Event-Driven Architecture

Apply when implementing message-based or event-driven systems. Reference: [`standards/message-queues.md`](../standards/message-queues.md), [`standards/distributed-systems.md`](../standards/distributed-systems.md) covering Outbox Pattern, Event Ordering and Delivery Guarantees.

- [ ] All event handlers are idempotent with deduplication by event ID
- [ ] Event schemas versioned with backward-compatible handlers
- [ ] Partition keys use aggregate or entity IDs for ordering guarantees
- [ ] Failed events routed to dead-letter queues, never silently dropped
- [ ] Consumer lag monitored with alerts when exceeding threshold
- [ ] Outbox pattern used for transactional event publishing

### 58. Licensing and SPDX Compliance

Apply when creating or modifying source files. Reference: [`standards/licensing.md`](../standards/licensing.md).

**File Headers:**
- [ ] Every new source file has `SPDX-FileCopyrightText` and `SPDX-License-Identifier` on the first comment lines
- [ ] Modified files that lack the header receive one in the same commit
- [ ] SPDX identifier matches the project's root LICENSE file
- [ ] `SPDX-FileCopyrightText` format used, not bare `Copyright (c)`
- [ ] C headers and assembly use `/* */` block comments, not `//`
- [ ] Shebang scripts place the SPDX header on line 2, not line 1

**Uncommentable Files:**
- [ ] Binary files, images, fonts, PDFs have `.license` sidecar files
- [ ] JSON, .env, and other commentless formats covered by REUSE.toml or sidecar
- [ ] Generated files and build artifacts excluded. Covered by .gitignore

**License Expressions:**
- [ ] GNU licenses use `-only` or `-or-later` suffix, never bare identifiers
- [ ] License expressions are single-line, no line breaks mid-expression
- [ ] AND/OR/WITH operators use correct case. All upper or all lower
- [ ] Parentheses used when precedence override is needed

**Third-Party and Mixed Licensing:**
- [ ] Third-party vendored files preserve their original license headers
- [ ] Snippet tags via `SPDX-SnippetBegin` and `SPDX-SnippetEnd` used when a file section has a different license
- [ ] License compatibility verified when mixing permissive and copyleft code
- [ ] LICENSES/ directory contains full text for every referenced license identifier

**Configuration and CI:**
- [ ] REUSE.toml used for bulk licensing, not deprecated `.reuse/dep5`
- [ ] `reuse lint` passes in CI when REUSE compliance is adopted
- [ ] CI workflow configured. GitHub Actions `fsfe/reuse-action@v6` or equivalent

---

### 59. Time Zone and Calendar Correctness

**Storage:**
- [ ] Timestamps stored in UTC at the database layer, never local time
- [ ] Time zone offset captured separately when the user's local context matters
- [ ] DST transitions handled by storing UTC and computing local on render

**Comparison and Arithmetic:**
- [ ] Date arithmetic crosses DST boundaries without producing 23-hour or 25-hour days
- [ ] Calendar math, add 1 month, end of month uses a date library, never raw arithmetic
- [ ] Recurring schedules account for DST transitions at the user's location

**Formatting:**
- [ ] All user-facing dates render in the user's locale and time zone
- [ ] System logs and audit trails render in UTC with explicit `Z` suffix
- [ ] ISO 8601 used for machine-to-machine date interchange

### 60. Numerical Precision

**Money:**
- [ ] Monetary amounts stored as integer minor units, cents, never floats
- [ ] Currency code stored alongside every monetary amount
- [ ] Rounding rule, banker's, half-up, truncate explicit at every conversion

**Floating Point:**
- [ ] Float comparison uses an epsilon, never `==`
- [ ] Sums of floats use Kahan summation when precision matters
- [ ] Decimal types such as `BigDecimal` or `Decimal` used for tax, interest, and unit conversions

**Integer Overflow:**
- [ ] Counters and IDs sized to outlast the system. I64 or larger for monotonic counters
- [ ] Arithmetic on user-supplied integers checked for overflow at the boundary

### 61. Internationalization Edge Cases

**Text:**
- [ ] String length measured in grapheme clusters, never UTF-16 code units, when displayed to users
- [ ] Sorting uses locale-aware comparison, never byte order
- [ ] Case conversion routes through Unicode such as Turkish dotless i, or German ß

**Bidirectional and RTL:**
- [ ] UI mirrors correctly for Arabic, Hebrew, Persian
- [ ] Bidirectional override characters stripped from user input
- [ ] Mixed LTR/RTL strings render with explicit Unicode markers

**Plural and Gender:**
- [ ] Plural rules cover the locale such as Russian has six plural forms, or Arabic has six
- [ ] Gendered translations supplied for languages that require them

### 62. Browser and Device Diversity

**Browsers:**
- [ ] Tested on the latest Chrome, Firefox, Safari, Edge
- [ ] Mobile Safari and Chrome on Android verified for any responsive change
- [ ] Polyfills loaded only for browsers that need them. No unnecessary payload

**Inputs:**
- [ ] Touch events handled alongside mouse and keyboard
- [ ] On-screen keyboard does not obscure focused input
- [ ] Hardware keyboard shortcuts work without a mouse

**Network:**
- [ ] Slow 3G profile tested for critical path
- [ ] Offline state degrades gracefully such as cached UI, or queued mutations
- [ ] Reconnection retries do not duplicate writes

### 63. Backups and Recovery

**Frequency:**
- [ ] Backup interval matches the recovery point objective. RPO
- [ ] Continuous WAL archiving for any database with RPO under 1 hour
- [ ] Application-level snapshots when database backup is insufficient

**Verification:**
- [ ] Backups restored to a clean environment at least monthly
- [ ] Restore time tested against the recovery time objective. RTO
- [ ] Backup integrity, checksum or hash verified before declaring success

**Storage:**
- [ ] Backups encrypted at rest
- [ ] Off-site copies in a separate region or cloud account
- [ ] Retention policy documented and enforced

### 64. Disaster Recovery

**Plan:**
- [ ] DR plan exists and names a recovery owner per service
- [ ] Tabletop exercise run every 6 months
- [ ] Runbook for the last-known-good restore is current

**Failover:**
- [ ] Primary and secondary regions tested for failover end-to-end
- [ ] DNS, certificates, and IAM roles function in the secondary region
- [ ] Data replication lag monitored with alerts

**Recovery:**
- [ ] Application can boot from backup within RTO
- [ ] Customer notification template ready for an extended outage
- [ ] Post-incident review captures what was lost and why

### 65. Capacity Planning

**Forecast:**
- [ ] Growth model exists for users, requests, and storage
- [ ] Capacity headroom of at least 30% for traffic spikes
- [ ] Load test confirms peak forecast plus 50% margin

**Scaling Triggers:**
- [ ] Auto-scaling rules tied to a leading indicator such as queue depth, or latency p95
- [ ] Scale-up faster than scale-down to avoid thrashing
- [ ] Manual override available for unusual events

**Cost vs Capacity:**
- [ ] Reserved or committed capacity used for predictable baseline
- [ ] On-demand capacity for spikes
- [ ] Capacity unused at 50% review for downsizing

### 66. Multi-Region

**Data Locality:**
- [ ] User data stored in the region matching their locale or compliance requirement
- [ ] Cross-region replication topology documented
- [ ] Read paths prefer local region; writes route to primary

**Latency:**
- [ ] Inter-region calls minimized; cross-region in the request path is rare
- [ ] DNS routes users to the nearest healthy region
- [ ] Cache layers regional, not global

**Failover:**
- [ ] Region failure does not lose committed writes. Sync replication or accept RPO
- [ ] Read replicas in secondary regions stay current within RPO
- [ ] Backups exist in a region separate from the primary

### 67. Compliance and Audit Trail

**Audit Log:**
- [ ] Every sensitive action logged with actor, target, timestamp, IP, user agent
- [ ] Logs append-only and tamper-evident. Hash chain or write-once storage
- [ ] Retention period meets the regulatory requirement

**Personal Data:**
- [ ] Data subject access request fulfilled within the regulatory window
- [ ] Right to erasure honored across primary, replicas, backups, analytics
- [ ] Lawful basis recorded for every data category

**Controls:**
- [ ] Separation of duties: production access requires a second approver
- [ ] Production data access logged and reviewed
- [ ] Access reviews run quarterly

### 68. Vendor and Third-Party Risk

**Selection:**
- [ ] Vendor evaluated on security posture, certifications, SOC 2, ISO 27001, uptime SLA
- [ ] Data processing agreement signed before sending personal data
- [ ] Sub-processor list reviewed and tracked

**Operational:**
- [ ] Vendor outage runbook documented such as graceful degradation, or fallback
- [ ] Vendor SLA metrics tracked against contractual targets
- [ ] Renewal calendar prevents auto-renewal of underperforming vendors

**Exit:**
- [ ] Data export format documented and tested
- [ ] Migration path to an alternative vendor estimated
- [ ] Vendor lock-in, proprietary protocols, custom data formats flagged in ADR

### 69. Schema-Migration Sync (Prisma)

Apply on every PR that adds, edits, or removes a file under `prisma/migrations/` or modifies `schema.prisma`. Reference: [`standards/orm-migrations.md`](../standards/orm-migrations.md) Prisma section, core rule [`rules/lang/orm-migrations.md`](../rules/lang/orm-migrations.md).

**Static parity, offline:**
- [ ] Every `CREATE INDEX` in migration SQL has a matching `@@index([...], map: "<exact name>")` on the target model
- [ ] Every `CREATE UNIQUE INDEX` has a matching `@@unique([...], map: "<exact name>")`
- [ ] Every `ALTER TABLE ... ADD COLUMN` has the column declared as a field on the model with matching type and nullability
- [ ] Every `ALTER TABLE ... DROP COLUMN` removes the corresponding field from the model
- [ ] Every `DROP INDEX` removes the corresponding `@@index` from the model
- [ ] Every `CREATE TABLE` has a matching `model` block; every `DROP TABLE` removes it
- [ ] Every index name follows `<Model>_<col>(_<col>)*_<purpose>_idx` and is passed via explicit `map:`
- [ ] Unmanaged objects such as extensions, materialized views, triggers, or GIN/GiST trgm indexes are documented in the PR description or an ADR explaining why no schema entry exists, never in a comment in the migration file

**Authoritative drift, requires DB:**
- [ ] `prisma migrate diff --from-schema-datamodel <schema> --to-migrations <dir> --exit-code` returns 0
- [ ] `prisma migrate dev` against a fresh DB after deploying all migrations produces no follow-up migration

**Cross-checks:**
- [ ] Migration timestamp is later than every migration on the base branch. Cross-reference with [`standards/git-workflow.md`](../standards/git-workflow.md) "Migration Ordering"
- [ ] Migration file uses `IF NOT EXISTS` / `IF EXISTS` per [`standards/git-workflow.md`](../standards/git-workflow.md) "Migration Idempotency"
- [ ] If the migration creates indexes on tables with significant row counts, `CREATE INDEX CONCURRENTLY` is used
- [ ] New model passes the [`standards/orm-migrations.md`](../standards/orm-migrations.md) "Schema Completeness in Prisma" gate such as createdAt, updatedAt, companyId index, or FK indexes

**Verification evidence:**
- [ ] Output of `prisma migrate diff --exit-code` pasted in PR description
- [ ] If non-trivial schema change: screenshot or log of fresh-DB `prisma migrate dev` showing zero follow-up migrations

### 70. Question and Communication Quality

Apply on every message that asks a clarifying question, briefs a subagent, reports status or an error, or closes a loop. Reference rule: [`rules/smart-questions.md`](../rules/smart-questions.md).

- [ ] Pre-flight investigation was exhausted before asking; the message states what was read, grepped, or checked, with file paths and line numbers when relevant
- [ ] Clarifying questions to the user are single, one blocking question per turn, specific, and present the viable options with one decisive trade-off each
- [ ] The first line of the message contains the actual question or report, not a meta-question, "Can I ask you something?", "Quick question" or hello-only opener
- [ ] If the user request was narrow, the underlying goal was verified before execution, XY check; the broader goal is named in the response when it differs from the literal request
- [ ] Status and error reports lead with the symptom, what happened, then chronology, what was attempted, then hypothesis, what I think; short updates use Object-Deviation form. `<object> - <deviation>`
- [ ] Bug reports include exact error text verbatim, with codes, paths, and hashes, plus environment and reproduction steps; patching is deferred until the report is captured. Antelope rule
- [ ] Subagent prompts include scope, file:line references from prior investigation, prior attempts with errors, expected output shape, and a response-length cap
- [ ] Loop closure: every completed task ends with a one-line resolution tagged `FIXED:`, `RESOLVED:`, or `DONE:` that names what changed, where, file:line, and the verification evidence command
- [ ] Every comment published on a pull request is a reply inside a thread a person opened. No review summary body, no conversation comment, no commit-comment reply, no reply of any length to a bot
- [ ] Every reply is four sentences or fewer, leads with what changed or with the answer, restates nothing, and ends without an offer of further help
- [ ] No finding was answered with a tracker item, a follow-up change, or a code marker. Anything fixable in the open change was fixed there, and anything blocked outside it names the blocker in one sentence
- [ ] One task has one pull request per repository. A follow-up from the same delivery sits on the open pull request's branch, whose title and body name every tracker key it carries
- [ ] A pull request reported done has a counted zero: no unresolved review thread and no unminimized bot review body. Bot status comments such as previews, coverage reports, approval markers and tracker links stay visible

### 71. Frontend Compliance Defaults

Apply to every frontend change. Reference: [`../rules/compliance-defaults.md`](../rules/compliance-defaults.md). Strictest-applicable-rule-wins; existing-but-not-yet-mandatory rules count as mandatory.

**Accessibility (WCAG 2.2 AA + AAA where feasible):**

- [ ] Every `<img>` has an `alt` attribute. Decorative images use `alt=""`. Icon-only buttons have `aria-label`
- [ ] Every form input has a programmatic label via `<label>`, `aria-label`, or `aria-labelledby`
- [ ] Every interactive element is keyboard-operable. Click handlers on non-interactive elements have `role`, `tabIndex`, and key handlers
- [ ] Heading order: one `<h1>` per page, no skipped levels
- [ ] `<html>` has `lang` attribute; multi-language content uses `lang` on inline elements
- [ ] Focus indicator is visible with 3:1 contrast against adjacent colors
- [ ] Target size is at least 44x44 CSS pixels, locked per [`standards/compliance-defaults.md`](../standards/compliance-defaults.md) Cross-Cutting Targets; 48x48 on Android
- [ ] Color contrast aims for 7:1 (AAA target); 4.5:1 is the absolute floor
- [ ] `prefers-reduced-motion: reduce` is honored on every animation
- [ ] Authentication uses passkey, OAuth, or magic link; no image-recognition CAPTCHA, no math puzzle
- [ ] Time limits are user-adjustable with warning + extension within security envelope
- [ ] Sign-language video provided where signing community exists for the locale
- [ ] Every accessibility feature implemented per supported language (locale equivalence)
- [ ] Accessibility statement present on every project
- [ ] WCAG 2.2 new criteria covered: 2.4.11 Focus Not Obscured, 2.5.7 Dragging Movements, 2.5.8 Target Size, 3.2.6 Consistent Help, 3.3.7 Redundant Entry, 3.3.8 Accessible Authentication
- [ ] WCAG 2.0 SC 4.1.1 Parsing still met despite removal in 2.2 (older laws reference it)
- [ ] `<input type="password">` has `autocomplete` attribute (`current-password` or `new-password`)

**Visual evidence in published text:**

- [ ] A pull request, issue, review reply, or tracker item about a visible change attaches image files, never a text-only Before and After section
- [ ] Each capture is the full page at device scale 2 or more, longer side at least 1600 px; no image is exactly one viewport tall when the page scrolls
- [ ] An inner scroll container was unclipped with `height: auto` before capture, never `overflow: visible`
- [ ] Every image in one set has the same pixel width, reached by proportional scaling, never by padding onto a canvas
- [ ] Desktop and mobile sit in separate groups under their own headings; every alt text starts with `Before:` or `After:` and names device and viewport
- [ ] A new page states in one line that it has no Before

**Privacy and data protection (GDPR-grade default):**

- [ ] Every processing activity has a documented lawful basis
- [ ] Consent is opt-in, granular, withdrawable as easily as granted; no pre-ticked boxes, no bundled consents
- [ ] DSAR endpoint exists; window 30 days max
- [ ] Erasure is truly gone or irreversibly anonymized; soft delete with `isDeleted` flag rejected
- [ ] Breach notification window observed: 72h external + 4 business days SEC for reporting entities
- [ ] Retention default 24 months operational; longer only with explicit legal hold
- [ ] DPO designated; DPIA triggered by profiling, sensitive data, monitoring, ADM, child data, biometric, geolocation
- [ ] International transfers use SCCs or BCRs or adequacy; multi-region with EU data primary in EU
- [ ] Pseudonymous data treated as personal data
- [ ] Sensitive data union of all jurisdictions applied: encryption + access logging + separate consent
- [ ] Personal data not logged; identifiers only
- [ ] Personal data not in URLs, query parameters, or error messages

**Cookies and ePrivacy:**

- [ ] Cookie banner shows essential-only by default; non-essential requires explicit affirmative action
- [ ] Reject-all parity with accept-all (same number of clicks)
- [ ] Granular categories: strictly necessary, functional, analytics, marketing, personalization
- [ ] No pre-ticked boxes; no cookie walls; one-click withdrawal
- [ ] Banner is keyboard-operable, focus-trapped, ESC closes (default reject)
- [ ] Consent record kept per user with timestamp, text version, categories, source
- [ ] CCPA "Do Not Sell or Share My Personal Information" link in footer

**Cybersecurity baseline:**

- [ ] TLS 1.3 on new endpoints; HTTPS-only; HSTS preload + 2-year max-age
- [ ] Cookies have HttpOnly + Secure + SameSite; `__Host-` prefix where applicable
- [ ] CSP is nonce-based with strict-dynamic; no unsafe-inline; no unsafe-eval
- [ ] Password: NIST 12-char minimum, no complexity, no rotation, breach-database check
- [ ] MFA mandatory for any account touching personal, payment, health, or admin data
- [ ] Session timeout 15 min sensitive, 60 min non-sensitive, with warning + extension
- [ ] Access tokens never in localStorage; refresh tokens in httpOnly cookies
- [ ] Subresource integrity on every external script
- [ ] Open redirect prevented via allowlist
- [ ] SSRF prevented: private IP ranges and cloud metadata blocked

**Consumer protection and e-commerce (if applicable):**

- [ ] 14-day withdrawal for distance-sale contracts, no questions asked
- [ ] Pre-contractual info displayed: total price (incl. taxes + fees), seller identity, contact, complaint channel
- [ ] Price transparency: total visible on first display
- [ ] Auto-renewal disclosure pre-purchase with affirmative consent
- [ ] Click-to-Cancel: cancellation requires same number of clicks as subscription
- [ ] Fake-review prohibition observed
- [ ] No dark patterns (countdown without genuine deadline, pre-selected upgrades, confusing decline buttons)

**Children's privacy (when users may be under 18):**

- [ ] Behavioral profiling and advertising disabled for under-18
- [ ] High-privacy default for under-18 (no behavioral profiling, no targeted ads, geolocation off, profile not public)
- [ ] Age verification proportional to risk; ID upload only when legally required
- [ ] Verifiable parental consent under 13 (COPPA acceptable method documented)
- [ ] No streak counts, "active now", or other nudge techniques for under-18
- [ ] Plain-language age-appropriate transparency notice

**AI compliance (when AI features present):**

- [ ] Every AI feature classified per EU AI Act risk tier
- [ ] EU AI Act Art. 5 prohibitions respected (no social scoring, no emotion recognition in workplace/education, etc.)
- [ ] Visible AI disclosure label on every model-produced user-facing output
- [ ] Chatbot identifies its nature on first interaction
- [ ] Deepfake watermark on generated content depicting real persons
- [ ] Automated decision with legal/significant effect provides human review path + plain-language explanation + appeal
- [ ] Annual bias audit for any automated decision system
- [ ] Training data transparency for large GenAI providers (California AB 2013)

**Anti-spam and marketing (when sending communications):**

- [ ] Marketing opt-in everywhere (GDPR + CASL + LGPD); CAN-SPAM opt-out treated as floor only
- [ ] One-click unsubscribe + List-Unsubscribe header (RFC 8058)
- [ ] Identity disclosure (legal name + physical address) in every commercial email
- [ ] Accurate subject lines; no clickbait; no "Re:"/"Fwd:" abuse
- [ ] Transactional vs marketing separation; > ~20% marketing content makes transactional become marketing
- [ ] Suppression list permanent; re-imports re-apply suppression
- [ ] Frequency cap respected

**Sectoral overlays (if applicable):**

- [ ] Health: HIPAA + GDPR Art. 9 + LGPD sensitive; BAA with vendors handling PHI; no analytics or marketing pixels on PHI pages
- [ ] Financial: PCI DSS 4.0 client-side script management; PSD2 SCA; GLBA Safeguards
- [ ] Biometric: BIPA-grade written consent + retention schedule everywhere; treated as sensitive
- [ ] Identity/KYC: regulated provider; never store raw ID documents long-term
- [ ] Crypto: MiCA authorization; reserve disclosure; FATF Travel Rule on transfers at or above USD/EUR 1,000
- [ ] Tax: EU VAT OSS/IOSS; US post-Wayfair sales tax; Brazil PIS/COFINS + ISS
- [ ] Whistleblower: anonymous channel; 7-day acknowledgment; 3-month feedback (EU 2019/1937)

**Topical (if applicable):**

- [ ] DSA: notice-and-action UI, statement of reasons, internal complaint mechanism, recommender transparency
- [ ] NetzDG (Germany social networks 2M+): 24h removal for manifestly unlawful, 7-day for other unlawful, transparency report
- [ ] Government transparency: 15-working-day response window (strictest among FOIA/LAI/Reg 1049/2001)
- [ ] Open data: machine-readable formats (CSV/JSON/RDF); open license; DCAT metadata
- [ ] Election advertising: sponsor identification + targeting criteria disclosure + public ad repository
- [ ] Geolocation truncated when full precision not needed

### 72. Embedded C

Applies to C or C++ for a microcontroller. Full text: [`../standards/embedded-c.md`](../standards/embedded-c.md), [`../standards/esp-idf.md`](../standards/esp-idf.md).

- [ ] Every wait, retry and boot loop has a bound, a defined result at the bound, and leaves an update path reachable
- [ ] Integer promotion, overflow, shift width and narrowing are safe; bounds are checked as `length <= limit - offset`
- [ ] No cast from a byte buffer to a struct or integer pointer; no struct compared, hashed or stored by its bytes
- [ ] Every object shared with an interrupt or another core is behind an atomic, a lock or a critical section; `volatile` is never the guard
- [ ] No task argument, queued pointer or DMA buffer points into a stack frame that can return
- [ ] Check and act sit under one lock: worker slots, cancellation, persistence
- [ ] Every status return decides the result the user sees; a failed store never reports success
- [ ] The watchdog stays on and is fed by progress; stack sizes carry a measured peak
- [ ] State changes before its effect is emitted; a refresh keeps the selection by identity
- [ ] Host-testable core has no SDK header, and its suite runs under AddressSanitizer and UndefinedBehaviorSanitizer

### 73. RTL and Timing

Applies to Verilog, SystemVerilog, VHDL, constraints and bitstreams. Full text: [`../standards/rtl-fpga.md`](../standards/rtl-fpga.md).

- [ ] Every clock is constrained from the programmed PLL values, and every clock pair is related or grouped
- [ ] Every crossing uses two marked registers, a handshake, gray code or an asynchronous FIFO, before any edge detection
- [ ] Each reset change lists the blocks it must reach; no core's reset output reaches its own reset; release is synchronous
- [ ] PLL and bus configuration releases reset only after every write was acknowledged
- [ ] No latch, no open instance input, no width or sign mismatch, no functional code inside `translate_off`
- [ ] `VALID` holds until sampled with `READY`; every bus wait has a timeout; a NACK has a path
- [ ] An unknown opcode parks the parser, and the last item of a frame survives the end of the frame
- [ ] RAM and ROM contents are initialized or written before read, and image loads are checked for non-zero content
- [ ] Device timing model equals the fitted speed grade; pin directions agree across every file that states them
- [ ] Setup and hold slack are read against the recorded baseline, and negative slack fails the release gate
- [ ] Forked files were compared with the updated upstream; every core variant elaborates
- [ ] Benches are self-checking, bounded, in CI, and compare with literals

### 74. Hardware and Software Protocol

Applies when an opcode, register, capability bit or frame changes. Full text: [`../standards/hw-sw-protocol.md`](../standards/hw-sw-protocol.md).

- [ ] Table, firmware, RTL, host tool and document agree, and a parity test fails on a planted mismatch
- [ ] Length encoding, byte order and checksum coverage are stated and tested at length 1 and the maximum
- [ ] New opcodes are gated on a capability bit; an absent bit is normal; reserved bits reject the read
- [ ] Both compatibility directions were tested: new firmware with old logic, and old firmware with new logic
- [ ] Values that steer an action are read twice or checksummed; writes that matter are read back
- [ ] The driver bounds addresses below and above, including address plus length and the wire width
- [ ] Host tools exit non-zero on an unconfirmed completion

### 75. Update and Power Loss

Applies to OTA, bitstream update, rescue, partitions, channels and signing. Full text: [`../standards/firmware-update-safety.md`](../standards/firmware-update-safety.md).

- [ ] A power-loss matrix names the only good copy at every step, with a test that stops at each step and restarts from it
- [ ] Intent is journalled before a destructive step; torn records read as absent
- [ ] A failed verify forces an erase on retry; no crash state refuses to start
- [ ] Confirmation follows a health check that can fail, and nothing unbounded runs after it
- [ ] Identity comes from committed pins, is recomputed in CI, and is read back from the device
- [ ] A channel or device never moves to an older version; versions compare numerically
- [ ] The size budget is the padded, signed artifact against its slot
- [ ] The signing key exists only in the signing step; enforcement is a separate, owner-opened door

### 76. Hardware Operations

Applies to any command that reaches a board and any claim about one. Full text: [`../standards/bench-evidence.md`](../standards/bench-evidence.md).

- [ ] The operator acknowledged that exact step, with device, artifact, size and SHA-256 shown
- [ ] No fuse write, full erase, inferred port, silent `sudo` or retry without a new acknowledgement
- [ ] Simulated, programmed and verified are separate claims, each with its own evidence
- [ ] The record names board, revision, bodges, commit, artifact digest, tool, command, conditions, repetitions and operator
- [ ] A short transfer, a warm reset or one board is never reported as more than itself
- [ ] A cause in an erratum was checked against nets or a measurement, or is labelled a hypothesis
