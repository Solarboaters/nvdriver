//! Native process-reporting regressions using only simulated OS identities.
use super::*;
use crate::rmapi::memory::{MappingContext, OsMemory, OsToken};
use nv_rs_abi::NvStatus;
struct Issue354Os(Vec<(u32, u64, u32)>);
impl OsMemory for Issue354Os {
    fn process_id_in_namespace(&self, pid: u32, start: u64) -> u32 {
        self.0
            .iter()
            .find(|&&(p, s, _)| (p, s) == (pid, start))
            .map_or(0, |&(_, _, visible)| visible)
    }
    fn alloc_pages(
        &mut self,
        _: u32,
        _: u64,
        _: u64,
        _: bool,
        _: u32,
        _: i32,
    ) -> Result<OsToken, NvStatus> {
        Err(status::NOT_SUPPORTED)
    }
    fn free_pages(&mut self, _: u32, _: OsToken, _: u64, _: bool, _: u32) {}
    fn kernel_map(&mut self, _: u32, _: OsToken, _: u64) -> Result<(), NvStatus> {
        Err(status::NOT_SUPPORTED)
    }
    fn kernel_unmap(&mut self, _: u32, _: OsToken) {}
    fn user_map(&mut self, _: OsToken, _: u64, _: u32, _: u64, _: u32) -> Result<u64, NvStatus> {
        Err(status::NOT_SUPPORTED)
    }
    fn user_unmap(&mut self, _: OsToken, _: u64) {}
    fn match_offset(&mut self, _: OsToken, _: u64) -> Option<u64> {
        None
    }
    fn add_context(&mut self, _: &MappingContext) -> NvStatus {
        status::NOT_SUPPORTED
    }
    fn lock_user_pages(&mut self, _: u64, _: u64, _: bool) -> Result<OsToken, NvStatus> {
        Err(status::NOT_SUPPORTED)
    }
    fn unlock_user_pages(&mut self, _: OsToken, _: u64, _: bool) {}
    fn lookup_user_io(&mut self, _: u64, _: u64) -> NvStatus {
        status::NOT_SUPPORTED
    }
    fn register_user_pages(
        &mut self,
        _: u32,
        _: OsToken,
        _: u64,
        _: bool,
    ) -> Result<OsToken, NvStatus> {
        Err(status::NOT_SUPPORTED)
    }
    fn unregister_user_pages(&mut self, _: u32, _: OsToken, _: u64) {}
    fn reserve_page_tables(&mut self, _: u32, _: u64, _: u64) -> NvStatus {
        status::NOT_SUPPORTED
    }
    fn flush_gpu_cache(&mut self, _: u32) {}
    fn map_video(&mut self, _: u32, _: u64, _: u64, _: i32) -> Result<u64, NvStatus> {
        Err(status::NOT_SUPPORTED)
    }
    fn unmap_video(&mut self, _: u32, _: u64) {}
}

// Issue #354: host-only native RM dispatch reproduction. No GPU/device I/O.
// Expected interface: NVIDIA 580.178.04 ctrl2080gpu.h and
// subdeviceCtrlCmdGpuGetPids_IMPL/subdeviceCtrlCmdGpuGetPidInfo_IMPL.
fn issue354_setup() -> (Box<Node>, Caller, u32, u32) {
    let mut node = Box::new(Node::new());
    node.gpus.add(v100(0)).unwrap();
    node.gpu_open(0).unwrap();
    let mut who = caller(0, false, 1);
    who.pid = 4242;
    let client = root(&mut node, &who);
    assert_eq!(node.server.client_pid(client), Some(4242));
    node.server.record_client_process_start(client, 100);
    let (res, device) = alloc(&mut node, &who, client, CLASS_DEVICE, &device_block(client));
    assert_eq!(res, 0);
    let (res, subdevice) = alloc(&mut node, &who, device, CLASS_SUBDEVICE, &[0; 4]);
    assert_eq!(res, 0);
    (node, who, client, subdevice)
}

