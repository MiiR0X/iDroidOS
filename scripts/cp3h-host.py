#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the disposable runner's Docker cgroup and a private tracefs instance."""

import json
import os
from pathlib import Path
import re
import sys
import time

FOCUS = {"Preferences", "MobileTimer", "SpringBoard", "backboardd", "launchd",
         "lockdownd", "runningboardd", "mediaserverd", "watchdogd"}
CG_FILES = ("memory.events", "memory.events.local", "memory.current", "memory.max",
            "memory.high", "memory.swap.current", "memory.peak", "memory.pressure",
            "memory.swap.max", "pids.current", "pids.max")
EVENTS = ("signal/signal_generate", "signal/signal_deliver", "syscalls/sys_enter_kill",
          "syscalls/sys_enter_tkill", "syscalls/sys_enter_tgkill",
          "syscalls/sys_enter_pidfd_send_signal", "syscalls/sys_enter_rt_sigqueueinfo",
          "syscalls/sys_enter_rt_tgsigqueueinfo", "oom/mark_victim")


def record(kind, **fields):
    print(json.dumps(dict(utc_ns=time.time_ns(), mono_ns=time.monotonic_ns(),
                          kind=kind, **fields)), flush=True)


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return None


def group_of(pid):
    raw = read(Path("/proc", str(pid), "cgroup")) or ""
    rel = next((s[3:] for s in raw.splitlines() if s.startswith("0::")), "")
    group = Path("/sys/fs/cgroup") / rel.lstrip("/")
    if not rel or not (group / "cgroup.procs").is_file() or rel == "/":
        raise RuntimeError("no dedicated v2 cgroup")
    return group


def process(pid, full=False):
    base = Path("/proc", str(pid))
    status = read(base / "status")
    st = read(base / "stat")
    if not status or not st:
        return None
    fields = dict(line.split(":", 1) for line in status.splitlines() if ":" in line)
    stats = st.rsplit(")", 1)[1].split()
    info = dict(comm=fields["Name"].strip(), pid=int(pid), tgid=int(fields["Tgid"]),
                ppid=int(fields["PPid"]), nspid=fields.get("NSpid", "").split(),
                state=stats[0], start=int(stats[19]), utime=int(stats[11]), stime=int(stats[12]))
    if not full:
        info["leader"] = read(Path("/proc", str(info["tgid"]), "comm"))
        info["group"] = read(base / "cgroup")
    if full:
        try:
            info["threads"] = sorted(int(p.name) for p in (base / "task").iterdir())
        except OSError:
            info["threads"] = []
        info.update(status=status, oom_score=read(base / "oom_score"),
                    oom_score_adj=read(base / "oom_score_adj"), wchan=read(base / "wchan"))
    return info


def sample(group, index):
    tasks = []
    pids = (read(group / "cgroup.procs") or "").split()
    for pid in pids:
        name = read(Path("/proc", pid, "comm"))
        if name in FOCUS:
            task = process(pid, True)
            if task:
                tasks.append(task)
    mem = {f: read(group / f) for f in CG_FILES}
    if index % 5 == 0:
        mem["memory.stat"] = read(group / "memory.stat")
    host = {s.split(":")[0]: s.split(":")[1].strip()
            for s in (read(Path("/proc/meminfo")) or "").splitlines()
            if s.startswith(("MemTotal:", "MemAvailable:", "SwapFree:", "SwapTotal:"))}
    record("sample", cgroup=mem, host=host, tasks=tasks, pids=pids)


def setup(root):
    (root / "tracing_on").write_text("0")
    for option, value in (("trace_clock", "mono"), ("options/record-tgid", "1")):
        try:
            (root / option).write_text(value)
        except OSError as exc:
            record("option_error", option=option, error=str(exc))
    for name in EVENTS:
        event = root / "events" / name
        try:
            if not name.startswith("oom/"):
                (event / "filter").write_text("sig == 9 || sig == 15")
            (event / "enable").write_text("1")
            record("enabled", event=name, format=read(event / "format"),
                   filter=read(event / "filter"))
        except OSError as exc:
            record("unavailable", event=name, error=str(exc))
    record("clock", value=read(root / "trace_clock"))
    fd = os.open(root / "trace_pipe", os.O_RDONLY | os.O_NONBLOCK)
    (root / "tracing_on").write_text("1")
    return fd


def drain(fd):
    while True:
        try:
            buf = os.read(fd, 65536)
        except BlockingIOError:
            return
        if not buf:
            return
        for line in buf.decode(errors="replace").splitlines():
            # The task prefix is the generating thread for signal_generate,
            # the receiving thread for signal_deliver. Keep the original line.
            source = re.search(r"-(\d+)\s+(?:\(\s*[-\d]+\)\s+)?\[\d+\]", line)
            target = re.search(r"\bpid=(\d+)\b", line)
            record("trace", raw=line, current=process(source[1]) if source else None,
                   target=process(target[1]) if target else None)


def monitor(pid, done):
    group = group_of(pid)
    record("start", init=pid, cgroup=str(group),
           boot_id=read(Path("/proc/sys/kernel/random/boot_id")))
    root = Path("/sys/kernel/tracing/instances", f"cp3h-{os.getpid()}")
    fd, created = None, False
    try:
        try:
            root.mkdir()
            created = True
            fd = setup(root)
        except OSError as exc:
            record("trace_unavailable", error=str(exc))
        start = tick = time.monotonic()
        index = 0
        while not done.exists() and time.monotonic()-start < 1200:
            if fd is not None:
                drain(fd)
            if time.monotonic() >= tick:
                sample(group, index)
                index += 1
                tick += 1
            time.sleep(0.05)
        sample(group, index)
    finally:
        if created:
            (root / "tracing_on").write_text("0")
            if fd is not None:
                drain(fd)
                os.close(fd)
            record("stats", cpu={f.parent.name: read(f) for f in root.glob("per_cpu/cpu*/stats")})
            root.rmdir()
        record("end", stop=done.exists())


if __name__ == "__main__":
    monitor(int(sys.argv[1]), Path(sys.argv[2]))
