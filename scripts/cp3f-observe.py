#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Passive CP3-F observations from inside the isolated boot container."""
import hashlib
import json
import os
from pathlib import Path
import select
import socket
import sys
import time

sys.path.insert(0, "/opt/idroid/tools")
from panel import read_message, write_png


def record(kind, **fields):
    print(json.dumps(dict(utc_ns=time.time_ns(), kind=kind, **fields)), flush=True)


def endpoints():
    result = {}
    for net in ("unix", "tcp", "tcp6"):
        try:
            rows = Path("/proc/net", net).read_text(errors="replace").splitlines()[1:]
        except OSError:
            continue
        for line in rows:
            fields = line.split()
            if net == "unix" and len(fields) >= 7:
                result[fields[6]] = [net, fields[5], fields[7] if len(fields) > 7 else ""]
            elif net != "unix" and len(fields) >= 10:
                result[fields[9]] = [net, fields[3], int(fields[1].split(":")[1], 16)]
    return result


def snapshot():
    net = endpoints()
    tasks = []
    for path in Path("/proc").glob("[0-9]*"):
        try:
            name = (path / "comm").read_text().strip()
            if name not in ("launchd", "lockdownd", "SpringBoard", "backboardd"):
                continue
            stat = (path / "stat").read_text().rsplit(")", 1)[1].split()
            # /proc/PID/stat fields 3, 4, 14, 15, 20 and 22.
            task = dict(pid=int(path.name), name=name, state=stat[0], ppid=int(stat[1]),
                        utime=int(stat[11]), stime=int(stat[12]), threads=int(stat[17]),
                        start_ticks=int(stat[19]))
            tasks.append(task)
            if name not in ("launchd", "lockdownd"):
                continue
            task["sockets"] = {}
            for fd in (path / "fd").iterdir():
                try:
                    target = os.readlink(fd)
                except OSError:
                    continue
                if target.startswith("socket:["):
                    inode = target[8:-1]
                    task["sockets"][fd.name] = [inode, net.get(inode)]
        except (OSError, ValueError, IndexError):
            continue  # process exited while sampling
    record("snapshot", tasks=tasks)


def observe(out, duration=342, port=27042):
    out.mkdir(mode=0o700)
    start = time.monotonic()
    stop = start + duration
    tick = start
    milestones = iter((0, 25, 50, 75, 100, 150, 220, 280, 330))
    goal = next(milestones)
    count, link, last = 0, None, None

    def save(label):
        w, h, seq, pixels, digest = last
        name = f"sample-{label}.png"
        write_png(out / name, w, h, pixels)
        record("sample", name=name, seq=seq, index=count, sha256=digest)

    # Read the same IDFB messages as CP3-E. No touch, button or sensor input.
    while time.monotonic() < stop:
        if time.monotonic() >= tick:
            snapshot()
            tick += 10
        try:
            if link is None:
                link = socket.create_connection(("127.0.0.1", port), timeout=2)
                link.settimeout(8)
                record("connected")
            if select.select([link], [], [], 1)[0]:
                kind, item = read_message(link)
                if kind == "power":
                    record("power", on=item)
                else:
                    w, h, seq, rgba = item
                    if not w or not h or len(rgba) != 4*w*h:
                        raise ValueError("invalid RGBA length")
                    count += 1
                    digest = hashlib.sha256(rgba).hexdigest()
                    last = w, h, seq, rgba, digest
                    record("frame", width=w, height=h, seq=seq, index=count, sha256=digest)
                    if count in (2, 10, 30, 100):
                        save(f"frame-{count}")
            if last and time.monotonic() - start >= goal:
                save(f"{goal:03d}")
                goal = next(milestones, float("inf"))
        except (OSError, EOFError) as err:
            if link is not None:
                link.close()
                link = None
                record("disconnected", reason=type(err).__name__)
            time.sleep(1)
    if link is not None:
        link.close()
    if last:
        save("last")
    snapshot()
    record("end", count=count)


if __name__ == "__main__":
    observe(Path("/tmp/cp3f-panel"))
