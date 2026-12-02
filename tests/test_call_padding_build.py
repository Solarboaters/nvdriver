#!/usr/bin/env python3
"""Exercise production Make dependencies with tiny, genuinely compiled Rust crates.

Needs the repository's Rust toolchain and x86_64-unknown-none target (or RUSTC).
No kernel headers, module link/load, privileged operation or GPU access.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CallPaddingBuildTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="nvrs-padding-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.out = self.root / "kernel-open/nvidia"
        self.out.mkdir(parents=True)
        for relative in ("utils.mk", "src/nvidia/Makefile", "rust-toolchain.toml",
                         "tools/timer-timeout-build-product.py"):
            destination = self.root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, destination)
        for relative in ("src/common/abi/src/lib.rs", "src/nvidia/src/lib.rs", "src/nvidia/kernel/lib.rs",
                         "src/nvidia/kernel/rmapi_memory.rs"):
            destination = self.root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            source = "#![no_std]\n"
            if relative == "src/nvidia/kernel/lib.rs":
                source += "#[panic_handler]\nfn panic(_: &core::panic::PanicInfo) -> ! { loop {} }\n"
            destination.write_text(source)
        self.config = self.root / "headers"
        self.config.mkdir()
        (self.config / ".config").write_text("")
        compiler = os.environ.get("RUSTC") or shutil.which("rustc")
        if not compiler:
            self.fail("Set RUSTC or install the pinned Rust toolchain")
        self.log = self.root / "compiler.jsonl"
        self.wrapper = self.root / "record-rustc"
        self.wrapper.write_text(
            f"#!{sys.executable}\nimport json, os, sys\n"
            f"with open({str(self.log)!r}, 'a') as log: log.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            f"os.execv({str(Path(compiler).absolute())!r}, [{str(Path(compiler).absolute())!r}, *sys.argv[1:]])\n"
        )
        self.wrapper.chmod(0o755)
        self.env = dict(os.environ)
        for name in tuple(self.env):
            if name.startswith(("NV_RS_", "VGX_")) or name in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "ARCH", "LLVM"):
                self.env.pop(name)

    def build(self, enabled, size=16, product="", expected_compiles=3):
        previous = self.log.read_text().splitlines() if self.log.exists() else []
        result = subprocess.run(
            ["make", "--no-print-directory", "-C", str(self.root / "src/nvidia"),
             str(self.out / "libnv_rs_kernel.a"), f"RUSTC={self.wrapper}", "NV_RS_ARCH=x86_64",
             f"KERNEL_OUTPUT={self.config}", f"NV_RS_KERNEL_CALL_PADDING={enabled}",
             f"NV_RS_KERNEL_CALL_PADDING_BYTES={size}", f"VGX_BUILD={product}"],
            capture_output=True, text=True, env=self.env,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = self.log.read_text().splitlines()
        calls = [json.loads(line) for line in lines[len(previous):]]
        self.assertEqual(len(calls), expected_compiles, result.stdout)
        for args in calls:
            padding = [arg for arg in args if arg.startswith("patchable-function-entry=")]
            self.assertEqual(padding, [f"patchable-function-entry={size},{size}"] if enabled else [])
            self.assertEqual("--cfg=nv_rs_vgx_dom0" in args, bool(product))
        if calls:
            self.assertEqual({Path(args[args.index("-o") + 1]).name for args in calls},
                             {"libnv_rs_abi.rlib", "libnv_rs_core.rlib", "libnv_rs_kernel.a"})

    def test_padding_transitions_rebuild_all_crates_and_repeats_reuse_them(self):
        for enabled, size, compiles in ((0, 16, 3), (0, 16, 0), (1, 16, 3), (1, 16, 0),
                                        (1, 32, 3), (1, 32, 0), (0, 32, 3), (0, 64, 0)):
            with self.subTest(enabled=enabled, size=size, compiles=compiles):
                self.build(enabled, size, expected_compiles=compiles)

    def test_build_product_dependency_is_retained(self):
        self.build(1)
        self.build(1, product="1")
        self.build(1, product="1", expected_compiles=0)
        self.build(1)


if __name__ == "__main__":
    unittest.main()
