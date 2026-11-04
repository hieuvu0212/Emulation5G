"""Tests for Task T1.2: RRCSetupComplete carrying Registration Request (TS 38.331 and TS 24.501).

Verifies:
1. Codec NAS 5GMM Registration Request with SUCI null-scheme and UE Security Capability.
   Tshark verification: nas-5gs.mm.message_type == 0x41, nas-5gs.mm.suci.msin == MSIN.
2. Codec RRCSetupComplete UPER: selectedPLMN-Identity == 1, dedicatedNAS-Message.
   registeredAMF and ng-5G-S-TMSI absent on initial registration; present when 5G-GUTI available.
3. End-to-end integration: Camped UE -> RACH -> RRCSetup -> RRCSetupComplete -> gNB queues NAS for AMF.
4. T3510 virtual timer lifecycle (15 seconds per TS 24.501 §10.2).
5. Defensive handling: oversized (>9000 bytes) and malformed UL-DCCH PDUs handled safely without crashing.
"""

from binascii import unhexlify
import os
import subprocess
import tempfile
import pytest

from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.nas.fgmm import build_registration_request, decode_registration_request
from emu5g.nas.suci import build_suci_null, parse_suci
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.rrc.cell_selection import STATE_CAMPED_NORMALLY
from emu5g.rrc.nr_rrc_dcch import decode_rrc_setup_complete, encode_rrc_setup_complete
from emu5g.ue.idle import UeIdleController
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    UeRrcConnController,
)

TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


def test_1_codec_nas_registration_request_and_suci(tmp_path):
    """Test 1: Registration Request encodes 4 mandatory IEs and validates with tshark."""
    mcc, mnc, msin = "001", "01", "0000000001"
    raw_nas = build_registration_request(mcc=mcc, mnc=mnc, msin=msin, ngksi=7, follow_on_req=True)
    assert len(raw_nas) > 10

    # 1. Decode with project dissector
    decoded = decode_registration_request(raw_nas)
    assert decoded["msg_type"] == 65  # 0x41 Registration Request
    assert decoded["sec_hdr"] == 0   # Plain NAS
    assert decoded["ngksi"] == 7
    assert decoded["for_bit"] is True
    assert decoded["reg_type"] == 1  # Initial registration

    suci = decoded["suci"]
    assert suci["mcc"] == mcc
    assert suci["mnc"] == mnc
    assert suci["msin"] == msin
    assert suci["scheme_id"] == 0  # Null-scheme

    sec_cap = decoded["ue_sec_cap"]
    assert sec_cap["5G-EA0"] is True
    assert sec_cap["5G-EA2_128"] is True
    assert sec_cap["5G-IA2_128"] is True

    # 2. Inspect with tshark
    if os.path.exists(TSHARK):
        pcap_path = str(tmp_path / "nas_reg_req.pcapng")
        writer = PcapNGWriter(pcap_path)
        writer.write_event({
            "kind": "msg",
            "proto": "nas-5gs",
            "name": "Registration request",
            "raw_hex": raw_nas.hex(),
        })
        writer.close()

        res = subprocess.run(
            [
                TSHARK,
                "-r",
                pcap_path,
                "-T",
                "fields",
                "-e",
                "nas-5gs.mm.message_type",
                "-e",
                "nas-5gs.mm.suci.msin",
                "-e",
                "_ws.malformed",
            ],
            capture_output=True,
            text=True,
        )
        assert "0x41" in res.stdout
        assert msin in res.stdout
        assert "Malformed" not in res.stdout


def test_2_codec_rrc_setup_complete_presence_rules():
    """Test 2: RRCSetupComplete presence: registeredAMF omitted for initial reg; present when 5G-GUTI available."""
    sample_nas = b"\x7e\x00\x41\x79\x00"

    # Case A: Initial registration (no 5G-GUTI) -> registeredAMF and s_tmsi must be absent
    raw_initial = encode_rrc_setup_complete(
        tx_id=1,
        selected_plmn_id=1,
        dedicated_nas_bytes=sample_nas,
        registered_amf=None,
        s_tmsi=None,
    )
    dec_initial = decode_rrc_setup_complete(raw_initial)
    assert dec_initial["tx_id"] == 1
    assert dec_initial["selected_plmn_id"] == 1
    assert dec_initial["dedicated_nas_bytes"] == sample_nas
    assert dec_initial["registered_amf"] is None
    assert dec_initial["s_tmsi"] is None

    # Case B: Subsequent registration with existing 5G-GUTI -> registeredAMF present
    guami_data = {
        "plmn": {"mcc": "001", "mnc": "01"},
        "region_id": 1,
        "set_id": 1,
        "pointer": 0,
    }
    raw_subsequent = encode_rrc_setup_complete(
        tx_id=2,
        selected_plmn_id=1,
        dedicated_nas_bytes=sample_nas,
        registered_amf=guami_data,
        s_tmsi=0x123456789ABC,
    )
    dec_subsequent = decode_rrc_setup_complete(raw_subsequent)
    assert dec_subsequent["tx_id"] == 2
    assert dec_subsequent["registered_amf"] is not None
    assert dec_subsequent["s_tmsi"] is not None


