# Issue #354: native process-query reproduction

Investigation evidence, not a driver fix. The optional tests below intentionally fail until the native path is corrected; they are not included in the default test suite.

Issue: https://github.com/QuixiAI/nvdriver/issues/354

## Results

On upstream `c36d8a2e179d553c63e027bf9efb25424cf7bdd0`, and separately on PR #341 head `a4449fc32eed7f1886722143c1d9c9c5ae379c65`, the same host-only reproduction gives **three failures and one passing control** (exit 101):

| Case | Expected | Actual on both heads |
|---|---|---|
| GET_PIDS for subdevice class, live client PID 4242 | One entry: 4242 | Status OK, zero entries |
| GET_PIDS with invalid idType=2 | INVALID_ARGUMENT (0x1f) | Status OK |
| GET_PID_INFO for live PID 4242, no memory allocations | Entry OK, zero usage | Outer status OK, entry INVALID_ARGUMENT (0x1f) |
| GPU_GET_ID on the same client/subdevice | Correct GPU ID | Pass |

The setup uses the existing modelled GV100 fixture and production `ControlNode::prepare` / `ControlNode::execute` for client creation, device/subdevice allocation and RM control dispatch. The stored client PID is asserted before the queries. It does not load a kernel module, open a GPU device, call CUDA or execute nvidia-smi. It does not reproduce the reporter's full 8 GiB workload or verify Linux PID-namespace behavior.

## Interface correction

The reported `0x2080a0a7` is `PERF_PSTATES_GET_INFO`, not the process-list command. In `control_table.rs`, `0x10248` is the method flags value; its parameter size is **14988 bytes**. The actual process controls are:

- `GPU_GET_PIDS`: **0x2080018d**, 3812 bytes.
- `GPU_GET_PID_INFO`: **0x2080018e**, 14408 bytes.

Reference: NVIDIA [580.178.04 header](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/580.178.04/src/common/sdk/nvidia/inc/ctrl/ctrl2080/ctrl2080gpu.h#L3493), [query handlers](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/580.178.04/src/nvidia/src/kernel/gpu/subdevice/subdevice_ctrl_gpu_kernel.c#L2272), and [client iteration](https://github.com/NVIDIA/open-gpu-kernel-modules/blob/580.178.04/src/nvidia/src/kernel/gpu/gpu_rmapi.c#L705). These are source references, not a claim of an executed original-driver oracle.

On the tested upstream head, `gpu.rs` calls 0x2080018d `CMD_GPU_GET_ENGINES_V2` and clears its reply; `ctrl_ext3.rs::gpu_018e_ms` assigns 0x1f to every requested entry. The dispatcher therefore never consults the live native clients for these requests.

The tree already has `Server::client_pid`, `pid_info.rs` parameter helpers and `memory.rs::video_usage` (including shared/duplicated accounting). Five existing pid-info tests and the existing private/shared/duplicated video-usage test pass on the upstream head. Adding a second per-open accounting registry should not be assumed necessary.

## Overlap and remaining work

PR [#341](https://github.com/QuixiAI/nvdriver/pull/341) adds Ada/GSP process reporting, including PID/start-time identity and namespace translation. Its author reports physical AD107 validation. That is valuable related work; the native GV100 reproduction still fails on that exact PR head. Avoid independently duplicating those helpers and OS identity changes.

A production correction should connect the native controls to existing client/resource/memory state while preserving authorization, per-GPU filtering, PID namespace/lifetime behavior, shared allocations and teardown. It needs multi-client/multi-GPU and cleanup tests, original-driver behavior verification and a V100 tester before claiming the reported nvidia-smi problem fixed. No production handler change or full-driver validation is included here.

## Run in a disposable checkout

Rust 1.100.0, Linux x86_64, no external Cargo dependencies needed. Use either exact head above, with a clean `gpu_tests.rs`; append the supplied tests once:

```sh
cat /path/to/regression_tests.rs >> src/nvidia/src/rmapi/gpu_tests.rs
cargo test --offline -p nv-rs-core --lib issue354 -- --nocapture
```

Expected current outcome: `FAILED. 1 passed; 3 failed`. These assertions describe expected behavior, rather than making the broken behavior pass.

Existing helper checks on the upstream head:

```sh
cargo test --offline -p nv-rs-core --lib rmapi::pid_info:: -- --nocapture
cargo test --offline -p nv-rs-core --lib video_usage_tells_private_owned_and_duplicated_objects_apart -- --nocapture
```
