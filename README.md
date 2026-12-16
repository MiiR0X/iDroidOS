# iDroidOS

**iDroidOS is an experimental research project exploring iOS userspace execution on ARM64 Linux by reusing and adapting the existing [tiann/iDroid](https://github.com/tiann/iDroid) implementation.**

Initial target device: **Samsung Galaxy S23** (Snapdragon 8 Gen 2, Adreno 740, 8 GB RAM).

> **ARM64 Linux research update · 17 December 2026.** Both [CP3-L hosts](docs/CHECKPOINT_3L_REPORT.md) reached Home and opened Settings three times. RunningBoard terminated the first Settings process on each host. Search indexing still failed after reopening Settings. Galaxy S23 installation and dual boot remain untested.

See the [current repository status](docs/REPOSITORY_STATUS.md) for the verified state, evidence, and remaining diagnostic work.

## Project direction

The project does not aim to build a new iOS emulator from scratch. It starts from mechanisms present in [`tiann/iDroid`](https://github.com/tiann/iDroid) and investigates how to run and adapt them in a standalone ARM64 Linux environment.

The current experimental architecture keeps **Linux as the host system**:

```text
Linux kernel
  └─ Linux userspace / host services
      └─ ikernel
          └─ iOS launchd
              └─ iOS userspace
                  ├─ backboardd (panel and touch input)
                  └─ SpringBoard (interactive Home Screen)
                      └─ Settings (touch, rendering and Home gesture)
```

A future Android/iDroidOS dual-boot setup has been considered, but it is not part of the currently verified implementation.

## Current development status

The rows below describe the linked experiments. Each result applies to its tested revision.

| Checkpoint | Result |
| --- | --- |
| CP1 — initial ARM64 launch test | Exercised the ARM64 Linux/Docker environment and initial `ikernel` launch path. This did not establish a complete iOS boot. |
| CP2 — boot diagnostics | Two independent experiments reproduced the same 19-event launch sequence and reached the `tzinit` startup path. |
| CP3-A — cold ARM64 diagnostics | Two cold runs identified the same wait at an eight-byte `write_nocancel(fd=2)` call. Thread snapshots were unavailable because access to `/proc` returned EACCES. |
| CP3-D — Unix datagram write handling | **Passed 2/2.** The write returned with Darwin errno 55 (ENOBUFS) rather than waiting indefinitely; `tzinit` exited with status 0 in both cold runs. |
| CP3-D — subsequent guest execution | **Passed 2/2.** `first_guest_trap` reached 175 events in each run; guest code execution was recorded for `SpringBoard` and `backboardd`. |
| [CP3-E](https://github.com/MiiR0X/iDroidOS/actions/runs/49619570392) | Both runs delivered only the Apple logo. Each recorded seven `lockdownd` crashes after a failed socket handoff. |
| [CP3-F](https://github.com/MiiR0X/iDroidOS/actions/runs/49625234189) | Both v0.9 runs showed the Home Screen. Each `lockdownd` instance acquired three descriptors and remained alive during observation. |
| [CP3-G](https://github.com/MiiR0X/iDroidOS/actions/runs/49629979112) | Settings opened and returned to Home in both runs. In the second, the background app later received SIGKILL. |
| [CP3-H](https://github.com/MiiR0X/iDroidOS/actions/runs/49639881263) | **Partial.** Both runs preserved the General page across app switches. The earlier spontaneous SIGKILL did not recur. Three early exits remain unexplained. |
| [CP3-I](https://github.com/MiiR0X/iDroidOS/actions/runs/49794844336) | **Partial.** Both hosts completed the switcher and memory tests. One spontaneous Settings termination was traced to RunningBoard. |
| [CP3-J](https://github.com/MiiR0X/iDroidOS/actions/runs/49801276273) | **Partial.** Identified the overdue Settings task and the wallpaper metadata path in the earlier crashes. The cause of the missing metadata remains open. |
| [CP3-K](docs/CHECKPOINT_3K_REPORT.md) | Neither host confirmed Home with three Spotlight jobs allowed. Both recorded repeated fileindexerd crashes. |
| [CP3-L](docs/CHECKPOINT_3L_REPORT.md) | Both hosts confirmed Home with only IndexAgent allowed among those jobs. Settings still missed its background deadline on both. |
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

### From CP3-D to an interactive Home Screen

The last recorded `first_guest_trap` in both CP3-D runs belonged to a repeated launch of `/usr/libexec/lockdownd` (Darwin PID 101). Each run recorded seven launches and seven `boot exit status=5` events. For the first six launches, the raw Linux wait status was 133, which decodes to termination by `SIGTRAP`. The seventh launch had no recorded wait before the observation window ended.

CP3-E traced the repeated failure to descriptor transfer. Linux rejected `pidfd_getfd` and reopening the socket through `/proc` failed. CP3-F verified successful transfers on v0.9. The upgrade also changed other code, so these runs cannot isolate the effect of this fix on rendering.

### CP3-H lifecycle experiments

The [test revision](https://github.com/MiiR0X/iDroidOS/commit/fc0f942905a916104cb1cf5aeb6bfd6ec91c4c5f) adds two observers and a workflow on top of CP3-G. The `ikernel` source tree is unchanged. The experiment uses one fresh Docker volume per ARM64 host, observes Linux signal and memory events, and correlates them with process identities and panel frames.

In each run, the same Settings process handled the first three opens. Returning from World Clock with a horizontal swipe restored General. The app switcher displayed both cards, but the client skipped card selection because it could not identify a safe target. After a further 150 seconds on the Home Screen, the test client deliberately sent SIGKILL to the background Settings process. Both runs then produced a new process and a rendered Settings list.

The CP3-G sender remains unknown. The CP3-H traces identify the test client and eight separate terminations of wallpaper extensions by `runningboardd` per run. Neither run showed a restart of SpringBoard, backboardd or lockdownd. H4 remains **FAIL** because `sysstatuscheck`, `prng_seedctl` and one `xpcproxy` instance returned unexplained nonzero exit codes during startup. [CP3-I](docs/CHECKPOINT_3I_REPORT.md) followed up on all three exits and extended the idle window to 240 seconds.

See the [report](https://github.com/MiiR0X/iDroidOS/blob/cp3h-lifecycle/docs/CHECKPOINT_3H_REPORT.md) for the full results, exact SHA, limits and links to both diagnostic archives. Raw traces and frames are encrypted. The repository contains no firmware.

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

The CP3-H workflow and observers are on [`cp3h-lifecycle`](https://github.com/MiiR0X/iDroidOS/tree/cp3h-lifecycle). Use the tested SHA in the report to reproduce the measurements. The README on other branches summarizes these results without merging the experimental code.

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
