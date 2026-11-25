"""Unit tests for TS 38.331 §5.3.10 MDT AS security activation enforcement."""

from __future__ import annotations

import pytest

from emu5g.common.simclock import LocalClock
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.rrc.nr_rrc_dcch import encode_ue_information_request
from emu5g.ue.rrc_conn import STATE_RRC_CONNECTED, UeRrcConnController


def test_t10_2_reject_pre_security_ue_information_request() -> None:
    """Verify gNB and UE enforce AS SecurityModeComplete before UEInformationRequest (TS 38.331 §5.3.10)."""
    clock = LocalClock()
    gnb = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
    c_rnti = 0x4601
    gnb.ue_contexts[c_rnti] = {"ue_id": "ue1", "as_security_active": False}

    with pytest.raises(RuntimeError, match="AS security activation"):
        gnb.send_ue_information_request(c_rnti=c_rnti, log_meas_report_req=True)

    with pytest.raises(RuntimeError, match="AS security activation"):
        gnb.send_logged_measurement_configuration(c_rnti=c_rnti)

    sent_air = []

    class _DummyAir:
        sock = True

        def send(self, msg):
            sent_air.append(msg)

    ue = UeRrcConnController(ue_id="ue1", clock=clock, air_client=_DummyAir())
    ue.state = STATE_RRC_CONNECTED
    ue.as_security_active = False
    ue.record_logged_measurement(x=10.0, y=20.0, rsrp=-85.0, rsrq=-10.0, rel_ts=500)
    pre_sec_req = encode_ue_information_request(tx_id=1, log_meas_report_req=True)
    ue.handle_incoming_message({
        "msg_type": "DL_DCCH_MESSAGE",
        "pci": 1,
        "srb_id": 1,
        "pdcp_pdu": pre_sec_req.hex(),
    })
    assert len(sent_air) == 0, "UE must reject UEInformationRequest received before AS security activation"
    assert len(ue.logged_measurements) == 1, "UE must retain logged measurements when rejecting pre-security request"
