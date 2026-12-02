"""Exercise incremental Make dependencies without compiling or loading a driver."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ("libnv_rs_abi.rlib", "libnv_rs_core.rlib", "libnv_rs_kernel.a")


@unittest.skipUnless(shutil.which("make"), "requires GNU Make")
class ExtraFlagsRebuildTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name)
        (self.project / "tools").mkdir()
        shutil.copy2(ROOT / "tools/timer-timeout-build-product.py", self.project / "tools")
        self.out = self.project / "kernel-open/nvidia"
        self.out.mkdir(parents=True)
        self.source = self.project / "input.txt"
        self.source.write_text("original source\n")
        os.utime(self.source, (1, 1))
        self.targets = [self.out / name for name in ARTIFACTS]
        self.receipt = self.project / "target/build-product/extra-flags.txt"
        self.makefile = self.project / "Makefile"
        self.makefile.write_text(
            f"ROOT := {self.project}\n"
            f"include {ROOT / 'utils.mk'}\n"
            ".PHONY: all\n"
            "all: " + " ".join(map(str, self.targets)) + "\n"
            + " ".join(map(str, self.targets)) + f": {self.source}\n"
            # Actual utils.mk supplies the prerequisites; stand-in recipes
            # preserve $< and record the flags instead of invoking rustc.
            "\t@cp $< $@\n"
            "\t@printf '%s\\n' $(call nv_rs_shell_quote,$(RUST_KERNEL_EXTRA_FLAGS)) >> $@\n"
        )

    def build(self, flags, arch="x86_64"):
        env = dict(os.environ)
        for name in list(env):
            if name.startswith(("NV_RS_", "VGX_", "RUST_")) or name in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES"):
                env.pop(name)
        result = subprocess.run(
            ["make", "--no-print-directory", "-f", str(self.makefile), "all",
             f"RUST_KERNEL_EXTRA_FLAGS={flags}", f"NV_RS_ARCH={arch}",
             f"KERNEL_OUTPUT={self.project / 'no-kernel'}", "RUSTC=unused", "LLVM=0"],
            cwd=self.project, env=env, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for target in self.targets:
            self.assertEqual(target.read_text(), "original source\n" + flags + "\n")

    def age_artifacts(self):
        # Avoid sleeps and timestamp-resolution races: all receipts precede
        # artifacts, and a changed receipt will become newer than artifacts.
        for receipt in self.receipt.parent.iterdir():
            os.utime(receipt, (2, 2))
        for target in self.targets:
            os.utime(target, (3, 3))

    def test_quoted_whitespace_changes_rebuild_all_artifacts(self):
        for arch in ("x86_64", "arm64"):
            for path in ("/build  tree/", "/build tree/", "/build\ttree/"):
                with self.subTest(arch=arch, path=path):
                    self.build(f"--remap-path-prefix '/={path}'", arch)
                    self.age_artifacts()

    def test_identical_added_and_removed_flags(self):
        for flags in ("", "-C opt-level=1", "-C opt-level=2", ""):
            with self.subTest(flags=flags):
                self.build(flags)
                self.age_artifacts()
                self.build(flags)
                self.assertEqual(self.receipt.stat().st_mtime_ns, 2_000_000_000)
                for target in self.targets:
                    self.assertEqual(target.stat().st_mtime_ns, 3_000_000_000)


if __name__ == "__main__":
    unittest.main()
