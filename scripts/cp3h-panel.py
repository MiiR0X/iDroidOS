#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CP3-H. Input via the stock panel. The final restart control is isolated."""

import hashlib
import json
import os
from pathlib import Path
import runpy
import signal
import socket
import sys
import threading
import time

sys.path.insert(0, "/opt/idroid/tools")
from panel import read_message, touch, write_png

home_screen = runpy.run_path(str(Path(__file__).with_name("cp3g-touch.py")))["home_screen"]
output = threading.Lock()
OUT = Path("/tmp/cp3h-panel")


def record(kind, **fields):
    with output:
        print(json.dumps(dict(utc_ns=time.time_ns(), mono_ns=time.monotonic_ns(),
                              kind=kind, **fields)), flush=True)


def general_row(pixels):
    # CP3-G: the fully drawn General label, never a placeholder or a toggle.
    data = b"".join(pixels[(r*1170+209)*4:(r*1170+439)*4] for r in range(1817, 1885))
    return hashlib.sha256(data).hexdigest() == "2cedb3ce675a7b88822a60aee2f4ec908fe845fe517041b0c0099c3239499889"


def tasks():
    result = {}
    for p in Path("/proc").glob("[0-9]*"):
        try:
            name = (p / "comm").read_text().strip()
            if name in ("launchd", "backboardd", "SpringBoard", "Preferences", "MobileTimer"):
                st = (p / "stat").read_text().rsplit(")", 1)[1].split()
                if st[0] not in ("Z", "X"):
                    result.setdefault(name, []).append([int(p.name), int(st[1]), int(st[19])])
        except (OSError, ValueError, IndexError):
            continue
    return result


class Panel:
    def __init__(self, link):
        self.link = link
        self.last = None
        self.count = 0
        self.on = False
        self.stopping = False
        self.closed = False
        self.ready = None

    def receive(self):
        try:
            while True:
                kind, item = read_message(self.link)
                if kind == "power":
                    self.on = item
                    record("power", on=item)
                    continue
                w, h, seq, px = item
                if (w, h) != (1170, 2532) or len(px) != w*h*4:
                    raise ValueError("unexpected panel geometry")
                self.count += 1
                home = home_screen(w, h, px)
                fields = dict(index=self.count, seq=seq, width=w, height=h,
                              sha256=hashlib.sha256(px).hexdigest(), home=home,
                              general=general_row(px))
                record("frame", **fields)
                self.last = (fields, px)
                if not home:
                    self.ready = None
                elif self.ready is None:
                    self.ready = time.monotonic()
        except (EOFError, OSError, ValueError, AssertionError) as exc:
            if self.stopping:
                return
            self.closed = True
            record("link_error", error=str(exc))

    def check(self):
        if self.closed or not self.on or not self.last:
            raise RuntimeError("no active panel")
        return self.last[0]

    def shot(self, stage):
        self.check()
        fields, px = self.last
        path = OUT / f"sample-{stage}.png"
        write_png(path, 1170, 2532, px)
        state = tasks()
        record("sample", stage=stage, name=path.name, tasks=state, **fields)
        return state

    def gesture(self, stage, mode):
        current = self.check()
        if mode in ("settings", "clock") and not current["home"]:
            raise RuntimeError("launcher not confirmed")
        if mode == "general" and not current["general"]:
            record("skip", stage=stage, reason="General row not confirmed")
            return
        if mode in ("home", "previous", "switcher") and current["home"]:
            record("skip", stage=stage, reason="already on launcher")
            return

        def send(phase, x, y):
            touch(self.link, phase, x, y)
            record("sent", stage=stage, mode=mode, phase=phase, x=x, y=y)

        if mode in ("settings", "clock", "general", "card"):
            x, y = {"settings": (720, 1765), "clock": (720, 1170),
                    "general": (370, 1850), "card": (585, 1266)}[mode]
            send(0, x/1170, y/2532)
            time.sleep(0.080)
            send(2, x/1170, y/2532)
            return
        if mode == "switcher":
            # PanelView.appSwitcher: drag from the lower rim, slow down, hold.
            send(0, 0.5, 1.0)
            for i in range(1, 29):
                time.sleep(0.016)
                send(1, 0.5, 0.62 + 0.38*(1-i/28)**2)
            time.sleep(0.300)
            send(2, 0.5, 0.62)
            return
        if mode == "home":
            x, y, x1, y1 = 0.5, 0.995, 0.5, 0.3
        elif mode == "previous":
            x, y, x1, y1 = 0.18, 0.995, 0.87, 0.973
        else:
            raise ValueError(mode)
        send(0, x, y)
        for i in range(1, 19):
            time.sleep(0.3/18)
            send(1, x+(x1-x)*i/18, y+(y1-y)*i/18)
        send(2, x1, y1)

    def back(self, stage, delay=6):
        self.gesture(stage, "home")
        time.sleep(delay)
        self.shot(stage)
        if not self.check()["home"]:
            record("recovery", stage=stage)
            self.gesture(stage+"-retry", "home")
            time.sleep(8)
            self.shot(stage+"-retry")
            if not self.check()["home"]:
                raise RuntimeError("Home not confirmed after " + stage)

    def restart_control(self, previous):
        # Only the disposable container may opt in. Refuse PID reuse, a different
        # parent, an unexpected screen, or a target not seen in the earlier cycle.
        state = tasks()
        found = state.get("Preferences", [])
        record("control_check", tasks=state, observer=os.getpid())
        if not found:
            record("skip", stage="control", reason="Preferences already absent")
            return
        if (os.getenv("CP3H_FIXTURE") != "disposable" or not Path("/.dockerenv").is_file()
                or len(found) != 1 or found != previous or len(state.get("launchd", [])) != 1
                or found[0][1] != state["launchd"][0][0] or not self.check()["home"]):
            record("skip", stage="control", reason="identity or fixture guard")
            return
        try:
            fd = os.pidfd_open(found[0][0])
            try:
                if tasks().get("Preferences") != found or not self.check()["home"]:
                    record("skip", stage="control", reason="identity changed")
                    return
                record("control_begin", observer=os.getpid(), target=found[0], sig=9)
                signal.pidfd_send_signal(fd, signal.SIGKILL)
                record("control_sent", observer=os.getpid(), target=found[0], sig=9)
            finally:
                os.close(fd)
        except (AttributeError, OSError) as exc:
            record("control_error", error=str(exc))


