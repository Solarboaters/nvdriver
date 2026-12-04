# PR #509: independent n/y/m build evidence

Tested head: `5004997707085170636fbf921feabb47abe8f4a3` in [PR #509](https://github.com/nvdriver/nvdriver/pull/509).
Baseline: `e51e0ac86e30fc6e505c94d7a06e5f09abe620f1`. Validation date: 2026-12-04.
This follow-up adds tests and evidence for the existing author's fix, with no production changes.

| CONFIG_HWMON | Prepared kernel | Full make modules + module audit | Resulting hwmon dependency |
|---|---|---|---|
| n | Debian 6.12.117+deb13-cloud-amd64 | Pass | No API imports; no module dependency |
| y | Debian 6.12.117+deb13-amd64 | Pass | Both API imports supplied by vmlinux; no module dependency |
| m | Alpine 6.12.120-0-virt | Pass | Both API imports supplied by drivers/hwmon/hwmon; depends includes hwmon |

The original source fails MODPOST on `hwmon_device_register_with_info` and
`hwmon_device_unregister` with the disabled configuration. The regression also
rejects a deliberately incorrect `#ifdef CONFIG_HWMON` guard in the modular case.
The exact PR source passes all three. See `matrix-results.json` and the corresponding
logs. Both temporary control mutations were restored before final full builds.

The reusable test is [test_hwmon_config.py](../../tests/kernel-module-gate/test_hwmon_config.py);
[usage and scope](../../tests/kernel-module-gate/README-hwmon-config.md).
The full-build logs include commands and module checker output; `full-build-results.json`
records exit status, dependencies and imports. `*-audit.json` records each module audit.
Header hashes and actual symbol-provider entries are in `header-evidence.json`.
Package download URLs and hashes are in `packages.json` and `alpine-packages.json`.
Machine-local path prefixes in logs are replaced with `${TASK}` and `${RUST_TOOLCHAIN}`;
this is the only log redaction. Binary modules are retained locally, not committed here.

## Environment and limits

Rust 1.100.0, GCC 14.2.0. The focused matrix uses Alpine GCC. Full Debian builds use
Ubuntu GCC 14.2.0; the full Alpine build uses Alpine GCC with its real GCC plugins.
Headers and tools were extracted locally rather than installed. The Debian header
Makefile include path was relocated to the extracted common headers; Alpine tool
interpreters/library paths were relocated, with unmodified cc1 invoked through the
extracted musl loader. Kernel configs, generated config headers and symbol tables
were not edited. These are three genuine distro configurations, not one kernel
rebuilt with three configurations. Debian uses pahole 1.30 / libbpf 1.5; Alpine
Kbuild skipped module BTF generation because its headers contain no vmlinux.

Initial environment failures were resolved locally: GCC 13 lacked a kernel flag;
pahole was missing/too old; the Alpine headers needed the matching compiler plugins;
relocated cc1 needed the explicit loader wrapper. These are not reported as driver
bugs. The sparse checkout's reports directory was created before final build/audit.

No driver was installed or loaded, no GPU was accessed, and live telemetry was not
tested. The full Rust suite, QEMU guest suite and physical-hardware validation were
not run for this test-only follow-up. Successful compilation/linking and static checks
do not establish live sensor or GPU correctness.
