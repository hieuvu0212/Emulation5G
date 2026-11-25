"""4G LTE Radio Resource Control (RRC) Codec per 3GPP TS 36.331.



Provides encoding and decoding for:

- Broadcast Channels:

  - MIB (MasterInformationBlock on BCCH-BCH)

  - SIB1 (SystemInformationBlockType1 on BCCH-DL-SCH)

  - SystemInformation (SIB2, SIB3, SIB6, SIB7 on BCCH-DL-SCH)

- RRC Connection Establishment:

  - RRCConnectionRequest (Msg3 on UL-CCCH)

  - RRCConnectionSetup (Msg4 on DL-CCCH)

  - RRCConnectionSetupComplete (Msg5 on UL-DCCH carrying dedicatedInfoNAS)

- Cell Selection Evaluation:

  - S-criterion calculator per TS 36.304 §5.2.3.2.

"""



from __future__ import annotations



import logging

from typing import Any, Dict, List, Optional, Tuple



import pycrate_asn1dir.RRCLTE as rrc

from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK



logger = logging.getLogger(__name__)

R = rrc.EUTRA_RRC_Definitions





def check_s_criterion(

    q_rxlevmeas_dbm: float,

    q_rxlevmin_dbm: float = -128.0,

    p_compensation_db: float = 0.0,

) -> Tuple[bool, float]:

    """Calculate LTE Cell Selection S-criterion per 3GPP TS 36.304 §5.2.3.2.



    Formula:

        Srxlev = Qrxlevmeas - (Qrxlevmin + Qrxlevminoffset) - Pcompensation - Qoffsettemp

    Simplified standard criterion:

        Srxlev = Qrxlevmeas - Qrxlevmin - Pcompensation > 0



    Args:

        q_rxlevmeas_dbm: Measured cell RX level value (RSRP in dBm).

        q_rxlevmin_dbm: Minimum required RX level in the cell (default -128 dBm).

        p_compensation_db: max(P_EMAX - P_PowerClass, 0) in dB (default 0.0 dB).



    Returns:

        (is_suitable, s_rxlev_value)

    """

    s_rxlev = q_rxlevmeas_dbm - q_rxlevmin_dbm - p_compensation_db

    is_suitable = s_rxlev > 0.0

    return is_suitable, s_rxlev





