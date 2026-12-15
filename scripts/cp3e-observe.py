#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only CP3-E observations. Run inside the disposable boot container."""
import bisect
import ctypes
import hashlib
import json
import os
from pathlib import Path
import select
import socket
import struct
import sys
import time


def record(kind, **values):
    print(json.dumps(dict(utc_ns=time.time_ns(), kind=kind, **values)), flush=True)


def panel():
    sys.path.insert(0, "/opt/idroid/tools")
    from panel import read_message, write_png

    # No HID packets. Sample the display the guest supplies on its own.
    out = Path("/tmp/cp3e-panel")
    out.mkdir(mode=0o700)
    end = time.monotonic() + 342
    next_save = iter([0, 25, 100, 220, 330])
    target = next(next_save)
    start, last, last_hash, count = time.monotonic(), None, None, 0
    while time.monotonic() < end:
        try:
            with socket.create_connection(("127.0.0.1", 27042), timeout=2) as link:
                record("connected")
                link.settimeout(8)
                while time.monotonic() < end:
                    if select.select([link], [], [], 1)[0]:
                        kind, item = read_message(link)
                        if kind == "power":
                            record("power", on=item)
                        else:
                            w, h, seq, pixels = item
                            if not w or not h or len(pixels) != w*h*4:
                                raise ValueError("invalid RGBA length")
                            count += 1
                            last_hash = hashlib.sha256(pixels).hexdigest()
                            last = item
                            record("frame", width=w, height=h, seq=seq, index=count, sha256=last_hash)
                    if last and time.monotonic() - start >= target:
                        w, h, seq, pixels = last
                        name = "sample-%03d.png" % target
                        write_png(out / name, w, h, pixels)
                        record("sample", name=name, seq=seq, index=count, sha256=last_hash)
                        target = next(next_save, float("inf"))
        except (OSError, EOFError) as e:
            if not isinstance(e, ConnectionRefusedError):
                record("disconnected", reason=type(e).__name__)
            time.sleep(1)
    record("end", count=count)


def fd_report(pairs):
    # Only descriptors identified by ikernel's own fileport_makefd error.
    for pid, fd in pairs:
        try:
            target = os.readlink(f"/proc/{pid}/fd/{fd}")
            comm = Path(f"/proc/{pid}/comm").read_text().strip()
            ports = []
            if target.startswith("socket:["):
                inode = target[8:-1]
                for proto in ("tcp", "tcp6", "udp", "udp6"):
                    for row in Path("/proc/net", proto).read_text().splitlines()[1:]:
                        fields = row.split()
                        if fields[9] == inode:
                            ports.append([proto, int(fields[1].split(":")[1], 16), fields[3]])
            record("owner", pid=pid, fd=fd, comm=comm, ports=ports,
                   target=target if target.startswith("socket:[") else "other")
        except OSError as e:
            record("unavailable", pid=pid, fd=fd, error=e.errno)


def control():
    # Test only a socket created here, never a descriptor of the guest.
    # Compare child -> parent with parent -> child under identical Docker policy.
    if os.uname().machine != "aarch64":
        raise RuntimeError("native ARM64 expected")
    libc = ctypes.CDLL(None, use_errno=True)
    scope = Path("/proc/sys/kernel/yama/ptrace_scope")
    record("policy", scope=scope.read_text().strip() if scope.exists() else None,
           status=[line for line in Path("/proc/self/status").read_text().splitlines()
                   if line.startswith(("CapEff:", "Seccomp:", "Uid:"))])

    def check(pid, fd, direction):
        handle = os.pidfd_open(pid)
        result = libc.syscall(438, handle, fd, 0)  # Linux arm64 __NR_pidfd_getfd
        code = ctypes.get_errno() if result < 0 else 0
        if result >= 0:
            os.close(result)
        os.close(handle)
        try:
            copy = os.open(f"/proc/{pid}/fd/{fd}", os.O_RDWR)
            os.close(copy)
            fallback = 0
        except OSError as e:
            fallback = e.errno
        record("socket_control", direction=direction, pidfd_getfd=code, reopen=fallback)

    with socket.socket() as test:
        rx, tx = os.pipe()
        child = os.fork()
        if not child:
            os.close(tx)
            check(os.getppid(), test.fileno(), "child-to-parent")
            os.read(rx, 1)
            os._exit(0)
        os.close(rx)
        check(child, test.fileno(), "parent-to-child")
        os.close(tx)
        os.waitpid(child, 0)


