#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare CP3-I/J pre-stop observers and timestamped Docker logs. No guest access."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


def records(path):
    with path.open("rb", buffering=2**20) as stream:
        for line in stream:
            yield json.loads(line)


def summarize(directory, cutoff):
    homes = {}
    samples = {}
    observed = Counter()
    for row in records(directory / "panel.jsonl"):
        if row["kind"] == "sent" and row["mode"] == "home" and row["phase"] == 2:
            homes[row["stage"]] = row["mono_ns"]
        if row["kind"] == "sample":
            samples[row["stage"]] = [t[0] for t in row["tasks"].get("Preferences", [])]
        if row["kind"] == "threads":
            observed["thread_samples"] += 1
        if row["kind"] == "store":
            observed["store_snapshots"] += 1

    signals = []
    for row in records(directory / "host.jsonl"):
        if row["kind"] != "trace":
            continue
        match = re.search(r"(\d+)\.(\d+): signal_generate: sig=9 .*?comm=Preferences pid=(\d+) .*res=0\b",
                          row["raw"])
        if not match:
            continue
        at = int(match[1]) * 10**9 + int(match[2].ljust(9, "0"))
        before = [(t, name) for name, t in homes.items() if t <= at]
        delay = None
        stage = None
        if before:
            t, stage = max(before)
            delay = round((at - t) / 10**9, 6)
        target = row.get("target") or {}
        signals.append(dict(host_pid=int(match[3]), nspid=target.get("nspid"),
                            sender=(row.get("current") or {}).get("leader"),
                            last_home=stage, seconds_after_home=delay))

    # Crash annotations have no PID. Count them separately from PID-tagged events.
    processes = {}
    indexing = []
    activity = Counter()
    markers = {
        "Expiring background task: com.apple.settings.indexing": "expiration",
        "Background task still not ended after expiration handlers": "pending",
        "Ending background task: com.apple.settings.indexing": "ended",
        "Full indexing failed: SettingsHost.": "index_failed",
    }

    def mark(event):
        indexing.append(dict(event=event, line=number, utc=stamp, **activity))
        activity.clear()

    failures = Counter()
    with (directory / "stderr.log").open("rb", buffering=2**20) as stream:
        for number, raw in enumerate(stream, 1):
            if raw[31:32] == b"[":  # Per-thread trap lines cannot contain these events.
                continue
            line = raw.decode(errors="replace")
            stamp, _, message = line.partition(" ")
            if stamp >= cutoff and stamp.endswith("Z"):
                continue
            if "writev fd 2:" in message:
                if "CSIndexErrorDomain Code=-1003" in message and "Code=4099" in message:
                    activity["index_errors"] += 1
                for token, label in markers.items():
                    if token in message and (label != "pending" or "com.apple.settings.indexing" in message):
                        mark(label)
            elif "strings: " in message and "com.apple.spotlight.IndexAgent|lookup-handle" in message:
                activity["index_agent_lookups"] += 1
            elif message.startswith("boot first_guest_trap "):
                match = re.search(r"pid=(\d+) linux=(\d+) .*path=.*/(Preferences|CollectionsPoster)$", message)
                if match:
                    processes[match[1]] = dict(program=match[3], linux=int(match[2]), first=number)
            elif "CoreFoundation's message:" in message and "WKWallpaperBundle:" in message:
                observed["wallpaper_exceptions"] += 1
                path = re.search(r"PRBPosterExtensionDataStore/([^']+/Wallpaper\.plist)'", message)
                if path:
                    failures[path[1]] += 1
            elif message.startswith("ikernel: guest breakpoint"):
                match = re.search(r" pid (\d+)\): signal 5 ", message)
                if match and match[1] in processes:
                    processes[match[1]]["brk"] = number
            elif message.startswith("terminate_with_payload:"):
                match = re.search(r"pid (\d+) ends pid (\d+): ", message)
                if match and match[2] in processes:
                    proc = processes[match[2]]
                    proc.update(terminate=number, sender=int(match[1]))
                    if "0x2182BAD2" in message and "Shared Background Assertion" in message:
                        proc["reason"] = "background_assertion_timeout"
                        if proc["program"] == "Preferences":
                            mark("termination")
                    elif "Error during snapshotting" in message:
                        proc["reason"] = "snapshot_error"
                    elif "Provider tracker invalidated" in message:
                        proc["reason"] = "provider_invalidated"
            elif message.startswith("boot wait "):
                match = re.search(r"child=(\d+) .*linux_wait_status=(\d+)", message)
                if match and match[1] in processes:
                    processes[match[1]].update(wait=number, status=int(match[2]))
    return dict(observed=observed, distinct_metadata_paths=len(failures), processes=processes,
                indexing_intervals=indexing, remaining_activity=activity,
                preferences_linux_at_sample=samples, preferences_signal_candidates=signals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory with decrypted logs")
    parser.add_argument("stop_request", type=Path, help="stop-request.utc from the same ZIP")
    args = parser.parse_args()
    limit = args.stop_request.read_text().strip()
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{9}Z", limit):
        parser.error("expected a UTC stop timestamp with nanoseconds")
    print(json.dumps(summarize(args.directory, limit), indent=2))
