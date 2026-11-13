"""Tests for Task T2.5a — UE Capability Enquiry / Information and UERadioCapabilityInfoIndication.

References:
- 3GPP TS 38.331 §5.6.1 (UE capability transfer)
- 3GPP TS 38.331 §6.2.2 (UECapabilityEnquiry, UECapabilityInformation UPER)
- 3GPP TS 38.306 (User Equipment radio access capabilities)
- 3GPP TS 38.413 §8.14.1 (UE Radio Capability Info Indication procedure)
- 3GPP TS 38.413 §9.2.6.1, §9.3.1.74 (UERadioCapabilityInfoIndication syntax and UERadioCapability IE)
- 3GPP TS 36.331 (E-UTRA RRC for UE-EUTRA-Capability container)

Mandatory Verification Points:
1. gNB transmits UECapabilityEnquiry only after AS security is active (TS 38.331 §5.6.1.1).
   Calling enquiry prior to AS security raises RuntimeError.
2. UE responds with UECapabilityInformation containing UE-CapabilityRAT-ContainerList:
   - rat-Type "nr": UE-NR-Capability with supportedBandListNR (n41, n78) and pdcp-Parameters.
   - rat-Type "eutra-nr": UE-MRDC-Capability with supportedBandCombinationList (EN-DC B3 + n78).
   - rat-Type "eutra": UE-EUTRA-Capability with supportedBandListEUTRA (b1, b3, b8, b28).
   Data loaded from data/ue_capability.yaml.
3. gNB receives UECapabilityInformation defensively (rejects > 64 KiB payloads).
4. gNB encodes UERadioAccessCapabilityInformation (TS 38.331 inter-node) and transmits
   NGAP UERadioCapabilityInfoIndication (procedureCode 44) to AMF.
5. AMF stores UERadioCapability per UE context.
6. Wireshark/tshark validation:
   - 1 frame nr-rrc.ueCapabilityInformation_element with supportedBandListNR n41, n78 and pdcp-Parameters.
   - 0 malformed packets, 0 expert warnings.
   - NGAP procedureCode 44 cleanly dissected.
"""

import asyncio
from binascii import unhexlify
import logging
import os
import socket
import subprocess
import time
from typing import Any, Dict, List, Optional
import pytest

from pycrate_asn1dir import RRCLTE, RRCNR

from emu5g.amf.auth import AmfAuthController
from emu5g.amf.n2 import AMF_DEFAULT_IP, AMF_DEFAULT_PORT, AmfN2Server
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AUSF_DEFAULT_IP, AUSF_DEFAULT_PORT, AusfServer
from emu5g.collector.pcapng import PcapNGWriter
from emu5g.common.simclock import LocalClock
from emu5g.gnb.n2 import GnbN2Client
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.ngap.codec import (
    decode_ngap_pdu,
    encode_ue_radio_access_capability_information,
    encode_ue_radio_capability_info_indication,
)
from emu5g.protocols.pdcp import PdcpEntity
from emu5g.radio.air import AirClient, AirProcess
from emu5g.rrc.nr_rrc_dcch import (
    decode_rrc_security_mode_command,
    decode_rrc_security_mode_complete,
    decode_rrc_ue_capability_enquiry,
    decode_rrc_ue_capability_information,
    encode_rrc_security_mode_command,
    encode_rrc_security_mode_complete,
    encode_rrc_ue_capability_enquiry,
    encode_rrc_ue_capability_information,
)
from emu5g.udm.ueau import UDM_DEFAULT_IP, UDM_DEFAULT_PORT, UdmServer
from emu5g.ue.capability import (
    build_ue_capability_containers,
    load_ue_capability_config,
)
from emu5g.ue.rrc_conn import (
    STATE_RRC_CONNECTED,
    UeRrcConnController,
)
from emu5g.ue.usim import Usim

logger = logging.getLogger(__name__)
TSHARK = os.environ.get("TSHARK", r"D:\Tools\Wireshark\tshark.exe")


