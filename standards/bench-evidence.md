# Bench Evidence

## Scope

Loaded on demand before a command that reaches a physical board, before a claim that something works on hardware, and before an erratum, a lab record, or a root cause is written down.

## Core Rule

A hardware claim names the exact board, artifact and operator that produced it, or it is rejected. A simulation result, a successful write, and an observed behavior are three different claims, and none of them implies the next.

## The Operator Gate

Before any command that reaches hardware, state these in the conversation, then wait:

1. The physical target and the interface.
2. The source commit and whether the tree is dirty.
3. Each artifact with its path, size and SHA-256.
4. The exact command, and what the operator must do: hold a button, unplug a cable, cycle power.

Run only the step that was acknowledged.

- A failed attempt never authorizes a retry. A reset, a new capture window, a power cycle, an erase, or a different artifact needs a new acknowledgement.
- Never supply an acknowledgement flag, such as `--ack ready`, before the operator has acknowledged that step in the conversation.
- Never infer a serial port, add `sudo`, reset a board as a side effect of detecting it, or combine two programming operations into one command.
- A fuse write and a full flash erase are never run by the agent. The user gets one line to run and one sentence on what it destroys.
- Reading source, enumerating USB devices, building, simulating, hashing and running host tests reach no hardware and need no acknowledgement. Opening a serial port can reset the board, so it does.

[`hooks/hardware-action-guard.py`](../hooks/hardware-action-guard.py) holds this gate. Its confirmation is the acknowledgement for that one command.

## Three Claims

| Claim | Evidence that supports it | What it never proves |
|---|---|---|
| Passes in simulation | The bench name, the simulator and version, the exit code, and the checks that ran | That the synthesized image behaves the same |
| Programmed | The tool's own verify or read-back result, with the artifact's SHA-256 | That the board runs the image |
| Verified at run time | An observation after a power cycle, on a named board, of the behavior claimed | Any board, artifact, title or load that was not tried |

Report each with its own word: `simulated`, `programmed`, `verified`. `Works` and `tested` name none of them and are never used in a record.

## The Record

A run-time claim carries every field below. A missing field makes the claim unverified, and the record says so instead of leaving the field out.

| Field | Content |
|---|---|
| Board | Revision, serial, and every bodge on it |
| Source | Commit and clean or dirty |
| Artifact | Path, size, SHA-256 |
| Identity read back | The version or build id the running board reports, compared with the artifact's |
| Tool | Name and version |
| Interface | Port, programmer, cable |
| Command | The exact line |
| Conditions | Supply, temperature when it matters, peripherals attached, what was powered |
| Action | What the operator did, in order |
| Result | What was seen or captured, with the capture file's SHA-256 |
| Repetitions | Attempts and successes, as two numbers |
| Operator and time | Who, and when in GMT |

## What A Result Covers

- A short transfer is never evidence for a long one. A link that passes sixteen bytes has not been tested on a page, a sector or an image; state the longest transfer that passed.
- One board covers that board. One title, peripheral or display covers that one.
- A warm reset is never evidence for a cold boot, and a cold boot is never evidence for a brownout.
- An intermittent fault needs a rate before and after the change, from the same procedure. A single success after a fix proves nothing about a fault that fails one time in ten: to see a one-in-ten fault at least once with 95 percent probability takes 29 attempts.
- A capture window that starts after the event proves nothing about the event.
- A negative result counts only when the same setup has shown the positive: first reproduce the fault, then show it gone.
- The tested set is never presented as the supported set.

## Causes And Errata

- A cause is checked against the extracted netlist, the schematic or the measured signal before it enters an erratum. A plausible cause that nobody checked is written as a hypothesis, with the measurement that would settle it.
- Read the net, not the label. A net whose name suggests a sense signal can be another chip's output.
- An erratum states the symptom first, then the boards it was seen on, then the checked cause or the open hypothesis, then the workaround and how the workaround was verified.
- A workaround never retires the erratum. Only a board revision or a verified fix does, and the record names it.

## Two Operators, One Board

- The person at the bench states the board's state at the start of a session; nobody assumes the state the last session left.
- One session drives one board. Two sessions never share a programmer or a port.
- After an interrupted write, the board's content is unknown until it is read back.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| `Verified` for something only simulated or only programmed | Three claims collapsed into the strongest |
| A result with no artifact digest | Nobody can tell which image produced it |
| Reading the build id from the file instead of from the running board | Proves what was meant to run |
| A completion message printed on timeout | An unconfirmed result reported as a good one |
| A retry without a new acknowledgement | The first failure changed the board's state |
| A lab record rewritten after the fact | Append a correction with its own date |

## Verification

Before a hardware claim is published, check that every record field is present, that the digest in the record matches the artifact on disk, and that the claim uses the word its evidence supports.

## Cross-References

- [`hardware-fidelity.md`](hardware-fidelity.md): what counts as a fact about a part.
- [`rtl-fpga.md`](rtl-fpga.md): what a simulation and a timing report each prove.
- [`firmware-update-safety.md`](firmware-update-safety.md): power-loss matrices and artifact identity.
- [`verification.md`](verification.md): evidence rules shared with every other task.
