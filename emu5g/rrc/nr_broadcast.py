"""NR RRC Broadcast System Information Encoding and Decoding (Task T0.6).

Covers:
- MIB (MasterInformationBlock) via BCCH-BCH-Message (TS 38.331 §6.2.2)
- SIB1 (SystemInformationBlockType1) via BCCH-DL-SCH-Message (TS 38.331 §6.2.2)
- SystemInformation (SIB2, SIB3, SIB4, SIB5) via BCCH-DL-SCH-Message (TS 38.331 §6.2.2)
- System Frame Number (SFN) derivation: 6 MSBs in MIB, 4 LSBs in physical layer / subframe timing.
"""

from binascii import hexlify, unhexlify
import logging
import threading
from typing import Any, Dict, List, Optional, Tuple

from pycrate_asn1dir import RRCNR

logger = logging.getLogger(__name__)

NR = RRCNR.NR_RRC_Definitions
from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK


def derive_full_sfn(sfn_msb_6bit: int, time_ms: int) -> int:
    """Derive full 10-bit System Frame Number (SFN) from MIB 6 MSBs and physical layer timing.

    3GPP TS 38.331 §6.2.2:
    - MIB conveys the 6 most significant bits of the 10-bit SFN (`systemFrameNumber BIT STRING (SIZE (6))`).
    - The 4 least significant bits (LSBs) are conveyed in the physical layer (PBCH transport block / frame timing).
    - In Emu5G virtual time, 1 radio frame = 10 ms.
    - SFN spans 0..1023 (1024 frames = 10.24 seconds period).

    Args:
        sfn_msb_6bit: The 6-bit MSB integer (0..63) from MIB.
        time_ms: Current virtual time in milliseconds.

    Returns:
        Full 10-bit SFN in range 0..1023.
    """
    sfn_lsb_4bit = (int(time_ms) // 10) & 0x0F
    full_sfn = ((sfn_msb_6bit & 0x3F) << 4) | sfn_lsb_4bit
    return full_sfn % 1024


def build_default_mib(
    sfn_msb: int = 0b100101,
    cell_barred: str = "notBarred",
    scs_common: str = "scs30or120",
    ssb_subcarrier_offset: int = 6,
    dmrs_typea_position: str = "pos2",
    pdcch_config_sib1_corset0: int = 12,
    pdcch_config_sib1_searchspace0: int = 0,
    intra_freq_reselection: str = "allowed",
) -> Dict[str, Any]:
    """Construct MIB ASN.1 dictionary per TS 38.331 §6.2.2."""
    return {
        "message": (
            "mib",
            {
                "systemFrameNumber": (sfn_msb & 0x3F, 6),
                "subCarrierSpacingCommon": scs_common,
                "ssb-SubcarrierOffset": ssb_subcarrier_offset,
                "dmrs-TypeA-Position": dmrs_typea_position,
                "pdcch-ConfigSIB1": {
                    "controlResourceSetZero": pdcch_config_sib1_corset0,
                    "searchSpaceZero": pdcch_config_sib1_searchspace0,
                },
                "cellBarred": cell_barred,
                "intraFreqReselection": intra_freq_reselection,
                "spare": (0, 1),
            },
        )
    }


def encode_mib(val: Optional[Dict[str, Any]] = None) -> bytes:
    """Encode MIB to UPER bytes."""
    if val is None:
        val = build_default_mib()
    with _ASN1_LOCK:
        NR.BCCH_BCH_Message.set_val(val)
        return NR.BCCH_BCH_Message.to_uper()


def decode_mib(raw: bytes) -> Dict[str, Any]:
    """Decode MIB from UPER bytes."""
    with _ASN1_LOCK:
        NR.BCCH_BCH_Message.from_uper(raw)
        return NR.BCCH_BCH_Message.get_val()


def build_default_sib1(
    q_rxlevmin: int = -60,  # Field value: -60 maps to -120 dBm (step 2 dBm)
    q_qualmin: int = -18,
    mcc: Tuple[int, int, int] = (0, 0, 1),
    mnc: Tuple[int, int] = (0, 1),
    tac: int = 1,
    cell_id: int = 1,
    cell_reserved: str = "notReserved",
    p_max: Optional[int] = 23,
) -> Dict[str, Any]:
    """Construct SIB1 ASN.1 dictionary per TS 38.331 §6.2.2.

    Note:
        `q-RxLevMin` has integer range -70..-22 (dBm = value * 2).
        For -120 dBm, `q_rxlevmin = -60`.
    """
    scc = {
        "downlinkConfigCommon": {
            "frequencyInfoDL": {
                "frequencyBandList": [{"freqBandIndicatorNR": 41}],
                "offsetToPointA": 24,
                "scs-SpecificCarrierList": [
                    {
                        "offsetToCarrier": 0,
                        "subcarrierSpacing": "kHz30",
                        "carrierBandwidth": 273,
                    }
                ],
            },
            "initialDownlinkBWP": {
                "genericParameters": {
                    "locationAndBandwidth": 1099,
                    "subcarrierSpacing": "kHz30",
                },
                "pdcch-ConfigCommon": (
                    "setup",
                    {
                        "controlResourceSetZero": 12,
                        "searchSpaceZero": 0,
                        "commonSearchSpaceList": [
                            {
                                "searchSpaceId": 1,
                                "controlResourceSetId": 0,
                                "monitoringSlotPeriodicityAndOffset": ("sl1", 0),
                                "monitoringSymbolsWithinSlot": (0x2000, 14),
                                "nrofCandidates": {
                                    "aggregationLevel1": "n0",
                                    "aggregationLevel2": "n0",
                                    "aggregationLevel4": "n1",
                                    "aggregationLevel8": "n0",
                                    "aggregationLevel16": "n0",
                                },
                                "searchSpaceType": (
                                    "common",
                                    {"dci-Format0-0-AndFormat1-0": {}},
                                ),
                            }
                        ],
                        "searchSpaceSIB1": 0,
                        "pagingSearchSpace": 1,
                        "ra-SearchSpace": 1,
                    },
                ),
            },
            "bcch-Config": {"modificationPeriodCoeff": "n4"},
            "pcch-Config": {
                "defaultPagingCycle": "rf128",
                "nAndPagingFrameOffset": ("oneT", 0),
                "ns": "one",
            },
        },
        "uplinkConfigCommon": {
            "frequencyInfoUL": {
                "scs-SpecificCarrierList": [
                    {
                        "offsetToCarrier": 0,
                        "subcarrierSpacing": "kHz30",
                        "carrierBandwidth": 273,
                    }
                ],
                "p-Max": p_max if p_max is not None else 23,
            },
            "initialUplinkBWP": {
                "genericParameters": {
                    "locationAndBandwidth": 1099,
                    "subcarrierSpacing": "kHz30",
                },
                "rach-ConfigCommon": (
                    "setup",
                    {
                        "rach-ConfigGeneric": {
                            "prach-ConfigurationIndex": 160,
                            "msg1-FDM": "one",
                            "msg1-FrequencyStart": 0,
                            "zeroCorrelationZoneConfig": 15,
                            "preambleReceivedTargetPower": -110,
                            "preambleTransMax": "n7",
                            "powerRampingStep": "dB4",
                            "ra-ResponseWindow": "sl20",
                        },
                        "ssb-perRACH-OccasionAndCB-PreamblesPerSSB": ("one", "n64"),
                        "ra-ContentionResolutionTimer": "sf64",
                        "prach-RootSequenceIndex": ("l139", 1),
                        "restrictedSetConfig": "unrestrictedSet",
                    },
                ),
            },
            "timeAlignmentTimerCommon": "infinity",
        },
        "ssb-PositionsInBurst": {"inOneGroup": (0x80, 8)},
        "ssb-PeriodicityServingCell": "ms20",
        "tdd-UL-DL-ConfigurationCommon": {
            "referenceSubcarrierSpacing": "kHz30",
            "pattern1": {
                "dl-UL-TransmissionPeriodicity": "ms5",
                "nrofDownlinkSlots": 7,
                "nrofDownlinkSymbols": 6,
                "nrofUplinkSlots": 2,
                "nrofUplinkSymbols": 4,
            },
        },
        "ss-PBCH-BlockPower": -16,
    }

    sib1 = {
        "cellSelectionInfo": {
            "q-RxLevMin": q_rxlevmin,
            "q-QualMin": q_qualmin,
        },
        "cellAccessRelatedInfo": {
            "plmn-IdentityInfoList": [
                {
                    "plmn-IdentityList": [{"mcc": list(mcc), "mnc": list(mnc)}],
                    "trackingAreaCode": (tac, 24),
                    "cellIdentity": (cell_id, 36),
                    "cellReservedForOperatorUse": cell_reserved,
                }
            ]
        },
        "si-SchedulingInfo": {
            "schedulingInfoList": [
                {
                    "si-BroadcastStatus": "broadcasting",
                    "si-Periodicity": "rf16",
                    "sib-MappingInfo": [{"type": "sibType2"}, {"type": "sibType3"}],
                },
                {
                    "si-BroadcastStatus": "broadcasting",
                    "si-Periodicity": "rf32",
                    "sib-MappingInfo": [{"type": "sibType4"}, {"type": "sibType5"}],
                },
            ],
            "si-WindowLength": "s20",
        },
        "servingCellConfigCommon": scc,
        "ue-TimersAndConstants": {
            "t300": "ms1000",
            "t301": "ms1000",
            "t310": "ms1000",
            "n310": "n1",
            "t311": "ms30000",
            "n311": "n1",
            "t319": "ms1000",
        },
    }

    return {"message": ("c1", ("systemInformationBlockType1", sib1))}


def encode_sib1(val: Optional[Dict[str, Any]] = None) -> bytes:
    """Encode SIB1 to UPER bytes."""
    if val is None:
        val = build_default_sib1()
    with _ASN1_LOCK:
        NR.BCCH_DL_SCH_Message.set_val(val)
        return NR.BCCH_DL_SCH_Message.to_uper()


def decode_sib1(raw: bytes) -> Dict[str, Any]:
    """Decode SIB1 from UPER bytes."""
    with _ASN1_LOCK:
        NR.BCCH_DL_SCH_Message.from_uper(raw)
        return NR.BCCH_DL_SCH_Message.get_val()


def build_default_sib2(
    q_hyst: str = "dB2",
    thresh_serving_low_p: int = 2,
    cell_reselection_priority: int = 7,
    q_rxlevmin: int = -60,
    s_intrasearch_p: int = 28,
    t_reselection_nr: int = 1,
) -> Dict[str, Any]:
    """Construct SIB2 ASN.1 dictionary per TS 38.331 §6.2.2."""
    return {
        "cellReselectionInfoCommon": {"q-Hyst": q_hyst},
        "cellReselectionServingFreqInfo": {
            "threshServingLowP": thresh_serving_low_p,
            "cellReselectionPriority": cell_reselection_priority,
        },
        "intraFreqCellReselectionInfo": {
            "q-RxLevMin": q_rxlevmin,
            "s-IntraSearchP": s_intrasearch_p,
            "t-ReselectionNR": t_reselection_nr,
            "deriveSSB-IndexFromCell": True,
        },
    }


def build_default_sib3(
    neigh_pci: int = 2,
    q_offset: str = "dB0",
    intra_freq_neigh_cell_list: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Construct SIB3 ASN.1 dictionary per TS 38.331 §6.2.2."""
    if intra_freq_neigh_cell_list is not None:
        return {"intraFreqNeighCellList": intra_freq_neigh_cell_list}
    return {
        "intraFreqNeighCellList": [
            {
                "physCellId": neigh_pci,
                "q-OffsetCell": q_offset,
            }
        ]
    }


def build_default_sib4(
    dl_carrier_freq: int = 640000,
    ssb_scs: str = "kHz30",
    q_rxlevmin: int = -60,
    t_reselection_nr: int = 1,
    thresh_x_high_p: int = 2,
    thresh_x_low_p: int = 2,
) -> Dict[str, Any]:
    """Construct SIB4 ASN.1 dictionary per TS 38.331 §6.2.2."""
    return {
        "interFreqCarrierFreqList": [
            {
                "dl-CarrierFreq": dl_carrier_freq,
                "ssbSubcarrierSpacing": ssb_scs,
                "deriveSSB-IndexFromCell": True,
                "q-RxLevMin": q_rxlevmin,
                "t-ReselectionNR": t_reselection_nr,
                "threshX-HighP": thresh_x_high_p,
                "threshX-LowP": thresh_x_low_p,
            }
        ]
    }


def build_default_sib5(
    t_reselection_eutra: int = 1,
) -> Dict[str, Any]:
    """Construct SIB5 ASN.1 dictionary per TS 38.331 §6.2.2."""
    return {
        "t-ReselectionEUTRA": t_reselection_eutra,
    }


def build_system_information(sib_type_and_info_list: Optional[List[Tuple[str, Any]]] = None) -> Dict[str, Any]:
    """Construct SystemInformation containing SIB2..5 per TS 38.331 §6.2.2."""
    if sib_type_and_info_list is None:
        sib_type_and_info_list = [
            ("sib2", build_default_sib2()),
            ("sib3", build_default_sib3()),
        ]

    si = {
        "criticalExtensions": (
            "systemInformation",
            {"sib-TypeAndInfo": sib_type_and_info_list},
        )
    }
    return {"message": ("c1", ("systemInformation", si))}


def encode_system_information(val: Optional[Dict[str, Any]] = None) -> bytes:
    """Encode SystemInformation to UPER bytes."""
    if val is None:
        val = build_system_information()
    with _ASN1_LOCK:
        NR.BCCH_DL_SCH_Message.set_val(val)
        return NR.BCCH_DL_SCH_Message.to_uper()


def decode_system_information(raw: bytes) -> Dict[str, Any]:
    """Decode SystemInformation from UPER bytes."""
    with _ASN1_LOCK:
        NR.BCCH_DL_SCH_Message.from_uper(raw)
        return NR.BCCH_DL_SCH_Message.get_val()
