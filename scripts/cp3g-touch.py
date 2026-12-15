#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One Settings tap and one Home swipe over the existing iPhone panel link."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import select
import socket
import sys
import threading
import time

sys.path.insert(0, "/opt/idroid/tools")
from panel import read_message, touch, write_png


output = threading.Lock()


def record(kind, **fields):
    with output:
        print(json.dumps(dict(utc_ns=time.time_ns(), mono_ns=time.monotonic_ns(),
                              kind=kind, **fields)), flush=True)


def snapshot():
    tasks = []
    for path in Path("/proc").glob("[0-9]*"):
        try:
            name = (path / "comm").read_text().strip()
            if name not in ("launchd", "backboardd", "SpringBoard", "lockdownd",
                            "Preferences", "Settings"):
                continue
            stat = (path / "stat").read_text().rsplit(")", 1)[1].split()
            tasks.append(dict(name=name, pid=int(path.name), ppid=int(stat[1]),
                              state=stat[0], start_ticks=int(stat[19]),
                              utime=int(stat[11]), stime=int(stat[12])))
        except (OSError, ValueError, IndexError):
            continue
    record("snapshot", tasks=tasks)
    return {p["name"] for p in tasks}


def home_screen(w, h, rgba):
    # CP3-F, both slots. Verify the Settings label at the expected location,
    # then reject the smooth placeholder until the gear has detail.
    if (w, h) != (1170, 2532):
        return False

    def region(x, y, width, height):
        return b"".join(rgba[(r*w+x)*4:(r*w+x+width)*4] for r in range(y, y+height))

    label = hashlib.sha256(region(610, 1882, 224, 40)).hexdigest()
    if label != "9bba0be51f8d5784483c0dd410c007b98502e016c395bf2bcb5f0bdd418d9a76":
        return False
    red = region(655, 1700, 130, 130)[::4]
    return sum(abs(a-b) > 45 for a, b in zip(red, red[1:])) > 500


def gesture(link, action):
    # Same phases, timings and normalized coordinates as tools/panel.py.
    def send(phase, x, y):
        touch(link, phase, x, y)
        record("sent", action=action, finger=0, phase=phase, x=x, y=y)

    if action == "tap":
        x, y = 720/1170, 1765/2532
        send(0, x, y)
        time.sleep(0.080)
        send(2, x, y)
    elif action == "home":
        send(0, 0.5, 0.995)
        for i in range(1, 19):
            time.sleep(0.3/18)
            send(1, 0.5, 0.995 + (0.3-0.995)*i/18)
        send(2, 0.5, 0.3)
    else:
        raise ValueError(action)


def observe(out):
    out.mkdir(mode=0o700)
    start = time.monotonic()
    stop = start + 342
    tick = start
    link = last = ready = pending = tapped = swiped = None
    powered = home = False
    count = 0
    saved = set()

    def save(label):
        if not last or label in saved:
            return
        w, h, seq, pixels, digest = last
        name = f"sample-{label}.png"
        write_png(out / name, w, h, pixels)
        saved.add(label)
        record("sample", name=name, seq=seq, index=count, sha256=digest, home=home)

    # Read frames concurrently with input. A successful send is not a guest ACK.
    with ThreadPoolExecutor(max_workers=1) as sender:
        while time.monotonic() < stop:
            if pending and pending.done():
                pending.result()
                pending = None
            if time.monotonic() >= tick:
                snapshot()
                tick = time.monotonic() + (2 if tapped and not swiped else 10)
            if link is None:
                try:
                    link = socket.create_connection(("127.0.0.1", 27042), timeout=2)
                except OSError:
                    time.sleep(1)
                    continue
                link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                link.settimeout(8)
                record("connected")
            # Never reconnect or repeat an action after a partial transmission.
            if select.select([link], [], [], 0.2)[0]:
                kind, item = read_message(link)
                if kind == "power":
                    powered = item
                    record("power", on=powered)
                else:
                    w, h, seq, pixels = item
                    if not w or not h or len(pixels) != w*h*4:
                        raise ValueError("invalid RGBA length")
                    count += 1
                    digest = hashlib.sha256(pixels).hexdigest()
                    home = home_screen(w, h, pixels)
                    last = w, h, seq, pixels, digest
                    record("frame", width=w, height=h, seq=seq, index=count,
                           sha256=digest, home=home)
                    if count == 1:
                        save("first")
            now = time.monotonic()
            if not powered or not last:
                ready = None
                continue
            if tapped is None:
                if not home:
                    ready = None
                    continue
                if ready is None:
                    ready = now
                if now-ready >= 8 and stop-now > 75:
                    if not {"SpringBoard", "backboardd"} <= snapshot():
                        ready = None
                        continue
                    save("before")
                    tapped = time.monotonic()
                    pending = sender.submit(gesture, link, "tap")
                    tick = tapped + 1
            elif swiped is None:
                for delay in (1, 5, 15, 30):
                    if now-tapped >= delay:
                        save(f"tap-{delay}")
                if 35 <= now-tapped < 45 and not pending and not home and last[:2] == (1170, 2532):
                    snapshot()
                    save("app")
                    swiped = time.monotonic()
                    pending = sender.submit(gesture, link, "home")
                    tick = swiped + 1
            else:
                for delay in (1, 5, 20, 60):
                    if now-swiped >= delay:
                        save(f"home-{delay}")
        if pending:
            pending.result()
    if link:
        link.close()
    save("last")
    snapshot()
    record("end", count=count, tap=tapped is not None, swipe=swiped is not None,
           home=home, power=powered)


if __name__ == "__main__":
    observe(Path("/tmp/cp3g-panel"))
