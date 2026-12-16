#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Start CP3-H signal tracing during preparation, sample PSS of this container only."""
import os
from pathlib import Path
import runpy
import sys
import time

base = runpy.run_path(str(Path(__file__).with_name("cp3h-host.py")))
read, record = base["read"], base["record"]
base["FOCUS"].update(("sysstatuscheck", "prng_seedctl", "xpcproxy"))


def memory(group):
    rows = []
    for pid in (read(group / "cgroup.procs") or "").split():
        path = Path("/proc", pid)
        if read(path / "comm") not in base["FOCUS"]:
            continue
        task = base["process"](pid)
        if not task or task["group"] != "0::/" + str(group.relative_to("/sys/fs/cgroup")):
            continue
        try:
            raw = (path / "smaps_rollup").read_text()
            stats = {k: int(v.split()[0]) for k, v in
                     (line.split(":", 1) for line in raw.splitlines() if ":" in line)
                     if k in {"Pss", "Pss_Anon", "Pss_File", "Pss_Shmem", "Private_Dirty", "SwapPss"}}
        except OSError as exc:
            stats = {"errno": exc.errno}
        check = base["process"](pid)
        if check and (check["start"], check["comm"]) == (task["start"], task["comm"]):
            rows.append(dict(pid=task["pid"], start=task["start"], comm=task["comm"], kib=stats))
    record("rollup", rows=rows)


def monitor(pid, done):
    group = base["group_of"](pid)
    record("start", init=pid, cgroup=str(group),
           boot_id=read(Path("/proc/sys/kernel/random/boot_id")))
    root = Path("/sys/kernel/tracing/instances", f"cp3i-{os.getpid()}")
    root.mkdir()
    fd = None
    try:
        fd = base["setup"](root)
        start = tick = time.monotonic()
        index = 0
        while not done.exists() and time.monotonic()-start < 2950:
            base["drain"](fd)
            if time.monotonic() >= tick:
                base["sample"](group, index)
                if index % 15 == 0:
                    memory(group)
                index += 1
                tick = max(tick+1, time.monotonic())
            time.sleep(0.05)
        base["sample"](group, index)
    finally:
        (root / "tracing_on").write_text("0")
        if fd is not None:
            base["drain"](fd)
            os.close(fd)
        record("stats", cpu={f.parent.name: read(f) for f in root.glob("per_cpu/cpu*/stats")})
        root.rmdir()
        record("end", stop=done.exists())


if __name__ == "__main__":
    monitor(int(sys.argv[1]), Path(sys.argv[2]))
