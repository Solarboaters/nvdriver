"""Check Make orchestration with stand-in tools, not Rust codegen or hardware."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STAGES = ["nv_rs_abi", "nv_rs_core", "software_manager_codegen", "link", "objcopy", "audit"]
TOOL = r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
stage = KIND
if stage == "compiler":
    stage = args[args.index("--crate-name") + 1]
with open(os.environ["TOOL_LOG"], "a") as log:
    log.write(json.dumps({"stage": stage, "cwd": os.getcwd(), "args": args}) + "\n")
if stage == os.environ.get("FAIL_STAGE"):
    raise SystemExit(23)
if KIND == "compiler":
    source = next(a for a in args if a.endswith(".rs"))
    if not Path(source).is_file():
        raise SystemExit("source not found from compiler working directory")
if "-o" in args:
    Path(args[args.index("-o") + 1]).write_text("fresh " + stage)
if stage == "audit":
    obj = Path(args[args.index("--object") + 1])
    if obj.read_text() != "fresh link":
        raise SystemExit("audit received stale object")
    Path(args[args.index("--report") + 1]).write_text("fixture audit ran\n")
'''


@unittest.skipUnless(shutil.which("make"), "requires GNU Make")
class TestSoftwareManagerCodegenMk(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "project"
        for name in ("utils.mk", "tests/software-manager/codegen.mk", "tools/timer-timeout-build-product.py"):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        # Only orchestration is under test. No actual source is compiled.
        for name in ("src/common/abi/src/lib.rs", "src/nvidia/src/lib.rs", "tests/software-manager/codegen.rs"):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.touch()
        (self.root / "reports").mkdir()
        self.bin = Path(temporary.name) / "bin"
        self.bin.mkdir()
        self.compiler = self.write_tool(self.bin / "rust compiler", "compiler")
        self.linker = self.write_tool(self.bin / "link-tool", "link")
        self.objcopy = self.write_tool(self.bin / "copy-tool", "objcopy")
        self.write_tool(self.root / "tools/check_native_codegen.py", "audit")
        self.log = Path(temporary.name) / "tool-log.jsonl"
        self.out = self.root / "target/software-manager/codegen"
        self.out.mkdir(parents=True)
        self.env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": temporary.name,
                    "TOOL_LOG": str(self.log)}

    def write_tool(self, path, kind):
        path.write_text(f"#!{sys.executable}\nKIND = {kind!r}\n" + TOOL)
        path.chmod(0o755)
        return path

    def run_make(self, compiler=None, cargo_home=None, fail_stage=""):
        self.log.write_text("")
        for name in ("libnv_rs_abi.rlib", "libnv_rs_core.rlib", "audit.a", "audit.o"):
            (self.out / name).write_text("stale output")
        # Empty environment value models failed discovery but still lets the
        # Makefile assign its fallback; a command-line RUSTC= would override it.
        compiler_args = [] if compiler == "" else [f"RUSTC={self.compiler if compiler is None else compiler}"]
        return subprocess.run(
            ["make", "--no-print-directory", "-f", str(self.root / "tests/software-manager/codegen.mk"),
             *compiler_args,
             f"CARGO_HOME={cargo_home or self.bin / 'no-cargo'}",
             f"LD={self.linker}", f"OBJCOPY={self.objcopy}", "LLVM=0",
             f"KERNEL_OUTPUT={self.root / 'no-kernel'}", "NV_RS_ARCH=x86_64"],
            cwd=self.root.parent, env={**self.env, "RUSTC": "", "FAIL_STAGE": fail_stage},
            capture_output=True, text=True, timeout=30,
        )

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_missing_rustc_fails_loudly_instead_of_false_green(self):
        # Explicitly unresolved even when the test host has rustc installed.
        proc = self.run_make(compiler="")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("rustc not found", proc.stderr)
        self.assertEqual(self.calls(), [])

    def test_build_from_other_directory_uses_overrides_and_fresh_outputs(self):
        proc = self.run_make()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        calls = self.calls()
        self.assertEqual([c["stage"] for c in calls], STAGES)
        self.assertTrue(all(c["cwd"] == str(self.root) for c in calls[:3]))
        self.assertEqual((self.out / "audit.o").read_text(), "fresh link")
        self.assertEqual((self.root / "reports/software-manager-production-codegen.json").read_text(), "fixture audit ran\n")

    def test_cargo_home_fallback(self):
        cargo_home = self.root.parent / "cargo"
        (cargo_home / "bin").mkdir(parents=True)
        self.write_tool(cargo_home / "bin/rustc", "compiler")
        proc = self.run_make(compiler="", cargo_home=cargo_home)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual([c["stage"] for c in self.calls()], STAGES)

    def test_failure_stops_before_later_stages(self):
        for index, stage in enumerate(STAGES):
            with self.subTest(stage=stage):
                proc = self.run_make(fail_stage=stage)
                self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertEqual([c["stage"] for c in self.calls()], STAGES[:index + 1])
                if index < 3:
                    self.assertFalse((self.out / "audit.a").exists())
                    self.assertFalse((self.out / "audit.o").exists())


if __name__ == "__main__":
    unittest.main()