# ---------------------------------------------------------------------------
# Test 1: Capability config and container builder
# ---------------------------------------------------------------------------
def test_1_ue_capability_containers_yaml():
    """Verify loading from data/ue_capability.yaml and UPER encoding of RAT containers."""
    cfg = load_ue_capability_config("data/ue_capability.yaml")
    assert "nr" in cfg
    assert "eutra-nr" in cfg
    assert "eutra" in cfg

    containers = build_ue_capability_containers(cfg)
    assert len(containers) == 3

    rat_types = [c["rat-Type"] for c in containers]
    assert rat_types == ["nr", "eutra-nr", "eutra"]

    # 1. NR Container: UE-NR-Capability
    nr_wire = containers[0]["ue-CapabilityRAT-Container"]
    assert isinstance(nr_wire, (bytes, bytearray)) and len(nr_wire) > 0
    NR_Cap = RRCNR.NR_RRC_Definitions.UE_NR_Capability
    NR_Cap.from_uper(nr_wire)
    nr_val = NR_Cap.get_val()
    assert nr_val.get("accessStratumRelease") == "rel15"
    bands_nr = [
        b["bandNR"]
        for b in nr_val.get("rf-Parameters", {}).get("supportedBandListNR", [])
    ]
    assert bands_nr == [41, 78], f"Expected NR bands [41, 78], got {bands_nr}"
    pdcp_params = nr_val.get("pdcp-Parameters", {})
    assert pdcp_params.get("maxNumberROHC-ContextSessions") == "cs2"
    rohc = pdcp_params.get("supportedROHC-Profiles", {})
    assert all(v is False for v in rohc.values())

    # 2. MRDC Container: UE-MRDC-Capability
    mrdc_wire = containers[1]["ue-CapabilityRAT-Container"]
    assert isinstance(mrdc_wire, (bytes, bytearray)) and len(mrdc_wire) > 0
    MRDC_Cap = RRCNR.NR_RRC_Definitions.UE_MRDC_Capability
    MRDC_Cap.from_uper(mrdc_wire)
    mrdc_val = MRDC_Cap.get_val()
    bc_list = mrdc_val.get("rf-ParametersMRDC", {}).get("supportedBandCombinationList", [])
    assert len(bc_list) >= 1
    band_list = bc_list[0].get("bandList", [])
    band_kinds = [b[0] for b in band_list]
    assert "eutra" in band_kinds and "nr" in band_kinds

    # 3. EUTRA Container: UE-EUTRA-Capability
    eutra_wire = containers[2]["ue-CapabilityRAT-Container"]
    assert isinstance(eutra_wire, (bytes, bytearray)) and len(eutra_wire) > 0
    LTE_Cap = RRCLTE.EUTRA_RRC_Definitions.UE_EUTRA_Capability
    LTE_Cap.from_uper(eutra_wire)
    eutra_val = LTE_Cap.get_val()
    eutra_bands = [
        b["bandEUTRA"]
        for b in eutra_val.get("rf-Parameters", {}).get("supportedBandListEUTRA", [])
    ]
    assert eutra_bands == [1, 3, 8, 28], f"Expected LTE bands [1, 3, 8, 28], got {eutra_bands}"


# ---------------------------------------------------------------------------
# Test 2: RRC DCCH Codecs for Enquiry and Information
# ---------------------------------------------------------------------------
def test_2_rrc_capability_codecs():
    """Verify UECapabilityEnquiry and UECapabilityInformation encoding and decoding."""
    # 1. Enquiry
    enq_bytes = encode_rrc_ue_capability_enquiry(tx_id=2, rat_types=["nr", "eutra"])
    dec_enq = decode_rrc_ue_capability_enquiry(enq_bytes)
    assert dec_enq["message_type"] == "ueCapabilityEnquiry"
    assert dec_enq["tx_id"] == 2
    assert dec_enq["rat_types"] == ["nr", "eutra"]

    # Default Enquiry
    enq_def = encode_rrc_ue_capability_enquiry()
    dec_def = decode_rrc_ue_capability_enquiry(enq_def)
    assert dec_def["tx_id"] == 1
    assert dec_def["rat_types"] == ["nr", "eutra-nr", "eutra"]

    # Invalid tx_id
    with pytest.raises(ValueError, match="tx_id"):
        encode_rrc_ue_capability_enquiry(tx_id=4)
    with pytest.raises(ValueError, match="tx_id"):
        encode_rrc_ue_capability_enquiry(tx_id=-1)

    # 2. Information
    containers = build_ue_capability_containers()
    info_bytes = encode_rrc_ue_capability_information(tx_id=2, containers=containers)
    dec_info = decode_rrc_ue_capability_information(info_bytes)
    assert dec_info["message_type"] == "ueCapabilityInformation"
    assert dec_info["tx_id"] == 2
    assert len(dec_info["containers"]) == 3
    assert dec_info["containers"][0]["rat-Type"] == "nr"
    assert dec_info["containers"][1]["rat-Type"] == "eutra-nr"
    assert dec_info["containers"][2]["rat-Type"] == "eutra"


