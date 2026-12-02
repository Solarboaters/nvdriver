"""Run gate orchestration with temporary parameter files and mocked GPU boundaries."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2]/'tools/hbm_gate.py'
spec = importlib.util.spec_from_file_location('hbm_gate_under_test', SCRIPT)
gate = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = gate
spec.loader.exec_module(gate)

class RestoreTests(unittest.TestCase):
    def run_gate(self, fail_restore=False, remove_parameter=False, no_sysfs=False, failed_probe=False):
        with tempfile.TemporaryDirectory() as directory:
            param = Path(directory)/'parameter'
            param.write_text('65\n')
            report_file = Path(directory)/'report.json'
            output, errors = io.StringIO(), io.StringIO()
            real_write = gate.write_sysfs_ndiv
            writes = []
            def write(path, value):
                writes.append(value)
                if value == 65 and fail_restore:
                    raise PermissionError('fixture restore denied')
                if not path.exists():
                    raise FileNotFoundError('fixture parameter disappeared')
                real_write(path, value)
            def sweep(*args):
                if remove_parameter:
                    param.unlink()
                return (1 if failed_probe else 0), ['stable']
            argv = ['--ndiv', '70', '--json-out', str(report_file)]
            if no_sysfs:
                argv += ['--no-sysfs']
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.dict(gate.SYSFS_PARAM_BY_ARCH, {'gv100': param}))
                stack.enter_context(patch.object(gate, 'write_sysfs_ndiv', side_effect=write))
                stack.enter_context(patch.object(gate, 'query_ecc_and_temp_nvidia_smi', return_value=gate.EccSample(gpu_temp_c=40, mem_temp_c=40)))
                stack.enter_context(patch.object(gate, 'run_cuda_vram_and_gemm_sweep', side_effect=sweep))
                stack.enter_context(patch.object(gate.time, 'sleep'))
                stack.enter_context(patch.object(gate.signal, 'signal'))
                stack.enter_context(patch.object(gate.subprocess, 'run', side_effect=AssertionError('unexpected external command')))
                stack.enter_context(contextlib.redirect_stdout(output))
                stack.enter_context(contextlib.redirect_stderr(errors))
                code = gate.main(argv)
            report = json.loads(output.getvalue())
            self.assertEqual(report, json.loads(report_file.read_text()))
            return code, report, errors.getvalue(), writes

    def test_failed_restore_is_failure_even_after_passing_probe(self):
        code, report, errors, writes = self.run_gate(fail_restore=True)
        self.assertEqual(writes, [70, 65])
        self.assertNotEqual(code, 0)
        self.assertIsNone(report['recommended_ndiv'])
        self.assertIn('restore denied', report['restore_error'])
        self.assertIn('restore denied', errors)

    def test_disappeared_parameter_is_not_silently_skipped(self):
        code, report, errors, writes = self.run_gate(remove_parameter=True)
        self.assertNotEqual(code, 0)
        self.assertIsNone(report['recommended_ndiv'])
        self.assertIn('disappeared', report['restore_error'])

    def test_successful_restore_preserves_passing_result(self):
        code, report, _, writes = self.run_gate()
        self.assertEqual(code, 0)
        self.assertEqual(report['recommended_ndiv'], 70)
        self.assertEqual(writes, [70, 65])

    def test_failed_probe_remains_failure_after_restore(self):
        code, report, _, writes = self.run_gate(failed_probe=True)
        self.assertNotEqual(code, 0)
        self.assertIsNone(report['recommended_ndiv'])
        self.assertEqual(writes, [70, 65])

    def test_no_sysfs_does_not_attempt_restore(self):
        code, _, _, writes = self.run_gate(no_sysfs=True)
        self.assertEqual(code, 0)
        self.assertEqual(writes, [])

if __name__ == '__main__':
    unittest.main()
