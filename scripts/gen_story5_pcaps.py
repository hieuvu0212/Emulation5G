"""Generate story5_handover_tshark.pcapng containing all Story 5 protocol PDUs for tshark inspection."""
import os
import sys
sys.path.insert(0, ".")
from emu5g.collector.pcapng import PcapNGWriter, sctp
import emu5g.xnap.codec as xnap_codec
import emu5g.ngap.codec as ngap_codec
import emu5g.nas.fgmm as fgmm
from emu5g.nas.security import NasSecurityContext, SEC_HDR_INTEGRITY_CIPHERED
from emu5g.rrc.nr_rrc_dcch import encode_rrc_reconfiguration


def generate():
    pcap_path = "story5_handover_tshark.pcapng"
    writer = PcapNGWriter(pcap_path)

    src_ip = [127, 0, 0, 2]
    tgt_ip = [127, 0, 0, 3]
    amf_ip = [127, 0, 0, 1]

    # RRC Reconfiguration for containers
    rrc_reconf = encode_rrc_reconfiguration(
        tx_id=1,
        reconfiguration_with_sync={
            "target_pci": 102,
            "new_c_rnti": 0x4601,
            "t304": "ms1000",
        },
    )
    s_to_t = ngap_codec.build_source_to_target_container(rrc_reconf)
    t_to_s = ngap_codec.build_target_to_source_container(rrc_reconf)

    # 1. Xn Handover Request
    ho_req = xnap_codec.encode_handover_request(
        source_ue_id=10,
        target_pci=102,
        amf_ue_ngap_id=1,
        k_gnb_star=bytes.fromhex("11" * 32),
        rrc_context=rrc_reconf,
        ncc=1,
    )
    writer.write_pkt(1, sctp(src_ip, tgt_ip, 38422, 38422, 61, ho_req), ts_ms=10)

    # 2. Xn Handover Request Acknowledge
    ho_ack = xnap_codec.encode_handover_request_ack(
        source_ue_id=10,
        target_ue_id=20,
        rrc_container=rrc_reconf,
    )
    writer.write_pkt(1, sctp(tgt_ip, src_ip, 38422, 38422, 61, ho_ack), ts_ms=20)

    # 3. Xn SN Status Transfer
    sn_trans = xnap_codec.encode_sn_status_transfer(
        source_ue_id=10,
        target_ue_id=20,
        drb_id=1,
        ul_sn=50,
        dl_sn=100,
    )
    writer.write_pkt(1, sctp(src_ip, tgt_ip, 38422, 38422, 61, sn_trans), ts_ms=30)

    # 4. NGAP Handover Required (N2 Handover)
    ho_reqd = ngap_codec.encode_handover_required(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=10,
        target_pci=102,
        tac=b"\x00\x00\x01",
        source_to_target_container=s_to_t,
    )
    writer.write_pkt(1, sctp(src_ip, amf_ip, 38412, 38412, 60, ho_reqd), ts_ms=40)

    # 5. NGAP Handover Request (N2 Handover)
    ho_req_n2 = ngap_codec.encode_handover_request(
        amf_ue_ngap_id=1,
        ncc=1,
        nh=bytes.fromhex("33" * 32),
        target_pci=102,
        source_to_target_container=s_to_t,
    )
    writer.write_pkt(1, sctp(amf_ip, tgt_ip, 38412, 38412, 60, ho_req_n2), ts_ms=50)

    # 6. NGAP Handover Request Acknowledge (N2 Handover)
    ho_ack_n2 = ngap_codec.encode_handover_request_ack(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=20,
        target_to_source_container=t_to_s,
    )
    writer.write_pkt(1, sctp(tgt_ip, amf_ip, 38412, 38412, 60, ho_ack_n2), ts_ms=60)

    # 7. NGAP Handover Command (N2 Handover)
    ho_cmd = ngap_codec.encode_handover_command(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=10,
        target_to_source_container=t_to_s,
    )
    writer.write_pkt(1, sctp(amf_ip, src_ip, 38412, 38412, 60, ho_cmd), ts_ms=70)

    # 8. NGAP Handover Notify (N2 Handover)
    ho_notif = ngap_codec.encode_handover_notify(
        amf_ue_ngap_id=1,
        ran_ue_ngap_id=20,
        target_pci=102,
        tac=b"\x00\x00\x02",
    )
    writer.write_pkt(1, sctp(tgt_ip, amf_ip, 38412, 38412, 60, ho_notif), ts_ms=80)

    # 9. NGAP Path Switch Request (Xn Handover)
    ps_req = ngap_codec.encode_path_switch_request(
        ran_ue_ngap_id=20,
        amf_ue_ngap_id=50,
        pdu_sessions=[{
            "pdu_session_id": 1,
            "target_dl_ip": "127.0.0.3",
            "target_dl_teid": b"\x00\x00\x00\x02",
            "qfi": 1,
        }],
        mcc="001",
        mnc="01",
        target_pci=102,
    )
    writer.write_pkt(1, sctp(tgt_ip, amf_ip, 38412, 38412, 60, ps_req), ts_ms=90)

    # 10. NGAP Path Switch Request Acknowledge (Xn Handover)
    ps_ack = ngap_codec.encode_path_switch_request_ack(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=20,
        pdu_sessions_switched=[{
            "pdu_session_id": 1,
            "upf_ip": "127.0.0.10",
            "upf_teid": b"\x00\x00\x00\x01",
        }],
        ncc=0,
        nh_key=bytes.fromhex("55" * 32),
        sst=1,
    )
    writer.write_pkt(1, sctp(amf_ip, tgt_ip, 38412, 38412, 60, ps_ack), ts_ms=100)

    # 11. NAS Mobility Registration Update (Uplink NAS Transport)
    nas_reg_req = fgmm.build_registration_request(
        mcc="001",
        mnc="01",
        msin="0000000001",
        registration_type=2,  # Mobility updating
    )
    sec_ctx = NasSecurityContext(k_amf=bytes.fromhex("11" * 32), ciph_algo=2, integ_algo=2)
    sec_nas_pdu = sec_ctx.protect_nas_pdu(nas_reg_req, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED)
    ul_nas = ngap_codec.encode_uplink_nas_transport(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=20,
        nas_pdu=sec_nas_pdu,
        cell_identity=1,
        tac=b"\x00\x00\x02",
    )
    writer.write_pkt(1, sctp(tgt_ip, amf_ip, 38412, 38412, 60, ul_nas), ts_ms=110)

    # 12. NAS Registration Accept (Downlink NAS Transport)
    nas_reg_acc = fgmm.build_registration_accept(
        mcc="001",
        mnc="01",
        region_id=1,
        set_id=1,
        pointer=0,
        fiveg_tmsi=0xCAFE1234,
        tac=b"\x00\x00\x02",
        t3512_value=5,
    )
    sec_acc_pdu = sec_ctx.protect_nas_pdu(nas_reg_acc, sec_hdr_type=SEC_HDR_INTEGRITY_CIPHERED)
    dl_nas = ngap_codec.encode_downlink_nas_transport(
        amf_ue_ngap_id=50,
        ran_ue_ngap_id=20,
        nas_pdu=sec_acc_pdu,
    )
    writer.write_pkt(1, sctp(amf_ip, tgt_ip, 38412, 38412, 60, dl_nas), ts_ms=120)

    # 13. Xn UE Context Release
    ue_rel = xnap_codec.encode_ue_context_release(
        source_ue_id=10,
        target_ue_id=20,
    )
    writer.write_pkt(1, sctp(tgt_ip, src_ip, 38422, 38422, 61, ue_rel), ts_ms=130)

    writer.close()
    print(f"Generated {pcap_path} successfully!")


if __name__ == "__main__":
    generate()