# ---------------------------------------------------------------------------
# Test 3: NGAP UERadioCapability Codecs
# ---------------------------------------------------------------------------
def test_3_ngap_capability_codecs():
    """Verify UERadioAccessCapabilityInformation UPER and NGAP UERadioCapabilityInfoIndication."""
    containers = build_ue_capability_containers()
    internode_wire = encode_ue_radio_access_capability_information(containers)
    assert isinstance(internode_wire, bytes) and len(internode_wire) > 0

    pdu = encode_ue_radio_capability_info_indication(
        amf_ue_ngap_id=42,
        ran_ue_ngap_id=101,
        ue_radio_capability=internode_wire,
    )
    assert isinstance(pdu, bytes) and len(pdu) > 0

    decoded = decode_ngap_pdu(pdu)
    assert decoded["msg_name"] == "UERadioCapabilityInfoIndication"
    assert decoded["procedure_code"] == 44
    assert decoded["named_ies"]["amf_ue_ngap_id"] == 42
    assert decoded["named_ies"]["ran_ue_ngap_id"] == 101
    assert decoded["named_ies"]["ue_radio_capability"] == internode_wire


# ---------------------------------------------------------------------------
# Test 4: Guard Tests (Enquiry before AS Security & UE Behavior)
# ---------------------------------------------------------------------------
def test_4_guard_enquiry_order_and_rejection():
    """Verify guards enforcing UECapabilityEnquiry order per TS 38.331 §5.6.1.1."""
    clock = LocalClock()
    sent_msgs = []

    class MockAir:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_msgs.append(m)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, air_client=MockAir(), require_ciphering=True)
    c_rnti = 0x0042
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "as_security_active": False,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }

    # 1. gNB must raise RuntimeError if enquiry triggered before AS security activation
    with pytest.raises(RuntimeError, match="Cannot send UECapabilityEnquiry before AS security activation"):
        gnb.send_ue_capability_enquiry(c_rnti)

    # 2. UE receiving enquiry before AS security must drop it and not respond
    ue = UeRrcConnController(
        ue_id="ue1",
        clock=clock,
        pci=1,
        air_client=MockAir(),
        require_ciphering=True,
    )
    ue.c_rnti = c_rnti
    ue.state = STATE_RRC_CONNECTED
    ue.as_security_active = False

    enq_raw = encode_rrc_ue_capability_enquiry(tx_id=1)
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "c_rnti": c_rnti,
        "pdcp_pdu": enq_raw.hex(),
    })
    assert len(sent_msgs) == 0, "UE must drop UECapabilityEnquiry received before AS security is active"


# ---------------------------------------------------------------------------
# Test 5: Defensive checks on oversized capability payloads (> 64 KiB)
# ---------------------------------------------------------------------------
def test_5_security_pitfall_oversized_capability_dropped(caplog):
    """Verify gNB defensively drops capability PDUs exceeding 64 KiB (TS 38.331 security pitfall)."""
    clock = LocalClock()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, require_ciphering=True)
    c_rnti = 0x0055
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "as_security_active": True,
        "srb1_pdcp": PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb"),
    }

    # 1. Direct codec guard: PDU > 64 KiB raises ValueError
    oversized_bytes = b"\x00" * 65537
    with pytest.raises(ValueError, match="exceeds maximum limit"):
        decode_rrc_ue_capability_information(oversized_bytes)

    # 2. gNB controller guard: dropped before decoding
    with caplog.at_level(logging.WARNING):
        res = gnb.handle_ul_dcch({
            "msg_type": "UL_DCCH_MESSAGE",
            "c_rnti": c_rnti,
            "ue_id": "ue1",
            "pdcp_pdu": (b"\x00" * 65601).hex(),
        })
    assert res is None, "gNB must discard oversized UL-DCCH PDUs"
    assert "capability_completed" not in gnb.ue_contexts[c_rnti]
    assert "exceeds 65600 bytes" in caplog.text, "gNB must log warning for PDCP PDU exceeding 65600 bytes (catches K4)"


