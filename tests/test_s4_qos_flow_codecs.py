"""Unit and tshark dissection tests for Step S4 QoS Flow codecs (NGAP, 5GSM, PFCP)."""

import asyncio
from pathlib import Path
import subprocess

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.nas.fgsm import (
    build_dl_nas_transport,
    build_pdu_session_modification_command,
    decode_pdu_session_modification_command,
)
from emu5g.ngap.codec import (
    decode_pdu_session_resource_modify_request_transfer,
    decode_pdu_session_resource_modify_response_transfer,
    encode_pdu_session_resource_modify_request,
    encode_pdu_session_resource_modify_request_transfer,
    encode_pdu_session_resource_modify_response,
    encode_pdu_session_resource_modify_response_transfer,
)
from emu5g.pfcp.codec import (
    CAUSE_REQUEST_ACCEPTED,
    PFCP_UDP_PORT,
    encode_association_setup_request,
    encode_session_establishment_request,
    encode_session_modification_request,
)
from emu5g.upf.n4 import UpfN4Server
from emu5g.upf.rules import APPLY_ACTION_FORW, INTERFACE_ACCESS, INTERFACE_CORE


TSHARK_PATH = Path(r"D:\Tools\Wireshark\tshark.exe")


def _tshark_query(pcap_path: Path, display_filter: str, fields: list[str] | None = None) -> list[str]:
    assert TSHARK_PATH.exists(), f"Missing tshark at {TSHARK_PATH}"
    cmd = [str(TSHARK_PATH), "-r", str(pcap_path), "-Y", display_filter]
    if fields:
        cmd.extend(["-T", "fields"])
        for f in fields:
            cmd.extend(["-e", f])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return [line for line in proc.stdout.splitlines() if line.strip()]


def test_ngap_modify_transfer_add_release_and_response() -> None:
    req_tr = encode_pdu_session_resource_modify_request_transfer(
        dl_mbps=200,
        ul_mbps=100,
        add_or_modify_flows=[{"qfi": 2, "five_qi": 1, "gbr_dl_bps": 64000, "gbr_ul_bps": 64000}],
    )
    dec_req = decode_pdu_session_resource_modify_request_transfer(req_tr)
    assert len(dec_req["add_or_modify_flows"]) == 1
    assert dec_req["add_or_modify_flows"][0]["qfi"] == 2
    assert dec_req["add_or_modify_flows"][0]["five_qi"] == 1
    assert dec_req["add_or_modify_flows"][0]["gbr_dl_bps"] == 64000

    rel_tr = encode_pdu_session_resource_modify_request_transfer(
        release_flows=[{"qfi": 2, "cause": ("nas", "normal-release")}],
    )
    dec_rel = decode_pdu_session_resource_modify_request_transfer(rel_tr)
    assert len(dec_rel["release_flows"]) == 1
    assert dec_rel["release_flows"][0]["qfi"] == 2

    rsp_tr = encode_pdu_session_resource_modify_response_transfer(added_qfis=[2])
    dec_rsp = decode_pdu_session_resource_modify_response_transfer(rsp_tr)
    assert dec_rsp["added_qfis"] == [2]

    fail_tr = encode_pdu_session_resource_modify_response_transfer(
        failed_flows=[{"qfi": 2, "cause": ("radioNetwork", "ims-voice-eps-fallback-or-rat-fallback-triggered")}]
    )
    dec_fail = decode_pdu_session_resource_modify_response_transfer(fail_tr)
    assert dec_fail["failed_flows"][0]["qfi"] == 2
    assert dec_fail["failed_flows"][0]["cause"] == (
        "radioNetwork",
        "ims-voice-eps-fallback-or-rat-fallback-triggered",
    )


def test_fgsm_modification_command_qos_flow_descriptions_add_and_delete() -> None:
    add_cmd = build_pdu_session_modification_command(pdu_session_id=1, pti=1, qfi=2, five_qi=1, gbr_kbps=64)
    dec_add = decode_pdu_session_modification_command(add_cmd)
    assert dec_add["qfi"] == 2
    assert dec_add["five_qi"] == 1
    assert dec_add["delete_rule"] is False
    assert dec_add["qos_rules"][0]["rule_id"] == 2
    assert dec_add["qos_rules"][0]["op_code"] == 1

    del_cmd = build_pdu_session_modification_command(pdu_session_id=1, pti=2, qfi=2, five_qi=1, delete_rule=True)
    dec_del = decode_pdu_session_modification_command(del_cmd)
    assert dec_del["qfi"] == 2
    assert dec_del["delete_rule"] is True
    assert dec_del["qos_rules"][0]["rule_id"] == 2
    assert dec_del["qos_rules"][0]["op_code"] == 2


