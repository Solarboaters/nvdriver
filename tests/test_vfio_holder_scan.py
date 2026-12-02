#!/usr/bin/env python3
"""Offline holder-scan regressions; no live sysfs or driver commands."""
import errno
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("vfio_runner", ROOT / "tools/vm/run_vfio_guest.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class HolderScanTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.proc = self.root / "proc"
        self.fd = self.proc / "123/fd"
        self.fd.mkdir(parents=True)
        (self.fd.parent / "comm").write_text("client\n")
        (self.fd / "4").symlink_to("/dev/nvidia0")

    def test_holder_is_reported_without_opening_device(self):
        self.assertEqual(runner.find_nvidia_dev_holders(self.proc), [(123, "client", "/dev/nvidia0")])

    @unittest.skipIf(os.geteuid() == 0, "needs unprivileged permission enforcement")
    def test_unreadable_process_blocks_before_any_unbind(self):
        self.fd.chmod(0)
        self.addCleanup(self.fd.chmod, 0o700)
        bdf = "0000:01:00.0"
        device = self.root / f"sys/bus/pci/devices/{bdf}"
        members = device / "iommu_group/devices"
        members.mkdir(parents=True)
        (members / bdf).mkdir()
        driver = self.root / "sys/bus/pci/drivers/nvidia"
        driver.mkdir(parents=True)
        (device / "driver").symlink_to(driver, target_is_directory=True)
        scan = runner.find_nvidia_dev_holders
        # Redirect only sysfs path construction and proc scan to fixtures. Every
        # privileged command is intercepted, even if the guard regresses.
        with mock.patch.object(runner, "Path", side_effect=lambda p: self.root / p.lstrip("/")), \
             mock.patch.object(runner, "find_nvidia_dev_holders", side_effect=lambda: scan(self.proc)), \
             mock.patch.object(runner, "sh") as command:
            with self.assertRaisesRegex(RuntimeError, "Cannot inspect"):
                runner.ensure_vfio_bound(bdf)
            command.assert_not_called()

    def test_descriptor_permission_and_io_errors_are_not_ignored(self):
        for error in (PermissionError(errno.EACCES, "denied"), OSError(errno.EIO, "I/O error")):
            with self.subTest(error=error), mock.patch.object(runner.os, "readlink", side_effect=error):
                with self.assertRaisesRegex(RuntimeError, "Cannot inspect"):
                    runner.find_nvidia_dev_holders(self.proc)

    def test_disappearing_descriptors_are_tolerated(self):
        for error in (FileNotFoundError(errno.ENOENT, "gone"), ProcessLookupError(errno.ESRCH, "gone")):
            with self.subTest(error=error), mock.patch.object(runner.os, "readlink", side_effect=error):
                self.assertEqual(runner.find_nvidia_dev_holders(self.proc), [])

    def test_exited_process_and_non_gpu_descriptors_are_tolerated(self):
        (self.proc / "456").mkdir()  # process disappeared before its fd directory was read
        (self.fd / "4").unlink()
        (self.fd / "4").symlink_to("/tmp/ordinary-file")
        self.assertEqual(runner.find_nvidia_dev_holders(self.proc), [])

    def test_missing_proc_root_does_not_mean_no_holders(self):
        with self.assertRaisesRegex(RuntimeError, "Cannot inspect"):
            runner.find_nvidia_dev_holders(self.root / "absent-proc")


if __name__ == "__main__":
    unittest.main()
