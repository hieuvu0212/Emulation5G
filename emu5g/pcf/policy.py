"""PCF SM Policy Control Decision Logic (3GPP TS 29.512).

Provides default QoS flow policies for PDU Sessions:
- 5QI 9 (default non-GBR flow)
- Session-AMBR: DL 100 Mbps, UL 50 Mbps
- ARP: Priority level 8
"""

from typing import Any, Dict, Optional


def make_sm_policy_decision(
    supi: str,
    pdu_session_id: int,
    dnn: str = "internet",
    five_qi: int = 9,
    dl_mbps: int = 100,
    ul_mbps: int = 50,
) -> Dict[str, Any]:
    """Build SmPolicyDecision JSON per 3GPP TS 29.512 §5.6.2.2."""
    return {
        "sessAmbr": {
            "downlink": f"{dl_mbps} Mbps",
            "uplink": f"{ul_mbps} Mbps",
        },
        "qosDecs": {
            "qos1": {
                "5qi": five_qi,
                "arp": {
                    "priorityLevel": 8,
                    "preemptCap": "NOT_PREEMPT",
                    "preemptVuln": "NOT_PREEMPTABLE",
                },
            }
        },
        "pccRules": {
            "rule1": {
                "pccRuleId": "rule1",
                "precedence": 100,
                "refQosData": ["qos1"],
            }
        },
    }
