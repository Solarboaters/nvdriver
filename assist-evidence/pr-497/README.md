# Offline Assist evidence for PR #497

Upstream: https://github.com/nvdriver/nvdriver/pull/497

Tested upstream head: `2071da9609db4803b7f1fbe9797355cd5078d050`.

The code/test-only commit is [084c19f8110a347288b403ddab98679dba52ddf1](https://github.com/Solarboaters/nvdriver/commit/084c19f8110a347288b403ddab98679dba52ddf1); cherry-pick that commit to omit this evidence directory.

Seven tests execute the complete uninstaller in private unprivileged bubblewrap namespaces, using fake sysfs, module lists and service/unload commands. Four cases fail against the PR base's uninstaller and all seven pass against the PR head. They cover multiple devices, operation order, no devices, unload opt-out, absent core, unbind/removal errors, and dangling entries.

This tests shell ordering and diagnostics only. Real devices, services, module removal and kernel reference release are not exercised. The test requires Linux, bubblewrap and unprivileged user namespaces.

## Reproduce

From the code/test commit, run:

```sh
python3 -m unittest discover -s tests/offline -p test_uninstall_unbind_order.py -v
```

Commands, exit status and environment are in `validation.json`; before/after and mutation logs are alongside this file. No complete driver gate or physical-device validation is claimed.
