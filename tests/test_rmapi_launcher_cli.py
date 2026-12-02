#!/usr/bin/env python3
"""Exercise the launcher CLI in dry-run mode, without opening GPU devices.

/dev/null stands in for a character-device source; only its metadata is read.
These tests validate argument handling and generated plans, not GPU operation.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LAUNCHER = Path(__file__).resolve().parents[1] / "tools/rmapi_namespace_launcher.py"


class LauncherCliTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="nvrs-launcher-cli-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.work = self.root / "staging"
        self.marker = self.root / "command-ran"
        self.command = [sys.executable, "-c",
                        "from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                        str(self.marker)]

    def run_launcher(self, *options):
        result = subprocess.run(
            [sys.executable, "-I", str(LAUNCHER), "--dry-run", "--json",
             "--workdir", str(self.work), "--ctl-node", "/dev/null",
             "--uvm-node", str(self.root / "absent-uvm"),
             *options, "--", *self.command],
            capture_output=True, text=True, timeout=10,
        )
        self.assertFalse(self.work.exists(), "dry run created its staging directory")
        self.assertFalse(self.marker.exists(), "dry run executed the supplied command")
        return result

    def plan(self, *options):
        result = self.run_launcher(*options)
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan["mode"], "dry-run")
        self.assertEqual(plan["problems"], [])
        self.assertEqual(plan["steps"][-1]["detail"]["argv"], self.command)
        return plan

    def presented_nodes(self, plan):
        return {Path(step["detail"]["target"]).name for step in plan["steps"]
                if step["kind"] == "mount" and step["detail"]["source"] == "/dev/null"}

    def test_missing_gpu_is_a_usage_error_not_a_successful_empty_plan(self):
        result = self.run_launcher()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("--gpu-node", result.stderr)
        self.assertIn("--allow-no-gpu", result.stderr)

    def test_explicit_no_gpu_mode_plans_only_control_node(self):
        nodes = self.presented_nodes(self.plan("--allow-no-gpu"))
        self.assertEqual(nodes, {"null", "nvidiactl"})

    def test_selected_gpus_reach_the_plan_with_or_without_override(self):
        for override in ([], ["--allow-no-gpu"]):
            with self.subTest(override=override):
                plan = self.plan(*override, "--gpu-node", "0=/dev/null",
                                 "--gpu-node", "3=/dev/null",
                                 "--bdf", "3=0000:01:00.0")
                self.assertEqual(self.presented_nodes(plan),
                                 {"null", "nvidiactl", "nvidia0", "nvidia3"})
                self.assertTrue(any(step["kind"] == "mkdir" and
                                    step["detail"]["path"].endswith("/gpus/0000:01:00.0")
                                    for step in plan["steps"]))

    def test_override_does_not_bypass_mapping_validation(self):
        for options, message in (
            (["--gpu-node", "bad"], "expects N=VALUE"),
            (["--gpu-node", "0=/dev/null", "--gpu-node", "0=/dev/null"], "given twice"),
            (["--bdf", "0=0000:01:00.0"], "has no --gpu-node"),
        ):
            with self.subTest(options=options):
                result = self.run_launcher("--allow-no-gpu", *options)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