def build_mib(

    dl_bandwidth: str = "n50",

    phich_duration: str = "normal",

    phich_resource: str = "one",

    sfn: int = 16,

) -> bytes:

    """Encode LTE MIB (MasterInformationBlock) on BCCH-BCH per TS 36.331.



    Returns:

        UPER encoded bytes of BCCH-BCH-Message.

    """

    with _ASN1_LOCK:

        msg = R.BCCH_BCH_Message

        val = {

            "message": {

                "dl-Bandwidth": dl_bandwidth,

                "phich-Config": {

                    "phich-Duration": phich_duration,

                    "phich-Resource": phich_resource,

                },

                "systemFrameNumber": (sfn & 0xFF, 8),

                "schedulingInfoSIB1-BR-r13": 0,

                "systemInfoUnchanged-BR-r15": False,

                "partEARFCN-r17": ("spare", (0, 2)),

                "spare": (0, 1),

            }

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_mib(raw: bytes) -> Dict[str, Any]:

    """Decode LTE MIB from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.BCCH_BCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        mib = val.get("message", {})

        sfn_val, _ = mib.get("systemFrameNumber", (0, 8))

        return {

            "dl_bandwidth": mib.get("dl-Bandwidth"),

            "phich_duration": mib.get("phich-Config", {}).get("phich-Duration"),

            "phich_resource": mib.get("phich-Config", {}).get("phich-Resource"),

            "sfn": sfn_val,

        }





def build_sib1(

    plmn: str = "00101",

    tac: int = 1,

    cell_id: int = 1,

    q_rxlevmin: int = -128,

    freq_band_indicator: int = 7,

) -> bytes:

    """Encode LTE SIB1 (SystemInformationBlockType1) on BCCH-DL-SCH per TS 36.331.



    Args:

        plmn: PLMN ID string (e.g. "00101" or "001001").

        tac: 16-bit Tracking Area Code.

        cell_id: 28-bit Cell Identity.

        q_rxlevmin: Minimum required RX level in dBm (-140..-44, step 2 dB, encoded as val/2).

        freq_band_indicator: E-UTRA operating band (1..64).



    Returns:

        UPER encoded bytes of BCCH-DL-SCH-Message.

    """

    mcc_digits = [int(d) for d in plmn[:3]]

    mnc_digits = [int(d) for d in plmn[3:]]



    # TS 36.331: q-RxLevMin INTEGER (-70..-22), value in dBm = IE value * 2

    q_rxlevmin_ie = int(q_rxlevmin // 2)

    q_rxlevmin_ie = max(-70, min(-22, q_rxlevmin_ie))



    with _ASN1_LOCK:

        msg = R.BCCH_DL_SCH_Message

        val = {

            "message": (

                "c1",

                (

                    "systemInformationBlockType1",

                    {

                        "cellAccessRelatedInfo": {

                            "plmn-IdentityList": [

                                {

                                    "plmn-Identity": {

                                        "mcc": mcc_digits,

                                        "mnc": mnc_digits,

                                    },

                                    "cellReservedForOperatorUse": "notReserved",

                                }

                            ],

                            "trackingAreaCode": (tac & 0xFFFF, 16),

                            "cellIdentity": (cell_id & 0x0FFFFFFF, 28),

                            "cellBarred": "notBarred",

                            "intraFreqReselection": "allowed",

                            "csg-Indication": False,

                        },

                        "cellSelectionInfo": {

                            "q-RxLevMin": q_rxlevmin_ie,

                        },

                        "freqBandIndicator": freq_band_indicator,

                        "schedulingInfoList": [

                            {

                                "si-Periodicity": "rf16",

                                "sib-MappingInfo": ["sibType3", "sibType6", "sibType7"],

                            }

                        ],

                        "si-WindowLength": "ms20",

                        "systemInfoValueTag": 0,

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_sib1(raw: bytes) -> Dict[str, Any]:

    """Decode LTE SIB1 from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.BCCH_DL_SCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        sib1 = val["message"][1][1]

        cari = sib1.get("cellAccessRelatedInfo", {})

        plmn_info = cari.get("plmn-IdentityList", [{}])[0].get("plmn-Identity", {})

        mcc = "".join(str(d) for d in plmn_info.get("mcc", []))

        mnc = "".join(str(d) for d in plmn_info.get("mnc", []))

        tac_val, _ = cari.get("trackingAreaCode", (0, 16))

        cell_id_val, _ = cari.get("cellIdentity", (0, 28))

        q_rxlevmin_ie = sib1.get("cellSelectionInfo", {}).get("q-RxLevMin", -64)

        return {

            "plmn": f"{mcc}{mnc}",

            "tac": tac_val,

            "cell_id": cell_id_val,

            "q_rxlevmin_dbm": q_rxlevmin_ie * 2,

            "freq_band_indicator": sib1.get("freqBandIndicator"),

        }





def build_system_information(

    q_rxlevmin: int = -128,

) -> bytes:

    """Encode LTE SystemInformation (SIB2, SIB3, SIB6, SIB7) on BCCH-DL-SCH per TS 36.331.



    Returns:

        UPER encoded bytes of BCCH-DL-SCH-Message carrying SystemInformation.

    """

    q_rxlevmin_ie = int(q_rxlevmin // 2)

    q_rxlevmin_ie = max(-70, min(-22, q_rxlevmin_ie))



    with _ASN1_LOCK:

        msg = R.BCCH_DL_SCH_Message

        val = {

            "message": (

                "c1",

                (

                    "systemInformation",

                    {

                        "criticalExtensions": (

                            "systemInformation-r8",

                            {

                                "sib-TypeAndInfo": [

                                    (

                                        "sib2",

                                        {

                                            "radioResourceConfigCommon": {

                                                "rach-ConfigCommon": {

                                                    "preambleInfo": {

                                                        "numberOfRA-Preambles": "n52"

                                                    },

                                                    "powerRampingParameters": {

                                                        "powerRampingStep": "dB2",

                                                        "preambleInitialReceivedTargetPower": "dBm-104",

                                                    },

                                                    "ra-SupervisionInfo": {

                                                        "preambleTransMax": "n6",

                                                        "ra-ResponseWindowSize": "sf10",

                                                        "mac-ContentionResolutionTimer": "sf48",

                                                    },

                                                    "maxHARQ-Msg3Tx": 4,

                                                },

                                                "bcch-Config": {

                                                    "modificationPeriodCoeff": "n2"

                                                },

                                                "pcch-Config": {

                                                    "defaultPagingCycle": "rf128",

                                                    "nB": "oneT",

                                                },

                                                "prach-Config": {

                                                    "rootSequenceIndex": 22,

                                                    "prach-ConfigInfo": {

                                                        "prach-ConfigIndex": 3,

                                                        "highSpeedFlag": False,

                                                        "zeroCorrelationZoneConfig": 5,

                                                        "prach-FreqOffset": 0,

                                                    },

                                                },

                                                "pdsch-ConfigCommon": {

                                                    "referenceSignalPower": 18,

                                                    "p-b": 1,

                                                },

                                                "pusch-ConfigCommon": {

                                                    "pusch-ConfigBasic": {

                                                        "n-SB": 1,

                                                        "hoppingMode": "interSubFrame",

                                                        "pusch-HoppingOffset": 4,

                                                        "enable64QAM": False,

                                                    },

                                                    "ul-ReferenceSignalsPUSCH": {

                                                        "groupHoppingEnabled": False,

                                                        "groupAssignmentPUSCH": 0,

                                                        "sequenceHoppingEnabled": False,

                                                        "cyclicShift": 0,

                                                    },

                                                },

                                                "pucch-ConfigCommon": {

                                                    "deltaPUCCH-Shift": "ds1",

                                                    "nRB-CQI": 1,

                                                    "nCS-AN": 0,

                                                    "n1PUCCH-AN": 0,

                                                },

                                                "soundingRS-UL-ConfigCommon": ("release", 0),

                                                "uplinkPowerControlCommon": {

                                                    "p0-NominalPUSCH": -70,

                                                    "alpha": "al1",

                                                    "p0-NominalPUCCH": -96,

                                                    "deltaFList-PUCCH": {

                                                        "deltaF-PUCCH-Format1": "deltaF0",

                                                        "deltaF-PUCCH-Format1b": "deltaF1",

                                                        "deltaF-PUCCH-Format2": "deltaF0",

                                                        "deltaF-PUCCH-Format2a": "deltaF0",

                                                        "deltaF-PUCCH-Format2b": "deltaF0",

                                                    },

                                                    "deltaPreambleMsg3": 4,

                                                },

                                                "ul-CyclicPrefixLength": "len1",

                                            },

                                            "ue-TimersAndConstants": {

                                                "t300": "ms200",

                                                "t301": "ms200",

                                                "t310": "ms1000",

                                                "n310": "n1",

                                                "t311": "ms1000",

                                                "n311": "n1",

                                            },

                                            "freqInfo": {

                                                "ul-Bandwidth": "n50",

                                                "additionalSpectrumEmission": 1,

                                            },

                                            "timeAlignmentTimerCommon": "infinity",

                                        },

                                    ),

                                    (

                                        "sib3",

                                        {

                                            "cellReselectionInfoCommon": {

                                                "q-Hyst": "dB0"

                                            },

                                            "cellReselectionServingFreqInfo": {

                                                "s-NonIntraSearch": 10,

                                                "threshServingLow": 6,

                                                "cellReselectionPriority": 7,

                                            },

                                            "intraFreqCellReselectionInfo": {

                                                "q-RxLevMin": q_rxlevmin_ie,

                                                "s-IntraSearch": 10,

                                                "presenceAntennaPort1": False,

                                                "neighCellConfig": (0, 2),

                                                "t-ReselectionEUTRA": 2,

                                            },

                                        },

                                    ),

                                    (

                                        "sib6",

                                        {

                                            "t-ReselectionUTRA": 2,

                                        },

                                    ),

                                    (

                                        "sib7",

                                        {

                                            "t-ReselectionGERAN": 2,

                                        },

                                    ),

                                ],

                            },

                        ),

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_system_information(raw: bytes) -> Dict[str, Any]:

    """Decode LTE SystemInformation from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.BCCH_DL_SCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        si = val["message"][1][1]["criticalExtensions"][1]

        sib_list = si.get("sib-TypeAndInfo", [])

        contained = [item[0] for item in sib_list]

        return {

            "contained_sibs": contained,

            "sib_count": len(contained),

        }





def build_rrc_connection_request(

    ue_identity: int = 0x123456789A,

    establishment_cause: str = "mo-Signalling",

) -> bytes:

    """Encode RRCConnectionRequest (Msg3) on UL-CCCH per TS 36.331.



    Args:

        ue_identity: 40-bit random value.

        establishment_cause: e.g. 'mo-Signalling', 'emergency', 'highPriorityAccess'.



    Returns:

        UPER encoded bytes of UL-CCCH-Message.

    """

    with _ASN1_LOCK:

        msg = R.UL_CCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "rrcConnectionRequest",

                    {

                        "criticalExtensions": (

                            "rrcConnectionRequest-r8",

                            {

                                "ue-Identity": ("randomValue", (ue_identity & 0xFFFFFFFFFF, 40)),

                                "establishmentCause": establishment_cause,

                                "spare": (0, 1),

                            },

                        )

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_rrc_connection_request(raw: bytes) -> Dict[str, Any]:

    """Decode RRCConnectionRequest from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.UL_CCCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        req = val["message"][1][1]["criticalExtensions"][1]

        ue_id_choice = req["ue-Identity"]

        ue_id_val, _ = ue_id_choice[1]

        return {

            "ue_identity_type": ue_id_choice[0],

            "ue_identity": ue_id_val,

            "establishment_cause": req.get("establishmentCause"),

        }





def build_rrc_connection_setup(

    rrc_transaction_identifier: int = 1,

) -> bytes:

    """Encode RRCConnectionSetup (Msg4) on DL-CCCH per TS 36.331.



    Returns:

        UPER encoded bytes of DL-CCCH-Message.

    """

    with _ASN1_LOCK:

        msg = R.DL_CCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "rrcConnectionSetup",

                    {

                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,

                        "criticalExtensions": (

                            "c1",

                            (

                                "rrcConnectionSetup-r8",

                                {

                                    "radioResourceConfigDedicated": {

                                        "srb-ToAddModList": [

                                            {

                                                "srb-Identity": 1,

                                                "rlc-Config": (

                                                    "explicitValue",

                                                    (

                                                        "am",

                                                        {

                                                            "ul-AM-RLC": {

                                                                "t-PollRetransmit": "ms45",

                                                                "pollPDU": "pInfinity",

                                                                "pollByte": "kBinfinity",

                                                                "maxRetxThreshold": "t4",

                                                            },

                                                            "dl-AM-RLC": {

                                                                "t-Reordering": "ms35",

                                                                "t-StatusProhibit": "ms0",

                                                            },

                                                        },

                                                    ),

                                                ),

                                                "logicalChannelConfig": (

                                                    "explicitValue",

                                                    {

                                                        "ul-SpecificParameters": {

                                                            "priority": 1,

                                                            "prioritisedBitRate": "infinity",

                                                            "bucketSizeDuration": "ms50",

                                                            "logicalChannelGroup": 0,

                                                        }

                                                    },

                                                ),

                                            }

                                        ]

                                    }

                                },

                            ),

                        ),

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_rrc_connection_setup(raw: bytes) -> Dict[str, Any]:

    """Decode RRCConnectionSetup from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.DL_CCCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        setup = val["message"][1][1]

        return {

            "rrc_transaction_identifier": setup.get("rrc-TransactionIdentifier"),

        }





def build_rrc_connection_setup_complete(

    rrc_transaction_identifier: int = 1,

    nas_pdu: bytes = b"",

    selected_plmn_identity: int = 1,

) -> bytes:

    """Encode RRCConnectionSetupComplete (Msg5) on UL-DCCH per TS 36.331.



    Args:

        rrc_transaction_identifier: 0..3.

        nas_pdu: Dedicated NAS PDU bytes (e.g. Attach Request).

        selected_plmn_identity: 1-based index into PLMN list.



    Returns:

        UPER encoded bytes of UL-DCCH-Message.

    """

    with _ASN1_LOCK:

        msg = R.UL_DCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "rrcConnectionSetupComplete",

                    {

                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,

                        "criticalExtensions": (

                            "c1",

                            (

                                "rrcConnectionSetupComplete-r8",

                                {

                                    "selectedPLMN-Identity": selected_plmn_identity,

                                    "dedicatedInfoNAS": nas_pdu,

                                },

                            ),

                        ),

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_rrc_connection_setup_complete(raw: bytes) -> Dict[str, Any]:

    """Decode RRCConnectionSetupComplete from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.UL_DCCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        crit = val["message"][1][1]["criticalExtensions"]

        # crit is ('c1', ('rrcConnectionSetupComplete-r8', {...}))

        cmp_ie = crit[1][1]

        return {

            "rrc_transaction_identifier": val["message"][1][1].get("rrc-TransactionIdentifier"),

            "selected_plmn_identity": cmp_ie.get("selectedPLMN-Identity"),

            "dedicated_info_nas": bytes(cmp_ie.get("dedicatedInfoNAS", b"")),

        }





def build_rrc_connection_release(

    rrc_transaction_identifier: int = 0,

    release_cause: str = "other",

) -> bytes:

    """Encode LTE RRCConnectionRelease on DL-DCCH per TS 36.331 §6.2.2."""

    with _ASN1_LOCK:

        msg = R.DL_DCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "rrcConnectionRelease",

                    {

                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,

                        "criticalExtensions": (

                            "c1",

                            (

                                "rrcConnectionRelease-r8",

                                {

                                    "releaseCause": release_cause,

                                },

                            ),

                        ),

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_rrc_connection_release(raw: bytes) -> Dict[str, Any]:

    """Decode LTE RRCConnectionRelease from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.DL_DCCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        rel_info = val["message"][1][1]

        crit = rel_info["criticalExtensions"][1][1]

        return {

            "rrc_transaction_identifier": rel_info.get("rrc-TransactionIdentifier"),

            "release_cause": crit.get("releaseCause"),

        }





def build_rrc_paging(

    mmec: int = 1,

    m_tmsi: int = 1,

    cn_domain: str = "ps",

) -> bytes:

    """Encode LTE RRC Paging on PCCH per TS 36.331 §6.2.2."""

    with _ASN1_LOCK:

        msg = R.PCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "paging",

                    {

                        "pagingRecordList": [

                            {

                                "ue-Identity": (

                                    "s-TMSI",

                                    {

                                        "mmec": (mmec & 0xFF, 8),

                                        "m-TMSI": (m_tmsi & 0xFFFFFFFF, 32),

                                    },

                                ),

                                "cn-Domain": cn_domain,

                            }

                        ]

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_rrc_paging(raw: bytes) -> Dict[str, Any]:

    """Decode LTE RRC Paging from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.PCCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        pag_info = val["message"][1][1]

        records = pag_info.get("pagingRecordList", [])

        result_records = []

        for rec in records:

            ue_id_type, ue_id_val = rec.get("ue-Identity", (None, {}))

            rec_dict = {

                "ue_identity_type": ue_id_type,

                "cn_domain": rec.get("cn-Domain"),

            }

            if ue_id_type == "s-TMSI":

                rec_dict["mmec"] = ue_id_val.get("mmec", (0, 8))[0]

                rec_dict["m_tmsi"] = ue_id_val.get("m-TMSI", (0, 32))[0]

            result_records.append(rec_dict)

        return {

            "paging_record_list": result_records,

        }





def build_rrc_connection_reconfiguration_meas_config(

    rrc_transaction_identifier: int = 0,

    gap_pattern: str = "gp0",

    gap_offset: int = 0,

    carrier_freq: int = 1850,

    a3_offset_half_db: int = 4,

) -> bytes:

    """Encode LTE RRCConnectionReconfiguration with Event A3 measConfig (TS 36.331 §6.2.2)."""

    with _ASN1_LOCK:

        msg = R.DL_DCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "rrcConnectionReconfiguration",

                    {

                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,

                        "criticalExtensions": (

                            "c1",

                            (

                                "rrcConnectionReconfiguration-r8",

                                {

                                    "measConfig": {

                                        "measObjectToAddModList": [

                                            {

                                                "measObjectId": 1,

                                                "measObject": (

                                                    "measObjectEUTRA",

                                                    {

                                                        "carrierFreq": carrier_freq,

                                                        "allowedMeasBandwidth": "mbw50",

                                                        "presenceAntennaPort1": False,

                                                        "neighCellConfig": (1, 2),

                                                    },

                                                ),

                                            }

                                        ],

                                        "reportConfigToAddModList": [

                                            {

                                                "reportConfigId": 1,

                                                "reportConfig": (

                                                    "reportConfigEUTRA",

                                                    {

                                                        "triggerType": (

                                                            "event",

                                                            {

                                                                "eventId": (

                                                                    "eventA3",

                                                                    {

                                                                        "a3-Offset": a3_offset_half_db,

                                                                        "reportOnLeave": False,

                                                                    },

                                                                ),

                                                                "hysteresis": 0,

                                                                "timeToTrigger": "ms40",

                                                            },

                                                        ),

                                                        "triggerQuantity": "rsrp",

                                                        "reportQuantity": "both",

                                                        "maxReportCells": 4,

                                                        "reportInterval": "ms480",

                                                        "reportAmount": "r4",

                                                    },

                                                ),

                                            }

                                        ],

                                        "measIdToAddModList": [

                                            {"measId": 1, "measObjectId": 1, "reportConfigId": 1}

                                        ],

                                        "measGapConfig": (

                                            "setup",

                                            {"gapOffset": (gap_pattern, gap_offset)},

                                        ),

                                    }

                                },

                            ),

                        ),

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def build_rrc_connection_reconfiguration_release_bearer(

    rrc_transaction_identifier: int = 2,

    drb_id: int = 2,

) -> bytes:

    """Encode LTE RRCConnectionReconfiguration releasing DRB (TS 36.331 §6.2.2)."""

    with _ASN1_LOCK:

        msg = R.DL_DCCH_Message

        msg.set_val({

            "message": (

                "c1",

                (

                    "rrcConnectionReconfiguration",

                    {

                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,

                        "criticalExtensions": (

                            "c1",

                            (

                                "rrcConnectionReconfiguration-r8",

                                {

                                    "radioResourceConfigDedicated": {

                                        "drb-ToReleaseList": [drb_id],

                                    }

                                },

                            ),

                        ),

                    },

                ),

            )

        })

        return msg.to_uper()





def build_rrc_connection_reconfiguration_mobility(

    rrc_transaction_identifier: int = 1,

    target_phys_cell_id: int = 2,

    c_rnti: int = 0x1234,

) -> bytes:

    """Encode LTE RRCConnectionReconfiguration with mobilityControlInfo (TS 36.331 §6.2.2)."""

    with _ASN1_LOCK:

        msg = R.DL_DCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "rrcConnectionReconfiguration",

                    {

                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,

                        "criticalExtensions": (

                            "c1",

                            (

                                "rrcConnectionReconfiguration-r8",

                                {

                                    "mobilityControlInfo": {

                                        "targetPhysCellId": target_phys_cell_id,

                                        "t304": "ms1000",

                                        "newUE-Identity": (c_rnti & 0xFFFF, 16),

                                        "radioResourceConfigCommon": {

                                            "prach-Config": {

                                                "rootSequenceIndex": 22,

                                                "prach-ConfigInfo": {

                                                    "prach-ConfigIndex": 0,

                                                    "highSpeedFlag": False,

                                                    "zeroCorrelationZoneConfig": 5,

                                                    "prach-FreqOffset": 2,

                                                },

                                            },

                                            "pusch-ConfigCommon": {

                                                "pusch-ConfigBasic": {

                                                    "n-SB": 1,

                                                    "hoppingMode": "interSubFrame",

                                                    "pusch-HoppingOffset": 2,

                                                    "enable64QAM": False,

                                                },

                                                "ul-ReferenceSignalsPUSCH": {

                                                    "groupHoppingEnabled": False,

                                                    "groupAssignmentPUSCH": 0,

                                                    "sequenceHoppingEnabled": False,

                                                    "cyclicShift": 0,

                                                },

                                            },

                                            "ul-CyclicPrefixLength": "len1",

                                        },

                                    }

                                },

                            ),

                        ),

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def build_measurement_report(

    meas_id: int = 1,

    pcell_rsrp: int = 60,

    pcell_rsrq: int = 20,

    target_phys_cell_id: int = 2,

    target_rsrp: int = 75,

    target_rsrq: int = 25,

) -> bytes:

    """Encode LTE MeasurementReport on UL-DCCH (TS 36.331 §6.2.2)."""

    with _ASN1_LOCK:

        msg = R.UL_DCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "measurementReport",

                    {

                        "criticalExtensions": (

                            "c1",

                            (

                                "measurementReport-r8",

                                {

                                    "measResults": {

                                        "measId": meas_id,

                                        "measResultPCell": {

                                            "rsrpResult": pcell_rsrp,

                                            "rsrqResult": pcell_rsrq,

                                        },

                                        "measResultNeighCells": (

                                            "measResultListEUTRA",

                                            [

                                                {

                                                    "physCellId": target_phys_cell_id,

                                                    "measResult": {

                                                        "rsrpResult": target_rsrp,

                                                        "rsrqResult": target_rsrq,

                                                    },

                                                }

                                            ],

                                        ),

                                    }

                                },

                            ),

                        )

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()





def decode_measurement_report(raw: bytes) -> Dict[str, Any]:

    """Decode LTE MeasurementReport from UPER bytes."""

    with _ASN1_LOCK:

        msg = R.UL_DCCH_Message

        msg.from_uper(raw)

        val = msg.get_val()

        r8 = val["message"][1][1]["criticalExtensions"][1][1]["measResults"]

        meas_id = r8.get("measId")

        pcell = r8.get("measResultPCell", {})

        neigh = r8.get("measResultNeighCells")

        target_pci = None

        target_rsrp = None

        if neigh and neigh[0] == "measResultListEUTRA" and neigh[1]:

            first_neigh = neigh[1][0]

            target_pci = first_neigh.get("physCellId")

            target_rsrp = first_neigh.get("measResult", {}).get("rsrpResult")

        return {

            "meas_id": meas_id,

            "pcell_rsrp": pcell.get("rsrpResult"),

            "pcell_rsrq": pcell.get("rsrqResult"),

            "target_pci": target_pci,

            "target_rsrp": target_rsrp,

        }





def build_rrc_connection_reconfiguration_dedicated_bearer(

    rrc_transaction_identifier: int = 1,

    drb_id: int = 2,

    eps_bearer_id: int = 6,

    qci: int = 1,

) -> bytes:

    """Encode LTE RRCConnectionReconfiguration adding dedicated radio bearer (TS 36.331 §6.2.2)."""

    with _ASN1_LOCK:

        msg = R.DL_DCCH_Message

        val = {

            "message": (

                "c1",

                (

                    "rrcConnectionReconfiguration",

                    {

                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,

                        "criticalExtensions": (

                            "c1",

                            (

                                "rrcConnectionReconfiguration-r8",

                                {

                                    "radioResourceConfigDedicated": {

                                        "drb-ToAddModList": [

                                            {

                                                "drb-Identity": drb_id,

                                                "eps-BearerIdentity": eps_bearer_id,

                                                "rlc-Config": (

                                                    "um-Bi-Directional",

                                                    {

                                                        "ul-UM-RLC": {"sn-FieldLength": "size10"},

                                                        "dl-UM-RLC": {"sn-FieldLength": "size10", "t-Reordering": "ms50"},

                                                    },

                                                ),

                                                "logicalChannelIdentity": drb_id + 2,

                                                "logicalChannelConfig": {

                                                    "ul-SpecificParameters": {

                                                        "priority": 2,

                                                        "prioritisedBitRate": "kBps64",

                                                        "bucketSizeDuration": "ms100",

                                                        "logicalChannelGroup": 1,

                                                    }

                                                },

                                            }

                                        ]

                                    }

                                },

                            ),

                        ),

                    },

                ),

            )

        }

        msg.set_val(val)

        return msg.to_uper()




def build_rrc_security_mode_command(
    rrc_transaction_identifier: int = 0,
    ciphering_alg: str = "eea2",
    integrity_alg: str = "eia2",
) -> bytes:
    """Encode LTE RRC SecurityModeCommand on DL-DCCH (TS 36.331 §6.2.2)."""
    with _ASN1_LOCK:
        msg = R.DL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "securityModeCommand",
                    {
                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                        "criticalExtensions": (
                            "c1",
                            (
                                "securityModeCommand-r8",
                                {
                                    "securityConfigSMC": {
                                        "securityAlgorithmConfig": {
                                            "cipheringAlgorithm": ciphering_alg,
                                            "integrityProtAlgorithm": integrity_alg,
                                        }
                                    }
                                },
                            ),
                        ),
                    },
                ),
            )
        })
        return msg.to_uper()


def build_rrc_security_mode_complete(rrc_transaction_identifier: int = 0) -> bytes:
    """Encode LTE RRC SecurityModeComplete on UL-DCCH (TS 36.331 §6.2.2)."""
    with _ASN1_LOCK:
        msg = R.UL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "securityModeComplete",
                    {
                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                        "criticalExtensions": ("securityModeComplete-r8", {}),
                    },
                ),
            )
        })
        return msg.to_uper()


def build_ue_capability_enquiry(rrc_transaction_identifier: int = 0) -> bytes:
    """Encode LTE RRC UECapabilityEnquiry on DL-DCCH (TS 36.331 §6.2.2)."""
    with _ASN1_LOCK:
        msg = R.DL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "ueCapabilityEnquiry",
                    {
                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                        "criticalExtensions": (
                            "c1",
                            (
                                "ueCapabilityEnquiry-r8",
                                {"ue-CapabilityRequest": ["eutra"]},
                            ),
                        ),
                    },
                ),
            )
        })
        return msg.to_uper()