# ---------------------------------------------------------------------------
# Test 6: End-to-End Live Integration and tshark Dissection
# ---------------------------------------------------------------------------
def test_6_t2_5a_integration_e2e_and_tshark(tmp_path):
    """Full live integration test through RACH, AKA, NAS SMC, AS SMC, and UE Capability.

    Captures pcapng and validates with Wireshark/tshark:
    - 1 frame nr-rrc.ueCapabilityInformation_element with supportedBandListNR (41, 78) and pdcp-Parameters.
    - NGAP UERadioCapabilityInfoIndication (procedureCode 44) carrying UERadioAccessCapabilityInformation.
    - 0 malformed packets, 0 expert warnings.
    - AMF stores exact UERadioCapability bytes in UE context.
    """
    pcap_path = str(tmp_path / "t2_5a_trace.pcapng")

    async def _run():
        clock = LocalClock()
        writer = PcapNGWriter(pcap_path)
        trace_events: List[Dict[str, Any]] = []

        def on_trace(event: Dict[str, Any]):
            trace_events.append(event)
            writer.write_event(event)

        # 1. Start core NFs (UDM, AUSF, AMF)
        udm = UdmServer(host=UDM_DEFAULT_IP, port=UDM_DEFAULT_PORT, subscribers_path="data/subscribers.yaml")
        await udm.start()

        ausf = AusfServer(host=AUSF_DEFAULT_IP, port=AUSF_DEFAULT_PORT, udm_url=f"http://{UDM_DEFAULT_IP}:{UDM_DEFAULT_PORT}")
        await ausf.start()

        amf = AmfN2Server(
            ip=AMF_DEFAULT_IP,
            port=AMF_DEFAULT_PORT,
            clock=clock,
            ausf_url=f"http://{AUSF_DEFAULT_IP}:{AUSF_DEFAULT_PORT}",
            trace_callback=on_trace,
            auto_smc=True,
            auto_ics=True,
        )
        await amf.start()

        # 2. Start real AirProcess medium
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            air_port = s.getsockname()[1]
        air_proc = AirProcess(host="127.0.0.1", port=air_port, clock=clock)
        air_proc.start()

        # 3. Connect gNB
        gnb_n2 = GnbN2Client(
            gnb_id=1,
            local_ip="127.0.0.2",
            amf_ip=AMF_DEFAULT_IP,
            amf_port=AMF_DEFAULT_PORT,
            clock=clock,
            trace_callback=on_trace,
        )
        gnb_air = AirClient(entity_id="gnb1", entity_type="gnb", air_port=air_port, pci=1, local_clock=clock)
        ue_air = AirClient(entity_id="ue_1", entity_type="ue", air_port=air_port, pci=1, local_clock=clock)

        try:
            assert await gnb_n2.setup() is True
            gnb_air.connect()
            gnb_rrc = GnbRrcConnController(
                cell_id="gnb1",
                clock=clock,
                pci=1,
                trace_callback=on_trace,
                n2_client=gnb_n2,
                air_client=gnb_air,
                require_ciphering=True,
                auto_capability_enquiry=True,
            )

            # 4. Connect UE and start connection
            usim = Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml")
            ue_air.connect()
            ue_rrc = UeRrcConnController(
                ue_id="1",
                clock=clock,
                pci=1,
                usim=usim,
                air_client=ue_air,
                trace_callback=on_trace,
                require_ciphering=True,
            )

            ue_rrc.start_connection()

            # 5. Wait for Capability Information and NGAP indication completion
            async def _wait_for_capability():
                while True:
                    if amf.ue_contexts:
                        amf_ctx = list(amf.ue_contexts.values())[0]
                        if amf_ctx.ue_radio_capability is not None:
                            return amf_ctx
                    await asyncio.sleep(0.02)

            amf_ctx = await asyncio.wait_for(_wait_for_capability(), timeout=6.0)

            # -------------------------------------------------------------------
            # Verification of state and data
            # -------------------------------------------------------------------
            assert amf_ctx.ue_radio_capability is not None
            assert len(amf_ctx.ue_radio_capability) > 0

            c_rnti = ue_rrc.c_rnti
            assert c_rnti in gnb_rrc.ue_contexts
            gnb_ctx = gnb_rrc.ue_contexts[c_rnti]
            assert gnb_ctx.get("capability_completed") is True
            assert gnb_ctx.get("ue_radio_capability") == amf_ctx.ue_radio_capability

            # Verify trace has both UECapabilityEnquiry and UECapabilityInformation
            enq_events = [e for e in trace_events if e.get("name") == "UECapabilityEnquiry"]
            info_events = [e for e in trace_events if e.get("name") == "UECapabilityInformation"]
            ngap_cap_events = [e for e in trace_events if e.get("name") == "UERadioCapabilityInfoIndication"]

            assert len(enq_events) >= 1, "Expected UECapabilityEnquiry in trace"
            assert len(info_events) >= 1, "Expected UECapabilityInformation in trace"
            assert len(ngap_cap_events) >= 1, "Expected UERadioCapabilityInfoIndication in trace"

        finally:
            try:
                ue_air.close()
                gnb_air.close()
                air_proc.stop()
            except Exception:
                pass
            await gnb_n2.disconnect()
            await amf.stop()
            await ausf.stop()
            await udm.stop()
            writer.close()

    asyncio.run(_run())

    # -----------------------------------------------------------------------
    # 6. Wireshark / tshark validation on generated PCAPNG
    # -----------------------------------------------------------------------
    if os.path.exists(TSHARK):
        # A. Malformed check
        r_mal = subprocess.run([TSHARK, "-r", pcap_path, "-Y", "_ws.malformed"], capture_output=True, text=True)
        assert not r_mal.stdout.strip(), f"Found malformed packets in tshark: {r_mal.stdout}"

        # B. Expert warnings check
        r_warn = subprocess.run(
            [TSHARK, "-r", pcap_path, "-Y", "_ws.expert.severity >= 6291456"],
            capture_output=True,
            text=True,
        )
        assert not r_warn.stdout.strip(), f"Found tshark expert warnings: {r_warn.stdout}"

        # C. Dissect UECapabilityInformation (1 frame, nr-rrc.ueCapabilityInformation_element)
        r_cap_elem = subprocess.run(
            [TSHARK, "-r", pcap_path, "-Y", "nr-rrc.ueCapabilityInformation_element"],
            capture_output=True,
            text=True,
        )
        assert r_cap_elem.stdout.strip(), "tshark did not find nr-rrc.ueCapabilityInformation_element"
        lines = [l for l in r_cap_elem.stdout.strip().splitlines() if l.strip()]
        assert len(lines) == 1, f"Expected exactly 1 frame of ueCapabilityInformation, got {len(lines)}"

        # D. Dissect NGAP UERadioCapabilityInfoIndication (procedureCode 44)
        r_ngap_cap = subprocess.run(
            [TSHARK, "-r", pcap_path, "-Y", "ngap.procedureCode == 44"],
            capture_output=True,
            text=True,
        )
        assert r_ngap_cap.stdout.strip(), "tshark did not find NGAP UERadioCapabilityInfoIndication (procedureCode 44)"

        # E. Detailed verification of bands in UECapabilityInformation
        r_bands = subprocess.run(
            [
                TSHARK, "-r", pcap_path,
                "-Y", "nr-rrc.ueCapabilityInformation_element",
                "-T", "fields",
                "-e", "nr-rrc.bandNR",
            ],
            capture_output=True,
            text=True,
        )
        band_out = r_bands.stdout.strip()
        assert "41" in band_out and "78" in band_out, f"Expected NR bands 41, 78 in tshark dissection, got '{band_out}'"



