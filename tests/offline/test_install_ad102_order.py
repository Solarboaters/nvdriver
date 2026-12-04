"""Exercise the actual installer up to its first service operation, without a GPU.

Requires unprivileged bubblewrap user namespaces. Host directories are read-only;
/sys and /dev are replaced, networking is disabled, and firmware writes go to a
temporary directory. Build/signing/service interfaces are shell test doubles.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

if __package__:
    from .test_extract_gsp_boot_ucode import ROOT, _make_elf64, _make_full_chip_entries
else:
    from test_extract_gsp_boot_ucode import ROOT, _make_elf64, _make_full_chip_entries


@unittest.skipUnless(shutil.which("bwrap") and os.geteuid() != 0,
                     "requires bubblewrap and an unprivileged user")
class InstallerAdaOrderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="nvdriver-install-order-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        repo = self.root / "repo"
        (repo / "tools").mkdir(parents=True)
        (repo / "kernel-open").mkdir()
        for source in ("install.sh", "tools/stage_ad102_firmware.sh",
                       "tools/extract_gsp_boot_ucode.py"):
            shutil.copyfile(ROOT / source, repo / source)
        device = self.root / "pci/0000:01:00.0"
        device.mkdir(parents=True)
        for name, value in (("vendor", "0x10de"), ("class", "0x030000"),
                            ("device", "0x2684")):
            (device / name).write_text(value)
        self.object = self.root / "sources/nvidia-open-580.178.04/kernel-open/nvidia/nv-kernel.o_binary"
        self.object.parent.mkdir(parents=True)
        (self.root / "firmware").mkdir()
        self.dest = self.root / "firmware/nvidia/ad102/gsp"
        (self.root / "hooks.sh").write_text("""
uname() { printf 'fixture-kernel\n'; }
make() {
    printf 'build\n' >> /work/events
    if [[ ${FAIL_BUILD:-0} == 1 ]]; then return 42; fi
    : > kernel-open/nvidia_rs.ko
}
mokutil() { printf 'SecureBoot disabled\n'; }
systemctl() {
    printf 'service-boundary\n' >> /work/events
    exit 77
}
sudo() {
    case "$1" in
        install|mktemp|tee|chmod|ln|rm) command "$@" ;;
        *) printf 'unexpected privileged operation: %s\n' "$*" >&2; exit 99 ;;
    esac
}
""")

    def run_installer(self, **options):
        command = [
            "bwrap", "--unshare-all", "--die-with-parent", "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
            "--symlink", "usr/sbin", "/sbin", "--symlink", "usr/lib", "/lib",
            "--symlink", "usr/lib64", "/lib64", "--proc", "/proc",
            "--dev", "/dev", "--tmpfs", "/tmp", "--dir", "/sys/bus/pci/devices",
            "--ro-bind", str(self.root / "pci"), "/sys/bus/pci/devices",
            "--ro-bind", str(self.root / "sources"), "/usr/src",
            "--bind", str(self.root / "firmware"), "/usr/lib/firmware",
            "--bind", str(self.root), "/work", "--chdir", "/work/repo", "--clearenv",
        ]
        environment = {
            "PATH": "/usr/bin:/bin", "HOME": "/tmp", "BASH_ENV": "/work/hooks.sh",
            "BUILD_BRIDGES": "0", "EXTRACT_FIRMWARE": "1",
            "MODPROBE_ARGS": "runtime_engines=1 pci_target=*", "GSP_RM_OBJECT": "",
            **options,
        }
        for key, value in environment.items():
            command.extend(["--setenv", key, value])
        command.extend(["/bin/bash", "install.sh"])
        return subprocess.run(command, capture_output=True, text=True, timeout=30)

    def events(self):
        path = self.root / "events"
        return path.read_text().splitlines() if path.exists() else []

    def test_missing_firmware_aborts_before_any_service_operation(self):
        result = self.run_installer()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Missing Ada firmware", result.stderr)
        self.assertEqual(self.events(), ["build"])
        self.assertFalse(self.dest.exists())

    def test_stripped_object_aborts_before_any_service_operation(self):
        self.object.write_bytes(_make_elf64({"unrelated": b"test"}))
        result = self.run_installer()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Missing Ada firmware", result.stderr)
        self.assertEqual(self.events(), ["build"])
        self.assertFalse(self.dest.exists())

    def test_complete_firmware_is_staged_before_service_boundary(self):
        self.object.write_bytes(_make_elf64(_make_full_chip_entries(["ad102"])))
        result = self.run_installer()
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertEqual(self.events(), ["build", "service-boundary"])
        reference = self.root / "reference"
        subprocess.run(["python3", str(ROOT / "tools/extract_gsp_boot_ucode.py"),
                        "--chip", "ad102", "--rm-object", str(self.object),
                        "--out-dir", str(reference)], check=True, capture_output=True)
        expected = reference / "ad102/gsp"
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()),
                         sorted(p.name for p in expected.iterdir()))
        for file in expected.iterdir():
            self.assertEqual((self.dest / file.name).read_bytes(), file.read_bytes())

    def test_extraction_opt_out_reaches_boundary_without_staging(self):
        result = self.run_installer(EXTRACT_FIRMWARE="0")
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertEqual(self.events(), ["build", "service-boundary"])
        self.assertFalse(self.dest.exists())

    def test_unselected_gpu_reaches_boundary_without_staging(self):
        result = self.run_installer(MODPROBE_ARGS="pci_target=0000:02:00.0")
        self.assertEqual(result.returncode, 77, result.stderr)
        self.assertEqual(self.events(), ["build", "service-boundary"])
        self.assertFalse(self.dest.exists())

    def test_failed_build_never_stages_or_reaches_service_boundary(self):
        self.object.write_bytes(_make_elf64(_make_full_chip_entries(["ad102"])))
        result = self.run_installer(FAIL_BUILD="1")
        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertEqual(self.events(), ["build"])
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