def build_ue_capability_information(rrc_transaction_identifier: int = 0) -> bytes:
    """Encode LTE RRC UECapabilityInformation on UL-DCCH (TS 36.331 §6.2.2)."""
    with _ASN1_LOCK:
        rohc_keys = list(R.PDCP_Parameters._cont["supportedROHC-Profiles"]._cont.keys())
        cap_eutra = R.UE_EUTRA_Capability
        cap_eutra.set_val({
            "accessStratumRelease": "rel10",
            "ue-Category": 4,
            "pdcp-Parameters": {
                "supportedROHC-Profiles": {k: False for k in rohc_keys},
                "maxNumberROHC-ContextSessions": "cs4",
            },
            "phyLayerParameters": {
                "ue-TxAntennaSelectionSupported": False,
                "ue-SpecificRefSigsSupported": False,
            },
            "rf-Parameters": {
                "supportedBandListEUTRA": [{"bandEUTRA": 3, "halfDuplex": False}],
            },
            "measParameters": {
                "bandListEUTRA": [{"interFreqBandList": [{"interFreqNeedForGaps": False}]}],
            },
            "interRAT-Parameters": {},
        })
        cap_bytes = cap_eutra.to_uper()
        msg = R.UL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "ueCapabilityInformation",
                    {
                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                        "criticalExtensions": (
                            "c1",
                            (
                                "ueCapabilityInformation-r8",
                                {
                                    "ue-CapabilityRAT-ContainerList": [
                                        {"rat-Type": "eutra", "ueCapabilityRAT-Container": cap_bytes}
                                    ]
                                },
                            ),
                        ),
                    },
                ),
            )
        })
        return msg.to_uper()