fn issue354_control(
    node: &mut Node,
    who: Caller,
    client: u32,
    subdevice: u32,
    cmd: u32,
    params: &mut [u8],
) -> u32 {
    issue354_control_os(
        node,
        who,
        client,
        subdevice,
        cmd,
        params,
        &mut Issue354Os(std::vec![
            (4242, 100, 4242),
            (4242, 101, 4242),
            (4343, 102, 4343),
            (4444, 103, 4444)
        ]),
    )
}

#[allow(clippy::too_many_arguments)]
fn issue354_control_os(
    node: &mut Node,
    who: Caller,
    client: u32,
    subdevice: u32,
    cmd: u32,
    params: &mut [u8],
    os: &mut dyn OsMemory,
) -> u32 {
    let mut req = [0u8; 0x20];
    req[0..4].copy_from_slice(&client.to_le_bytes());
    req[4..8].copy_from_slice(&subdevice.to_le_bytes());
    req[8..12].copy_from_slice(&cmd.to_le_bytes());
    req[16..24].copy_from_slice(&0x1000u64.to_le_bytes());
    req[24..28].copy_from_slice(&(params.len() as u32).to_le_bytes());
    let call = Call {
        caller: who,
        escape: escape::RM_CONTROL,
        control_node: true,
    };
    let mut top = req.to_vec();
    let rc = match node.prepare(&call, &mut top) {
        Step::Finish(rc) => rc,
        Step::Copy { len, .. } => node.execute_with(
            os,
            &call,
            &mut top,
            &mut params[..len],
            &mut UserWrites::default(),
        ),
    };
    assert_eq!(rc, 0);
    word(&top, 28)
}

#[test]
fn issue354_native_lists_live_subdevice_pid() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; crate::rmapi::pid_info::GET_PIDS_PARAMS];
    params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
    let st = issue354_control(
        &mut node,
        who,
        client,
        subdevice,
        crate::rmapi::pid_info::CMD_GET_PIDS,
        &mut params,
    );
    std::println!(
        "GET_PIDS status={st:#x}, count={}, first_pid={}",
        word(&params, 8),
        word(&params, 12)
    );
    assert_eq!(st, status::OK.0);
    assert_eq!(word(&params, 8), 1, "one live subdevice owned by PID 4242");
    assert_eq!(word(&params, 12), 4242);
}

#[test]
fn issue354_native_rejects_invalid_pid_query_type() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; crate::rmapi::pid_info::GET_PIDS_PARAMS];
    params[0..4].copy_from_slice(&2u32.to_le_bytes());
    params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
    let st = issue354_control(
        &mut node,
        who,
        client,
        subdevice,
        crate::rmapi::pid_info::CMD_GET_PIDS,
        &mut params,
    );
    std::println!("invalid GET_PIDS idType=2: status={st:#x}");
    assert_eq!(st, status::INVALID_ARGUMENT.0);
}

#[test]
fn issue354_native_pid_info_for_live_client_without_allocations() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; crate::rmapi::pid_info::GET_PID_INFO_PARAMS];
    params[0..4].copy_from_slice(&1u32.to_le_bytes());
    params[8..12].copy_from_slice(&who.pid.to_le_bytes());
    let st = issue354_control(
        &mut node,
        who,
        client,
        subdevice,
        crate::rmapi::pid_info::CMD_GET_PID_INFO,
        &mut params,
    );
    std::println!(
        "GET_PID_INFO status={st:#x}, entry_status={:#x}",
        word(&params, 16)
    );
    assert_eq!(st, status::OK.0);
    assert_eq!(word(&params, 16), status::OK.0);
    assert_eq!(&params[24..48], &[0u8; 24]);
}

#[test]
fn issue354_control_gpu_id_still_works() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; 4];
    assert_eq!(
        issue354_control(
            &mut node,
            who,
            client,
            subdevice,
            CMD_GPU_GET_ID,
            &mut params
        ),
        status::OK.0
    );
    assert_eq!(word(&params, 0), v100(0).card.gpu_id);
}

