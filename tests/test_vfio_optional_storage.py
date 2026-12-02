#!/usr/bin/env python3
"""Offline storage tests: intercept VFIO, then check options with a paused TCG VM."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("vfio_runner", ROOT / "tools/vm/run_vfio_guest.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class OptionalStorageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "reports").mkdir()
        self.home = self.root / "home, with space"
        self.home.mkdir()
        self.disk = self.root / "model, with space.raw"
        self.disk.write_bytes(bytes(4096))

    def plan(self, *options):
        read_text = Path.read_text
        def read(path, *args, **kwargs):
            if str(path) == "/proc/sys/kernel/tainted":
                return "0"
            return read_text(path, *args, **kwargs)
        result = subprocess.CompletedProcess([], 0, "NV_RS_VFIO_RUN_END rc=0\nNV_RS_VFIO_RMMOD_OK\n4752001a 00000000\n", "")
        with mock.patch.object(runner, "ROOT", self.root), \
             mock.patch.object(runner, "OUT", self.root / "out"), \
             mock.patch.object(runner, "ensure_vfio_bound") as bind, \
             mock.patch.object(runner, "build_initramfs") as build, \
             mock.patch.object(runner, "sh", side_effect=AssertionError("unexpected shell operation")), \
             mock.patch.object(runner.subprocess, "run", return_value=result) as qemu, \
             mock.patch.object(Path, "read_text", read), \
             mock.patch.object(sys, "argv", ["runner", *map(str, options)]), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                rc = runner.main()
            except SystemExit:
                bind.assert_not_called()
                build.assert_not_called()
                qemu.assert_not_called()
                raise
            self.assertEqual(rc, 0)
            command = qemu.call_args.args[0]
            return command, build.call_args.kwargs.get("storage_mounts", "")

    def storage_args(self, command):
        pairs = []
        for index, arg in enumerate(command[:-1]):
            if arg == "-drive" or (arg == "-virtfs" and "mount_tag=hosthome" in command[index + 1]):
                pairs += [arg, command[index + 1]]
        return pairs

    def test_default_run_has_no_machine_specific_storage(self):
        command, mounts = self.plan()
        self.assertEqual(self.storage_args(command), [])
        self.assertEqual(mounts, "")

    def test_requested_storage_is_readonly_and_mounts_are_conditional(self):
        for home, disk in ((True, False), (False, True), (True, True)):
            with self.subTest(home=home, disk=disk):
                options = (["--host-home", self.home] if home else []) + (["--model-disk", self.disk] if disk else [])
                command, mounts = self.plan(*options)
                args = self.storage_args(command)
                self.assertEqual(args.count("-virtfs"), int(home))
                self.assertEqual(args.count("-drive"), int(disk))
                self.assertTrue(all("readonly=on" in option for option in args[1::2]))
                self.assertEqual("hosthome /mnt/host-home" in mounts, home)
                self.assertEqual("ro,noload /dev/vda /mnt/ai-models" in mounts, disk)

    def test_invalid_storage_is_rejected_before_gpu_operations(self):
        for option, path in (("--host-home", self.root / "absent"), ("--host-home", self.disk),
                             ("--model-disk", self.root / "absent"), ("--model-disk", self.home)):
            with self.subTest(option=option, path=path):
                with self.assertRaises(SystemExit) as error:
                    self.plan(option, path)
                self.assertEqual(error.exception.code, 2)

    @unittest.skipUnless(shutil.which("qemu-system-x86_64"), "QEMU not installed")
    def test_real_qemu_accepts_storage_options_without_vfio(self):
        for options in ([], ["--host-home", self.home], ["--model-disk", self.disk],
                        ["--host-home", self.home, "--model-disk", self.disk]):
            with self.subTest(options=options):
                command, _ = self.plan(*options)
                # Only optional temporary storage is passed through. No sudo,
                # VFIO, host disks, kernel/initramfs, or guest execution.
                qemu = ["qemu-system-x86_64", "-machine", "q35,accel=tcg", "-m", "64",
                        "-nodefaults", "-display", "none", "-nic", "none", "-S", "-qmp", "stdio"]
                commands = '\n'.join(json.dumps({"execute": op}) for op in ("qmp_capabilities", "query-block", "quit")) + '\n'
                result = subprocess.run(qemu + self.storage_args(command), input=commands,
                                        text=True, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                responses = [json.loads(line) for line in result.stdout.splitlines()]
                self.assertFalse(any("error" in reply for reply in responses), responses)
                blocks = next(reply["return"] for reply in responses if isinstance(reply.get("return"), list))
                self.assertEqual(len(blocks), int("--model-disk" in options))
                for block in blocks:
                    self.assertTrue(block["inserted"]["ro"])
                    self.assertEqual(block["inserted"]["file"], str(self.disk))

    @unittest.skipUnless(Path("/usr/bin/busybox").exists(), "busybox not installed")
    def test_generated_init_script_contains_only_requested_mounts(self):
        kernel = self.root / "kernel-placeholder"
        kernel.touch()
        for options in ([], ["--host-home", self.home, "--model-disk", self.disk]):
            with self.subTest(options=options):
                _, mounts = self.plan(*options)
                out = self.root / "initramfs"
                with mock.patch.object(runner, "KMODS_ORDER", []), \
                     mock.patch.object(runner, "VMLINUZ", kernel), \
                     mock.patch.object(runner, "sh"):
                    runner.build_initramfs("/bin/true", "", "rust", out, out / "initramfs.gz", storage_mounts=mounts)
                script = (out / "root/init").read_text()
                self.assertNotIn("/home/archivect", script)
                self.assertEqual("hosthome /mnt/host-home" in script, bool(options))
                self.assertEqual("ro,noload /dev/vda /mnt/ai-models" in script, bool(options))
                subprocess.run(["sh", "-n", str(out / "root/init")], check=True)


if __name__ == "__main__":
    unittest.main()
