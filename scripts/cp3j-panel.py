#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""CP3-J. Observe two Settings background transitions and poster metadata without signals."""
import os
from pathlib import Path
import runpy
import socket
import stat
import threading
import time

base = runpy.run_path(str(Path(__file__).with_name("cp3h-panel.py")))
record, tasks = base["record"], base["tasks"]
STORE = Path("/data/root/private/var/mobile/Library/Application Support/PRBPosterExtensionDataStore")
FOCUS = {"Preferences", "runningboardd", "CollectionsPost", "posterboardd", "PosterBoard"}


def metadata(path):
    try:
        info = path.lstat()
        return [stat.filemode(info.st_mode), info.st_ino, info.st_size, info.st_mtime_ns]
    except OSError as exc:
        return ["errno", exc.errno]


def inventory():
    # Record names and stat data only. Do not follow symlinks or read plist data.
    files = {}
    errors = []
    def onerror(exc):
        errors.append((exc.filename, exc.errno))
    if STORE.is_symlink():
        return {"error": "store symlink"}
    for root, dirs, names in os.walk(STORE, onerror=onerror):
        path = Path(root)
        if path == STORE:
            dirs[:] = [d for d in dirs if d.isdigit()]
        elif path.parent == STORE:
            dirs[:] = [d for d in dirs if d == "Extensions"]
        elif path.name == "Extensions":
            dirs[:] = [d for d in dirs if d.endswith(".CollectionsPoster")]
        if path.name == "contents" or path.name.endswith(".wallpaper"):
            files[str(path.relative_to(STORE))] = {
                n: metadata(path / n) for n in set(dirs + names + ["Wallpaper.plist"])
                if n.endswith(".wallpaper") or n.lower() == "wallpaper.plist"}
    return dict(files=files, errors=errors)


def threads():
    rows = []
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            name = (proc / "comm").read_text().strip()
            if name not in FOCUS:
                continue
            for thread in (proc / "task").iterdir():
                try:
                    fields = (thread / "stat").read_text().rsplit(")", 1)[1].split()
                    rows.append([name, int(proc.name), int(thread.name), fields[0],
                                 int(fields[19]), int(fields[11]), int(fields[12]),
                                 (thread / "wchan").read_text().strip()])
                except OSError:
                    continue
        except OSError:
            continue
    return rows


def observe(done):
    last = None
    while not done.is_set():
        record("threads", rows=threads())
        snapshot = inventory()
        if snapshot != last:
            record("store", **snapshot)
            last = snapshot
        done.wait(0.5)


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
    for attempt in ("a", "b"):
        panel.gesture(attempt+"-open", "settings")
        time.sleep(15)
        panel.shot(attempt+"-app")
        time.sleep(20)
        panel.gesture(attempt+"-home", "home")
        idle = time.monotonic()
        for seconds in (6, 25, 30, 32, 35, 40, 65, 120):
            time.sleep(max(0, idle+seconds-time.monotonic()))
            panel.shot(f"{attempt}-idle-{seconds}")
        if not panel.check()["home"]:
            raise RuntimeError("Home absent after idle")
    panel.gesture("final-open", "settings")
    time.sleep(18)
    panel.shot("final-app")
    panel.back("final-home", 8)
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
    stop = threading.Event()
    observer = threading.Thread(target=observe, args=(stop,), daemon=True)
    observer.start()
    try:
        main()
    finally:
        stop.set()
        observer.join(timeout=3)
