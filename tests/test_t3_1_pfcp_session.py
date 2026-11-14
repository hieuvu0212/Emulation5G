"""Test suite for Task T3.1: PFCP Association and Session Establishment.

Part 1: PFCP codec encoding/decoding and Wireshark/tshark packet dissection according to 3GPP TS 29.244.
"""

import os
import pathlib
import subprocess
import time
from typing import List
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.trace import make_trace_event
from emu5g.pfcp.codec import (
    CAUSE_REQUEST_ACCEPTED,
    OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4,
    PFCP_ASSOCIATION_SETUP_REQ,
    PFCP_ASSOCIATION_SETUP_RESP,
    PFCP_SESSION_ESTABLISHMENT_REQ,
    PFCP_SESSION_ESTABLISHMENT_RESP,
    decode_pfcp,
    encode_association_setup_request,
    encode_association_setup_response,
    encode_heartbeat_request,
    encode_heartbeat_response,
    encode_session_establishment_request,
    encode_session_establishment_response,
    get_header_info,
    ntp_to_unix,
    unix_to_ntp,
)
from emu5g.upf.rules import (
    INTERFACE_ACCESS,
    INTERFACE_CORE,
)

TSHARK_PATH = r"D:\Tools\Wireshark\tshark.exe"


def run_tshark(pcap_path: pathlib.Path, extra_args: List[str] = None) -> str:
    """Run tshark on a pcapng file and return stdout text."""
    if not os.path.exists(TSHARK_PATH):
        pytest.skip("tshark not installed at D:\\Tools\\Wireshark\\tshark.exe")
    cmd = [TSHARK_PATH, "-r", str(pcap_path)]
    if extra_args:
        cmd.extend(extra_args)
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    return proc.stdout


def test_1_pfcp_codec_encode_decode_unit_and_tshark(tmp_path):
    """Test unit encoding and decoding of all PFCP messages and verify with tshark."""
    t_now = time.time()
    recovery_ts = unix_to_ntp(t_now)
    assert abs(ntp_to_unix(recovery_ts) - t_now) < 2.0

    # 1. Association Setup Request & Response
    req_b = encode_association_setup_request(
        seq_num=101,
        node_id="127.0.0.4",
        recovery_time_stamp=recovery_ts,
    )
    req_msg, err = decode_pfcp(req_b)
    assert err is None
    hdr = get_header_info(req_msg)
    assert hdr["msg_type"] == PFCP_ASSOCIATION_SETUP_REQ
    assert hdr["seq_num"] == 101
    assert hdr["s_flag"] is False

    resp_b = encode_association_setup_response(
        seq_num=101,
        node_id="127.0.0.7",
        cause=CAUSE_REQUEST_ACCEPTED,
        recovery_time_stamp=recovery_ts,
    )
    resp_msg, err = decode_pfcp(resp_b)
    assert err is None
    hdr = get_header_info(resp_msg)
    assert hdr["msg_type"] == PFCP_ASSOCIATION_SETUP_RESP
    assert hdr["seq_num"] == 101

    # 2. Session Establishment Request & Response
    pdr_list = [
        {
            "pdr_id": 1,
            "precedence": 100,
            "pdi": {
                "source_interface": INTERFACE_ACCESS,
                "choose_fteid": True,
                "network_instance": "internet",
                "ue_ip": "10.45.0.2",
                "sd": 0,
            },
            "outer_header_removal": OUTER_HEADER_REMOVAL_GTPU_UDP_IPV4,
            "far_id": 1,
            "qer_id": 1,
        },
        {
            "pdr_id": 2,
            "precedence": 100,
            "pdi": {
                "source_interface": INTERFACE_CORE,
                "ue_ip": "10.45.0.2",
                "sd": 1,
            },
            "far_id": 2,
            "qer_id": 1,
        },
    ]
    far_list = [
        {
            "far_id": 1,
            "apply_action": {"FORW": 1},
            "forwarding_parameters": {"destination_interface": INTERFACE_CORE},
        },
        {
            "far_id": 2,
            "apply_action": {"BUFF": 1},
        },
    ]
    qer_list = [
        {
            "qer_id": 1,
            "ul_gate": 0,
            "dl_gate": 0,
            "mbr": (100_000_000, 100_000_000),
            "qfi": 1,
        }
    ]

    sreq_b = encode_session_establishment_request(
        seq_num=201,
        seid=0,
        node_id="127.0.0.4",
        cp_fseid=(1001, "127.0.0.4"),
        pdr_list=pdr_list,
        far_list=far_list,
        qer_list=qer_list,
    )
    sreq_msg, err = decode_pfcp(sreq_b)
    assert err is None
    shdr = get_header_info(sreq_msg)
    assert shdr["msg_type"] == PFCP_SESSION_ESTABLISHMENT_REQ
    assert shdr["seq_num"] == 201
    assert shdr["seid"] == 0
    assert shdr["s_flag"] is True

    sresp_b = encode_session_establishment_response(
        seq_num=201,
        seid=1001,
        node_id="127.0.0.7",
        cause=CAUSE_REQUEST_ACCEPTED,
        up_fseid=(2001, "127.0.0.7"),
        created_pdrs=[{"pdr_id": 1, "fteid": (5001, "127.0.0.7")}],
    )
    sresp_msg, err = decode_pfcp(sresp_b)
    assert err is None
    srhdr = get_header_info(sresp_msg)
    assert srhdr["msg_type"] == PFCP_SESSION_ESTABLISHMENT_RESP
    assert srhdr["seq_num"] == 201
    assert srhdr["seid"] == 1001

    # 3. Heartbeat Request & Response
    hb_req_b = encode_heartbeat_request(seq_num=301, recovery_time_stamp=recovery_ts)
    hb_resp_b = encode_heartbeat_response(seq_num=301, recovery_time_stamp=recovery_ts)
    hb_msg, err = decode_pfcp(hb_req_b)
    assert err is None and get_header_info(hb_msg)["seq_num"] == 301
    hb_rmsg, err = decode_pfcp(hb_resp_b)
    assert err is None and get_header_info(hb_rmsg)["seq_num"] == 301

    # 4. Write to pcapng and verify tshark dissection
    pcap_file = tmp_path / "test_pfcp_codec.pcapng"
    writer = PcapNGWriter(pcap_file)

    writer.write_event(
        make_trace_event(
            run_id="test",
            ts_sim_ms=0,
            src="SMF",
            dst="UPF",
            kind="msg",
            name="PFCP Session Establishment Request",
            proto="pfcp",
            iface="N4",
            raw_hex=sreq_b.hex(),
            l4={"src": "127.0.0.4:8805", "dst": "127.0.0.7:8805"},
        )
    )
    writer.write_event(
        make_trace_event(
            run_id="test",
            ts_sim_ms=10,
            src="UPF",
            dst="SMF",
            kind="msg",
            name="PFCP Session Establishment Response",
            proto="pfcp",
            iface="N4",
            raw_hex=sresp_b.hex(),
            l4={"src": "127.0.0.7:8805", "dst": "127.0.0.4:8805"},
        )
    )
    writer.close()

    # Assert tshark finds pfcp.msg_type == 50 and 0 malformed
    out = run_tshark(pcap_file, ["-Y", "pfcp.msg_type == 50"])
    assert "PFCP Session Establishment Request" in out

    out_malformed = run_tshark(pcap_file, ["-Y", "_ws.malformed"])
    assert out_malformed.strip() == ""