# ---------------------------------------------------------------------------
# Test 7: UE Capability RAT Filtering and Ordering (TS 38.331 §5.6.1.3 / Probe P214)
# ---------------------------------------------------------------------------
def test_7_ue_capability_rat_filtering_and_order():
    """UE returns containers only for the requested RATs in requested order."""
    from emu5g.ue.capability import build_ue_capability_containers
    from emu5g.rrc.nr_rrc_dcch import (
        encode_rrc_ue_capability_enquiry,
        decode_rrc_ue_capability_enquiry,
        decode_rrc_ue_capability_information,
    )
    from emu5g.ue.rrc_conn import UeRrcConnController
    from emu5g.ue.usim import Usim

    class DummyAir:
        def __init__(self):
            self.sock = object()
            self.sent = []
        def send(self, msg):
            self.sent.append(msg)

    clock = LocalClock()
    evs = []
    air = DummyAir()
    ue = UeRrcConnController(
        ue_id="ue_rat_test",
        clock=clock,
        usim=Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml"),
        air_client=air,
        trace_callback=evs.append,
    )

    # 1. Enquiry with rat_types=["nr"] -> UE returns only ["nr"] container (P214)
    enq_nr = decode_rrc_ue_capability_enquiry(encode_rrc_ue_capability_enquiry(tx_id=1, rat_types=["nr"]))
    ue._handle_ue_capability_enquiry(enq_nr)
    info_ev = [e for e in evs if e.get("name") == "UECapabilityInformation"]
    assert len(info_ev) == 1
    dec_info = decode_rrc_ue_capability_information(bytes.fromhex(info_ev[0]["raw_hex"]))
    rats = [c.get("rat-Type") for c in dec_info.get("containers", [])]
    assert rats == ["nr"], f"Expected ['nr'], got {rats}"

    # 2. Enquiry with rat_types=["eutra", "nr"] -> UE returns ["eutra", "nr"] in order
    evs.clear()
    enq_order = decode_rrc_ue_capability_enquiry(encode_rrc_ue_capability_enquiry(tx_id=2, rat_types=["eutra", "nr"]))
    ue._handle_ue_capability_enquiry(enq_order)
    info_ev = [e for e in evs if e.get("name") == "UECapabilityInformation"]
    assert len(info_ev) == 1
    dec_info = decode_rrc_ue_capability_information(bytes.fromhex(info_ev[0]["raw_hex"]))
    rats = [c.get("rat-Type") for c in dec_info.get("containers", [])]
    assert rats == ["eutra", "nr"], f"Expected ['eutra', 'nr'], got {rats}"


