# RTK - Rust Token Killer

**Usage**: Token-optimized CLI proxy with 60 to 90 percent savings on dev operations.

## Meta Commands, always use rtk directly

```bash
rtk gain              # Show token savings analytics
rtk gain --history    # Show command usage history with savings
rtk discover          # Analyze Claude Code history for missed opportunities
rtk proxy <cmd>       # Execute raw command without filtering (for debugging)
```

## Installation Verification

```bash
rtk --version         # Should show: rtk X.Y.Z
rtk gain              # Should work (not "command not found")
which rtk             # Verify correct binary
```

**Name collision**: If `rtk gain` fails, you may have the `reachingforthejack/rtk` Rust Type Kit installed instead.

## Hook-Based Usage

In auto mode, commands run exactly as written, because a hook that changes a reviewed command voids that review. Call `rtk` directly when the output will be large: `rtk git log`, `rtk git diff`, `rtk grep`, `rtk read`, and test or lint runs. Never prefix a command whose exact output a script parses.

In every other mode, the hook rewrites supported commands on its own: `git status` becomes `rtk git status`.

Run `rtk --help` for the full command reference.
