# Offline Assist evidence for PR #459

Upstream: https://github.com/nvdriver/nvdriver/pull/459

Tested upstream head: `38dd7413e51f97dc94dd9b16b83dd394739b1e9c`.

The code/test-only commit is [d1931b9be6a50841cd4ac92f601b1c5ae4164f12](https://github.com/Solarboaters/nvdriver/commit/d1931b9be6a50841cd4ac92f601b1c5ae4164f12); cherry-pick that commit to omit this evidence directory.

Implements the existing review finding at https://github.com/nvdriver/nvdriver/pull/459#discussion_r4791628724. An any-group is test-only if every alternative requires test; an all-group is test-only if any conjunct requires it. Nested test-only alternatives now mask correctly, while production-capable alternatives remain visible. Added predicate/masking controls exercise both audits, plus a production scan regression. Before the fix the expanded suite has five subcase failures; after it all 20 methods pass both normally and under Python -O.

This addresses the nested cfg finding only, not the other outstanding review findings or full Rust language parsing. Unsupported predicates remain production-visible. No driver or GPU execution is involved.

## Reproduce

From the code/test commit, run:

```sh
python3 -m unittest discover -s tests -p test_audit_bad_patterns.py -v
```

Commands, exit status and environment are in `validation.json`; before/after and mutation logs are alongside this file. No complete driver gate or physical-device validation is claimed.
