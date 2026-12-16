# Exynos7420 local C2 trial

## Hypothesis

The Pro 5 idle counter can increase without powering an Apollo core down. Samsung's
M576 kernel performs local PMU preparation before `cpu_suspend()`: it sets the
Apollo L2 standby option, programs each CPU's reset/call durations, clears that
CPU's `LOCAL_PWR_CFG` request, saves context, then calls the legacy PSCI function
with raw state 0. It restores the local power request after resume. Mainline's
generic PSCI cpuidle driver only makes the PSCI call, so its state counter alone
does not reproduce that path. Evidence: local vendor commit
`2d3fa1ca1fbc8b52c75b2bcc3784b7e52085768b`, files
`drivers/cpuidle/cpuidle-exynos64.c`, `arch/arm64/mach-exynos/pmu.c`, and
`arch/arm64/mach-exynos/pmu_cal_sys_exynos7420.c`.

## Candidate behavior

The r78 local-only driver mirrors only the Apollo per-core C2 preparation and
resume sequence. It leaves CPU0 awake for `bc_hrtimer`, restricts C2 to Apollo
secondary CPUs, uses raw state 0 with the legacy `0xC4000001` PSCI function ID,
and leaves C2 disabled by default. It does not request cluster power-down,
system LPM, clock changes, voltage changes, or Atlas states.

## Validation

First verify the new kernel boots with C2 disabled and USB ECM/SSH, UFS, Wi-Fi,
thermal reading, and systemd remain healthy. Then enable C2 on CPU5 only. The
hardware gate is repeated read-only sampling of Apollo CPU1 PMU status while the
CPU is idle: observe whether the status reaches the documented off value, and
confirm CPU5 reliably resumes and its cpuidle time increases without timer, RCU,
storage, network, or kernel errors. Only after that compare temperature over
equal quiet intervals in the same boot. Record the TMU output as a temperature
trend, not as an A53-local sensor reading.

The trial is inconclusive if CPU status remains on, if wake reliability is not
established, or if temperature does not move beyond sensor quantization and
ambient drift. Do not add Atlas, cluster, system-LPM, CPU frequency, or external
clock changes to this candidate.

## Current baseline

### r78 result and r79 prerequisite

r78 (`7.3.8+8c5e076-dirty`) booted with C2 disabled; four A53 CPUs, USB SSH,
UFS, Wi-Fi and systemd remained available. During a 20-second CPU5-only enable
window, C2 usage/time/rejected remained zero. All 989 PMU status samples retained
low nibble `0xf`; TMU0 stayed 52 degrees C. Restoring `disable=1` succeeded. A
second brief window with WFI disabled also left C2 usage zero; both state disable
flags were restored. Neither trial proves the C2 finisher ran. Raw logs are in
ignored `out/r78-cpu5-c2-trial.jsonl`.

Code inspection identifies a prerequisite: when only CPU5 requests a timer-
stopping state, `bc_hrtimer` arms its timer on CPU5; `broadcast_needs_cpu()` then
returns busy and cpuidle falls back to WFI. Keeping CPU0 awake alone does not
guarantee a working broadcast. This is a code-based explanation, not a function
trace proving each fallback. Dropping TIMER_STOP is not part of a built or
tested candidate.

r79 adds a board-only late platform driver for MCT global comparator 0. It keeps
CNTPCT timekeeping and architectural local clockevents unchanged, checks that
the existing 24 MHz FRC is running, and performs a 10 ms hardware IRQ self-test
before registering an independent oneshot broadcast clockevent. G0 IRQ SPI 112
is decoded from the stock M576 DT interrupt-map: entry 0 maps to 0x70. It does
not instantiate the early MCT timer driver, local MCT channels or a clocksource.
C2 remains default-disabled. First validate normal boot and broadcast IRQ, then
restore r76 to sda26 before a bounded CPU5 C2 trial.

The rollback r76 image is 17,502,208 bytes; verify its full length, not the r78
candidate length. No temperature improvement has yet been demonstrated.

At 2026-12-16, device was reachable on r76 (`7.3.8+3a729c3-dirty`), boot ID
`68a1b4a5-8112-4705-ab86-91e6a2d6247e`, CPUs `0,5-7`, load 0.00, TMU0 50°C,
`bc_hrtimer` broadcast timer, and Apollo BUCK3 at 925 mV. Read-only PMU samples
showed CPU configuration requests `0x8000000f`, secondary CPU options
`0x10010103`, Apollo L2 option `0x00020010`, and CPU duration registers
`0xffffffff`. The driver checks the option prerequisites, applies the vendor
Apollo L2 option and duration setup, and keeps the C2 state disabled until
manual validation. Raw clock, regulator, idle, and kernel log snapshots are in
ignored `out/r76-live-heat-baseline.txt`; no user identifiers are included.

## r79 result and r80 test gate

r79 (7.3.8+7b74301-dirty), image 17,436,672 B, SHA-256
d3f7e6cee7f89f3a04729c17767c52c20825fba3faf543d919f8ae7d34afc25a,
passed the MCT G0 IRQ self-test and retained CNTPCT timekeeping. Before C2
trials the entire r76 image was restored and read back on sda26.
CPU5 entered C2 521 times over 20 seconds (19,947,518 us residency); 968/989
PMU samples read 0x10490000 with the local request cleared, versus low nibble
0xf before/after. CPU6 and CPU7 independent ten-second tests also powered off
and resumed. Logs: out/r79-cpu5-c2-trial.jsonl and
out/r79-c2-three-core-temperature.jsonl (ignored, local only).

A 120/300/120 second WFI/C2/WFI comparison on CPU5/6/7 completed without
reboot. All four A53 CPUs stayed online; all three C2 flags were restored
to disabled. The enabled phase showed 50–51 C, versus 51 C baseline, with
50 C continuing during recovery. This does not establish a reversible
thermal improvement. Hardware power-down is proven; heat is not resolved.

r80 (source 66d5476) expands C2 eligibility to the boot A53 (logical CPU0).
It uses the identical per-core PMU/firmware path and independent MCT wakeup.
All C2 states remain OFF by default. No CPD, system LPM, PLL, voltage, or
peripheral changes. After normal boot and rollback readback, first test CPU0
alone for twenty seconds while the PMU collector is pinned to CPU5. Require
physical off samples, successful wake and restored flags, rising MCT IRQs,
and healthy USB/UFS/kernel logs before enabling C2 on all four cores.