def build_rrc_connection_reconfiguration_attach(
    rrc_transaction_identifier: int = 1,
    drb_id: int = 1,
    eps_bearer_id: int = 5,
    nas_pdu: Optional[bytes] = None,
) -> bytes:
    """Encode LTE RRCConnectionReconfiguration establishing DRB1 and optionally carrying NAS Attach Accept."""
    with _ASN1_LOCK:
        r8_ies: Dict[str, Any] = {
            "radioResourceConfigDedicated": {
                "drb-ToAddModList": [
                    {
                        "eps-BearerIdentity": eps_bearer_id,
                        "drb-Identity": drb_id,
                        "pdcp-Config": {
                            "discardTimer": "infinity",
                            "rlc-AM": {"statusReportRequired": True},
                            "headerCompression": ("notUsed", 0),
                        },
                        "rlc-Config": (
                            "am",
                            {
                                "ul-AM-RLC": {
                                    "t-PollRetransmit": "ms45",
                                    "pollPDU": "p32",
                                    "pollByte": "kB25",
                                    "maxRetxThreshold": "t4",
                                },
                                "dl-AM-RLC": {
                                    "t-Reordering": "ms35",
                                    "t-StatusProhibit": "ms0",
                                },
                            },
                        ),
                        "logicalChannelIdentity": drb_id + 2,
                        "logicalChannelConfig": {
                            "ul-SpecificParameters": {
                                "priority": 5,
                                "prioritisedBitRate": "kBps8",
                                "bucketSizeDuration": "ms100",
                                "logicalChannelGroup": 1,
                            }
                        },
                    }
                ]
            }
        }
        if nas_pdu:
            r8_ies["dedicatedInfoNASList"] = [nas_pdu]

        msg = R.DL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "rrcConnectionReconfiguration",
                    {
                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                        "criticalExtensions": ("c1", ("rrcConnectionReconfiguration-r8", r8_ies)),
                    },
                ),
            )
        })
        return msg.to_uper()


