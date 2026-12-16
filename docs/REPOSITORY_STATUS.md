# iDroidOS repository status

Updated 16 December 2026.

## Verified state

The [CP3-K Spotlight experiment](CHECKPOINT_3K_REPORT.md) failed on both hosts.
The panel received one frame per host and never confirmed Home during observation.
fileindexerd crashed repeatedly. CP3-J remains the last interactive baseline.

Two native ARM64 Linux hosts completed [CP3-J](CHECKPOINT_3J_REPORT.md).
One Settings process missed its background deadline while indexing search data.
The other reported the same expiration warning, ended the task and survived.
Both reported repeated Core Spotlight errors. The earlier CollectionsPoster
exceptions named one missing wallpaper metadata path. Neither CP3-J host
reproduced the exception.

Two independent native ARM64 Linux hosts completed CP3-I. Both selected the
Settings card, returned from General to the Settings list, completed four
open/Home cycles and responded to a final touch after 17 minutes. SpringBoard,
backboardd and lockdownd retained their process identities.

On host 1, runningboardd terminated Settings 33.105 seconds after the first Home
gesture because a background assertion had timed out. Settings reopened with a
new PID. On host 2 the same process survived. CP3-I did not capture the task name.
The sender in the earlier CP3-G case is still unknown.

Both hosts showed three early nonzero exits. Host 1 also recorded 12
CollectionsPoster breakpoints. The short memory comparison cannot exclude slow
leaks. Device installation, dual boot and long-term stability remain untested.

## Reproducible evidence

- [CP3-J run](https://github.com/MiiR0X/iDroidOS/actions/runs/49801276273) on [b170960](https://github.com/MiiR0X/iDroidOS/commit/b17096082ed29d296b1befd83585f02ef94491aa) with [archive 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49801276273/artifacts/17002876495) and [archive 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49801276273/artifacts/17004545349).
- [CP3-I report](CHECKPOINT_3I_REPORT.md) for [8630d85](https://github.com/MiiR0X/iDroidOS/commit/8630d85b10801f6f73c66f886d338e1eea7ffe01).
- [CP3-I run](https://github.com/MiiR0X/iDroidOS/actions/runs/49794844336) with [archive 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49794844336/artifacts/16999527252) and [archive 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49794844336/artifacts/16999955743).
- Tested CP3-H revision: [`fc0f942`](https://github.com/MiiR0X/iDroidOS/commit/fc0f942905a916104cb1cf5aeb6bfd6ec91c4c5f).
- Published documentation revision: [`8f45ef8`](https://github.com/MiiR0X/iDroidOS/commit/8f45ef85a3d91121629c422c13e98f069e6dcdf3).
- Full CP3-H report: [`CHECKPOINT_3H_REPORT.md`](CHECKPOINT_3H_REPORT.md).
- ARM64 workflow run: [GitHub Actions run 49639881263](https://github.com/MiiR0X/iDroidOS/actions/runs/49639881263).
- Diagnostic archives: [runner 1](https://github.com/MiiR0X/iDroidOS/actions/runs/49639881263/artifacts/16927817498) and [runner 2](https://github.com/MiiR0X/iDroidOS/actions/runs/49639881263/artifacts/16928202676).

The CP3-H through CP3-J workflows verified that the `ikernel` tree was unchanged. No
firmware, extracted binaries, encrypted diagnostic payloads, or private keys are
tracked in Git. Diagnostic archives contain encrypted raw logs and frames and are
stored by Actions for a limited retention period.

## Next diagnostic work

1. Compare Spotlight service availability, indexing completion and background
   task release in a controlled experiment with a disposable Data volume.
2. Trace the full wallpaper descriptor path from creation to opening if the
   CollectionsPoster exception recurs.
3. Repeat the memory test over more cycles.
