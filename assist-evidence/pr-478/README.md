# Offline Assist evidence for PR #478

Upstream: https://github.com/nvdriver/nvdriver/pull/478

Tested upstream head: `525bf11792295403748d9947788b7530c82d09d6`.

The code/test-only commit is [6597b04266e9fbb9fedfc3a6d6f3ab6bc9d69f7c](https://github.com/Solarboaters/nvdriver/commit/6597b04266e9fbb9fedfc3a6d6f3ab6bc9d69f7c); cherry-pick that commit to omit this evidence directory.

The existing forbidden-call fixtures omit required protocol exports, so the overall gate is already failing even for an allowed call. The added test assembles complete-export ELF fixtures and checks the actual CLI's per-check result, overall JSON verdict and exit code. No-call and strlen controls pass; memcpy, memset and memmove fail solely the intended check. All 14 test methods pass. A deliberate mutation which leaves the diagnostic check in place but omits it from the overall verdict is caught by three subcases; the mutation is not retained.

This is synthetic ELF/checker validation, not a compiled driver or hardware test. GNU as/ld/objdump and Python are required.

## Reproduce

From the code/test commit, run:

```sh
python3 -m unittest discover -s tests/kernel-module-gate -p test_gate_cases.py -v
```

Commands, exit status and environment are in `validation.json`; before/after and mutation logs are alongside this file. No complete driver gate or physical-device validation is claimed.