def build_rrc_connection_reconfiguration_complete(rrc_transaction_identifier: int = 1) -> bytes:
    """Encode LTE RRCConnectionReconfigurationComplete on UL-DCCH (TS 36.331 §6.2.2)."""
    with _ASN1_LOCK:
        msg = R.UL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "rrcConnectionReconfigurationComplete",
                    {
                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                        "criticalExtensions": ("rrcConnectionReconfigurationComplete-r8", {}),
                    },
                ),
            )
        })
        return msg.to_uper()


def build_dl_information_transfer(nas_pdu: bytes, rrc_transaction_identifier: int = 0) -> bytes:
    """Encode LTE DLInformationTransfer carrying dedicatedInfoNAS on DL-DCCH."""
    with _ASN1_LOCK:
        msg = R.DL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "dlInformationTransfer",
                    {
                        "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                        "criticalExtensions": (
                            "c1",
                            (
                                "dlInformationTransfer-r8",
                                {"dedicatedInfoType": ("dedicatedInfoNAS", nas_pdu)},
                            ),
                        ),
                    },
                ),
            )
        })
        return msg.to_uper()


def build_ul_information_transfer(nas_pdu: bytes) -> bytes:
    """Encode LTE ULInformationTransfer carrying dedicatedInfoNAS on UL-DCCH."""
    with _ASN1_LOCK:
        msg = R.UL_DCCH_Message
        msg.set_val({
            "message": (
                "c1",
                (
                    "ulInformationTransfer",
                    {
                        "criticalExtensions": (
                            "c1",
                            (
                                "ulInformationTransfer-r8",
                                {"dedicatedInfoType": ("dedicatedInfoNAS", nas_pdu)},
                            ),
                        ),
                    },
                ),
            )
        })
        return msg.to_uper()


