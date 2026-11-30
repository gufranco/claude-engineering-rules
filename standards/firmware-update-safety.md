# Firmware Update Safety

## Scope

Loaded on demand for anything that replaces code or configuration on a device: OTA, UART and USB update, bitstream update, rescue flows, partition changes, release channels, signing, and rollback.

## Core Rule

At every instant of an update, losing power leaves a device that boots and can be updated again. A step that cannot meet this is not shipped, and one that has not been shown to meet it is not claimed.

## Power-Loss Matrix

Write one row per step before writing the code. Every cell has a test on a fake flash that stops at that point.

| Column | Content |
|---|---|
| Step | One erase, one write, one verify, or one record |
| State after the step | What storage holds |
| Power lost during it | What storage may hold: old, new, or torn |
| Next boot sees | What the code reads, and how it tells those apart |
| Recovery | The action it takes, and that it is safe to repeat |
| Only good copy | Where the last bootable image is at this instant |

The last column is never empty.

## Order Of Steps

- Intent is journalled before a destructive step. An erase that runs before its record leaves a state that looks finished or looks untouched, and both are wrong.
- A journal is not erased before the state it describes has been written elsewhere. Its own update is atomic: two slots with a sequence number and a checksum, written alternately.
- A record is valid only with its checksum. A torn record reads as absent, and absent has a defined meaning.
- The only good copy is never discarded on the strength of a flag. It is discarded after the replacement was read back and verified in this boot.
- A failed verify marks the region as needing an erase. A retry that believes the sector is already erased writes over old bits, fails again, and can never recover.
- Every state a crash can leave has an exit. A state machine that refuses to start from one of its own states is a permanent deadlock.
- An operation that restarts or reconfigures another part of the system runs last, with the screen or session already moved on. A second event must not restart it.

## Identity

| Rule | Reason |
|---|---|
| An artifact is named by version, source commit and SHA-256, and the device reports all three | A file name proves nothing |
| Identity is computed from committed pins, never from checkout state | The same commit must give the same identity on every machine |
| CI recomputes the identity of every committed artifact and fails on a mismatch. A notice is not a gate | A stale artifact otherwise ships |
| The identity is read back from the running part after the update, and compared | Proves what runs, not what was sent |
| A compatibility manifest ties firmware, logic and board revision, and the updater refuses a pair it does not list | Two valid parts can be an invalid system |

## Versions And Channels

- A channel never moves to an older version. The publisher reads the channel, compares versions numerically, and refuses; a rerun of an older release job is the case that tests it.
- An official device never accepts a lower version over the air. A downgrade is a local, deliberate action.
- Publication replaces an alias in one step. Where the server cannot rename over a file, the order leaves the old alias valid until the new one is complete, and a reader that finds neither retries.
- Immutable objects are never overwritten. A conflict stops the publication.

## Signing

- Signing an image and requiring the signature are two facts. A release states both.
- The signing key is present only in the step that signs, never while third-party build code runs.
- Turning on enforcement is a one-way door. It is opened by the owner, after a tested transition from signed to enforced on a unit that can be lost, with redundant offline backups of the key.
- A test that expects a rejection proves the named cause: it passes once that cause alone is removed.

## Rollback

- A new image is confirmed only after a health check that can fail and that covers the path to the next update.
- Nothing that can block or repeat forever runs between the confirmation and a working update path. A wait for another part that may never answer belongs before it.
- A device that cannot update itself but boots has a documented recovery that needs no working firmware.
- Rollback is tested by shipping an image built to fail its check, not only by calling the function.

## Size

- The budget is the artifact as it is written: padded, signed and with its headers, against the slot it goes into.
- Each release records the size, the slot and the distance to the next step, where padding rounds up.
- A build that does not fit fails before anything is published.

## Reporting

- An update reports success only for a confirmed completion. An unconfirmed one exits non-zero and says what is unknown.
- A cancel is honored or refused, and the screen says which. A cancel that arrives after the last cancellable step is refused.
- Progress reports bytes verified, never bytes sent.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| `erase(slot); journal(ERASING)` | The crash between the two is undetectable |
| `verify failed; retry without erase` | Flash bits only clear until the next erase |
| `confirm(); wait_for_other_chip()` | No rollback from the wait |
| `cmp "$new" "$old"` on version strings as text | `0.0.10` sorts before `0.0.9` |
| A release gate that prints a warning | It is not a gate |

## Verification

An update change is done when every row of the matrix has a test that stops at that row and one that restarts from it, the channel test rejects an older version, and a hardware run has a record from [`bench-evidence.md`](bench-evidence.md) including a power cut.

## Cross-References

- [`esp-idf.md`](esp-idf.md), [`embedded-c.md`](embedded-c.md), [`hw-sw-protocol.md`](hw-sw-protocol.md), [`artifact-identity.md`](artifact-identity.md).