def test_3_integration_rrc_setup_to_complete_e2e(tmp_path):
    """Test 3: Full end-to-end integration: Camping -> RACH -> Setup -> Complete -> gNB queues NAS."""
    clock = LocalClock()
    clock.on_tick(0)
    events = []

    pcap_path = str(tmp_path / "t1_2_complete.pcapng")
    writer = PcapNGWriter(pcap_path)

    def on_trace(ev):
        events.append(ev)
        writer.write_event(ev)

    # 1. Broadcaster and UE Idle Controller
    ue_idle = UeIdleController(ue_id="ue_t12", clock=clock, position=(50.0, 0.0), trace_callback=on_trace)
    bcast = GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=ue_idle.handle_broadcast_message, q_rxlevmin_field=-60)
    bcast.start()

    clock.on_tick(0)
    clock.on_tick(200)
    assert ue_idle.state == STATE_CAMPED_NORMALLY

    # 2. gNodeB Controller
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1, trace_callback=on_trace)

    # 3. Channel dispatch callback
    def ue_tx(msg):
        mtype = msg.get("msg_type")
        if mtype == "PRACH_MSG1":
            rar = gnb.handle_msg1(msg)
            if ue_idle.rrc_conn:
                ue_idle.rrc_conn.handle_incoming_message(rar)
        elif mtype == "MSG3_RRC_SETUP_REQ":
            msg4 = gnb.handle_msg3(msg)
            if msg4 and ue_idle.rrc_conn:
                ue_idle.rrc_conn.handle_incoming_message(msg4)
        elif mtype == "UL_DCCH_MESSAGE":
            gnb.handle_ul_dcch(msg)

    # 4. UE initiates RRC connection
    ue_rrc = ue_idle.start_rrc_setup(establishment_cause="mo-Signalling", send_callback=ue_tx)

    # Verify UE state
    assert ue_rrc.state == STATE_RRC_CONNECTED
    assert ue_rrc.fgmm_state == "5GMM-REGISTERED-INITIATED"

    # Verify gNodeB received and queued NAS Registration Request for AMF
    assert len(gnb.nas_uplink_queue) == 1
    nas_item = gnb.nas_uplink_queue[0]
    assert nas_item["c_rnti"] == ue_rrc.c_rnti
    assert len(nas_item["nas_pdu"]) > 0

    # Decoded NAS from gNB queue matches UE's identity
    nas_decoded = decode_registration_request(nas_item["nas_pdu"])
    assert nas_decoded["suci"]["msin"] == ue_rrc.msin

    writer.close()

    # Tshark verification
    if os.path.exists(TSHARK):
        # Frame with RRCSetupComplete
        res = subprocess.run(
            [
                TSHARK,
                "-r",
                pcap_path,
                "-Y",
                "nr-rrc.rrcSetupComplete_element",
                "-T",
                "fields",
                "-e",
                "nr-rrc.selectedPLMN_Identity",
                "-e",
                "_ws.malformed",
            ],
            capture_output=True,
            text=True,
        )
        assert "1" in res.stdout
        assert "Malformed" not in res.stdout


def test_4_t3510_virtual_timer_lifecycle():
    """Test 4: T3510 virtual timer runs for 15 seconds (TS 24.501 §10.2)."""
    clock = LocalClock()
    clock.on_tick(0)
    events = []

    ue = UeRrcConnController(ue_id="ue_t3510", clock=clock, pci=1, trace_callback=events.append)
    ue.state = STATE_RRC_CONNECTED
    ue.srb1_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")

    # Transmit RRCSetupComplete at t=1000 ms
    clock.on_tick(1000)
    ue.send_rrc_setup_complete(tx_id=1)

    assert ue.fgmm_state == "5GMM-REGISTERED-INITIATED"
    assert ue._t3510_timer_handle is not None

    # Advance to t=15000 ms (elapsed 14000 ms -> T3510 still active)
    clock.on_tick(15000)
    assert ue._t3510_timer_handle is not None

    # Advance past 16000 ms (elapsed 15000 ms -> T3510 expires)
    clock.on_tick(16100)
    assert ue._t3510_timer_handle is None
    exp_events = [e for e in events if e.get("name") == "T3510 expired"]
    assert len(exp_events) == 1


def test_5_defensive_oversized_and_malformed_ul_dcch():
    """Test 5: Defensive validation of oversized and malformed UL-DCCH PDUs."""
    clock = LocalClock()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)

    # Register mock UE context
    c_rnti = 100
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
        "ue_id": "ue_test",
    }

    # 1. Unknown C-RNTI discarded
    res_unknown = gnb.handle_ul_dcch({"c_rnti": 999, "raw_hex": "00"})
    assert res_unknown is None

    # 2. Corrupt hex discarded cleanly
    res_corrupt = gnb.handle_ul_dcch({"c_rnti": c_rnti, "raw_hex": "not_hex"})
    assert res_corrupt is None

    # 3. Oversized payload discarded cleanly
    oversized_hex = "00" * 10000
    res_oversized = gnb.handle_ul_dcch({"c_rnti": c_rnti, "raw_hex": oversized_hex})
    assert res_oversized is None
    assert len(gnb.nas_uplink_queue) == 0
