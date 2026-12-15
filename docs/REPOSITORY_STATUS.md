# iDroidOS repository status

Updated 16 December 2026.

## Verified state

The current research result is CP3-H on native ARM64 Linux. Two independent cold
runs reached SpringBoard, rendered the Home Screen, opened Settings several times,
returned through Home gestures, and rendered a new Settings process after a
controlled SIGKILL.

The CP3-H stability criterion remains open. The spontaneous Preferences SIGKILL
observed in CP3-G did not recur, so its original sender and cause are still unknown.
The CP3-H trace did identify the deliberate test signal and eight
`runningboardd` terminations of wallpaper extensions per run. Three early exits
remain unexplained in both runs: `sysstatuscheck`, `prng_seedctl`, and one
`xpcproxy` process.

The app switcher was displayed in both runs. Selecting a card was not tested because
the diagnostic guard could not identify a safe target. Physical-device operation,
Galaxy S23 installation, dual boot, and long-duration device stability remain
untested.

## Reproducible evidence

- Tested CP3-H revision: [`fc0f942`](https://github.com/MiiR0X/iDroidOS/commit/fc0f942905a916104cb1cf5aeb6bfd6ec91c4c5f).
- Published documentation revision: [`8f45ef8`](https://github.com/MiiR0X/iDroidOS/commit/8f45ef85a3d91121629c422c13e98f069e6dcdf3).
- Full CP3-H report: [`CHECKPOINT_3H_REPORT.md`](CHECKPOINT_3H_REPORT.md).
- ARM64 workflow run: [GitHub Actions run 49639881263](https://github.com/MiiR0X/iDroidOS/actions/runs/49639881263).
- Diagnostic archives: [runner 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49639881263/artifacts/16927817498) and [runner 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49639881263/artifacts/16928202676).

The CP3-H workflow verified that the `ikernel` source tree was unchanged. No
firmware, extracted binaries, encrypted diagnostic payloads, or private keys are
tracked in Git. Diagnostic archives contain encrypted raw logs and frames and are
stored by Actions for a limited retention period.

## Next diagnostic work

1. Repeat the CP3-G idle case with full stderr, signal tracing, cgroup counters,
   and at least 200 seconds of observation after the first Home gesture, without a
   control signal.
2. Capture the earliest startup exits with their complete arguments and return
   paths, especially `sysstatuscheck`, `prng_seedctl`, and `xpcproxy`.
3. Test selecting a specific switcher card and verify the resulting active app with
   a follow-up action inside that app.
4. Compare longer idle periods and repeated app cycles while separating `anon`,
   `file`, and PSS memory growth.

No `ikernel` change is justified by CP3-H alone.