def test_upf_pfcp_modify_create_and_remove_qos_rules() -> None:
    async def _run() -> None:
        clock = LocalClock()
        upf = UpfN4Server(ip="127.0.0.1", port=0, clock=clock)
        await upf.start()
        try:
            peer = ("127.0.0.4", PFCP_UDP_PORT)
            upf.handle_datagram(
                encode_association_setup_request(seq_num=1, node_id="127.0.0.4", recovery_time_stamp=100),
                peer,
            )
            cp_seid = 0x11223344
            upf.handle_datagram(
                encode_session_establishment_request(
                    seq_num=2,
                    seid=0,
                    node_id="127.0.0.4",
                    cp_fseid=(cp_seid, "127.0.0.4"),
                    pdr_list=[{
                        "pdr_id": 1,
                        "precedence": 255,
                        "pdi": {"source_interface": INTERFACE_ACCESS, "choose_fteid": True},
                        "outer_header_removal": 0,
                        "far_id": 1,
                        "qer_id": 1,
                    }],
                    far_list=[{
                        "far_id": 1,
                        "apply_action": APPLY_ACTION_FORW,
                        "forwarding_parameters": {"destination_interface": INTERFACE_CORE},
                    }],
                    qer_list=[{"qer_id": 1, "qfi": 1, "mbr": (50_000_000, 100_000_000)}],
                ),
                peer,
            )
            assert len(upf.sessions) == 1
            up_seid = next(iter(upf.sessions))

            # Add dedicated QFI=2 (5QI=1) rules via PFCP Session Modification Request
            mod_add = encode_session_modification_request(
                seq_num=3,
                seid=up_seid,
                node_id="127.0.0.4",
                create_pdr_list=[{
                    "pdr_id": 3,
                    "precedence": 10,
                    "pdi": {"source_interface": INTERFACE_ACCESS, "fteid": (1, "127.0.0.1"), "ue_ip": "10.45.0.2", "sd": 0},
                    "outer_header_removal": 0,
                    "far_id": 3,
                    "qer_id": 2,
                }],
                create_far_list=[{
                    "far_id": 3,
                    "apply_action": APPLY_ACTION_FORW,
                    "forwarding_parameters": {"destination_interface": INTERFACE_CORE},
                }],
                create_qer_list=[{"qer_id": 2, "qfi": 2, "mbr": (128_000, 128_000), "gbr": (64_000, 64_000)}],
            )
            upf.handle_datagram(mod_add, peer)
            sess = upf.sessions[up_seid]
            assert 3 in sess.pdrs
            assert 3 in sess.fars
            assert 2 in sess.qers
            assert sess.qers[2].qfi == 2
            assert sess.qers[2].gbr == (64_000, 64_000)

            # Remove dedicated QFI=2 rules
            mod_del = encode_session_modification_request(
                seq_num=4,
                seid=up_seid,
                node_id="127.0.0.4",
                remove_pdr_list=[3],
                remove_far_list=[3],
                remove_qer_list=[2],
            )
            upf.handle_datagram(mod_del, peer)
            assert 3 not in sess.pdrs
            assert 3 not in sess.fars
            assert 2 not in sess.qers
            assert CAUSE_REQUEST_ACCEPTED == 1
        finally:
            await upf.stop()
            clock.close()

    asyncio.run(_run())


def test_tshark_dissects_ngap_fiveqi_nas_fiveqi_and_pfcp_qfi(tmp_path: Path) -> None:
    mod_cmd = build_pdu_session_modification_command(pdu_session_id=1, pti=1, qfi=2, five_qi=1, gbr_kbps=64)
    dl_nas = build_dl_nas_transport(pdu_session_id=1, payload_container=mod_cmd)
    req_tr = encode_pdu_session_resource_modify_request_transfer(
        add_or_modify_flows=[{"qfi": 2, "five_qi": 1, "gbr_dl_bps": 64000, "gbr_ul_bps": 64000}],
    )
    ngap_mod_req = encode_pdu_session_resource_modify_request(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        pdu_session_id=1,
        transfer_bytes=req_tr,
        nas_pdu=dl_nas,
    )
    rsp_tr = encode_pdu_session_resource_modify_response_transfer(added_qfis=[2])
    ngap_mod_rsp = encode_pdu_session_resource_modify_response(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=1,
        pdu_session_id=1,
        transfer_bytes=rsp_tr,
    )
    pfcp_mod = encode_session_modification_request(
        seq_num=10,
        seid=0x1,
        node_id="127.0.0.4",
        create_qer_list=[{"qer_id": 2, "qfi": 2, "mbr": (128_000, 128_000), "gbr": (64_000, 64_000)}],
    )

    pcap_path = tmp_path / "s4_qos_codecs.pcapng"
    writer = PcapNGWriter(str(pcap_path))
    writer.write_event({
        "kind": "msg",
        "ts_sim_ms": 1000,
        "iface": "N2",
        "proto": "ngap",
        "raw_hex": ngap_mod_req.hex(),
        "l4": {"src": "127.0.0.1:38412", "dst": "127.0.0.2:38412", "ppid": 60},
    })
    writer.write_event({
        "kind": "msg",
        "ts_sim_ms": 1010,
        "iface": "N2",
        "proto": "ngap",
        "raw_hex": ngap_mod_rsp.hex(),
        "l4": {"src": "127.0.0.2:38412", "dst": "127.0.0.1:38412", "ppid": 60},
    })
    writer.write_event({
        "kind": "msg",
        "ts_sim_ms": 1020,
        "iface": "N4",
        "proto": "pfcp",
        "raw_hex": pfcp_mod.hex(),
        "l4": {"src": "127.0.0.4:8805", "dst": "127.0.0.7:8805"},
    })
    writer.close()

    assert _tshark_query(pcap_path, "_ws.malformed") == []
    assert _tshark_query(pcap_path, "ngap.fiveQI == 1", ["frame.number"])
    assert _tshark_query(pcap_path, "nas-5gs.sm.5qi == 1", ["frame.number"])
    assert _tshark_query(pcap_path, "pfcp.qfi_value == 2", ["frame.number"])
