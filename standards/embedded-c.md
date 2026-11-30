# Embedded C

## Scope

Loaded on demand for C or C++ that runs on a microcontroller, and for the host tests of that code. Rules specific to ESP-IDF live in [`esp-idf.md`](esp-idf.md).

## Core Rule

Every wait, loop, buffer and integer has a stated bound. A device has no operator to kill a stuck process, so an unbounded path is a defect even when it has never been reached.

## Sources

`C11` is ISO/IEC 9899:2011, read as the committee draft N1570 of 2011-04-12 from <https://www.open-std.org/jtc1/sc22/wg14/www/docs/n1570.pdf>. C17 keeps these clause numbers. The draft is copyrighted by ISO, so it is cited for facts and no text is copied. `Mechanism` marks an engineering rule with no normative clause; its reason is stated beside it.

## Integers

| Rule | Source |
|---|---|
| Use `uint8_t` to `uint64_t` for anything that mirrors a register, a wire format or a flash layout; plain `char` never holds a byte, because its signedness is implementation-defined | C11 6.3.1.1 p3 |
| A `uint8_t` or `uint16_t` operand is promoted to `int` before arithmetic, so `~x`, `x << n` and `x - y` are signed. Cast the result back, or widen the operand first | C11 6.3.1.1 p2 |
| Signed overflow is undefined. Do address, length and time arithmetic in an unsigned type, and check before the operation, never after it | C11 6.5 p5 |
| A shift count is below the width of the promoted left operand, and a left shift that reaches the sign bit uses an unsigned operand: `UINT32_C(1) << 31` | C11 6.5.7 p3, p4 |
| A right shift of a negative value is implementation-defined. Shift unsigned values | C11 6.5.7 p5 |
| Converting an out-of-range value to a signed type is implementation-defined, and to an unsigned type it wraps. Range-check before narrowing | C11 6.3.1.3 p2, p3 |
| Check `length <= limit - offset`, never `offset + length <= limit`, because the sum wraps | C11 6.3.1.3 p2 |
| Compare elapsed time as `(uint32_t)(now - start) >= period`, never `now >= start + period`, so a wrapping counter stays correct | C11 6.3.1.3 p2 |

## Memory

| Rule | Source |
|---|---|
| Never cast a byte buffer to a struct or integer pointer. Copy with `memcpy`, or assemble the value from bytes with shifts | C11 6.3.2.3 p7, 6.5 p7 |
| Never define a wire or register layout with bit-fields: their order and packing are implementation-defined | C11 6.7.2.1 p11 |
| Never compare, hash or persist a struct by its bytes: padding holds unspecified values. Serialize field by field | C11 6.2.6.1 p6 |
| Initialize every automatic object at its declaration | C11 6.7.9 p10 |
| No pointer outlives the object it points to. A task argument, a queued pointer and a DMA buffer are never on a stack frame that can return first | C11 6.2.4 p2 |
| Pointer arithmetic stays inside one array or one past its end; check the index, not the pointer | C11 6.5.6 p8 |
| `memcpy` never takes overlapping ranges; use `memmove` | C11 7.24.2.1 p2 |
| `strncpy` does not terminate a source of `n` characters or more. Use a bounded copy that always terminates and reports truncation | C11 7.24.2.4 p2 |
| `snprintf` output is complete only when the return value is nonnegative and less than the size. Check both | C11 7.21.6.5 p3 |
| No allocation after startup on a path that must not fail. Where one is needed, the failure has a tested result | Mechanism: fragmentation turns a good build into one that fails after days |
| No variable-length array and no unbounded recursion | Mechanism: stack use must be known before the task is created |
| One owner per buffer, named in the function contract by type or name: borrowed, transferred, or copied | Mechanism: ownership by convention is how a double free and a leak start |

## Sharing

| Rule | Source |
|---|---|
| `volatile` makes each access happen. It gives no atomicity, no ordering against other objects and no mutual exclusion | C11 6.7.3 p7 |
| Two threads of execution touching one object, at least one of them writing, need an atomic type or a lock. An interrupt handler counts as one of them | C11 5.1.2.4 p25 |
| A check and the act it decides sit under one lock. Claim a worker slot in the lock that found it free; recheck cancellation in the lock that persists the result | Mechanism: the state can change between the two |
| A register is written with one full-width access. Read, modify and write of a shared register needs the same lock on both sides | Mechanism: an interrupt between the read and the write is lost |
| Read a hardware status register once into a local, then test the local | C11 6.7.3 p7: each read is a side effect, and many flags clear on read |

## Bounds

