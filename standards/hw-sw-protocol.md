# Hardware and Software Protocol

## Scope

Loaded on demand for a wire protocol between a processor and programmable logic, between two microcontrollers, or between a device and a host tool: opcodes, registers, capability bits, frames and checksums.

## Core Rule

One table defines the protocol. Firmware, RTL, host tools and the document are each checked against that table, and a change to one side that leaves another behind fails a test.

## The Table

- Every opcode, register and capability bit is one row: value, name, direction, payload length, length encoding, minimum revision, capability bit, and what happens when it is unsupported.
- The table is machine-readable and committed. Constants on each side are generated from it, or a test extracts them from the source and compares.
- A test fails when an opcode exists in only one of the three places, when two names share a value, or when a length encoding differs. Run the extraction against a planted mismatch first, so a parser that finds nothing cannot pass.
- A removed opcode keeps its row, marked reserved. Its value is never reused.

[`tools/protocol-parity.py`](../tools/protocol-parity.py) does this for a CSV table, C constants, Verilog constants and case labels, and a Markdown table. It exits 1 on an opcode missing from any source, and 2 when a source yields none:

```bash
python3 tools/protocol-parity.py --prefix OP_ opcodes.csv opcodes.h decoder.sv protocol.md
```

## Framing And Lengths

| Rule | Reason |
|---|---|
| Each opcode states whether its length field is N or N minus 1, and a test covers length 1 and the maximum | Two encodings in one protocol is the easiest off-by-one to ship |
| Byte order, bit order, clock edge and idle level are in the table | Each side can be self-consistent and still wrong |
| The checksum states what it covers: header, payload, or both | A command whose header is outside the checksum can be corrupted into another command |
| A destructive command is covered by its checksum in full, address and length included | A flipped address bit erases the wrong sector |
| A frame ends on a defined boundary, and the last item of a frame is committed before the boundary clears state | The final byte is the one that is lost |
| Reserved bits are written as zero, and a read with one set is rejected | Otherwise they can never be used later |

## Capability And Compatibility

- Every opcode past the first release is gated on a capability bit. An absent bit is normal, never an error.
- A capability read is repeated and compared before it is trusted, reserved bits make it invalid, and its result is never cached across a reset of the other side.
- Test both directions: new firmware with old logic, and old firmware with new logic. State which pairs are supported, and what the unsupported ones do.
- An unknown opcode parks the receiver until the next frame boundary and is counted. It never leaves the parser where payload bytes run as commands.
- A version or identity is read back from the running part before any command that depends on it.

## Integrity

- A value that steers an action is read twice or carries a checksum. A link that has shown one corrupted read is treated as corrupting.
- A write that matters is read back and compared. A status bit alone proves the command was accepted, not that the data arrived.
- A transfer's length is part of what was tested: a short transfer is never evidence for a long one, as [`bench-evidence.md`](bench-evidence.md) sets out.
- A retry is bounded and safe to repeat, or is preceded by a query of what already happened.

## Addresses

- The driver bounds every address from below and above, including address plus length, checked as `length <= end - address` after `address` is in range.
- The width the wire carries is checked against the width the caller passes. A caller's `0x1000000` on a 24-bit wire is sector 0.
- Regions that must survive, such as a boot image, are refused by the driver itself, not by its callers.

## Host Tools

- A completion the device did not confirm exits non-zero.
- A lost final acknowledgement is resolved by asking the device, never by assuming either outcome.
- A read split across two reads is joined before it is parsed.
- A key or command documented for users is never taken by a diagnostic.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| The same constant typed in C, in RTL and in a document | They diverge at the next change |
| Treating a missing capability as a fault | Breaks every older board |
| `default: state <= IDLE` on an unknown opcode inside a frame | Payload becomes commands |
| Trusting one read of a capability or identity register | One corrupted read enables what is not there |

## Verification

A protocol change is done when the parity test passes after having been seen to fail, both compatibility directions have a test, and the document's table is regenerated or compared in CI.

## Cross-References

- [`rtl-fpga.md`](rtl-fpga.md), [`embedded-c.md`](embedded-c.md), [`firmware-update-safety.md`](firmware-update-safety.md).
