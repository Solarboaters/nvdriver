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
    let (res, device) = alloc(&mut node, &who, client, CLASS_DEVICE, &device_block(client));
    assert_eq!(res, 0);
    let (res, subdevice) = alloc(&mut node, &who, device, CLASS_SUBDEVICE, &[0; 4]);
    assert_eq!(res, 0);
    (node, who, client, subdevice)
}

fn issue354_control(node: &mut Node, who: Caller, client: u32, subdevice: u32,
                    cmd: u32, params: &mut Vec<u8>) -> u32 {
    let mut req = [0u8; 0x20];
    req[0..4].copy_from_slice(&client.to_le_bytes());
    req[4..8].copy_from_slice(&subdevice.to_le_bytes());
    req[8..12].copy_from_slice(&cmd.to_le_bytes());
    req[16..24].copy_from_slice(&0x1000u64.to_le_bytes());
    req[24..28].copy_from_slice(&(params.len() as u32).to_le_bytes());
    let call = Call { caller: who, escape: escape::RM_CONTROL, control_node: true };
    let (rc, top) = escape_call(node, &call, &req, params);
    assert_eq!(rc, 0);
    word(&top, 28)
}

#[test]
fn issue354_native_lists_live_subdevice_pid() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; super::pid_info::GET_PIDS_PARAMS];
    params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
    let st = issue354_control(&mut node, who, client, subdevice,
                             super::pid_info::CMD_GET_PIDS, &mut params);
    std::println!("GET_PIDS status={st:#x}, count={}, first_pid={}", word(&params,8), word(&params,12));
    assert_eq!(st, status::OK.0);
    assert_eq!(word(&params, 8), 1, "one live subdevice owned by PID 4242");
    assert_eq!(word(&params, 12), 4242);
}

#[test]
fn issue354_native_rejects_invalid_pid_query_type() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; super::pid_info::GET_PIDS_PARAMS];
    params[0..4].copy_from_slice(&2u32.to_le_bytes());
    params[4..8].copy_from_slice(&CLASS_SUBDEVICE.to_le_bytes());
    let st = issue354_control(&mut node, who, client, subdevice,
                             super::pid_info::CMD_GET_PIDS, &mut params);
    std::println!("invalid GET_PIDS idType=2: status={st:#x}");
    assert_eq!(st, status::INVALID_ARGUMENT.0);
}

#[test]
fn issue354_native_pid_info_for_live_client_without_allocations() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; super::pid_info::GET_PID_INFO_PARAMS];
    params[0..4].copy_from_slice(&1u32.to_le_bytes());
    params[8..12].copy_from_slice(&who.pid.to_le_bytes());
    let st = issue354_control(&mut node, who, client, subdevice,
                             super::pid_info::CMD_GET_PID_INFO, &mut params);
    std::println!("GET_PID_INFO status={st:#x}, entry_status={:#x}",word(&params,16));
    assert_eq!(st, status::OK.0);
    assert_eq!(word(&params, 16), status::OK.0);
    assert_eq!(&params[24..48], &[0u8;24]);
}

#[test]
fn issue354_control_gpu_id_still_works() {
    let (mut node, who, client, subdevice) = issue354_setup();
    let mut params = std::vec![0u8; 4];
    assert_eq!(issue354_control(&mut node, who, client, subdevice,
                              CMD_GPU_GET_ID, &mut params), status::OK.0);
    assert_eq!(word(&params,0), v100(0).card.gpu_id);
}
