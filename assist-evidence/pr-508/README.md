# Offline Assist evidence for PR #508

Upstream: https://github.com/nvdriver/nvdriver/pull/508

Tested upstream head: `069ce165b4f6d82fafaff0a70976ff3c73225a6e`.

The code/test-only commit is [536030c9546617119888022aa79ea10e88248a0e](https://github.com/Solarboaters/nvdriver/commit/536030c9546617119888022aa79ea10e88248a0e); cherry-pick that commit to omit this evidence directory.

The revised Stage 3b block continues to unbind/remove after a failed insmod, missing required node, or failed unbind, and can return success. Restoring `set -euo pipefail` makes these failure paths stop. The regression extracts and executes the actual fenced block in private unprivileged namespaces, with fake device/proc/sysfs paths and command doubles. Four failures reproduce before the one-line fix; all five cases pass afterward, including a successful control.

This validates shell error propagation only, not the documentation's hardware or stock-ABI claims. No host modules/devices are exposed. Linux, bubblewrap and unprivileged user namespaces are required.

## Reproduce

From the code/test commit, run:

```sh
python3 -m unittest discover -s tests/offline -p test_bringup_stage3b_shell.py -v
```

Commands, exit status and environment are in `validation.json`; before/after and mutation logs are alongside this file. No complete driver gate or physical-device validation is claimed.
