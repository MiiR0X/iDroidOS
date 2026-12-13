# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class SummaryTest(unittest.TestCase):
    def run_summary(self, child_event, prepared):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "state.json").write_text('{"ExitCode":137}')
            (root / "stop-reason").write_text("time_limit")
            (root / "stdout.log").write_text(
                f"t boot source_launchd member=vol sha256={'a'*64}\n"
                f"t boot prepared_launchd sha256={prepared*64}\n")
            (root / "stderr.log").write_text(
                "t boot spawn pid=2 ppid=1 linux=34 linux_ppid=7 path=/sbin/fsck\n"
                + child_event)
            script = Path(__file__).resolve().parents[2] / "scripts/summarize-linux-boot.py"
            status = subprocess.run([sys.executable, script, root]).returncode
            return status, json.loads((root / "summary.json").read_text())

    def test_spawn_is_insufficient(self):
        status, report = self.run_summary("", "a")
        self.assertEqual(status, 1)
        self.assertEqual(report["processes"]["2"][0][1], "spawn")

    def test_hash_and_guest_execution(self):
        event = "t boot first_guest_trap pid=1 linux=7 pc=1 path=/sbin/launchd\n"
        self.assertEqual(self.run_summary(event, "a")[0], 0)
        self.assertEqual(self.run_summary(event, "b")[0], 1)


if __name__ == "__main__":
    unittest.main()
