"""Exercise the documented Stage 3b block without kernel modules or GPU access.

Only shell error propagation is covered. All device/proc paths are private regular
files, and insmod/unbind/rmmod are doubles inside unprivileged namespaces.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
HOOKS = r'''
insmod() { echo insmod >> /work/events; return "$INSMOD_STATUS"; }
rmmod() { echo rmmod >> /work/events; return 0; }
tee() {
    if [ "$1" != /sys/bus/pci/drivers/nvidia_rs/unbind ]; then exit 98; fi
    echo unbind >> /work/events
    cat >/dev/null
    return "$UNBIND_STATUS"
}
'''

@unittest.skipUnless(shutil.which('bwrap'), 'requires bubblewrap and unprivileged user namespaces')
class Stage3bShell(unittest.TestCase):
    def exercise(self, missing=None, insmod=0, unbind=0):
        doc = (ROOT / 'docs/GPU_BRINGUP_GUIDE.md').read_text()
        stage = doc.split('### Stage 3b — Persistent Runtime Engines', 1)[1]
        block = stage.split('```bash\n', 1)[1].split('```', 1)[0]
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            for name in ['dev', 'sys', 'proc', 'etc']:
                (work / name).mkdir()
            for name in ['nvidia-rs-0000:01:00.0', 'nvidia-rs-rmapi-gpu0',
                         'nvidia-rs-rmapi-ctl', 'nvidia-rs-uvm', 'null']:
                if name != missing:
                    (work / 'dev' / name).touch()
            info = work / 'proc/driver/nvidia/gpus/0000:01:00.0/information'
            info.parent.mkdir(parents=True)
            info.write_text('synthetic device\n')
            (work / 'stage.sh').write_text(block)
            (work / 'hooks.sh').write_text(HOOKS)
            (work / 'events').touch()
            command = [shutil.which('bwrap'), '--unshare-all', '--die-with-parent',
                       '--cap-drop', 'ALL', '--ro-bind', '/usr', '/usr',
                       '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/sbin', '/sbin',
                       '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
                       '--tmpfs', '/tmp', '--bind', str(work), '/work',
                       '--chdir', '/work', '--clearenv', '--setenv', 'PATH', '/usr/bin:/bin',
                       '--setenv', 'BASH_ENV', '/work/hooks.sh',
                       '--setenv', 'INSMOD_STATUS', str(insmod),
                       '--setenv', 'UNBIND_STATUS', str(unbind)]
            for name in ['dev', 'sys', 'proc', 'etc']:
                command += ['--bind', str(work / name), '/' + name]
            command += ['/bin/bash', '/work/stage.sh']
            proc = subprocess.run(command, capture_output=True, text=True, timeout=15)
            events = (work / 'events').read_text().splitlines()
            self.assertIn('insmod', events, proc.stderr)  # Do not mistake namespace failure for success.
            return proc.returncode, events, proc.stderr

    def test_successful_block_reaches_unload(self):
        code, events, err = self.exercise()
        self.assertEqual(code, 0, err)
        self.assertEqual(events, ['insmod', 'unbind', 'rmmod'])

    def test_failed_insmod_is_a_stop_signal(self):
        code, events, _ = self.exercise(insmod=42)
        self.assertEqual(code, 42)
        self.assertEqual(events, ['insmod'])

    def test_missing_control_node_is_a_stop_signal(self):
        code, events, _ = self.exercise(missing='nvidia-rs-rmapi-ctl')
        self.assertNotEqual(code, 0)
        self.assertEqual(events, ['insmod'])

    def test_missing_uvm_node_is_a_stop_signal(self):
        code, events, _ = self.exercise(missing='nvidia-rs-uvm')
        self.assertNotEqual(code, 0)
        self.assertEqual(events, ['insmod'])

    def test_failed_unbind_is_a_stop_signal(self):
        code, events, _ = self.exercise(unbind=43)
        self.assertEqual(code, 43)
        self.assertEqual(events, ['insmod', 'unbind'])

if __name__ == '__main__':
    unittest.main()
