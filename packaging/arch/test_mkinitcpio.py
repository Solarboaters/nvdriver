#!/usr/bin/env python3
"""Source the real drop-in in Bash with a simulated module inventory."""
from pathlib import Path
import subprocess
import unittest

DROP_IN = Path(__file__).with_name("50-nvdriver.conf")
# modinfo is deliberately replaced: the test never inspects installed drivers.
HARNESS = r'''
modinfo() {
    [[ $1 == -b && $2 == /fixture && $3 == -k && $4 == test-kernel && $5 == -- ]] || exit 99
    [[ $6 == nvidia_drm ]]
}
_optmoduleroot=/fixture
KERNELVERSION=test-kernel
'''
FINISH = r'''
source "$1"
for entry in "${MODULES[@]}"; do printf '%s\0' "$entry"; done
'''


class MkinitcpioTests(unittest.TestCase):
    def check_modules(self, setup, expected):
        result = subprocess.run(["bash", "--noprofile", "--norc", "-c",
                                 HARNESS + setup + FINISH, "test", str(DROP_IN)],
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(result.stdout.split(b"\0")[:-1], [s.encode() for s in expected])

    def test_indexed_arrays_preserve_unrelated_and_available_modules(self):
        for declaration in ("declare -a", "declare -ax"):
            with self.subTest(declaration=declaration):
                self.check_modules(
                    declaration + ' MODULES=(nvidia ext4 vfio_pci nvidia-drm nvidia_uvm? nvidia_rs)\n',
                    ["ext4", "vfio_pci", "nvidia-drm", "nvidia_rs"],
                )

    def test_scalars_preserve_unrelated_and_available_modules(self):
        for declaration in ("declare", "export"):
            with self.subTest(declaration=declaration):
                self.check_modules(
                    declaration + ' MODULES="nvidia ext4 vfio_pci nvidia-drm nvidia_uvm? nvidia_rs"\n',
                    ["ext4", "vfio_pci", "nvidia-drm", "nvidia_rs"],
                )

    def test_empty_and_unset_modules_stay_empty(self):
        for setup in ("unset MODULES\n", "MODULES=()\n", 'MODULES=""\n'):
            with self.subTest(setup=setup):
                self.check_modules(setup, [])

    def test_no_kernel_leaves_exported_array_untouched(self):
        for kernel in ("", "none"):
            with self.subTest(kernel=kernel):
                self.check_modules(f'KERNELVERSION="{kernel}"\ndeclare -ax MODULES=(nvidia ext4 vfio_pci)\n',
                                   ["nvidia", "ext4", "vfio_pci"])


if __name__ == "__main__":
    unittest.main()