// Allocate through production dispatch with an explicit client (the older
// gpu_tests::alloc fixture always uses the first client).
fn issue354_alloc_client(
    node: &mut Node,
    who: Caller,
    client: u32,
    parent: u32,
    class: u32,
    params: &[u8],
) -> u32 {
    let mut request = [0u8; 0x30];
    request[0..4].copy_from_slice(&client.to_le_bytes());
    request[4..8].copy_from_slice(&parent.to_le_bytes());
    request[12..16].copy_from_slice(&class.to_le_bytes());
    request[16..24].copy_from_slice(&0x1000u64.to_le_bytes());
    let call = Call {
        caller: who,
        escape: escape::RM_ALLOC,
        control_node: true,
    };
    let (rc, top) = escape_call(node, &call, &request, &mut params.to_vec());
    assert_eq!((rc, word(&top, 40)), (0, 0), "fixture allocation");
    word(&top, 8)
}

fn issue354_client_on_gpu(node: &mut Node, file: u64, pid: u32, gpu: u32) -> (Caller, u32, u32) {
    let mut who = caller(file, false, 3);
    who.pid = pid;
    let client = root(node, &who);
    // PR341 records this from the OS after a root allocation. Give host clients
    // a synthetic identity as well; this is not a namespace/OS lifetime test.
    node.server.record_client_process_start(client, 100 + file);
    let mut block = device_block(client);
    block[0..4].copy_from_slice(&gpu.to_le_bytes());
    let device = issue354_alloc_client(node, who, client, client, CLASS_DEVICE, &block);
    let subdevice = issue354_alloc_client(node, who, client, device, CLASS_SUBDEVICE, &[0; 4]);
    (who, client, subdevice)
}

#[test]
fn issue354_native_pid_list_separates_gpus_deduplicates_and_cleans_up() {
    let mut node = Box::new(Node::new());
    node.gpus.add(v100(0)).unwrap();
    let mut second = v100(1);
    second.card.gpu_id = 0xb400;
    second.card.pci_info.bus = 0xb4;
    node.gpus.add(second).unwrap();
    node.gpu_open(0).unwrap();
    node.gpu_open(1).unwrap();
    let (who, client, subdevice) = issue354_client_on_gpu(&mut node, 0, 4242, 0);
    let (same, _, _) = issue354_client_on_gpu(&mut node, 1, 4242, 0);
    let (other, _, _) = issue354_client_on_gpu(&mut node, 2, 4343, 0);
    let (gpu1, client1, subdevice1) = issue354_client_on_gpu(&mut node, 3, 4444, 1);
    let query = |node: &mut Node, who, client, subdevice| {
        let mut params = std::vec![0; crate::rmapi::pid_info::GET_PIDS_PARAMS];
        params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
        assert_eq!(
            issue354_control(
                node,
                who,
                client,
                subdevice,
                crate::rmapi::pid_info::CMD_GET_PIDS,
                &mut params
            ),
            status::OK.0
        );
        let count = word(&params, 8) as usize;
        assert!(count <= crate::rmapi::pid_info::GET_PIDS_MAX);
        let mut pids: Vec<u32> = (0..count).map(|i| word(&params, 12 + 4 * i)).collect();
        pids.sort_unstable();
        pids
    };
    // Capture all stages before asserting, so an empty-result stub cannot hide
    // fixture/cleanup problems behind the first expected failure.
    let before = query(&mut node, who, client, subdevice);
    let separate = query(&mut node, gpu1, client1, subdevice1);
    assert_eq!(node.close(same.owner), 1);
    let after_duplicate_close = query(&mut node, who, client, subdevice);
    assert_eq!(node.close(other.owner), 1);
    let after_other_close = query(&mut node, who, client, subdevice);
    std::println!("native stages: {before:?}, GPU1 {separate:?}, duplicate close {after_duplicate_close:?}, other close {after_other_close:?}");
    assert_eq!(before, [4242, 4343]);
    assert_eq!(separate, [4444]);
    assert_eq!(after_duplicate_close, [4242, 4343]);
    assert_eq!(after_other_close, [4242]);
}