def locate(addresses):
    # Resolve crash PCs on the runner. Cache mappings and image table as in
    # kernel/loader.cpp and kernel/signals.cpp. Never copy a cache or code bytes.
    root = Path("/data/root")
    name = "dyld_shared_cache_arm64e"
    cache = next(Path(d) / name for d, _, files in os.walk(root) if name in files)
    mappings = []
    for path in cache.parent.glob(name + "*"):
        if not path.is_file():
            continue
        with path.open("rb") as f:
            hdr = f.read(512)
            if not hdr.startswith(b"dyld_v1"):
                continue
            off, count = struct.unpack_from("<II", hdr, 16)
            if count > 256:
                continue
            f.seek(off)
            for _ in range(count):
                base, size, pos, _, _ = struct.unpack("<QQQII", f.read(32))
                mappings.append((base, base+size, pos, path))

    def memory(addr, n):
        for lo, hi, pos, path in mappings:
            if lo <= addr and addr+n <= hi:
                with path.open("rb") as f:
                    f.seek(pos+addr-lo)
                    return f.read(n)
        raise ValueError("no mapping")

    with cache.open("rb") as f:
        f.seek(0x1c0)
        offset, count = struct.unpack("<II", f.read(8))
        if not 0 < count <= 20000:
            raise ValueError("invalid cache image count")
        f.seek(offset)
        images = sorted(struct.iter_unpack("<Q16xI4x", f.read(32*count)))
        starts = [a for a, _ in images]
        for pc in addresses:
            i = bisect.bisect_right(starts, pc) - 1
            if i < 0:
                record("address", pc=hex(pc), image="outside cache")
                continue
            base, path_offset = images[i]
            f.seek(path_offset)
            path = f.read(512).split(b"\0", 1)[0].decode(errors="replace")
            info = dict(pc=hex(pc), image=path, image_offset=hex(pc-base))
            try:
                header = memory(base, 32)
                ncmds, size = struct.unpack_from("<II", header, 16)
                if size > 1 << 20 or ncmds > 4096:
                    raise ValueError("bad load commands")
                cmds = memory(base+32, size)
                at, symbols, linkedit = 0, None, None
                for _ in range(ncmds):
                    cmd, length = struct.unpack_from("<II", cmds, at)
                    if cmd == 0x19:
                        seg, vm, n, pos = struct.unpack_from("<16sQQQ", cmds, at+8)
                        if seg.rstrip(b"\0") == b"__LINKEDIT":
                            linkedit = vm-pos
                        if vm <= pc < vm+n:
                            info["segment"] = seg.rstrip(b"\0").decode()
                    if cmd == 2:
                        symbols = struct.unpack_from("<IIII", cmds, at+8)
                    at += length
                if symbols and linkedit is not None and info.get("segment") == "__TEXT":
                    symoff, n, stroff, strsize = symbols
                    if n > 500000:
                        raise ValueError("symtab too large")
                    entries = struct.iter_unpack("<IBBHQ", memory(linkedit+symoff, n*16))
                    near = max(((value, idx) for idx, typ, _, _, value in entries
                                if base <= value <= pc and typ & 14 == 14 and 0 < idx < strsize),
                               default=None)
                    if near:
                        value, idx = near
                        symbol = memory(linkedit+stroff+idx, min(256, strsize-idx)).split(b"\0")[0]
                        info.update(nearest=symbol.decode(errors="replace"), delta=hex(pc-value))
            except (ValueError, struct.error) as err:
                info["incomplete"] = type(err).__name__
            record("address", **info)


if __name__ == "__main__":
    if sys.argv[1] == "panel":
        panel()
    elif sys.argv[1] == "inspect":
        query = json.loads(sys.argv[2])
        fd_report(query["pairs"])
        control()
        locate(query["addresses"])
