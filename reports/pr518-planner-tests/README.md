# PR #518: allocation planner regression coverage

Upstream: https://github.com/nvdriver/nvdriver/pull/518
Tested production head: `fb9464b7d7147d960e6471b2056ec42f679e8be7` (2026-12-04).
This Assist changes tests only; it is not an independent production fix.

The new integration tests compare `prepare_alloc_stateless` with the existing
`ControlNode::prepare` for all 279 resource-table classes, both accepted allocation
envelopes, both node kinds, null/non-null/full-width addresses and rejected request
lengths/classes. They also check that planning does not rewrite the request.
The existing host fixture now calls the actual exported Rust FFI entry point and
checks valid planning, node rejection, null input/output pointers, zero length and
the 16,384-byte input limit. This is not an extracted/reimplemented planner.

Validation (Rust 1.100.0):
- Added differential tests pass; existing host FFI fixtures and new checks pass.
- `cargo test --offline --workspace --no-fail-fast`: pass, with existing ignored tests
  still ignored. The initial sparse checkout lacked the repository's analysis/gr-580
  and captures/golden fixtures; restoring those exact tracked fixtures resolved the
  setup failures, without changes to source or expected results.
- `cargo clippy --offline --workspace --all-targets -- -D warnings`: pass.
- `cargo fmt --all -- --check`: pass.
- Full `make modules` and `tools/check_kernel_module.py`: pass with Debian
  6.12.117+deb13-amd64 headers, GCC 14.2.0, Rust 1.100.0 and pahole 1.30.
- Three temporary production mutations are detected: ignoring device-node gating,
  truncating the parameter pointer, and rejecting the valid maximum FFI input size.
  All were restored before the final runs; no production change is submitted.

Logs accompany this report. Trailing blank lines are omitted and machine-local prefixes are replaced by `${TASK}`
and `${OUTPUTS}`. Initial environment-failure logs remain in the local evidence.
The focused command is `cargo test --offline -p nv-rs-core --test prepare_alloc_stateless`;
the FFI command is `RUSTC=/path/to/rustc sh src/nvidia/kernel/run-host-fixtures.sh`.

These are software-only tests against the existing implementation, not proof of
parity with NVIDIA's original driver. The modified kernel C ioctl function is built
and statically checked, but its locking, buffer cleanup, allocation-failure handling
and performance are not exercised by these host tests. No modules were installed or
loaded, and no GPU, runtime concurrency, QEMU guest or performance test was run.