#[test]
fn issue354_native_pid_info_missing_nonzero_pid_is_empty_success() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0xa5; crate::rmapi::pid_info::GET_PID_INFO_PARAMS];
    params[0..4].copy_from_slice(&1u32.to_le_bytes());
    params[8..12].copy_from_slice(&9999u32.to_le_bytes());
    params[12..16].copy_from_slice(&0u32.to_le_bytes());
    assert_eq!(
        issue354_control(
            &mut node,
            who,
            client,
            subdevice,
            crate::rmapi::pid_info::CMD_GET_PID_INFO,
            &mut params
        ),
        status::OK.0
    );
    // NVIDIA gpuFindClientInfoWithPidIterator_IMPL returns OK after an empty
    // traversal for a nonzero PID; absence is not INVALID_ARGUMENT.
    assert_eq!(word(&params, 16), status::OK.0);
    assert_eq!(&params[24..72], &[0; 48]);
    assert_eq!(&params[72..80], &[0xff; 8]);
}

#[test]
fn issue354_native_pid_info_rejects_invalid_counts() {
    let (mut node, who, client, subdevice) = issue354_setup();
    for count in [0u32, 201, u32::MAX] {
        let mut params = std::vec![0; crate::rmapi::pid_info::GET_PID_INFO_PARAMS];
        params[0..4].copy_from_slice(&count.to_le_bytes());
        assert_eq!(
            issue354_control(
                &mut node,
                who,
                client,
                subdevice,
                crate::rmapi::pid_info::CMD_GET_PID_INFO,
                &mut params
            ),
            status::INVALID_ARGUMENT.0,
            "count {count}"
        );
    }
}

#[test]
fn issue354_native_pid_info_rejects_zero_pid_and_unknown_index_per_entry() {
    let (mut node, who, client, subdevice) = issue354_setup();
    for (pid, index) in [(0u32, 0u32), (4242, 1)] {
        let mut params = std::vec![0; crate::rmapi::pid_info::GET_PID_INFO_PARAMS];
        params[0..4].copy_from_slice(&1u32.to_le_bytes());
        params[8..12].copy_from_slice(&pid.to_le_bytes());
        params[12..16].copy_from_slice(&index.to_le_bytes());
        assert_eq!(
            issue354_control(
                &mut node,
                who,
                client,
                subdevice,
                crate::rmapi::pid_info::CMD_GET_PID_INFO,
                &mut params
            ),
            status::OK.0
        );
        assert_eq!(word(&params, 16), status::INVALID_ARGUMENT.0);
    }
}

#[test]
#[ignore = "requires captured stock instruction outputs in NV_RS_354_ORACLE"]
fn issue354_exact_stock_instruction_outputs() {
    let path = std::env::var("NV_RS_354_ORACLE").expect("path to captured stock vectors");
    let source = std::fs::read_to_string(path).unwrap();
    let mut mismatches = 0;
    let mut compared = 0;
    for line in source.lines() {
        let fields: Vec<_> = line.split('\t').collect();
        assert_eq!(fields.len(), 5);
        let (mut node, who, client, subdevice) = issue354_setup();
        let command = u32::from_str_radix(fields[1], 16).unwrap();
        let mut params = hex(fields[2]);
        let expected_status: u32 = fields[3].parse().unwrap();
        let expected = hex(fields[4]);
        let st = issue354_control(&mut node, who, client, subdevice, command, &mut params);
        let matching = st == expected_status && params == expected;
        std::println!(
            "stock comparison {}: match={}, status={:#x}/{:#x}, first byte difference={:?}",
            fields[0],
            matching,
            st,
            expected_status,
            params.iter().zip(&expected).position(|(a, b)| a != b)
        );
        if !matching {
            mismatches += 1;
        }
        compared += 1;
    }
    assert_eq!(compared, 6);
    assert_eq!(
        mismatches, 0,
        "native output differs from captured unmodified stock instructions"
    );
}