# ---------------------------------------------------------------------------
# Test 8: Unsolicited UECapabilityInformation Discarded (Probe P209b)
# ---------------------------------------------------------------------------
def test_8_unsolicited_capability_information_discarded():
    """gNB drops UECapabilityInformation when no enquiry is pending or tx_id mismatches."""
    from emu5g.rrc.nr_rrc_dcch import encode_rrc_ue_capability_information
    clock = LocalClock()
    sent_msgs = []

    class MockAir:
        def __init__(self):
            self.sock = object()
        def send(self, m):
            sent_msgs.append(m)

    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, air_client=MockAir(), require_ciphering=True)
    c_rnti = 0x0061
    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    ue_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "as_security_active": True,
        "capability_enquiry_pending": False,  # Unsolicited!
        "capability_enquiry_tx_id": 1,
        "srb1_pdcp": gnb_pdcp,
    }

    raw_info = encode_rrc_ue_capability_information(tx_id=1, containers=[])
    pdcp_pdu = ue_pdcp.send(raw_info)
    res = gnb.handle_ul_dcch({
        "msg_type": "UL_DCCH_MESSAGE",
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "pdcp_pdu": pdcp_pdu.hex(),
    })
    assert res is None, "gNB must discard unsolicited UECapabilityInformation"
    assert "capability_completed" not in gnb.ue_contexts[c_rnti]

    # Mismatched tx_id
    gnb.ue_contexts[c_rnti]["capability_enquiry_pending"] = True
    gnb.ue_contexts[c_rnti]["capability_enquiry_tx_id"] = 2
    raw_info_tx1 = encode_rrc_ue_capability_information(tx_id=1, containers=[])
    pdcp_pdu2 = ue_pdcp.send(raw_info_tx1)
    res = gnb.handle_ul_dcch({
        "msg_type": "UL_DCCH_MESSAGE",
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "pdcp_pdu": pdcp_pdu2.hex(),  # tx_id is 1 != 2
    })
    assert res is None, "gNB must discard UECapabilityInformation with mismatched tx_id"
    assert "capability_completed" not in gnb.ue_contexts[c_rnti]