def decode_rrc_dl_dcch(raw: bytes) -> Dict[str, Any]:
    """Decode any LTE DL-DCCH-Message into message type and key fields."""
    with _ASN1_LOCK:
        msg = R.DL_DCCH_Message
        msg.from_uper(raw)
        val = msg.get_val()
        c1 = val.get("message", (None, (None, {})))[1]
        mtype, body = c1[0], c1[1]
        res: Dict[str, Any] = {
            "msg_type": mtype,
            "rrc_transaction_identifier": body.get("rrc-TransactionIdentifier", 0),
        }
        if mtype == "rrcConnectionReconfiguration":
            crit = body.get("criticalExtensions", (None, (None, {})))
            r8 = crit[1][1] if crit[0] == "c1" else {}
            res["nas_pdu_list"] = list(r8.get("dedicatedInfoNASList", []))
            rrc_ded = r8.get("radioResourceConfigDedicated", {})
            drbs = rrc_ded.get("drb-ToAddModList", [])
            res["drb_ids"] = [d.get("drb-Identity") for d in drbs]
            res["eps_bearer_ids"] = [d.get("eps-BearerIdentity") for d in drbs]
            res["eps_bearer_id"] = res["eps_bearer_ids"][0] if res["eps_bearer_ids"] else None
            res["drb_to_release_list"] = list(rrc_ded.get("drb-ToReleaseList", []))
            if "measConfig" in r8:
                mc = r8["measConfig"]
                res["meas_config"] = mc
                for rc in mc.get("reportConfigToAddModList", []):
                    r_ch = rc.get("reportConfig", ())
                    if len(r_ch) == 2 and r_ch[0] == "reportConfigInterRAT":
                        tt = r_ch[1].get("triggerType", ())
                        if len(tt) == 2 and tt[0] == "event":
                            ev = tt[1].get("eventId", ())
                            if len(ev) == 2 and ev[0] == "eventB1-NR-r15":
                                thr = ev[1].get("b1-ThresholdNR-r15", ())
                                mid = next((m.get("measId") for m in mc.get("measIdToAddModList", []) if m.get("reportConfigId") == rc.get("reportConfigId")), 2)
                                res["b1_nr_meas_config"] = {
                                    "meas_id": mid,
                                    "b1_threshold_rsrp": thr[1] if len(thr) == 2 else 70,
                                }
            ext = r8
            while isinstance(ext, dict) and "nonCriticalExtension" in ext:
                ext = ext["nonCriticalExtension"]
                if isinstance(ext, dict) and "nr-Config-r15" in ext:
                    nr_cfg = ext["nr-Config-r15"]
                    if isinstance(nr_cfg, tuple) and nr_cfg[0] == "setup":
                        setup_d = nr_cfg[1]
                        scg_b = bytes(setup_d.get("nr-SecondaryCellGroupConfig-r15", b""))
                        rb_b = bytes(ext.get("nr-RadioBearerConfig1-r15", b""))
                        res["nr_config"] = {
                            "sk_counter": ext.get("sk-Counter-r15", 1),
                            "nr_scg_config": scg_b,
                            "nr_rb_config": rb_b,
                        }
                    break
            if "mobilityControlInfo" in r8:
                mob = r8["mobilityControlInfo"]
                res["mobility_control_info"] = {
                    "target_phys_cell_id": mob.get("targetPhysCellId"),
                    "c_rnti": mob.get("newUE-Identity"),
                }
        elif mtype == "dlInformationTransfer":
            crit = body.get("criticalExtensions", (None, (None, {})))
            r8 = crit[1][1] if crit[0] == "c1" else {}
            dit = r8.get("dedicatedInfoType")
            if isinstance(dit, tuple) and dit[0] == "dedicatedInfoNAS":
                res["nas_pdu"] = dit[1]
        elif mtype == "rrcConnectionRelease":
            crit = body.get("criticalExtensions", (None, (None, {})))
            r8 = crit[1][1] if crit[0] == "c1" else {}
            res["release_cause"] = r8.get("releaseCause", "other")
        return res


