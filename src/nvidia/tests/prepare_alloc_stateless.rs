//! Differential coverage for the lock-free RM_ALLOC copy planner in PR #518.
//! This compares existing driver paths, not original-driver or hardware behaviour.
use nv_rs_core::resources::RESOURCES;
use nv_rs_core::rmapi::escape;
use nv_rs_core::rmapi::node::{Call, ControlNode, Step};
use nv_rs_core::rmapi::server::Caller;

fn compare(class: u32, address: u64, size: usize, control_node: bool) {
    let node = ControlNode::<8, 64>::new();
    let mut bytes = vec![0xa5; size.max(48)];
    bytes[12..16].copy_from_slice(&class.to_le_bytes());
    bytes[16..24].copy_from_slice(&address.to_le_bytes());
    bytes.truncate(size);
    let original = bytes.clone();
    let call = Call {
        caller: Caller {
            owner: 1,
            pid: 1,
            admin: false,
            gpu_access: u32::MAX,
            pinned: false,
        },
        escape: escape::RM_ALLOC,
        control_node,
    };
    let legacy = node.prepare(&call, &mut bytes);
    let (address, len) = ControlNode::<8, 64>::prepare_alloc_stateless(control_node, &original);
    assert_eq!(
        legacy,
        Step::Copy { address, len },
        "class={class:#x}, size={size}, control_node={control_node}"
    );
    assert_eq!(
        bytes, original,
        "prepare must not rewrite the allocation envelope"
    );
}

#[test]
fn all_resource_classes_preserve_copy_plans_on_both_nodes() {
    for resource in &RESOURCES {
        for address in [0, 1, 0x1234_5678_9abc_def0, u64::MAX] {
            for size in [32, 48] {
                for control_node in [false, true] {
                    compare(resource.class, address, size, control_node);
                }
            }
        }
    }
}

#[test]
fn allocation_envelope_boundaries_and_unknown_classes_preserve_rejection() {
    for size in [
        0, 1, 12, 15, 16, 23, 24, 31, 32, 33, 47, 48, 49, 95, 96, 97, 16384,
    ] {
        for class in [
            0,
            1,
            0x41,
            5,
            0x78,
            0x79,
            0x7e,
            0x80,
            0xc3c0,
            0xc36f,
            u32::MAX,
        ] {
            for address in [0, 0x1234_5678_9abc_def0] {
                for control_node in [false, true] {
                    compare(class, address, size, control_node);
                }
            }
        }
    }
}
