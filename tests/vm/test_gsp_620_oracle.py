"""Check C-header evidence handling with local synthetic trees."""

import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest
from unittest.mock import patch

ORACLE = Path(__file__).resolve().parents[2] / "tools/oracle_gsp_620.py"
SPEC = importlib.util.spec_from_file_location("oracle_gsp_620", ORACLE)
oracle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(oracle)


class GspOracleTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "header tree"
        self.headers = [
            "src/nvidia/arch/nvalloc/common/inc/mctp_format.h",
            "src/nvidia/arch/nvalloc/common/inc/nvdm_format.h",
            "src/nvidia/inc/kernel/gsp/gsp_fw_wpr_meta.h",
            "src/nvidia/interface/vgpu/rpc_global_enums.h",
            "src/nvidia/interface/gmcapi/gmcapi_base.h",
            "src/nvidia/interface/gmcapi/gmcapi_system_info.h",
            "src/nvidia/interface/gmcapi/gmcapi_gsp_config.h",
        ]

    def write_tree(self):
        for name in self.headers:
            header = self.root / name
            header.parent.mkdir(parents=True, exist_ok=True)
            header.write_text(f"/* fixture: {name} */\n", encoding="utf-8")
        (self.root / "version.mk").write_text(
            "NVIDIA_NVID_VERSION = 620.73.04\nNVIDIA_VERSION = 620.70.06\n",
            encoding="utf-8",
        )

    def run_oracle(self, c_values=None):
        output = io.StringIO()
        with (
            patch.object(oracle, "OPEN_GPU_ROOT", str(self.root)),
            patch.object(oracle.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)),
            patch.object(oracle.subprocess, "check_output", return_value=json.dumps(c_values)),
            contextlib.redirect_stdout(output),
        ):
            rc = oracle.main()
        return rc, json.loads(output.getvalue())

    def test_missing_headers_are_reported_as_unavailable(self):
        self.assertEqual(self.run_oracle()[0], 2)
        self.write_tree()
        (self.root / self.headers[0]).unlink()
        rc, result = self.run_oracle(oracle.EXPECTED_RUST)
        self.assertEqual(rc, 2)
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["source_tree"], str(self.root.resolve()))

    def test_success_and_mismatch_identify_the_actual_header_tree(self):
        self.write_tree()
        rc, result = self.run_oracle(oracle.EXPECTED_RUST)
        self.assertEqual(rc, 0)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["source_tree"], str(self.root.resolve()))
        self.assertEqual(result["source_version"], "620.70.06")
        expected = {name: hashlib.sha256((self.root / name).read_bytes()).hexdigest()
                    for name in self.headers}
        self.assertEqual(result["header_sha256"], expected)

        different = dict(oracle.EXPECTED_RUST, sizeof_gmcapi_header=0)
        rc, result = self.run_oracle(different)
        self.assertEqual(rc, 1)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["header_sha256"], expected)
        self.assertEqual(result["diffs"][0]["field"], "sizeof_gmcapi_header")

    def test_both_supported_releases_reach_the_comparison(self):
        self.write_tree()
        for version in ("620.70.06", "620.73.04"):
            with self.subTest(version=version):
                (self.root / "version.mk").write_text(
                    f"NVIDIA_VERSION = {version}\n", encoding="utf-8"
                )
                rc, result = self.run_oracle(oracle.EXPECTED_RUST)
                self.assertEqual(rc, 0)
                self.assertEqual(result["source_version"], version)
                self.assertEqual(result["checked_fields"], len(oracle.EXPECTED_RUST))
                rc, result = self.run_oracle(dict(oracle.EXPECTED_RUST, sizeof_gmcapi_header=0))
                self.assertEqual(rc, 1)
                self.assertEqual(result["diffs"][0]["field"], "sizeof_gmcapi_header")

    def test_unsupported_release_is_skipped(self):
        self.write_tree()
        (self.root / "version.mk").write_text(
            "NVIDIA_VERSION = 580.178.04\n", encoding="utf-8"
        )
        rc, result = self.run_oracle(oracle.EXPECTED_RUST)
        self.assertEqual(rc, 2)
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["source_version"], "580.178.04")
        self.assertIn("expected NVIDIA_VERSION 620.70.06 or 620.73.04", result["error"])

    def test_each_new_header_is_required(self):
        for name in self.headers[-2:]:
            with self.subTest(header=name):
                self.write_tree()
                (self.root / name).unlink()
                rc, result = self.run_oracle(oracle.EXPECTED_RUST)
                self.assertEqual(rc, 2)
                self.assertIn("missing probe header", result["error"])

    @unittest.skipUnless(shutil.which("gcc"), "requires gcc")
    def test_real_compiler_probe_reports_match_and_mismatch(self):
        # Exercise compilation/execution without NVIDIA headers or hardware.
        # This checks the oracle pipeline, not the real 107-field ABI comparison.
        self.write_tree()
        header = self.root / self.headers[0]
        header.write_text("#define FIXTURE_VALUE 17\n", encoding="utf-8")
        probe = '#include <stdio.h>\n#include "mctp_format.h"\nint main(void) { printf("{\\\"value\\\": %d}\\n", FIXTURE_VALUE); }\n'
        for expected, expected_rc in ((17, 0), (18, 1)):
            with self.subTest(expected=expected):
                output = io.StringIO()
                with (
                    patch.object(oracle, "OPEN_GPU_ROOT", str(self.root)),
                    patch.object(oracle, "C_PROBE", probe),
                    patch.object(oracle, "EXPECTED_RUST", {"value": expected}),
                    contextlib.redirect_stdout(output),
                ):
                    rc = oracle.main()
                report = json.loads(output.getvalue())
                self.assertEqual(rc, expected_rc, report)
                self.assertEqual(report["checked_fields"], 1)
                self.assertEqual(report["passed"], expected_rc == 0)


if __name__ == "__main__":
    unittest.main()
