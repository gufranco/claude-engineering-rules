# Embedded Testing

## Scope

Loaded on demand for tests of firmware, device adapters and RTL. It states how [`testing.md`](testing.md) applies to code that runs on a board, and never relaxes it for code that runs on a host.

## Core Rule

Code that can run on the host meets the 100 percent gate there. Code that cannot is thin enough to hold no decision, and is proven by a fake that behaves like the device or by a bench record.

## What Applies Where

| Code | Gate |
|---|---|
| Host-testable C: logic, parsers, state machines, menus, protocol encoding | 100 percent statements, branches, functions and lines per file, under AddressSanitizer and UndefinedBehaviorSanitizer |
| Device adapters: SDK calls, register access, driver setup | No decision left in them. Each has a contract test against its fake, and a bench record for the real part |
| RTL | Every line and every toggle of owned modules, plus protocol coverage: each handshake, each error response, each back-to-back and each stalled case |
| Vendor, generated and forked code | Out of the percentage, listed by path in the coverage configuration. A forked file's own delta is in |

A repository that starts below the gate records the measured baseline per file. No change lowers a file's figure, and every file a change touches reaches the gate in that change. The baseline is a starting point with a date, never a lowered threshold.

An adapter that contains an `if` on device state has logic in it. Move the logic into the host-testable core and leave the call.

## Sanitizers

Build and run the host suite with:

```bash
cc -std=c17 -g -O1 -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all -Wall -Wextra -Werror -o suite *.c && ./suite
```

- A sanitizer report fails the run. `-fno-sanitize-recover=all` makes it so; without it, UndefinedBehaviorSanitizer prints and continues.
- The sanitizer run is a CI job, not an optional target.
- A leak in a fake is fixed like any other: the fake is owned code.

## Arrange, Act, Assert In C

A C test keeps the three blocks of [`testing.md`](testing.md), with the bare markers and one call in the middle block:

```c
static void test_a_full_queue_rejects_the_next_event(void)
{
    // Arrange
    struct queue queue = full_queue();

    // Act
    enum queue_result result = queue_push(&queue, EVENT_DOWN);

    // Assert
    assert_int_equal(result, QUEUE_FULL);
    assert_int_equal(queue_length(&queue), QUEUE_CAPACITY);
}
```

Use a framework or a helper that prints both values and exits non-zero. Plain `assert` disappears under `NDEBUG`, so a suite built with it proves nothing; the build fails when `NDEBUG` is defined for tests.

## Fakes

- A fake rejects what the adapter rejects: unaligned lengths, writes outside a partition, writes to unerased flash, calls before init, calls from the wrong context.
- A fake can emit every event and every error the adapter can, including in an order no healthy device produces.
- A flash fake models erase and bit-clearing, and can stop at any operation to simulate a power cut.
- A fake's contract comes from the vendor documentation and is cited beside it. A test runs the same cases against the real part where a bench exists.
- A fake that accepts more than the device is a defect in the suite, and is fixed before the code it hid.

## Flow Tests

- A flow test drives the interface with user actions. It never assigns the selection, the screen or any internal state.
- Time is injected. A test advances the clock and never sleeps.
- Cancellation, timeout and a second event arrive at each step, one test each.
- A refresh arriving between two actions is a case in every list screen.

## Benches

- Expected values at pins and buses are literals from a specification or a captured trace. A value read from the design under test asserts that the design equals itself.
- A bench fails non-zero, has a timeout, and runs in CI. One that cannot is named waveform-only and is never evidence.
- A negative bench proves its cause: it fails with the fault planted and passes once that fault alone is removed.
- The bench list is derived from the build's module list, and a module with no bench is reported.
- Randomized runs print the seed, and a failing seed becomes a fixed case.

## Negative Tests

A test that expects a rejection asserts the reason, not only the failure. Start from an input that is accepted, change one thing, and expect the specific error. A test whose input is invalid for a second reason passes whatever the code does.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| A threshold under 100 for host-testable files | The gate is the same for C |
| `ui.selected = 3` in a flow test | Skips the navigation a user would have to do |
| A fake flash with no erase state | Every power-loss test passes |
| `$display("PASS")` with no check above it | Passes always |
| A bench outside CI counted as coverage | Nobody runs it |

## Verification

Report per file: statements, branches, functions and lines for host C; line, toggle and protocol coverage for RTL; the adapters, each with its fake's test and its bench record or the word `unverified`.

## Cross-References

- [`testing.md`](testing.md), [`embedded-c.md`](embedded-c.md), [`rtl-fpga.md`](rtl-fpga.md), [`bench-evidence.md`](bench-evidence.md).