def run(panel):
    start = time.monotonic()
    while time.monotonic()-start < 210 and not panel.closed:
        if panel.on and panel.ready and time.monotonic()-panel.ready >= 8:
            if {"backboardd", "SpringBoard"} <= tasks().keys():
                break
        time.sleep(0.2)
    else:
        raise RuntimeError("no stable Home Screen")
    panel.shot("start")
    panel.gesture("a-open", "settings")
    time.sleep(15)
    panel.shot("a-app")
    time.sleep(20)
    panel.back("a-home")
    # Match the first CP3-G cycle and leave the guest alone past its +33 s kill.
    time.sleep(59)
    panel.shot("a-idle")
    panel.gesture("b-open", "settings")
    time.sleep(22)
    panel.shot("b-app")
    panel.gesture("b-detail", "general")
    time.sleep(10)
    panel.shot("b-detail")
    panel.back("b-home")
    panel.gesture("c-open", "settings")
    time.sleep(12)
    previous = panel.shot("c-app").get("Preferences", [])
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
    fields, px = panel.last
    # A reduced light card on a darker backdrop. Visual inspection is still
    # required to establish which app actually appeared.
    if not fields["home"] and not fields["general"] and px[4*(100*1170+60)] < 160 and px[4*(1220*1170+585)] > 185:
        panel.gesture("card", "card")
    else:
        record("skip", stage="card", reason="card not identifiable")
    time.sleep(8)
    panel.shot("selection")
    panel.back("switch-home", 8)
    time.sleep(75)
    panel.shot("idle-75")
    time.sleep(75)
    panel.shot("idle-150")
    panel.restart_control(previous)
    time.sleep(6)
    panel.shot("before-final")
    panel.gesture("d-open", "settings")
    time.sleep(22)
    panel.shot("d-app")
    panel.back("d-home")
    time.sleep(70)
    panel.shot("last")


def main():
    OUT.mkdir(mode=0o700)
    deadline = time.monotonic()+35
    while True:
        try:
            link = socket.create_connection(("127.0.0.1", 27042), timeout=2)
            break
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)
    link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    link.settimeout(None)
    record("connected", observer=os.getpid())
    panel = Panel(link)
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
        link.close()
    record("end", count=panel.count, home=panel.check()["home"])


if __name__ == "__main__":
    main()
