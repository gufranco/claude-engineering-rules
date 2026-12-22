# Security Vulnerability Patterns

Condensed reference for code review and architecture assessment. Each pattern has its CWE, how to detect it, and the fix.

Used by `/review`, `/assessment`, and `/audit`.

---

## Injection Patterns

### Raw Query Injection
**CWE-89.** A raw database query interpolates user input into the query string. The database treats user input as command structure, not data.

**Detect:** `$queryRawUnsafe`, `$executeRawUnsafe`, string concatenation near SQL keywords, template literals in raw query calls.

**Fix:** Pass a validated value to the ORM query builder, which binds it. No raw SQL outside migrations.

### Second-Order Injection
**CWE-89.** User input is stored safely but retrieved later and interpolated into a raw query. The developer trusts data from the database.

**Detect:** `$queryRawUnsafe` or `$executeRawUnsafe` using values from ORM reads, not from `req.body`.

**Fix:** Treat a stored value like any other input: it goes through the query builder.

### ORM Operator Injection
**CWE-943.** User-controlled input passed directly as an ORM filter object. The attacker supplies query operators instead of plain values.

**Detect:** ORM `where` clauses receiving `req.body` or `req.query` directly, `as any` casts on filter objects.

**Fix:** Parse the query with Zod and pass named fields, never the object.

### Command Injection via Library
**CWE-78.** User input reaches an OS command through library calls like image conversion, archive handling, or PDF generation.

**Detect:** `child_process.exec` with string interpolation, `execSync` with user-derived arguments, `spawn` with `shell: true`.

**Fix:** `execFile` with an argument array and no shell, and an error path that logs and answers.

---

## Authentication and Session Patterns

### Weak JWT Secret
**CWE-798.** JWT signed with a short, common, or default HMAC secret. An attacker cracks it offline and forges tokens with arbitrary claims.

**Detect:** `jwt.sign` with hardcoded strings, `JWT_SECRET` defaulting to a fallback, secrets shorter than 32 characters.

**Fix:** Fail at startup when the secret is unset or under 32 characters, and sign with a 15-minute expiry.

### Session Cookie Missing Security Flags
**CWE-1004.** Session cookies without HttpOnly, JS can read them, Secure, transmitted over HTTP, or SameSite, sent in cross-site requests.

**Detect:** Cookie configuration missing `httpOnly`, `secure`, or `sameSite` properties.

**Fix:** Set `httpOnly`, `secure`, and `sameSite`.

### Auth State in Mutable Session
**CWE-384.** Multi-step auth flow stores intermediate state in a mutable session shared across concurrent requests. A concurrent request can skip steps.

**Detect:** `req.session.pending*`, `req.session.step`, `req.session.mfa*` set in one handler and read in another.

**Fix:** Carry the step in a single-use state token with a short TTL.

### OAuth Code Non-Atomic Consumption
**CWE-367.** OAuth authorization code checked in one query and marked used in a separate query. Concurrent requests both pass the check.

**Detect:** `findFirst` with `usedAt: null` followed by a separate `update` on the same record.

**Fix:** One conditional `updateMany` on `usedAt: null` and `expiresAt`, then reject when `count` is 0.

---

## Authorization Patterns

### IDOR via Sequential IDs
**CWE-639.** Resource endpoint accepts an ID parameter but checks authentication without checking ownership. An attacker enumerates adjacent IDs.

**Detect:** `findUnique`/`findById` with `req.params` but no `userId`/`req.user` in the where clause.

**Fix:** Put the owner in the `where` clause and answer 404 when nothing matches.

### Mass Assignment
**CWE-915.** ORM create/update receives `req.body` directly, allowing the client to set privileged fields like `role`, `isAdmin`, `balance`.

**Detect:** `prisma.*.create({ data: req.body })`, `data: { ...req.body }`, spread of user input into ORM data argument.

**Fix:** List the writable fields one by one.

---

## Race Condition Patterns

### Read-Modify-Write Race
**CWE-362.** Balance or counter is read, modified in application memory, then written back. Concurrent requests read the same value and overwrite each other.

**Detect:** `findUnique` followed by `update` with computed value, balance arithmetic before save, missing `decrement`/`increment`.

**Fix:** One `updateMany` with the balance check in `where` and `decrement` in `data`, then reject when `count` is 0.

### Single-Use Token Race (Find-Then-Update)
**CWE-367.** A single-use resource, coupon, bonus, OTP, is checked in one query and marked used in another. Concurrent requests both see it as unused.

**Detect:** `findFirst` with `usedAt: null` or `used: false` followed by a separate `update`.

**Fix:** Claim it with a conditional `updateMany` and apply its effect in the same transaction.

### Transaction Isolation Race (READ COMMITTED)
**CWE-362.** Two transactions under READ COMMITTED each read the same row, compute a new value, and write back. Neither sees the other's uncommitted write.

**Detect:** `$transaction` containing `findUnique` + arithmetic + `update` without `FOR UPDATE` or atomic `decrement`/`increment`.

**Fix:** One conditional write, so the check and the change are a single statement under any isolation level.

### Lock Fail-Open
**CWE-362.** Distributed lock acquisition error handler returns true or proceeds without the lock. When the lock store is down, the critical section runs unprotected.

**Detect:** Lock acquisition in try/catch where the catch returns `true`, does not rethrow, or calls the protected function.

**Fix:** Return `false` only for a unique violation. Log and rethrow any other error, because the lock state is then unknown.

### Lock TTL Shorter Than Operation
**CWE-362.** Lock expires before the protected operation completes under load. A concurrent request acquires the expired lock and runs simultaneously.

