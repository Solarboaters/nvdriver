"""Verifier acceptance tests with real ELF/nm; no proprietary binary or GPU."""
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
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / 'tools/verify_580_citations.py'
spec = importlib.util.spec_from_file_location('citations', SCRIPT)
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)

@unittest.skipUnless(shutil.which('cc') and shutil.which('nm'), 'requires cc and nm')
class CanonicalBinaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        source = root/'fixture.c'
        source.write_text('void _nv041332rm(void) {}\n')
        self.binary = root/'fixture.o'
        subprocess.run(['cc', '-c', str(source), '-o', str(self.binary)], check=True)
        self.source = root/'fixture.rs'
        self.source.write_text('// _nv041332rm\n')
        self.args = ['--binary', str(self.binary), '--paths', str(self.source), '--json']

    def test_wrong_binary_fails_cli_even_when_all_citations_exist(self):
        result = subprocess.run([sys.executable, str(SCRIPT), *self.args], capture_output=True, text=True)
        report = json.loads(result.stdout)
        self.assertEqual(report['missing_count'], 0)
        self.assertFalse(report['canonical_580_sha256_match'])
        self.assertFalse(report['passed'])
        self.assertEqual(result.returncode, 1)

    def run_with_fixture_digest(self):
        # Use a synthetic expected digest only for acceptance-path controls.
        # This does not claim to validate the canonical NVIDIA object.
        output = io.StringIO()
        with patch.object(verifier, 'CANONICAL_580_SHA256', verifier.sha256_file(self.binary)), contextlib.redirect_stdout(output):
            code = verifier.main(self.args)
        return code, json.loads(output.getvalue())

    def test_matching_binary_and_citations_pass(self):
        code, report = self.run_with_fixture_digest()
        self.assertEqual(code, 0)
        self.assertTrue(report['passed'])
        self.assertTrue(report['canonical_580_sha256_match'])

    def test_matching_binary_with_missing_citation_fails(self):
        self.source.write_text('// _nv000000rm\n')
        code, report = self.run_with_fixture_digest()
        self.assertEqual(code, 1)
        self.assertFalse(report['passed'])
        self.assertEqual(report['missing_count'], 1)

if __name__ == '__main__':
    unittest.main()
