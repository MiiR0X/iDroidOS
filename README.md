# iDroidOS

**iDroidOS is an experimental research project exploring iOS userspace execution on ARM64 Linux by reusing and adapting the existing [tiann/iDroid](https://github.com/tiann/iDroid) implementation.**

Initial target device: **Samsung Galaxy S23** (Snapdragon 8 Gen 2, Adreno 740, 8 GB RAM).

> **Current status (15 December 2026):** Two independent cold ARM64 runs have passed the CP3-D boot milestone. In both runs, `tzinit` exited successfully and guest code execution was confirmed for `SpringBoard` and `backboardd`. Frame output, a visible graphical interface, and input readiness have **not** been verified. Repeated `lockdownd` crashes with `SIGTRAP` are the next investigation target. This is not yet a verified, usable iOS desktop or a ready-to-install operating system.

## Project direction

The project does not aim to build a new iOS emulator from scratch. It starts from mechanisms present in [`tiann/iDroid`](https://github.com/tiann/iDroid) and investigates how to run and adapt them in a standalone ARM64 Linux environment.

The current experimental architecture keeps **Linux as the host system**:

```text
Linux kernel
  └─ Linux userspace / host services
      └─ ikernel
          └─ iOS launchd
              └─ iOS userspace
                  ├─ backboardd (guest code execution reached)
                  └─ SpringBoard (guest code execution reached)
                      └─ frame output / interactive UI (not verified)
```

A future Android/iDroidOS dual-boot setup has been considered, but it is not part of the currently verified implementation.

## Current development status

**Latest completed milestone: CP3-D, 15 December 2026.**

| Checkpoint | Result |
| --- | --- |
| CP1 — initial ARM64 launch test | Exercised the ARM64 Linux/Docker environment and initial `ikernel` launch path. This did not establish a complete iOS boot. |
| CP2 — boot diagnostics | Two independent experiments reproduced the same 19-event launch sequence and reached the `tzinit` startup path. |
| CP3-A — cold ARM64 diagnostics | Two cold runs identified the same wait at an eight-byte `write_nocancel(fd=2)` call. Thread snapshots were unavailable because access to `/proc` returned EACCES. |
| CP3-D — Unix datagram write handling | **Passed 2/2.** The write returned with Darwin errno 55 (ENOBUFS) rather than waiting indefinitely; `tzinit` exited with status 0 in both cold runs. |
| CP3-D — subsequent guest execution | **Passed 2/2.** `first_guest_trap` reached 175 events in each run; guest code execution was recorded for `SpringBoard` and `backboardd`. |
| Graphical output / input | Not verified. No confirmed frame output or interactive Home Screen. |
| `lockdownd` stability | Unresolved. Repeated launches ended in `SIGTRAP`; the cause and impact on the interface are not established. |
| Galaxy S23 device validation | Not yet performed. |

### CP3-D: resolving the `tzinit` wait

In CP3-A, both cold runs reached an eight-byte write to guest file descriptor 2 through `write_nocancel`, with no recorded return. The CP3-C investigation associated the wait with a full local Unix datagram socket: the receiver socket at `/private/var/run/syslog` was held by `launchd`, and thread snapshots showed the sender waiting in `unix_wait_for_peer`.

The CP3-D patch adds 20 lines across two `ikernel` files. It routes local datagram writes through the existing datagram-send path and makes the send nonblocking for that operation. On Linux `EAGAIN`, the guest receives Darwin `ENOBUFS` (55). The change does not add program-, PID-, path-, or descriptor-specific conditions.

A separate host regression test reproduced the full-queue wait and verified the scalar and vector write paths, the nonblocking error, and delivery after queue space became available. File and pipe writes, descriptor errors, and relevant socket behavior were also checked.

In both independent cold ARM64 runs:
- the eight-byte write returned with errno 55;
- `tzinit` (Darwin PID 18) exited with status 0, confirmed by `wait`;
- the next launchd child executed;
- guest code execution was recorded for both `SpringBoard` and `backboardd`;
- neither process was recorded exiting before the experiment's observation window ended.

The two runs used separate ARM64 hosts, boot IDs, containers, and anonymous `/data` volumes. The `ikernel` hash was identical in both runs. The experiment stopped after its observation window; this is evidence of process execution, not proof of a functioning graphical interface.

### Remaining CP3-D findings

The last recorded `first_guest_trap` in both runs belonged to a repeated launch of `/usr/libexec/lockdownd` (Darwin PID 101). Each run recorded seven launches and seven `boot exit status=5` events. For the first six launches, the raw Linux wait status was 133, which decodes to termination by `SIGTRAP`. The seventh launch had no recorded wait before the observation window ended.

The signal's cause and the effect of these restarts on the interface are unknown. Other nonzero child wait statuses and IOKit property lookup errors were recorded, but the available summaries do not establish a connection to frame output or UI readiness.

## Next objective: CP3-E

CP3-E is the next proposed investigation; it has **not** been authorized or run.

Its objectives are:

1. Enable the existing `--log frames` path and determine whether SpringBoard produces frames.
2. Check frame delivery separately from process presence and guest-code execution.
3. Investigate input responsiveness separately; do not infer it from frame output.
4. Capture the address and execution context of the first `SIGTRAP` in `lockdownd`, before its restart.
5. Preserve logs and artifacts and distinguish confirmed observations from hypotheses.

No CP3-E result should be claimed until the experiment is explicitly authorized, executed, and its artifacts reviewed.

## Reproducibility and change-control rules

- Do not modify `ikernel` without diagnostic evidence.
- Keep diagnostic experiments separate from implementation changes.
- Do not start experiments without separate authorization.
- Preserve existing logs, containers, and workflow artifacts.
- Record and verify the exact commit SHA used for every experiment.
- Keep confirmed results separate from hypotheses.
- Distinguish process creation, guest-code execution, frame output, and interactive UI readiness.
- Do not describe the system as a working iOS port or Home Screen until those capabilities are directly verified.
- Do not move to Galaxy S23 device testing until there is a reliable and safe experimental environment.

## Technical notes and experiment records

The CP3-D implementation is on the [`cp3d-dgram` branch](https://github.com/MiiR0X/iDroidOS/tree/cp3d-dgram).

- [CP3-D patch](https://github.com/MiiR0X/iDroidOS/commit/29c0c277b390c77cc03023485368a1a06250e5f2) — 20-line change across two `ikernel` files.
- [CP3-D ARM64 run 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49613986823) · [Artifact 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49613986823/artifacts/16917565101).
- [CP3-D ARM64 run 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49613356224) · [Artifact 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49613356224/artifacts/16915966741).

Earlier investigation records:

- [CP2 — ARM64 boot diagnostics](https://github.com/MiiR0X/iDroidOS/blob/cp3a-preflight/docs/CHECKPOINT_2_ARM64_RUN.md).
- [CP3-A — ARM64 cold-run report](https://github.com/MiiR0X/iDroidOS/actions/runs/49157785207).
- [CP3-C — Unix socket investigation](https://github.com/MiiR0X/iDroidOS/blob/cp3c-sockets/docs/CHECKPOINT_3C_SOCKETS.md).

For the upstream implementation and its original documentation, see [tiann/iDroid](https://github.com/tiann/iDroid). The upstream project and this research fork should not be treated as having the same development status.

## Legal

iDroidOS is an independent research fork and is not affiliated with or endorsed by Apple or Google. iOS and iPhone are trademarks of Apple Inc.; Android is a trademark of Google LLC.

This repository is based on [tiann/iDroid](https://github.com/tiann/iDroid). Review the repository's [LICENSE](LICENSE), upstream notices, and the applicable licenses of third-party components before using or distributing the code.
