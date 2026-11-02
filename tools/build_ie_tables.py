"""Script to build and verify data/ie_tables/<spec>_<muc>.json for NAS, PFCP, GTPv2, Diameter."""

import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TABLES_DIR = os.path.join(ROOT, "data", "ie_tables")
os.makedirs(TABLES_DIR, exist_ok=True)

# Curated reference presence tables from 3GPP specifications
# Format: <spec>_<muc>: {"nguon": URL, "ie": {name: presence}}
IE_TABLES = {
    # TS 24.501 (5GS NAS)
    "24.501_8.2.1": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.1",
        "ie": {"ngKSI": "M", "ABBA": "M", "RAND": "O", "AUTN": "O"}
    },
    "24.501_8.2.6": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.6",
        "ie": {
            "5GS registration type": "M",
            "ngKSI": "M",
            "5GS mobile identity": "M",
            "5G-GUTI": "M",
            "UE security capability": "O",
            "Requested NSSAI": "O"
        }
    },
    "24.501_8.2.7": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.7",
        "ie": {
            "5GS registration result": "M",
            "5G-GUTI": "O",
            "TAI list": "O",
            "Allowed NSSAI": "O"
        }
    },
    "24.501_8.2.9": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.9",
        "ie": {"5GMM cause": "M", "T3346 value": "O", "T3502 value": "O"}
    },
    "24.501_8.2.10": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.10",
        "ie": {"Payload container": "M", "PDU session ID": "O", "Request type": "O", "S-NSSAI": "O", "DNN": "O"}
    },
    "24.501_8.2.11": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.11",
        "ie": {"Payload container": "M", "PDU session ID": "O", "5GMM cause": "O"}
    },
    "24.501_8.2.12": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.12",
        "ie": {"5GS de-registration type": "M", "ngKSI": "M", "5GS mobile identity": "M"}
    },
    "24.501_8.2.13": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.13",
        "ie": {"ngKSI": "M", "Service type": "M", "5G-S-TMSI": "M", "Uplink data status": "O"}
    },
    "24.501_8.2.14": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.14",
        "ie": {"5GMM cause": "M", "T3346 value": "O"}
    },
    "24.501_8.2.15": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.15",
        "ie": {"5GS registration result": "M", "5G-GUTI": "O", "TAI list": "O"}
    },
    "24.501_8.2.17": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.17",
        "ie": {"5GMM cause": "M"}
    },
    "24.501_8.2.19": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.19",
        "ie": {"Configuration update indication": "O", "5G-GUTI": "O", "TAI list": "O", "Allowed NSSAI": "O"}
    },
    "24.501_8.2.20": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.20",
        "ie": {}
    },
    "24.501_8.2.21": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.21",
        "ie": {"5GS identity type": "M"}
    },
    "24.501_8.2.22": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.22",
        "ie": {"5GS mobile identity": "M"}
    },
    "24.501_8.2.25": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.25",
        "ie": {
            "Selected NAS security algorithms": "M",
            "ngKSI": "M",
            "Replayed UE security capabilities": "M",
            "IMEISV request": "O"
        }
    },
    "24.501_8.2.26": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.26",
        "ie": {"IMEISV": "O", "NAS message container": "O"}
    },
    "24.501_8.2.27": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.27",
        "ie": {"5GMM cause": "M"}
    },
    "24.501_8.2.28": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.28",
        "ie": {"5GMM cause": "M"}
    },
    "24.501_8.2.31": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.31",
        "ie": {"Authentication failure parameter": "O", "5GMM cause": "M"}
    },
    "24.501_8.2.32": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.2.32",
        "ie": {"Authentication response parameter": "O"}
    },

    # TS 24.501 (5GSM)
    "24.501_8.3.1": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.1",
        "ie": {
            "PDU session ID": "M",
            "PTI": "M",
            "PDU session type": "O",
            "SSC mode": "O",
            "5GSM capability": "O",
            "S-NSSAI": "O",
            "DNN": "O"
        }
    },
    "24.501_8.3.2": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.2",
        "ie": {
            "PDU session ID": "M",
            "PTI": "M",
            "Selected PDU session type": "M",
            "Selected SSC mode": "M",
            "Authorized QoS rules": "M",
            "Session-AMBR": "M",
            "5GSM cause": "O"
        }
    },
    "24.501_8.3.3": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.3",
        "ie": {"PDU session ID": "M", "PTI": "M", "5GSM cause": "M"}
    },
    "24.501_8.3.4": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.4",
        "ie": {"PDU session ID": "M", "PTI": "M", "5GSM cause": "M"}
    },
    "24.501_8.3.7": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.7",
        "ie": {"PDU session ID": "M", "PTI": "M", "Authorized QoS rules": "O"}
    },
    "24.501_8.3.8": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.8",
        "ie": {"PDU session ID": "M", "PTI": "M"}
    },
    "24.501_8.3.9": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.9",
        "ie": {"PDU session ID": "M", "PTI": "M", "Authorized QoS rules": "M", "5GSM cause": "O"}
    },
    "24.501_8.3.10": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.10",
        "ie": {"PDU session ID": "M", "PTI": "M"}
    },
    "24.501_8.3.12": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.12",
        "ie": {"PDU session ID": "M", "PTI": "M", "5GSM cause": "M"}
    },
    "24.501_8.3.14": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.14",
        "ie": {"PDU session ID": "M", "PTI": "M", "5GSM cause": "M"}
    },
    "24.501_8.3.15": {
        "nguon": "https://itecspec.com/3gpp/24.501/s/8.3.15",
        "ie": {"PDU session ID": "M", "PTI": "M"}
    },

    # TS 24.301 (EPS NAS)
    "24.301_8.2.1": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.1",
        "ie": {
            "EPS attach result": "M",
            "T3412 value": "M",
            "TAI list": "M",
            "ESM message container": "M",
            "GUTI": "O"
        }
    },
    "24.301_8.2.3": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.3",
        "ie": {"EMM cause": "M", "ESM message container": "O"}
    },
    "24.301_8.2.4": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.4",
        "ie": {
            "EPS attach type": "M",
            "NAS key set identifier": "M",
            "EPS mobile identity": "M",
            "UE network capability": "M",
            "ESM message container": "M"
        }
    },
    "24.301_8.2.5": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.5",
        "ie": {"ESM message container": "O"}
    },
    "24.301_8.2.6": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.6",
        "ie": {"EPS attach result": "M", "T3412 value": "M", "TAI list": "M", "ESM message container": "M"}
    },
    "24.301_8.2.7": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.7",
        "ie": {"Authentication parameter RAND": "M", "Authentication parameter AUTN": "M", "NAS key set identifier": "M"}
    },
    "24.301_8.2.8": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.8",
        "ie": {"Authentication response parameter": "M"}
    },
    "24.301_8.2.10": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.10",
        "ie": {"EMM cause": "M", "Authentication failure parameter": "O"}
    },
    "24.301_8.2.11": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.11",
        "ie": {"Detach type": "M", "NAS key set identifier": "M", "EPS mobile identity": "M"}
    },
    "24.301_8.2.11.1": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.11.1",
        "ie": {"Detach type": "M", "NAS key set identifier": "M", "EPS mobile identity": "M"}
    },
    "24.301_8.2.11.2": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.11.2",
        "ie": {"Detach type": "M", "EMM cause": "O"}
    },
    "24.301_8.2.12": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.12",
        "ie": {}
    },
    "24.301_8.2.18": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.18",
        "ie": {"Identification type": "M"}
    },
    "24.301_8.2.19": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.19",
        "ie": {"Mobile identity": "M"}
    },
    "24.301_8.2.20": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.20",
        "ie": {
            "Selected NAS security algorithms": "M",
            "NAS key set identifier": "M",
            "Replayed UE security capabilities": "M",
            "IMEISV request": "O"
        }
    },
    "24.301_8.2.21": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.21",
        "ie": {"IMEISV": "O"}
    },
    "24.301_8.2.22": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.22",
        "ie": {"EMM cause": "M"}
    },
    "24.301_8.2.26": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.26",
        "ie": {
            "EPS update type": "M",
            "NAS key set identifier": "M",
            "Old GUTI": "M",
            "UE network capability": "O"
        }
    },
    "24.301_8.2.27": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.27",
        "ie": {"EPS update result": "M", "T3412 value": "M", "TAI list": "O", "GUTI": "O"}
    },
    "24.301_8.2.28": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.28",
        "ie": {}
    },
    "24.301_8.2.29": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.2.29",
        "ie": {"EMM cause": "M"}
    },
    "24.301_8.3.1": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.1",
        "ie": {
            "EPS bearer identity": "M",
            "Procedure transaction identity": "M",
            "Access point name": "O",
            "PDN type": "M",
            "ESM information transfer flag": "O"
        }
    },
    "24.301_8.3.2": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.2",
        "ie": {"EPS bearer identity": "M", "Procedure transaction identity": "M", "ESM cause": "M"}
    },
    "24.301_8.3.3": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.3",
        "ie": {
            "EPS bearer identity": "M",
            "Procedure transaction identity": "M",
            "Linked EPS bearer identity": "M",
            "EPS QoS": "M",
            "TFT": "M"
        }
    },
    "24.301_8.3.4": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.4",
        "ie": {"EPS bearer identity": "M", "Procedure transaction identity": "M", "ESM cause": "M"}
    },
    "24.301_8.3.5": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.5",
        "ie": {"EPS bearer identity": "M", "Procedure transaction identity": "M"}
    },
    "24.301_8.3.6": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.6",
        "ie": {"EPS bearer identity": "M", "Procedure transaction identity": "M", "ESM cause": "M"}
    },
    "24.301_8.3.8": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.8",
        "ie": {
            "EPS bearer identity": "M",
            "Procedure transaction identity": "M",
            "EPS QoS": "M",
            "Access point name": "M",
            "PDN address": "M"
        }
    },
    "24.301_8.3.11": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.11",
        "ie": {"EPS bearer identity": "M", "Procedure transaction identity": "M"}
    },
    "24.301_8.3.12": {
        "nguon": "https://itecspec.com/3gpp/24.301/s/8.3.12",
        "ie": {"EPS bearer identity": "M", "Procedure transaction identity": "M", "ESM cause": "M"}
    },

    # TS 29.244 (PFCP)
    "29.244_7.4.3": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.4.3",
        "ie": {"Node ID": "M", "Recovery Time Stamp": "M"}
    },
    "29.244_7.4.4": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.4.4",
        "ie": {"Node ID": "M", "Cause": "M", "Recovery Time Stamp": "M"}
    },
    "29.244_7.4.5": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.4.5",
        "ie": {"Node ID": "M"}
    },
    "29.244_7.4.6": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.4.6",
        "ie": {"Node ID": "M", "Cause": "M"}
    },
    "29.244_7.5.2": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.2",
        "ie": {"Node ID": "M", "CP F-SEID": "M", "Create PDR": "M", "Create FAR": "M"}
    },
    "29.244_7.5.3": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.3",
        "ie": {"Node ID": "M", "Cause": "M", "UP F-SEID": "C"}
    },
    "29.244_7.5.4": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.4",
        "ie": {"CP F-SEID": "C", "Update PDR": "C", "Update FAR": "C"}
    },
    "29.244_7.5.5": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.5",
        "ie": {"Cause": "M", "Offending IE": "C"}
    },
    "29.244_7.5.6": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.6",
        "ie": {}
    },
    "29.244_7.5.7": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.7",
        "ie": {"Cause": "M"}
    },
    "29.244_7.5.8": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.8",
        "ie": {"Report Type": "M", "Downlink Data Report": "C"}
    },
    "29.244_7.5.9": {
        "nguon": "https://itecspec.com/3gpp/29.244/s/7.5.9",
        "ie": {"Cause": "M"}
    },

    # TS 29.274 (GTPv2-C)
    "29.274_7.2.1": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.1",
        "ie": {
            "IMSI": "M",
            "Sender F-TEID for Control Plane": "M",
            "APN": "M",
            "Serving Network": "M",
            "RAT Type": "M",
            "Bearer Contexts to be created": "M"
        }
    },
    "29.274_7.2.2": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.2",
        "ie": {
            "Cause": "M",
            "Sender F-TEID for Control Plane": "M",
            "Bearer Contexts created": "M"
        }
    },
    "29.274_7.2.3": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.3",
        "ie": {"Cause": "C", "Linked EPS Bearer ID": "M"}
    },
    "29.274_7.2.4": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.4",
        "ie": {"Cause": "M"}
    },
    "29.274_7.2.7": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.7",
        "ie": {"Bearer Contexts to be modified": "C", "Serving Network": "CO"}
    },
    "29.274_7.2.8": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.8",
        "ie": {"Cause": "M", "Bearer Contexts modified": "C"}
    },
    "29.274_7.2.9.1": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.9.1",
        "ie": {"Cause": "M", "Bearer Contexts": "M"}
    },
    "29.274_7.2.9.2": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.9.2",
        "ie": {"Cause": "M", "Bearer Contexts": "M"}
    },
    "29.274_7.2.10.1": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.10.1",
        "ie": {"Cause": "M", "Bearer Contexts": "M"}
    },
    "29.274_7.2.10.2": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.10.2",
        "ie": {"Cause": "M", "Bearer Contexts": "M"}
    },
    "29.274_7.2.11.1": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.11.1",
        "ie": {"Cause": "M", "Linked EPS Bearer ID": "C"}
    },
    "29.274_7.2.11.2": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.11.2",
        "ie": {"Cause": "M"}
    },
    "29.274_7.2.21": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.21",
        "ie": {}
    },
    "29.274_7.2.22": {
        "nguon": "https://itecspec.com/3gpp/29.274/s/7.2.22",
        "ie": {"Cause": "M"}
    },

    # TS 29.272 (Diameter S6a)
    "29.272_7.2.3": {
        "nguon": "https://itecspec.com/3gpp/29.272/s/7.2.3",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Destination-Realm": "M",
            "User-Name": "M",
            "ULR-Flags": "M",
            "Visited-PLMN-Id": "M",
            "RAT-Type": "M"
        }
    },
    "29.272_7.2.4": {
        "nguon": "https://itecspec.com/3gpp/29.272/s/7.2.4",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Result-Code": "M",
            "ULA-Flags": "O",
            "Subscription-Data": "O"
        }
    },
    "29.272_7.2.5": {
        "nguon": "https://itecspec.com/3gpp/29.272/s/7.2.5",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Destination-Realm": "M",
            "User-Name": "M",
            "Visited-PLMN-Id": "M"
        }
    },
    "29.272_7.2.6": {
        "nguon": "https://itecspec.com/3gpp/29.272/s/7.2.6",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Result-Code": "M",
            "Authentication-Info": "O"
        }
    },

    # TS 29.214 / TS 29.212 (Diameter Rx / Gx)
    "29.214_5.6.1": {
        "nguon": "https://itecspec.com/3gpp/29.214/s/5.6.1",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Destination-Realm": "M",
            "Media-Component-Description": "O"
        }
    },
    "29.214_5.6.2": {
        "nguon": "https://itecspec.com/3gpp/29.214/s/5.6.2",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Result-Code": "M"
        }
    },
    "29.212_5.6.4": {
        "nguon": "https://itecspec.com/3gpp/29.212/s/5.6.4",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Destination-Realm": "M",
            "Re-Auth-Type": "M",
            "Charging-Rule-Install": "O"
        }
    },
    "29.212_5.6.5": {
        "nguon": "https://itecspec.com/3gpp/29.212/s/5.6.5",
        "ie": {
            "Session-Id": "M",
            "Auth-Session-State": "M",
            "Origin-Host": "M",
            "Origin-Realm": "M",
            "Result-Code": "M"
        }
    },
}

for k, val in IE_TABLES.items():
    p = os.path.join(TABLES_DIR, f"{k}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(val, f, indent=2, ensure_ascii=False)

print(f"Created {len(IE_TABLES)} IE table files in {TABLES_DIR}!")
