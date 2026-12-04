# PR #502: whole-installer firmware ordering tests

PR: https://github.com/nvdriver/nvdriver/pull/502
Tested head: `a4ce215fcb5e318b46e8c27a7910a7f1c019027f`, 2026-12-04.
Parent: `19a0d16f3ce637c20dc8af212b3cae14e5ba12f7`.
This is a test-only Assist for the existing author's fix, not another production fix.

The existing helper tests cover firmware selection, extraction and preservation.
`tests/offline/test_install_ad102_order.py` adds the missing caller-level coverage:
it runs an unchanged copy of the complete `install.sh` with the real stage helper
and parser, then stops at the first mocked service operation.

Six cases pass:
- Missing firmware/object: aborts before the service boundary, no firmware written.
- Stripped input object: aborts before that boundary, no firmware written.
- Valid synthetic Ada object: all four files are staged byte-for-byte before it.
- EXTRACT_FIRMWARE=0: reaches the boundary without staging.
- An unselected Ada GPU: reaches the boundary without staging.
- Build failure: neither stages firmware nor reaches the service boundary.

All six run inside unprivileged bubblewrap namespaces. The test supplies fake PCI
files, private /dev, /proc and /tmp, disables networking and drops capabilities.
The host /usr is read-only, with temporary sources and firmware mounted over the
installer's normal paths. Build and Secure Boot queries are shell doubles; the
first service call exits with the test's sentinel status before any service change.
The sudo double permits only file operations inside this isolated filesystem.
No host device, firmware directory, system service or driver is modified.

Regression sensitivity: the parent installer fails the newly added staging/order
checks; moving staging after service handling also fails; swallowing a staging
failure also fails. These temporary mutations were restored before the final run.
No production change is included in this follow-up.

Commands:
```
python3 -m unittest discover -s tests/offline -p test_install_ad102_order.py -v
python3 -m unittest discover -s tests/offline -p test_stage_ad102.py -v
python3 -m unittest discover -s tests/offline -p test_extract_gsp_boot_ucode.py -v
bash -n install.sh tools/stage_ad102_firmware.sh
```

Results: new integration tests 6 passed; existing stage tests 4 passed, 1 root-only
privilege-drop test skipped; existing extractor tests 7 passed; Bash syntax passed.
Python 3.12 on Linux with working unprivileged bubblewrap namespaces. Logs accompany
this report; only the machine-local task prefix and trailing whitespace are removed.
The tests require bubblewrap and a non-root test process. Missing bubblewrap/root
execution is an explicit skip, not a validated result; namespace setup failures fail.

This is pre-unload installer sequencing with synthetic firmware and mocked external
operations. It does not test real module builds/signing, service stopping, module
loading, a root installer's privilege drop, or physical Ada first-open. No graphics
driver was installed, loaded, unloaded or otherwise changed. The Rust workspace and
module gates were not rerun for this Python-test-only addition.
