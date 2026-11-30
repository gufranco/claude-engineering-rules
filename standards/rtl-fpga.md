# RTL and FPGA

## Scope

Loaded on demand for Verilog, SystemVerilog or VHDL, timing constraints, pin and PLL configuration, simulation benches, and any decision about a bitstream. Modelling a historic part is covered by [`hardware-fidelity.md`](hardware-fidelity.md).

## Core Rule

RTL is correct in three places at once: in simulation, in the timing report, and on the pads. A result from one is never reported as a result from another, and every clock, reset and crossing has a written owner.

## Sources

| Key | Document |
|---|---|
| TC | Efinity Timing Closure User Guide, UG-EFN-TIMING-v7.0, November 2024 |
| SY | Efinity Synthesis User Guide, v4.7 |
| UG | Efinity Software User Guide, v18.1 |
| DS | T120 Data Sheet, v4.0 |
| AXI | AMBA AXI Protocol Specification, ARM IHI 0022 Issue L, 2025-08-27 |
| I2C | Understanding the I2C Bus, Texas Instruments SLVA704 |
| M | Mechanism: an engineering rule with no normative sentence behind it, its reason stated beside it |

The vendor documents are copyrighted, so they are cited for facts and no text is copied. Language rules cite no IEEE 1800 clause, because that text was not available to read; each is marked M. The Efinity rules apply to Efinity. Under another toolchain, read that vendor's equivalent before relying on one.

## Clocks And Crossings

| Rule | Source |
|---|---|
| Every clock in the design is defined. Logic on an undefined clock gets no timing analysis and is not optimized | TC Common Mistakes, Undefined Clocks |
| A constraint period is computed from the programmed PLL registers or dividers, and a test recomputes it. A period typed by hand can pass sign-off on a slower clock than the one that runs | TC Defining Clocks gives the period formula; the check is M |
| A clock the PLL is reprogrammed to at run time is constrained at its fastest setting | M: the static report covers only what was declared |
| Every pair of clocks is either related by source or placed in a clock group, and every defined clock is named in the groups. An unmentioned clock is assumed synchronous to all others | TC Using the set_clock_groups Constraint |
| A `create_clock` with a name and no target makes a virtual clock. Read the log for each one and confirm it was meant | TC Common Mistakes, Unintended Virtual Clock |
| A clock is defined before any constraint that names it | TC Common Mistakes, Incorrect Constraint Order |
| `set_false_path` cuts one direction. Two directions need two constraints or a clock group | TC Setting Constraints for Unrelated Clocks |
| Closing timing with `set_max_delay` or `set_min_delay` can hide a real violation and needs a written reason | TC Understanding Min and Max Delays |
| A single-bit crossing goes through at least two registers in the receiving domain, marked `(* async_reg = "true" *)`, before any logic or edge detection reads it | TC Clock Synchronizers; SY async_reg |
| A multi-bit crossing uses a handshake, a gray-coded counter or an asynchronous FIFO, never one synchronizer per bit | M: bits arrive on different edges |
| Board inputs and outputs carry input and output delays from the interface file, plus board delay where the block is not synchronized | TC Constraining I/O |
| No derived clock from logic or a ripple divider where a clock enable will do. A core that samples a clock as data on a master clock keeps it as data, never as a clock net | M: skew and an unconstrained domain |
| A clock enable honors the spacing the core it feeds requires, checked by an assertion | M: two enables on consecutive edges can break a multicycle core |

## Resets

| Rule | Source |
|---|---|
| `LOCKED` is asynchronous, can pulse shorter than the output clock, and stays high when the reference stops. Synchronize and stretch it, and never use it as the only proof of a running clock | DS PLL pins and footnote 5 |
| Hold the PLL in reset until its reference is stable, and assert its reset when the reference selection changes | DS PLL pins, RSTN |
| A PLL or peripheral programmed over a bus releases reset only after every write was acknowledged. An open acknowledge lets a failed write through | M: the reset then starts logic on the wrong clock |
| Keep the interface to the FPGA in reset until the configuration time after `CDONE` has elapsed | DS Timing Parameters for All Modes, tUSER notes |
| A reset pin reaches logic through a synchronizer: asserted asynchronously, released synchronously in each domain | M: release near an edge leaves registers in different states |
| Prefer synchronous resets, and never use both set and reset on one register | SY Flip-Flop Guidelines |
| A change to reset lists every block the reset must reach, and a bench checks each one. A block left running against a restarted partner is a defect even when both work alone | M |
| A core's reset output never feeds that core's own reset. A core that can reset its peripherals would restart itself on that instruction | M |
| A core that runs its own clock keeps the one its upstream uses; a different clock needs its own timing proof and test | M |

## Logic

