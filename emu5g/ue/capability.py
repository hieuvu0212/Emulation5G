"""UE Radio Capability Builder (TS 38.331 §5.6.1, TS 38.306, TS 36.331).

Constructs UE-CapabilityRAT-ContainerList from data/ue_capability.yaml:
- nr: UE-NR-Capability (n41, n78, pdcp-Parameters)
- eutra-nr: UE-MRDC-Capability (EN-DC combinations e.g. B3+n78)
- eutra: UE-EUTRA-Capability (b1, b3, b8, b28 via RRCLTE)
"""

import os
import pathlib
import threading
import logging
from typing import Any, Dict, List, Optional
import yaml
from pycrate_asn1dir import RRCLTE, RRCNR

logger = logging.getLogger(__name__)

from emu5g.common.asn1_lock import GLOBAL_ASN1_LOCK as _ASN1_LOCK
NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions

_PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_CAPABILITY_CONFIG_PATH = str(_PROJECT_ROOT / "data" / "ue_capability.yaml")


def resolve_capability_path(path: str = "data/ue_capability.yaml") -> pathlib.Path:
    p = pathlib.Path(path)
    if p.is_file():
        return p
    alt = _PROJECT_ROOT / path
    if alt.is_file():
        return alt
    return p


def load_ue_capability_config(path: str = "data/ue_capability.yaml") -> Dict[str, Any]:
    """Load UE capability configuration from YAML file."""
    resolved = resolve_capability_path(path)
    if not resolved.is_file():
        raise FileNotFoundError(f"UE capability configuration not found at {path}")
    try:
        with open(resolved, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.error(f"Error reading UE capability configuration at {resolved}: {e}")
        raise


def build_ue_capability_containers(
    config: Optional[Dict[str, Any]] = None,
    config_path: str = "data/ue_capability.yaml",
    rat_types: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Build list of UE-CapabilityRAT-Container items from config or yaml file.

    Returns:
        List of dicts: [{'rat-Type': 'nr', 'ue-CapabilityRAT-Container': bytes}, ...]
    """
    if config is None:
        try:
            config = load_ue_capability_config(config_path)
        except Exception as e:
            logger.error(f"Failed to load UE capability config from {config_path}: {e}")
            config = {}

    containers_map: Dict[str, Dict[str, Any]] = {}

    # 1. NR Capability
    nr_cfg = config.get("nr", {})
    if nr_cfg:
        pdcp_cfg = nr_cfg.get("pdcp-Parameters", {})
        rohc_cfg = pdcp_cfg.get("supportedROHC-Profiles", {})
        rohc_dict = {
            "profile0x0000": bool(rohc_cfg.get("profile0x0000", False)),
            "profile0x0001": bool(rohc_cfg.get("profile0x0001", False)),
            "profile0x0002": bool(rohc_cfg.get("profile0x0002", False)),
            "profile0x0003": bool(rohc_cfg.get("profile0x0003", False)),
            "profile0x0004": bool(rohc_cfg.get("profile0x0004", False)),
            "profile0x0006": bool(rohc_cfg.get("profile0x0006", False)),
            "profile0x0101": bool(rohc_cfg.get("profile0x0101", False)),
            "profile0x0102": bool(rohc_cfg.get("profile0x0102", False)),
            "profile0x0103": bool(rohc_cfg.get("profile0x0103", False)),
            "profile0x0104": bool(rohc_cfg.get("profile0x0104", False)),
        }
        bands_nr = nr_cfg.get("rf-Parameters", {}).get("supportedBandListNR", [])
        band_list_nr = [{"bandNR": b["bandNR"]} for b in bands_nr]

        val_nr = {
            "accessStratumRelease": nr_cfg.get("accessStratumRelease", "rel15"),
            "pdcp-Parameters": {
                "supportedROHC-Profiles": rohc_dict,
                "maxNumberROHC-ContextSessions": pdcp_cfg.get("maxNumberROHC-ContextSessions", "cs2"),
            },
            "phy-Parameters": {},
            "rf-Parameters": {
                "supportedBandListNR": band_list_nr,
            },
        }
        with _ASN1_LOCK:
            NR.UE_NR_Capability.set_val(val_nr)
            wire_nr = NR.UE_NR_Capability.to_uper()
        containers_map["nr"] = {"rat-Type": "nr", "ue-CapabilityRAT-Container": wire_nr}

    # 2. MRDC Capability (eutra-nr)
    mrdc_cfg = config.get("eutra-nr", {})
    if mrdc_cfg:
        bc_list = mrdc_cfg.get("rf-ParametersMRDC", {}).get("supportedBandCombinationList", [])
        asn_bc_list = []
        for bc in bc_list:
            band_entries = []
            for item in bc.get("bandList", []):
                if "eutra" in item:
                    e = item["eutra"]
                    band_entries.append(("eutra", {
                        "bandEUTRA": e["bandEUTRA"],
                        "ca-BandwidthClassDL-EUTRA": e.get("ca-BandwidthClassDL-EUTRA", "a"),
                    }))
                elif "nr" in item:
                    n = item["nr"]
                    band_entries.append(("nr", {
                        "bandNR": n["bandNR"],
                        "ca-BandwidthClassDL-NR": n.get("ca-BandwidthClassDL-NR", "a"),
                    }))
            asn_bc_list.append({
                "bandList": band_entries,
                "featureSetCombination": bc.get("featureSetCombination", 0),
            })

        val_mrdc = {
            "rf-ParametersMRDC": {
                "supportedBandCombinationList": asn_bc_list,
            }
        }
        with _ASN1_LOCK:
            NR.UE_MRDC_Capability.set_val(val_mrdc)
            wire_mrdc = NR.UE_MRDC_Capability.to_uper()
        containers_map["eutra-nr"] = {"rat-Type": "eutra-nr", "ue-CapabilityRAT-Container": wire_mrdc}

    # 3. EUTRA Capability
    eutra_cfg = config.get("eutra", {})
    if eutra_cfg:
        bands_eutra = eutra_cfg.get("rf-Parameters", {}).get("supportedBandListEUTRA", [])
        band_list_eutra = [
            {"bandEUTRA": b["bandEUTRA"], "halfDuplex": b.get("halfDuplex", False)}
            for b in bands_eutra
        ]
        val_eutra = {
            "accessStratumRelease": eutra_cfg.get("accessStratumRelease", "rel15"),
            "ue-Category": eutra_cfg.get("ue-Category", 4),
            "pdcp-Parameters": {
                "supportedROHC-Profiles": {
                    "profile0x0001-r15": False,
                    "profile0x0002-r15": False,
                    "profile0x0003-r15": False,
                    "profile0x0004-r15": False,
                    "profile0x0006-r15": False,
                    "profile0x0101-r15": False,
                    "profile0x0102-r15": False,
                    "profile0x0103-r15": False,
                    "profile0x0104-r15": False,
                }
            },
            "phyLayerParameters": {
                "ue-TxAntennaSelectionSupported": False,
                "ue-SpecificRefSigsSupported": False,
            },
            "rf-Parameters": {
                "supportedBandListEUTRA": band_list_eutra,
            },
            "measParameters": {
                "bandListEUTRA": [
                    {
                        "interFreqBandList": [{"interFreqNeedForGaps": False}],
                        "interRAT-BandList": [{"interRAT-NeedForGaps": False}],
                    }
                ]
            },
            "featureGroupIndicators": (0, 32),
            "interRAT-Parameters": {},
        }
        with _ASN1_LOCK:
            LTE.UE_EUTRA_Capability.set_val(val_eutra)
            wire_eutra = LTE.UE_EUTRA_Capability.to_uper()
        containers_map["eutra"] = {"rat-Type": "eutra", "ue-CapabilityRAT-Container": wire_eutra}

    if rat_types is not None:
        return [containers_map[r] for r in rat_types if r in containers_map]
    return list(containers_map.values())
