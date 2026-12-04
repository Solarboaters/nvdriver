# Offline Assist evidence for PR #513

Upstream: https://github.com/nvdriver/nvdriver/pull/513

Tested upstream head: `3c7bcf88b85a477a3981b04438a8abecf6b2146d`.

The code/test-only commit is [d7267b6c8a6f669607347f6b280919597eadf6ba](https://github.com/Solarboaters/nvdriver/commit/d7267b6c8a6f669607347f6b280919597eadf6ba); cherry-pick that commit to omit this evidence directory.

Seven added cases exercise the runtime-thread path of the actual C IRQ adapter in its existing mock harness: bypassing a self-reference, recording reference ownership across contexts, allocation/vector/handler/masking failures, and retry after quiesce failure. The normal harness passes 27 cases. Three separate mutations (always pin runtime threads, release an unowned reference on failure, and inspect the closing thread rather than stored ownership) each fail an assertion; none is retained. AddressSanitizer and UndefinedBehaviorSanitizer also pass, with leak detection enabled.

This only validates IRQ reference accounting in the host harness. It does not validate real module unload, kthread scheduling, hardware, or the other modeset/firmware changes in this PR.

## Reproduce

From the code/test commit, run:

```sh
sh tools/check_irq_mock.sh
```

Commands, exit status and environment are in `validation.json`; before/after and mutation logs are alongside this file. No complete driver gate or physical-device validation is claimed.
