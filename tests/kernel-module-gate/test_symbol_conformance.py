#!/usr/bin/env python3
"""Offline unit tests for UVM & modeset symbol conformance checks (#180)."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import check_modeset_symbol_conformance as ms_check  # noqa: E402
import check_uvm_symbol_conformance as uvm_check  # noqa: E402


class TestSymbolConformance(unittest.TestCase):
    def _uvm_base_inputs(self, modversions: bool = True) -> dict:
        uvm_syms = [f"nvUvmInterfaceSym{i:02d}" for i in range(76)]
        rust_syms = [f"nv_rs_uvm_iface_sym{i:02d}" for i in range(76)]
        crc = "0x12345678" if modversions else "0x00000000"
        return {
            "stock_uvm_ko": "/fake/nvidia-uvm.ko",
            "stock_nv_ko": "/fake/nvidia.ko",
            "stock_uvm_und": set(uvm_syms),
            "stock_nv_def": set(uvm_syms),
            "stock_uvm_crcs": {s: crc for s in uvm_syms} if modversions else None,
            "bridge_symvers": {s: crc for s in uvm_syms},
            "bridge_def": set(uvm_syms),
            "bridge_und": set(rust_syms),
            "bridge_modvers": {s: crc for s in rust_syms} if modversions else None,
            "nv_rs_symvers": {s: crc for s in rust_syms},
            "rust_def": set(rust_syms),
        }

    def _modeset_base_inputs(self, modversions: bool = True) -> dict:
        rust_syms = [f"nv_rs_modeset_op{i}" for i in range(8)]
        crc = "0xfb08ecf0" if modversions else "0x00000000"
        return {
            "stock_modeset_ko": "/fake/nvidia-modeset.ko",
            "stock_drm_ko": "/fake/nvidia-drm.ko",
            "stock_nv_ko": "/fake/nvidia.ko",
            "stock_nv_def": {"nvidia_get_rm_ops"},
            "stock_ms_def": {"nvKmsKapiGetFunctionsTable"},
            "stock_ms_und": {"nvidia_get_rm_ops"},
            "stock_drm_und": {"nvKmsKapiGetFunctionsTable"},
            "stock_ms_crcs": {"nvidia_get_rm_ops": crc} if modversions else None,
            "stock_drm_crcs": {"nvKmsKapiGetFunctionsTable": "0xabcdef01"} if modversions else None,
            "combined_symvers": {"nvidia_get_rm_ops": crc},
            "combined_def": {"nvidia_get_rm_ops"},
            "bridge_und": set(rust_syms),
            "bridge_modvers": {s: crc for s in rust_syms} if modversions else None,
            "nv_rs_symvers": {s: crc for s in rust_syms},
            "rust_def": set(rust_syms),
        }

    def test_uvm_passes_with_modversions(self) -> None:
        report = uvm_check.evaluate_conformance(**self._uvm_base_inputs(modversions=True))
        self.assertTrue(report["passed"])
        self.assertTrue(report["modversions_enabled"])
        self.assertEqual(report["exact_crc_match_count"], 76)

    def test_uvm_passes_without_modversions(self) -> None:
        report = uvm_check.evaluate_conformance(**self._uvm_base_inputs(modversions=False))
        self.assertTrue(report["passed"])
        self.assertFalse(report["modversions_enabled"])
        self.assertEqual(report["exact_crc_match_count"], 0)
        self.assertEqual(report["bridge_exported_count"], 76)

    def test_uvm_fails_without_modversions_when_export_missing(self) -> None:
        inputs = self._uvm_base_inputs(modversions=False)
        inputs["bridge_def"].remove("nvUvmInterfaceSym00")
        report = uvm_check.evaluate_conformance(**inputs)
        self.assertFalse(report["passed"])
        self.assertFalse(report["checks"]["all_stock_uvm_symbols_exported_by_bridge"])

    def test_uvm_fails_on_modversions_enabled_mismatch(self) -> None:
        inputs = self._uvm_base_inputs(modversions=True)
        inputs["bridge_modvers"] = None
        report = uvm_check.evaluate_conformance(**inputs)
        self.assertFalse(report["passed"])
        self.assertFalse(report["checks"]["all_stock_uvm_modversions_crcs_match"])
        self.assertFalse(report["checks"]["bridge_to_nvidia_rs_modversions_crcs_match"])

    def test_uvm_fails_without_modversions_on_direct_collision(self) -> None:
        inputs = self._uvm_base_inputs(modversions=False)
        inputs["nv_rs_symvers"]["nvUvmInterfaceSym00"] = "0x00000000"
        report = uvm_check.evaluate_conformance(**inputs)
        self.assertFalse(report["passed"])
        self.assertFalse(report["checks"]["no_direct_nvUvmInterface_collision_in_nvidia_rs"])

    def test_modeset_passes_with_modversions(self) -> None:
        report = ms_check.evaluate_conformance(**self._modeset_base_inputs(modversions=True))
        self.assertTrue(report["passed"])
        self.assertTrue(report["modversions_enabled"])
        self.assertEqual(report["exact_crc_match_count"], 1)

    def test_modeset_passes_without_modversions(self) -> None:
        report = ms_check.evaluate_conformance(**self._modeset_base_inputs(modversions=False))
        self.assertTrue(report["passed"])
        self.assertFalse(report["modversions_enabled"])
        self.assertEqual(report["exact_crc_match_count"], 0)
        self.assertEqual(report["bridge_exported_count"], 1)

    def test_modeset_fails_on_modversions_enabled_mismatch(self) -> None:
        inputs = self._modeset_base_inputs(modversions=True)
        inputs["stock_ms_crcs"] = None
        report = ms_check.evaluate_conformance(**inputs)
        self.assertFalse(report["passed"])
        self.assertFalse(report["checks"]["all_stock_modeset_drm_modversions_crcs_match"])

    def _extended_versions_fixture(self, directory: Path, sections: tuple[str, ...]) -> Path:
        obj = directory / "extended.ko"
        assembly = '.text\n.globl dummy\ndummy: ret\n'
        for section in sections:
            assembly += f'.section {section},"a"\n'
            assembly += '.asciz "test_symbol"\n' if section.endswith("names") else '.long 0x12345678\n'
        subprocess.run(["as", "-o", str(obj)], input=assembly, text=True, check=True)
        return obj

    def test_extended_modversions_are_read_or_rejected_never_disabled(self) -> None:
        # Older kmod cannot decode the extended format. A decoding failure must
        # not be mistaken for CONFIG_MODVERSIONS=n; newer kmod may read the CRC.
        with tempfile.TemporaryDirectory() as tmpdir:
            obj = self._extended_versions_fixture(
                Path(tmpdir), ("__version_ext_names", "__version_ext_crcs"))
            probe = subprocess.run([uvm_check.find_tool("modprobe"), "--dump-modversions", str(obj)],
                                   capture_output=True, text=True)
            for checker in (uvm_check, ms_check):
                with self.subTest(checker=checker.__name__):
                    if probe.returncode:
                        with self.assertRaises(subprocess.CalledProcessError):
                            checker.parse_modversions(obj)
                    else:
                        self.assertEqual(checker.parse_modversions(obj), {"test_symbol": "0x12345678"})

    def test_extended_sections_prevent_skipping_a_failed_dump(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            directory = Path(tmpdir)
            failing_tool = directory / "modprobe"
            failing_tool.write_text(f"#!{sys.executable}\nimport sys\nsys.exit(1)\n")
            failing_tool.chmod(0o755)
            for sections in (("__version_ext_names",), ("__version_ext_crcs",),
                             ("__version_ext_names", "__version_ext_crcs")):
                obj = self._extended_versions_fixture(directory, sections)
                for checker in (uvm_check, ms_check):
                    with self.subTest(checker=checker.__name__, sections=sections):
                        # Only replace the CRC dumper. Section discovery uses
                        # real readelf on a real ELF, including incomplete pairs.
                        with mock.patch.object(checker, "find_tool", return_value=str(failing_tool)):
                            with self.assertRaises(subprocess.CalledProcessError):
                                checker.parse_modversions(obj)

    def test_parse_modversions_returns_none_when_versions_section_absent(self) -> None:
        with tempfile.TemporaryDirectory(prefix="nvrs-modver-test-") as tmpdir:
            src = Path(tmpdir) / "empty.s"
            obj = Path(tmpdir) / "empty.ko"
            src.write_text(".text\n.globl dummy\ndummy:\n  ret\n")
            subprocess.check_call(["as", "-o", str(obj), str(src)])
            self.assertIsNone(uvm_check.parse_modversions(obj))
            self.assertIsNone(ms_check.parse_modversions(obj))

    def test_parse_modversions_raises_when_versions_section_present_but_modprobe_fails(self) -> None:
        fake_fail = subprocess.CompletedProcess(
            args=["modprobe", "--dump-modversions", "/fake.ko"],
            returncode=1,
            stdout="",
            stderr="modprobe: ERROR: unexpected failure\n",
        )
        with mock.patch.object(uvm_check.subprocess, "run", return_value=fake_fail):
            with mock.patch.object(uvm_check, "has_modversions_section", return_value=True):
                with self.assertRaises(subprocess.CalledProcessError):
                    uvm_check.parse_modversions(Path("/fake.ko"))


if __name__ == "__main__":
    unittest.main()