#[test]
fn issue354_native_namespace_visibility_and_pid_reuse() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let (_, other, _) = issue354_client_on_gpu(&mut node, 2, 4343, 0);
    for (identities, expected) in [
        (
            std::vec![(4242, 100, 42), (4343, 102, 143)],
            std::vec![42, 143],
        ),
        (std::vec![(4242, 100, 42)], std::vec![42]),
        // PID 4242 has been reused; its old client must not be attributed to the new task.
        (std::vec![(4242, 999, 42), (4343, 102, 143)], std::vec![143]),
        (std::vec![], std::vec![]),
    ] {
        let mut params = std::vec![0xa5; crate::rmapi::pid_info::GET_PIDS_PARAMS];
        params[0..4].copy_from_slice(&0u32.to_le_bytes());
        params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
        assert_eq!(
            issue354_control_os(
                &mut node,
                who,
                client,
                subdevice,
                crate::rmapi::pid_info::CMD_GET_PIDS,
                &mut params,
                &mut Issue354Os(identities)
            ),
            0
        );
        let count = word(&params, 8) as usize;
        let mut actual: Vec<_> = (0..count).map(|i| word(&params, 12 + 4 * i)).collect();
        actual.sort_unstable();
        assert_eq!(actual, expected);
        assert!(params[12 + 4 * count..].iter().all(|&b| b == 0xa5));
    }
    node.server.record_client_process_start(other, 0);
    let mut params = std::vec![0; crate::rmapi::pid_info::GET_PIDS_PARAMS];
    params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
    assert_eq!(
        issue354_control(
            &mut node,
            who,
            client,
            subdevice,
            crate::rmapi::pid_info::CMD_GET_PIDS,
            &mut params
        ),
        0
    );
    assert_eq!(word(&params, 8), 1);
}

fn issue354_video(node: &mut Node, who: Caller, client: u32, subdevice: u32, size: u64) -> u32 {
    let device = node.server.object(client, subdevice).unwrap().parent;
    let mut params = [0u8; 128];
    params[0..4].copy_from_slice(&client.to_le_bytes());
    params[8..12].copy_from_slice(&0x1c101u32.to_le_bytes());
    params[24..28].copy_from_slice(&0x18000000u32.to_le_bytes());
    params[64..72].copy_from_slice(&size.to_le_bytes());
    params[72..80].copy_from_slice(&0x200000u64.to_le_bytes());
    issue354_alloc_client(node, who, client, device, 0x40, &params)
}

fn issue354_memory_info(
    node: &mut Node,
    who: Caller,
    client: u32,
    subdevice: u32,
    pid: u32,
    os: &mut dyn OsMemory,
) -> [u64; 3] {
    let mut params = std::vec![0;crate::rmapi::pid_info::GET_PID_INFO_PARAMS];
    params[0..4].copy_from_slice(&1u32.to_le_bytes());
    params[8..12].copy_from_slice(&pid.to_le_bytes());
    assert_eq!(
        issue354_control_os(
            node,
            who,
            client,
            subdevice,
            crate::rmapi::pid_info::CMD_GET_PID_INFO,
            &mut params,
            os
        ),
        0
    );
    assert_eq!(word(&params, 16), 0);
    core::array::from_fn(|i| u64::from_le_bytes(params[24 + 8 * i..32 + 8 * i].try_into().unwrap()))
}

