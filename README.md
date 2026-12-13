# iDroidOS

**iDroidOS is an experimental research project exploring iOS userspace execution on ARM64 Linux by reusing and adapting the existing [tiann/iDroid](https://github.com/tiann/iDroid) implementation.**

The initial target device is the **Samsung Galaxy S23** (Snapdragon 8 Gen 2, Adreno 740, 8 GB RAM).

> **Current status:** this repository does not yet demonstrate a complete iOS boot. The current Linux boot experiments reach `tzinit`, but have not reached `backboardd` or SpringBoard. iDroidOS is not a ready-to-install operating system, and Dual Boot is a future architectural direction, not an implemented feature.

## Project direction

The project does not aim to build a new iOS emulator from scratch. It starts from the mechanisms already present in `tiann/iDroid` and investigates how to run and adapt them in a standalone ARM64 Linux environment.

The current architecture keeps **Linux as the host system**:

```text
Linux kernel
  └─ Linux userspace / host services
      └─ ikernel
          └─ iOS launchd
              └─ iOS userspace
                  └─ SpringBoard (not reached yet)
```

A future Android/iDroidOS dual-boot setup has been considered, but it is not part of the currently working implementation.

## Current development status

**Last documented checkpoint: CP3-A Preflight, 13 December 2026.**

| Checkpoint | Result |
| --- | --- |
| CP1 — initial ARM64 launch test | The ARM64 Linux/Docker environment and the initial `ikernel` launch path were exercised. This did not establish a complete iOS boot. |
| CP2 — boot diagnostics | Two independent experiments reproduced the same 19-event launch sequence. `fsck` completed successfully; `tzinit` was spawned and reached Mach-O mapping, dyld handoff, and `first_guest_trap`. |
| CP3-A — diagnostic preparation | Read-only process and thread diagnostics for `tzinit` were prepared. |
| CP3-A — infrastructure preflight | Two independent ARM64 runners passed the readiness checks. **The preflight ran zero cold boot experiments.** |
| SpringBoard / target phone | Not reached / not tested on the Galaxy S23. |

### What CP2 established

Both CP2 runs reached `tzinit` (PID 18) after the same preceding boot sequence. The last normally completed process was `aidearlyboot` (PID 17). No subsequent `backboardd` or `SpringBoard` process was observed.

The last recorded BSD error in both logs was `readlink(58)` with Darwin errno 2. **There is not enough evidence to say that this error caused the stall.** The experiments ended at the 30-minute limit; the containers were not reported as OOM-killed.

### What CP3-A Preflight established

The two ARM64 runners passed the updated infrastructure checks, including Linux architecture, Docker availability, storage checks, temporary-file I/O, and artifact round-trip verification.

This was an infrastructure-only preflight. It did **not** run the iDroidOS Docker image, `launchd`, or `tzinit`; it did not modify `ikernel`; and it did not collect new boot-thread observations.

## Next objective

The immediate objective is to determine what the `tzinit` threads are doing when boot progress stops.

After separate authorization for CP3-A, the plan is to:

1. Recheck the available storage on each runner immediately before the experiment.
2. Run one cold experiment on each of two independent ARM64 runners.
3. Collect read-only thread/process state, timestamps, boot logs, and container state.
4. Preserve the logs and containers, then compare the two runs.
5. Use the evidence to define the next diagnostic step (CP3-B).

If a runner fails its preflight checks, the experiment must not run on that machine.

## Reproducibility rules

- Do not rewrite `ikernel` without diagnostic evidence.
- Keep diagnostics separate from implementation changes.
- Do not start experiments without separate authorization.
- Preserve existing logs and workflow artifacts.
- Record and verify the exact commit SHA used for every experiment.
- Keep confirmed results separate from hypotheses.
- Do not describe `launchd` startup as a successful iOS boot.
- Do not move to Galaxy S23 testing until there is a reliable and safe experimental environment.

## Technical notes and experiment records

The detailed CP3-A documents are maintained on the [`cp3a-preflight` branch](https://github.com/MiiR0X/iDroidOS/tree/cp3a-preflight):

- [CP3-A Preflight report](https://github.com/MiiR0X/iDroidOS/blob/cp3a-preflight/docs/CHECKPOINT_3A_PREFLIGHT.md) — runner readiness, storage budget, and artifact verification.
- [CP3-A read-only diagnostics](https://github.com/MiiR0X/iDroidOS/blob/cp3a-preflight/docs/CHECKPOINT_3A_READONLY_DIAGNOSTICS.md) — available observations, limitations, and the planned `tzinit` investigation.

Previous workflow records:

- [CP1 — initial ARM64 launch test](https://github.com/MiiR0X/iDroidOS/actions/runs/49100371797/job/151036871460)
- [CP2 — two boot-diagnostic runs](https://github.com/MiiR0X/iDroidOS/actions/runs/49103064176)
- [CP3-A — infrastructure preflight](https://github.com/MiiR0X/iDroidOS/actions/runs/49155408612)

For the upstream implementation and its original documentation, see [tiann/iDroid](https://github.com/tiann/iDroid). The upstream project and this research fork should not be treated as having the same development status.

## Legal

iDroidOS is an independent research fork and is not affiliated with or endorsed by Apple or Google. iOS and iPhone are trademarks of Apple Inc.; Android is a trademark of Google LLC.

This repository is based on [tiann/iDroid](https://github.com/tiann/iDroid). Review the repository's [LICENSE](LICENSE), upstream notices, and the applicable licenses of third-party components before using or distributing the code.