def decode_rrc_ul_dcch(raw: bytes) -> Dict[str, Any]:
    """Decode any LTE UL-DCCH-Message into message type and key fields."""
    with _ASN1_LOCK:
        msg = R.UL_DCCH_Message
        msg.from_uper(raw)
        val = msg.get_val()
        c1 = val.get("message", (None, (None, {})))[1]
        mtype, body = c1[0], c1[1]
        res: Dict[str, Any] = {
            "msg_type": mtype,
            "rrc_transaction_identifier": body.get("rrc-TransactionIdentifier", 0),
        }
        if mtype == "ulInformationTransfer":
            crit = body.get("criticalExtensions", (None, (None, {})))
            r8 = crit[1][1] if crit[0] == "c1" else {}
            dit = r8.get("dedicatedInfoType")
            if isinstance(dit, tuple) and dit[0] == "dedicatedInfoNAS":
                res["nas_pdu"] = dit[1]
        elif mtype == "rrcConnectionSetupComplete":
            crit = body.get("criticalExtensions", (None, (None, {})))
            r8 = crit[1][1] if crit[0] == "c1" else {}
            res["nas_pdu"] = r8.get("dedicatedInfoNAS", b"")
        elif mtype == "measurementReport":
            crit = body.get("criticalExtensions", (None, (None, {})))
            r8 = crit[1][1] if crit[0] == "c1" else {}
            meas_results = r8.get("measResults", {})
            target_pci = None
            target_rsrp = None
            neigh = meas_results.get("measResultNeighCells")
            nr_neighbors = []
            if neigh and neigh[0] == "measResultListEUTRA" and neigh[1]:
                first_neigh = neigh[1][0]
                target_pci = first_neigh.get("physCellId")
                target_rsrp = first_neigh.get("measResult", {}).get("rsrpResult")
            elif neigh and neigh[0] == "measResultNeighCellListNR-r15" and neigh[1]:
                for n_item in neigh[1]:
                    nr_neighbors.append({
                        "pci": n_item.get("pci-r15"),
                        "rsrp": n_item.get("measResultCell-r15", {}).get("rsrpResult-r15"),
                        "rsrq": n_item.get("measResultCell-r15", {}).get("rsrqResult-r15"),
                    })
                target_pci = nr_neighbors[0]["pci"]
                target_rsrp = nr_neighbors[0]["rsrp"]
            res["meas_results"] = {
                "meas_id": meas_results.get("measId"),
                "pcell_rsrp": meas_results.get("measResultPCell", {}).get("rsrpResult"),
                "target_pci": target_pci,
                "target_rsrp": target_rsrp,
                "nr_neighbors": nr_neighbors,
            }
        return res