# ---------------------------------------------------------------------------
# Test 9: Mutation K3 - gNB Drops UECapabilityInformation Before AS SMC
# ---------------------------------------------------------------------------
def test_9_mutation_k3_gnb_drops_information_before_as_smc():
    """Verify gNB drops UECapabilityInformation received before AS security is active (Mutation K3)."""
    from emu5g.rrc.nr_rrc_dcch import encode_rrc_ue_capability_information
    clock = LocalClock()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, require_ciphering=True)
    c_rnti = 0x0062
    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    ue_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "as_security_active": False,  # Not active!
        "capability_enquiry_pending": True,
        "capability_enquiry_tx_id": 1,
        "srb1_pdcp": gnb_pdcp,
    }

    raw_info = encode_rrc_ue_capability_information(tx_id=1, containers=[])
    pdcp_pdu = ue_pdcp.send(raw_info)
    res = gnb.handle_ul_dcch({
        "msg_type": "UL_DCCH_MESSAGE",
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "pdcp_pdu": pdcp_pdu.hex(),
    })
    assert res is None, "gNB must discard UECapabilityInformation before AS security is active"
    assert "capability_completed" not in gnb.ue_contexts[c_rnti]


# ---------------------------------------------------------------------------
# Test 10: Mutation K7 - gNB Drops ReconfigurationComplete When Not Pending
# ---------------------------------------------------------------------------
def test_10_mutation_k7_gnb_drops_reconfiguration_complete_when_not_pending():
    """Verify gNB drops RRCReconfigurationComplete when reconfiguration is not pending (Mutation K7)."""
    from emu5g.rrc.nr_rrc_dcch import encode_rrc_reconfiguration_complete
    clock = LocalClock()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, require_ciphering=True)
    c_rnti = 0x0063
    gnb_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb")
    ue_pdcp = PdcpEntity(rb_id=1, is_srb=True, entity_side="ue")
    gnb.ue_contexts[c_rnti] = {
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "as_security_active": True,
        "reconfiguration_pending": False,  # Not pending!
        "reconfiguration_tx_id": 1,
        "srb1_pdcp": gnb_pdcp,
    }

    raw_comp = encode_rrc_reconfiguration_complete(tx_id=1)
    pdcp_pdu = ue_pdcp.send(raw_comp)
    res = gnb.handle_ul_dcch({
        "msg_type": "UL_DCCH_MESSAGE",
        "c_rnti": c_rnti,
        "ue_id": "ue1",
        "pdcp_pdu": pdcp_pdu.hex(),
    })
    assert res is None, "gNB must discard RRCReconfigurationComplete when not pending"
    assert "reconfiguration_completed" not in gnb.ue_contexts[c_rnti]


# ---------------------------------------------------------------------------
# Test 11: Capability Config Path Resolution and Error Tolerance (Probe P215)
# ---------------------------------------------------------------------------
def test_11_capability_config_path_resolution_and_error_tolerance(monkeypatch):
    """Verify capability loading is robust to relative paths and working directory changes (P215)."""
    import os
    from emu5g.ue.capability import load_ue_capability_config, build_ue_capability_containers

    # 1. Change cwd to review/ and verify loading still succeeds via package root resolution
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    review_dir = os.path.join(root, "review")
    if os.path.isdir(review_dir):
        monkeypatch.chdir(review_dir)
        cfg = load_ue_capability_config("data/ue_capability.yaml")
        assert "nr" in cfg
        containers = build_ue_capability_containers(config_path="data/ue_capability.yaml")
        assert len(containers) >= 1

    # 2. Non-existent path returns empty containers without crashing
    containers = build_ue_capability_containers(config_path="nonexistent_path_test.yaml")
    assert containers == []