fn issue354_free(node: &mut Node, who: Caller, client: u32, object: u32) {
    let mut req = [0u8; 16];
    req[0..4].copy_from_slice(&client.to_le_bytes());
    req[8..12].copy_from_slice(&object.to_le_bytes());
    let call = Call {
        caller: who,
        escape: escape::RM_FREE,
        control_node: true,
    };
    let (rc, top) = escape_call(node, &call, &req, &mut Vec::new());
    assert_eq!((rc, word(&top, 12)), (0, 0));
}

#[test]
fn issue354_native_memory_allocation_duplication_free_and_namespace() {
    let (mut node, who, client, subdevice) = issue354_setup();
    node.gpus.facts_mut(0xb300).unwrap().video = Some(crate::rmapi::memory::VideoRegion {
        base: 0,
        last: 0xffffff,
    });
    let mem = issue354_video(&mut node, who, client, subdevice, 0x200000);
    let mut os = Issue354Os(std::vec![(4242, 100, 4242)]);
    assert_eq!(
        issue354_memory_info(&mut node, who, client, subdevice, 4242, &mut os),
        [0x200000, 0, 0]
    );
    let mut translated = Issue354Os(std::vec![(4242, 100, 42)]);
    assert_eq!(
        issue354_memory_info(&mut node, who, client, subdevice, 42, &mut translated),
        [0x200000, 0, 0]
    );
    assert_eq!(
        issue354_memory_info(&mut node, who, client, subdevice, 4242, &mut translated),
        [0, 0, 0]
    );
    let mut reused = Issue354Os(std::vec![(4242, 101, 4242)]);
    assert_eq!(
        issue354_memory_info(&mut node, who, client, subdevice, 4242, &mut reused),
        [0, 0, 0]
    );
    let device = node.server.object(client, subdevice).unwrap().parent;
    let mut req = [0u8; 28];
    for (offset, value) in [(0, client), (4, device), (12, client), (16, mem)] {
        req[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
    }
    let call = Call {
        caller: who,
        escape: escape::RM_DUP_OBJECT,
        control_node: true,
    };
    let (rc, top) = escape_call(&mut node, &call, &req, &mut Vec::new());
    assert_eq!((rc, word(&top, 24)), (0, 0));
    let dup = word(&top, 8);
    assert_eq!(
        issue354_memory_info(&mut node, who, client, subdevice, 4242, &mut os),
        [0, 0x200000, 0x200000]
    );
    issue354_free(&mut node, who, client, dup);
    assert_eq!(
        issue354_memory_info(&mut node, who, client, subdevice, 4242, &mut os),
        [0x200000, 0, 0]
    );
    issue354_free(&mut node, who, client, mem);
    assert_eq!(
        issue354_memory_info(&mut node, who, client, subdevice, 4242, &mut os),
        [0, 0, 0]
    );
}

#[test]
fn issue354_native_process_order_follows_clients_not_resource_allocation_order() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut early_who = caller(3, false, 1);
    early_who.pid = 4444;
    let early = root(&mut node, &early_who);
    node.server.record_client_process_start(early, 103);
    let mut late_who = caller(2, false, 1);
    late_who.pid = 4343;
    let late = root(&mut node, &late_who);
    node.server.record_client_process_start(late, 102);
    for (owner, handle) in [(late_who, late), (early_who, early)] {
        let device = issue354_alloc_client(
            &mut node,
            owner,
            handle,
            handle,
            CLASS_DEVICE,
            &device_block(handle),
        );
        issue354_alloc_client(&mut node, owner, handle, device, CLASS_SUBDEVICE, &[0; 4]);
    }
    let mut params = std::vec![0;crate::rmapi::pid_info::GET_PIDS_PARAMS];
    params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
    assert_eq!(
        issue354_control(
            &mut node,
            who,
            client,
            subdevice,
            crate::rmapi::pid_info::CMD_GET_PIDS,
            &mut params
        ),
        0
    );
    assert_eq!(word(&params, 8), 3);
    assert_eq!(
        [word(&params, 12), word(&params, 16), word(&params, 20)],
        [4242, 4444, 4343]
    );
}