def build_rrc_connection_reconfiguration_b1_nr(
    rrc_transaction_identifier: int = 2,
    meas_id: int = 2,
    meas_obj_id: int = 2,
    report_cfg_id: int = 2,
    carrier_freq_nr: int = 636666,
    b1_threshold_nr_rsrp: int = 70,
) -> bytes:
    """Encode LTE DL-DCCH RRCConnectionReconfiguration configuring Event B1 for NR (TS 36.331)."""
    with _ASN1_LOCK:
        msg = R.DL_DCCH_Message
        msg.set_val({
            "message": ("c1", ("rrcConnectionReconfiguration", {
                "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                "criticalExtensions": ("c1", ("rrcConnectionReconfiguration-r8", {
                    "measConfig": {
                        "measObjectToAddModList": [{
                            "measObjectId": meas_obj_id,
                            "measObject": ("measObjectNR-r15", {
                                "carrierFreq-r15": carrier_freq_nr,
                                "rs-ConfigSSB-r15": {
                                    "measTimingConfig-r15": {
                                        "periodicityAndOffset-r15": ("sf20-r15", 0),
                                        "ssb-Duration-r15": "sf1",
                                    },
                                    "subcarrierSpacingSSB-r15": "kHz30",
                                },
                                "quantityConfigSet-r15": 1,
                            }),
                        }],
                        "reportConfigToAddModList": [{
                            "reportConfigId": report_cfg_id,
                            "reportConfig": ("reportConfigInterRAT", {
                                "triggerType": ("event", {
                                    "eventId": ("eventB1-NR-r15", {
                                        "b1-ThresholdNR-r15": ("nr-RSRP-r15", b1_threshold_nr_rsrp),
                                        "reportOnLeave-r15": False,
                                    }),
                                    "hysteresis": 2,
                                    "timeToTrigger": "ms160",
                                }),
                                "maxReportCells": 4,
                                "reportInterval": "ms480",
                                "reportAmount": "r1",
                            }),
                        }],
                        "measIdToAddModList": [{
                            "measId": meas_id,
                            "measObjectId": meas_obj_id,
                            "reportConfigId": report_cfg_id,
                        }],
                    },
                })),
            }))
        })
        return msg.to_uper()


def build_measurement_report_nr(
    meas_id: int = 2,
    pcell_rsrp: int = 55,
    pcell_rsrq: int = 20,
    nr_pci: int = 10,
    nr_rsrp: int = 85,
    nr_rsrq: int = 28,
) -> bytes:
    """Encode LTE UL-DCCH MeasurementReport reporting NR cell RSRP for Event B1 (TS 36.331)."""
    with _ASN1_LOCK:
        msg = R.UL_DCCH_Message
        msg.set_val({
            "message": ("c1", ("measurementReport", {
                "criticalExtensions": ("c1", ("measurementReport-r8", {
                    "measResults": {
                        "measId": meas_id,
                        "measResultPCell": {"rsrpResult": pcell_rsrp, "rsrqResult": pcell_rsrq},
                        "measResultNeighCells": ("measResultNeighCellListNR-r15", [{
                            "pci-r15": nr_pci,
                            "measResultCell-r15": {"rsrpResult-r15": nr_rsrp, "rsrqResult-r15": nr_rsrq},
                        }]),
                    }
                }))
            }))
        })
        return msg.to_uper()


def build_rrc_connection_reconfiguration_endc(
    rrc_transaction_identifier: int = 1,
    nr_scg_config: bytes = b"",
    sk_counter: int = 1,
    nr_rb_config: bytes = b"",
) -> bytes:
    """Encode LTE DL-DCCH RRCConnectionReconfiguration Rel-15 EN-DC nr-Config-r15 (TS 36.331)."""
    with _ASN1_LOCK:
        v1510: Dict[str, Any] = {
            "nr-Config-r15": ("setup", {
                "endc-ReleaseAndAdd-r15": False,
                "nr-SecondaryCellGroupConfig-r15": bytes(nr_scg_config),
            }),
            "sk-Counter-r15": sk_counter & 0xFFFF,
        }
        if nr_rb_config:
            v1510["nr-RadioBearerConfig1-r15"] = bytes(nr_rb_config)
        msg = R.DL_DCCH_Message
        msg.set_val({
            "message": ("c1", ("rrcConnectionReconfiguration", {
                "rrc-TransactionIdentifier": rrc_transaction_identifier & 0x03,
                "criticalExtensions": ("c1", ("rrcConnectionReconfiguration-r8", {
                    "nonCriticalExtension": {"nonCriticalExtension": {"nonCriticalExtension": {
                        "nonCriticalExtension": {"nonCriticalExtension": {"nonCriticalExtension": {
                            "nonCriticalExtension": {"nonCriticalExtension": v1510}
                        }}}
                    }}}
                })),
            }))
        })
        return msg.to_uper()