| Rule | Source |
|---|---|
| Sequential logic uses nonblocking assignment and combinational logic uses blocking, in `always_ff` and `always_comb` where the language allows. A RAM inference template that the vendor documents with blocking writes is the one exception | M; SY Inferring RAM |
| Every branch of an `if` or `case` assigns every output. A missing one infers a latch built from lookup tables, and the loop it creates is cut at an arbitrary point in timing | SY Latches; TC Latches and Combinational Loops |
| Never use `full_case` or `parallel_case`. They tell synthesis something simulation does not check | SY Synthesis Pragmas |
| Widths match on both sides, constants are sized, and a signed operation has every operand signed. `` `default_nettype none `` opens every owned file | M: an implicit one-bit net is silent |
| No input of an instance is left open. Synthesis only warns | UG messages EFX-0202 and EFX-0203 |
| No functional assignment inside `translate_off`. Registers power up to 0 on this family, so a simulation-only initial value must equal what the device does, or come from reset | SY translate_on, translate_off |
| A RAM that is not initialized holds undefined content. Initialize it, or write before read | DS Embedded Memory note; SY skip_ram_init |
| A RAM with two clocks returns undefined data when both ports touch one address. Prove the addresses differ, or add the arbitration | SY Inferring RAM, READ_UNKNOWN |
| A ROM or RAM image load is checked for non-zero content in simulation and in the build log | M: a missing file is all zeros, and the design still builds |
| Tri-state lives at the pad. Inside, a bus is a multiplexer with a defined value when nothing drives it, chosen to match the part being modelled | SY Tri-State Buffers; the value is M |
| Saturation is tested at both limits, with the expected literal at the output | M: an overflow that returns 0 or -1 reads as silence or noise |

## Buses And Protocols

| Rule | Source |
|---|---|
| `VALID`, once asserted, stays asserted with its payload stable until a clock edge samples `READY` with it, and never waits for `READY` first | AXI A2.2 and Figure A2.2 |
| A state leaves a request only on the sampled handshake, never on `READY` alone | M: the request may not have been seen |
| Every bus wait has a timeout with a defined recovery | M: one lost beat freezes the pipeline |
| An I2C or similar transfer is complete only after the acknowledge bit was sampled and was low; a NACK has its own path | I2C section 2.3 |
| An unknown opcode parks the parser until the next frame boundary. It never falls back to idle, where its payload runs as commands | M |
| A strobe that commits data survives the deassertion that ends the frame: the last item of a transfer has a bench | M: chip select and the last write race |

## Pads And Device

| Rule | Source |
|---|---|
| Pin direction is checked against every file that states it: the interface file, the peripheral file and the schematic. Two files that disagree is a stop | M |
| No pad drives a net that another chip drives, in any board state, including configuration and a cable attached to a service port | M: contention damages parts |
| Pad states during reset and configuration come from the data sheet table, and the board is safe in each | DS I/O Pin States |
| The device timing model equals the speed grade on the bill of materials. Any file that names another grade is a stop | UG Project Tab; the comparison is M |
| Configuration pins keep their function after user mode, or the sharing is written down with the board state that makes it safe | M |

## Project Files And Build

| Rule | Source |
|---|---|
| A build id covers committed inputs: source files, constraints, pin files, generated IP and submodule commits. It never depends on which submodules happen to be checked out | M: the same commit must give one id everywhere |
| A committed bitstream carries its build id, and CI recomputes it. Any tracked edit under the project makes the bitstream stale until it is rebuilt | M |
| Regenerating from a scripting file is compared with the committed peripheral file before it replaces it. A file that would drop a setting is not a source | M |
| Generated IP is never edited by hand. Change the generator input | M |
| A core-variant define has one owner file, and every variant elaborates in CI, used or not | M |
| A file forked from a submodule names its base commit and its delta, and is compared again on every submodule update | M: the update silently misses it |
| `-text` and line-ending attributes are kept; a formatter never runs over vendor or forked files | M |

## Timing

| Rule | Source |
|---|---|
| Read every SDC message in the log, and resolve each one | TC SDC Warnings |
| Read setup and hold. The clock frequency summary shows setup only | TC Clock Frequency Summary, note |
| Every build reports worst setup and hold slack per clock relationship, beside a recorded baseline. A release gate fails on negative slack | M |
| A design shipped with negative slack has a written acceptance naming the path, the value and the board evidence, and the value may not get worse | M |
| A slack figure quoted in a document names the build id it came from | M |

## Simulation

- A bench is self-checking, bounded in time, and exits non-zero on failure. Anything else is labelled waveform-only and is not evidence.
- Every bench is in CI. A bench that does not build is deleted or repaired, never left.
- Expected values at pins and buses are literals from a specification or a trace, never read from the design under test.
- Choose the simulator by the question: an event-driven simulator for delays, tri-state and unknown values; a compiled two-state simulator for speed and lint. A race, an X or a tri-state claim is never settled in a two-state run.
- Randomize reset values and memory contents where the simulator can, because zero hides missing initialization.
- Concurrent assertions hold protocol rules: handshake stability, one-hot states, no write while full.
- Coverage is line, toggle and protocol coverage, as [`embedded-testing.md`](embedded-testing.md) sets it. Toggle coverage never shows that two events overlapped.
- A formal proof states its depth, its assumptions and what they exclude. A bounded proof is not a proof past the bound.
- Simulation and synthesis see the same code for every function. A module that differs between the two is a module with no test.

## Forbidden Patterns

| Pattern | Reason |
|---|---|
| `set_false_path` added to make a report pass | Hides the crossing instead of fixing it |
| `#1` delays to fix a simulation race | The race is in the silicon too |
| `if (RESET)` fed from a button with one register or none | Metastability at the widest fan-out |
| `initial` as the only reset of state that must restart | It runs once, at configuration |
| `assign x = cond ? y : 'bz` inside the fabric | There is no internal tri-state |
| A passing build quoted as timing closure | Place and route finishes with negative slack |

## Analyzers

At the end of a turn, [`hooks/immutability-analyzers.py`](../hooks/immutability-analyzers.py) runs `verilator --lint-only -Wall` on every edited Verilog file and on its version at the last commit. A warning the last commit lacks blocks; the rest is the baseline. It also reads each tracked build manifest: a negative slack is reported beside the value at the last commit, and a slack worse than that value blocks.

## Verification

A change is done when every bench passes, lint adds no warning over the recorded baseline, the timing report is read for setup and hold against its baseline, the build id matches the committed inputs, and hardware claims carry a record from [`bench-evidence.md`](bench-evidence.md).

## Cross-References

- [`hw-sw-protocol.md`](hw-sw-protocol.md): the contract with the firmware on the other side.
- [`clean-room.md`](clean-room.md): forked sources, boot programs and licences.