**Detect:** Lock with hardcoded TTL followed by calls to external APIs, batch updates, or expensive queries.

**Fix:** Set the TTL above the measured p99 with headroom, and check a fencing token on every protected write.

### Missing Idempotency on Jobs/Webhooks
**CWE-841.** Job handler or webhook performs a side effect every invocation without checking if the event was already processed. At-least-once delivery causes double execution.

**Detect:** Job handlers and webhook endpoints that write without checking a dedup key or `processedEvent` table.

**Fix:** Insert the event id under a unique constraint in the same transaction as the effect.

### Retry Without Idempotency Key
**CWE-841.** HTTP client retries on timeout, but the endpoint runs the write again. The first attempt may have succeeded before the timeout.

**Detect:** `axiosRetry` or retry configuration on POST/PUT/PATCH without `Idempotency-Key` header.

**Fix:** Generate one key per operation and send it on every retry.

---

## Web Security Patterns

### CORS Wildcard with Credentials
**CWE-346.** CORS policy reflects any origin with `credentials: true`. An attacker's page can make credentialed cross-origin requests and read responses.

**Detect:** `cors({ origin: true, credentials: true })`, reflected `Origin` header in `Access-Control-Allow-Origin` with credentials.

**Fix:** Compare the origin with an explicit allowlist.

### Unvalidated Redirect
**CWE-601.** Redirect destination taken from user input without validating it belongs to the application's domain.

**Detect:** `res.redirect` with `req.query`, `req.body`, or `req.params` as argument.

**Fix:** Accept only known relative paths. A pattern that starts with `/` must also reject `//host`.

### GraphQL Missing Depth/Batching Limits
**CWE-400.** No depth or complexity limits on GraphQL queries. Clients can construct deeply nested queries causing O of n to the k database queries, or batch hundreds of operations.

**Detect:** `ApolloServer` without `validationRules`, missing `depthLimit` or `createComplexityLimitRule`.

**Fix:** Set depth and complexity rules and turn off HTTP batching.

---

## Source-to-Sink Analysis Reference

When reviewing code that handles user input, trace from entry points to dangerous sinks. Each sink type requires specific validation.

### Entry Points

`req.query`, `req.body`, `req.params`, `req.headers`, `req.cookies`, `req.files`

### Sink Categories

| Sink | Grep pattern | CWE | Severity |
|------|-------------|-----|----------|
| SQL query | `$queryRaw`, `$executeRaw`, `connection.query(`, `cursor.execute(` | CWE-89 | CRITICAL |
| OS command | `exec(`, `execSync(`, `spawn` with `shell: true`, `os.system(` | CWE-78 | CRITICAL |
| Template engine | `nunjucks.renderString(`, `ejs.render(` with user input, `eval(`, `new Function(` | CWE-1336 | CRITICAL |
| File system | `fs.readFile`, `fs.createReadStream`, `path.join` with user input | CWE-22 | HIGH |
| HTTP client (SSRF) | `fetch(`, `axios(`, `http.get(` with user-controlled URL | CWE-918 | HIGH |
| Redirect | `res.redirect(` with user-controlled destination | CWE-601 | MEDIUM |
| XSS | `res.send(` with unencoded user input, `innerHTML`, `dangerouslySetInnerHTML` | CWE-79 | HIGH |
| Deserialization | `pickle.loads(`, `yaml.load(` without SafeLoader, `JSON.parse(` on untrusted input | CWE-502 | CRITICAL |
| Log injection | `logger.info(` with unsanitized user input containing newlines | CWE-117 | MEDIUM |
| Header injection | `res.setHeader(` with user input containing CRLF | CWE-113 | HIGH |
| Dynamic regex | `new RegExp(` with user input (ReDoS) | CWE-1333 | HIGH |
| Prototype pollution | `Object.assign`, `_.merge`, `deepmerge` with user-controlled objects | CWE-1321 | HIGH |
| NoSQL operator | MongoDB `.find(` with user-controlled filter objects | CWE-943 | CRITICAL |
| CSV formula | Data export functions with values starting with `=`, `+`, `-`, `@` | CWE-1236 | MEDIUM |

### Verification Steps

1. Map all entry points in changed files
2. For each entry point, trace the data flow to any sink above
3. Verify sanitization or validation exists at each transition point
4. Check that custom sanitization functions handle all encoding forms
5. Check for second-order flows: stored data retrieved and used in a later raw query

---

## Financial Platform Security Checklist

When the system handles payments, balances, betting, or e-commerce transactions, check these additional patterns.

### High-Value Targets

| Target | What to check |
|--------|--------------|
| Balance operations | Atomic updates with `decrement`/`increment`, not read-modify-write |
| Payment processing | Idempotency keys on all write endpoints, retry safety |
| Single-use tokens | Atomic consumption (coupon, bonus, referral, promo code) |
| Concurrent transactions | Row-level locking or SERIALIZABLE isolation for financial writes |
| Refund/chargeback | Cannot be triggered twice for the same transaction |
| Spending limits | Enforced atomically, not checked-then-decremented |
| Promotional systems | Bonus stacking prevention, referral abuse detection |

### Verification Approach

For each financial endpoint:

1. Identify the data flow: what reads, what writes, what conditions gate the write
2. Check for atomic operations: is the condition check and the write in the same atomic operation?
3. Check for idempotency: can a network retry or queue redeliver cause double execution?
4. Check for authorization: does the endpoint verify ownership of the financial resource?
5. Check for race conditions: can concurrent requests exploit a window between check and write?
