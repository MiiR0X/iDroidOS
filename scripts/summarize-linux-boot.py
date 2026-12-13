#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Summarize one cold boot. Raw, timestamped Docker streams remain authoritative."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys


def summarize(directory):
    processes = defaultdict(list)
    errors = Counter()
    hashes = {}
    with (directory / "events.log").open("w") as events:
        for stream in ("stdout", "stderr"):
            with (directory / (stream + ".log")).open(errors="replace") as lines:
                for line in lines:
                    match = re.match(r"^(\S+) boot (\w+) (.*)$", line)
                    if not match:
                        continue
                    timestamp, event, details = match.groups()
                    fields = dict(re.findall(r"(\w+)=([^ ]+)", details))
                    if event in ("source_launchd", "prepared_launchd"):
                        if re.fullmatch(r"[a-f0-9]{64}", fields.get("sha256", "")):
                            hashes[event] = fields["sha256"]
                    elif event.endswith("_error"):
                        errors[event + " " + details] += 1
                        continue
                    elif "pid" in fields:
                        processes[fields["pid"]].append([timestamp, event, details])
                    events.write(line)
    return {
        "state": json.loads((directory / "state.json").read_text()),
        "stop_reason": (directory / "stop-reason").read_text().strip(),
        "launchd_sha256": hashes,
        "matching_launchd": len(hashes) == 2 and len(set(hashes.values())) == 1,
        "processes": processes,
        "error_counts": errors,
    }


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    summary = summarize(directory)
    (directory / "summary.json").write_text(json.dumps(summary, indent=2))
    launchd_trapped = any(event == "first_guest_trap" and details.endswith("path=/sbin/launchd")
                          for _, event, details in summary["processes"].get("1", []))
    sys.exit(0 if launchd_trapped and summary["matching_launchd"] else 1)
