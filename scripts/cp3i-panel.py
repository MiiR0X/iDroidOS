#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CP3-I. Exercise stock touch input without killing or launching any guest process directly."""
from pathlib import Path
import hashlib
import runpy
import socket
import threading
import time

base = runpy.run_path(str(Path(__file__).with_name("cp3h-panel.py")))
record, tasks, touch = (base[k] for k in ("record", "tasks", "touch"))


def region(px, x, y, w, h):
    return hashlib.sha256(b"".join(px[4*(1170*r+x):4*(1170*r+x+w)]
                                   for r in range(y, y+h))).hexdigest()


def detail(px):
    return region(px, 75, 650, 350, 120) == "94bdc16e2f341287558402e6cef5b5147b3d0221fa541cd0c3be8de985b68cfa"


def switcher(px):
    # CP3-H, both hosts. Clock and Settings labels plus the General preview.
    return (region(px, 370, 270, 150, 80) == "d9a2edbcfa65f2d5e8d9159ee1819cf14c554052d97d53f274fcf02d8ce1723b"
            and region(px, 840, 250, 210, 90) == "b6e29d7bf26be7a8ca74803f8bf447b21c545e5fd630199adac0d411e7b62a51"
            and region(px, 700, 810, 255, 110) == "a16850c62e11ec2afc36363bdfdef742d100f80f60c18a25a10f77003df68b9f")


def guarded(panel, stage, predicate, x, y):
    panel.check()
    fields, px = panel.last
    if fields["home"] or not predicate(px):
        record("skip", stage=stage, index=fields["index"], reason="screen mismatch")
        return False
    for phase in (0, 2):
        touch(panel.link, phase, x/1170, y/2532)
        record("sent", stage=stage, mode=stage, phase=phase, x=x/1170, y=y/2532)
        if phase == 0:
            time.sleep(0.08)
    return True


def pause_until(target):
    time.sleep(max(0, target-time.monotonic()))


def run(panel):
    start = time.monotonic()
    while time.monotonic()-start < 230 and not panel.closed:
        ready = panel.ready
        if panel.on and ready and time.monotonic()-ready >= 8 and {"SpringBoard", "backboardd"} <= tasks().keys():
            break
        time.sleep(0.2)
    else:
        raise RuntimeError("no stable Home Screen")
    panel.shot("start")
    panel.gesture("a-open", "settings")
    time.sleep(15)
    panel.shot("a-app")
    time.sleep(20)
    panel.gesture("a-home", "home")
    idle = time.monotonic()
    for seconds in (6, 32, 35, 65, 120, 180, 240):
        pause_until(idle+seconds)
        panel.shot(f"idle-{seconds}")
    if not panel.check()["home"]:
        raise RuntimeError("Home absent after idle")
    panel.gesture("b-open", "settings")
    time.sleep(22)
    panel.shot("b-app")
    panel.gesture("b-detail", "general")
    time.sleep(10)
    panel.shot("b-detail")
    panel.back("b-home")
    panel.gesture("c-open", "settings")
    time.sleep(12)
    panel.shot("c-app")
    panel.back("c-home")
    panel.gesture("clock", "clock")
    time.sleep(16)
    panel.shot("clock")
    panel.gesture("previous", "previous")
    time.sleep(10)
    panel.shot("previous")
    panel.gesture("switcher", "switcher")
    time.sleep(7)
    panel.shot("switcher")
    if guarded(panel, "card", switcher, 908, 1250):
        time.sleep(8)
        panel.shot("selection")
        if guarded(panel, "back", detail, 110, 206):
            time.sleep(8)
            panel.shot("root")
    panel.back("switch-home", 8)
    # Equal measured idle periods before and after the repeated actions.
    for block in ("before", "after"):
        t = time.monotonic()
        for seconds in (60, 120, 180):
            pause_until(t + seconds)
            panel.shot(f"{block}-{seconds}")
        if block == "before":
            for i in range(1, 5):
                stage = f"loop-{i}"
                panel.gesture(stage+"-open", "settings")
                time.sleep(12)
                panel.shot(stage+"-app")
                panel.back(stage+"-home", 8)
    pause_until(start+1030)
    panel.shot("resume")
    panel.gesture("final-open", "settings")
    time.sleep(14)
    panel.shot("final-app")
    panel.back("final-home", 8)
    time.sleep(10)
    panel.shot("last")


def main():
    base["OUT"].mkdir(mode=0o700)
    deadline = time.monotonic()+40
    while True:
        try:
            link = socket.create_connection(("127.0.0.1", 27042), timeout=2)
            break
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
    with link:
        link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        link.settimeout(None)
        record("connected")
        panel = base["Panel"](link)
        reader = threading.Thread(target=panel.receive, daemon=True)
        reader.start()
        try:
            run(panel)
        except Exception as exc:
            record("aborted", error=str(exc))
            raise
        finally:
            panel.stopping = True
            try:
                link.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            reader.join(timeout=3)
        record("end", count=panel.count, home=panel.check()["home"])


if __name__ == "__main__":
    main()
