"""Exercise the real initramfs builder with tiny compiled ELF fixtures, no root/GPU."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / 'tools/vm/build_initramfs.sh'

@unittest.skipUnless(all(shutil.which(x) for x in ('cc', 'ldd', 'cpio')), 'requires cc, ldd and cpio')
class DependencyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.script = self.root / 'tools/vm/build_initramfs.sh'
        self.script.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, self.script)
        for name in ('kernel', 'target/vm/root/dev/console', 'target/vm-module/nv_rs_edu_test.ko'):
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('fixture')
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.stub('sudo', 'echo UNEXPECTED_PRIVILEGE >&2; exit 99')
        (self.root / 'lib.c').write_text('int fixture(void) { return 7; }\n')
        (self.root / 'main.c').write_text('extern int fixture(void); int main(void) { return fixture() != 7; }\n')
        self.lib = self.root / 'libfixture.so'
        subprocess.run(['cc', '-shared', '-fPIC', str(self.root/'lib.c'), '-o', str(self.lib)], check=True)
        self.exe = self.root / 'busybox'
        subprocess.run(['cc', str(self.root/'main.c'), '-L'+str(self.root), '-lfixture', '-Wl,-rpath,'+str(self.root), '-o', str(self.exe)], check=True)
        shutil.copyfile('/bin/true', self.root/'target/vm-module/rmapi_user_test')
        self.output = self.root / 'target/vm/initramfs.cpio.gz'

    def stub(self, name, body):
        p = self.bin / name
        p.write_text('#!/bin/sh\n'+body+'\n')
        p.chmod(0o755)

    def build(self):
        result = subprocess.run(['/bin/sh', str(self.script)], capture_output=True, text=True,
            env=dict(os.environ, LC_ALL='C', BUSYBOX=str(self.exe), NV_RS_VMLINUZ=str(self.root/'kernel'), PATH=f'{self.bin}:/usr/bin:/bin'))
        self.assertNotIn('UNEXPECTED_PRIVILEGE', result.stderr)
        return result

    def test_dynamic_dependencies_are_copied(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        staged = self.root/'target/vm/root'/str(self.lib).lstrip('/')
        self.assertEqual(staged.read_bytes(), self.lib.read_bytes())
        self.assertTrue(self.output.exists())

    def test_missing_library_preserves_previous_archive(self):
        self.lib.unlink()
        self.output.write_bytes(b'previous archive')
        result = self.build()
        self.assertNotEqual(result.returncode, 0, 'builder accepted an unresolved shared library')
        self.assertIn('libfixture.so', result.stderr)
        self.assertEqual(self.output.read_bytes(), b'previous archive')

    def test_ldd_error_is_not_static_success(self):
        self.stub('ldd', 'echo failed-to-inspect >&2; exit 2')
        result = self.build()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())

    def test_static_binary_is_accepted(self):
        (self.root/'static.c').write_text('int main(void) { return 0; }\n')
        built = subprocess.run(['cc', '-static', str(self.root/'static.c'), '-o', str(self.exe)], capture_output=True)
        if built.returncode:
            self.skipTest('static C runtime not available')
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)

if __name__ == '__main__':
    unittest.main()