| Rule | Source |
|---|---|
| Every wait for hardware has a timeout and a defined result when it expires. Waiting forever for a peripheral is never a boot step | Mechanism: a part that does not answer bricks the board |
| Every retry has a maximum count, a delay, and a state it leaves the system in when the count is spent | Mechanism: a loop with no end hides the failure it was written for |
| Every boot loop is bounded and leaves an update path reachable. A step that can repeat forever comes before the image is confirmed, never after it | Mechanism: a confirmed image is never rolled back |
| The watchdog stays enabled. A long operation feeds it from the code that made progress, never from a timer that runs regardless | Mechanism: a timer keeps feeding while the task is stuck |
| A task stack size is a measurement plus a margin, with the measured peak recorded beside it | Mechanism: a guess is either a crash or a waste |
| A queue, ring or log has a named capacity and a tested policy when it is full | Mechanism: the full case is the one a busy field device reaches |

## Interrupt Handlers

- Do the minimum: capture, acknowledge, hand over. No blocking call, no allocation, no logging, no floating point unless the platform documents it.
- Every object a handler shares is reached through the platform's interrupt-safe primitive.
- A handler never waits for an event. Neither does a critical section.
- Clear the source before returning, and state which read or write clears it.

## Errors

- Every status return is checked, propagated or handled; discarding one needs a named reason in the change description.
- The result shown to a user comes from the operation's own status. A storage call that failed never reports saved or forgotten.
- `assert` covers programmer errors only. Input, hardware and storage failures take the error path.
- Cleanup runs in reverse order of acquisition through one exit, and every acquisition has its release.
- An error path is tested by making the fake return the error the real adapter returns.

## Structure

- The core is plain C with no SDK header, so it builds and runs on the host. Adapters hold the SDK calls and nothing that decides.
- State changes before its effect is emitted. An effect that fires from the old state lets a second event repeat or undo it.
- A refresh keeps a selection by identity, never by index, so a list that changes under the user cannot turn one action into another.
- A menu or state machine is a table or an exhaustive `switch` with no `default` over an enumeration, so a new state is a compiler warning.
- Build with `-Wall -Wextra -Wconversion -Wshadow -Wundef -Werror` for owned code; third-party code is isolated from those flags, never edited for them.

## Analyzer Catalog

At the end of a turn, [`hooks/immutability-analyzers.py`](../hooks/immutability-analyzers.py) runs clang-tidy with [`analyzers/clang-tidy-bugs.yaml`](../analyzers/clang-tidy-bugs.yaml) on every edited C and C++ file. A finding on a changed line blocks; one on an untouched line is reported. Each rule in that file is proven against the real tool by a fixture. A `compile_commands.json` gives it the real include paths, so a project exports one.

| Language | Tool | Rule | Severity |
|----------|------|------|----------|
| C, C++ | `clang-tidy` | `bugprone-assert-side-effect` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-implicit-widening-of-multiplication-result` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-infinite-loop` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-integer-division` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-macro-repeated-side-effects` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-misplaced-widening-cast` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-signed-char-misuse` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-sizeof-expression` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-suspicious-realloc-usage` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-suspicious-semicolon` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-suspicious-string-compare` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-too-small-loop-variable` | Blocks |
| C, C++ | `clang-tidy` | `bugprone-unused-return-value` | Blocks |
| C, C++ | `clang-tidy` | `clang-analyzer-core.DivideZero` | Blocks |
| C, C++ | `clang-tidy` | `clang-analyzer-core.NullDereference` | Blocks |
| C, C++ | `clang-tidy` | `clang-analyzer-core.StackAddressEscape` | Blocks |
| C, C++ | `clang-tidy` | `clang-analyzer-core.uninitialized.Assign` | Blocks |
| C, C++ | `clang-tidy` | `clang-analyzer-deadcode.DeadStores` | Blocks |
| C, C++ | `clang-tidy` | `clang-analyzer-security.ArrayBound` | Blocks |
| C, C++ | `clang-tidy` | `clang-analyzer-unix.Malloc` | Blocks |

## Host Tests

Host C runs under AddressSanitizer and UndefinedBehaviorSanitizer: `-fsanitize=address,undefined -fno-sanitize-recover=all`. The full rules are in [`embedded-testing.md`](embedded-testing.md).

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| `while (!(REG & READY)) {}` | No bound, no result |
| `(struct frame *)buffer` | Alignment and aliasing |
| `if (offset + length > SIZE)` | The sum wraps |
| `volatile bool ready` as a lock | Not atomic with the data it guards |
| `(void)nvs_set_blob(...)` followed by a success message | Reports an outcome nobody checked |
| A stack buffer handed to DMA and a return before completion | The frame is reused while hardware writes it |

## Verification

A change to this code is done when it compiles with the flags above and no warning, the host suite passes under both sanitizers, and the changed wait, loop or buffer has a test that reaches its bound.

## Cross-References

- [`esp-idf.md`](esp-idf.md), [`hw-sw-protocol.md`](hw-sw-protocol.md), [`firmware-update-safety.md`](firmware-update-safety.md), [`bench-evidence.md`](bench-evidence.md).
