"""Procedure Inspector, Timeline Classifier, and Deep Message Analyzer for Emu5G (Task T9.3).

Provides:
- Procedure identification and event clustering (Initial Registration, Xn Handover, N2 Handover, etc.).
- Wireshark-standard color/formatted Hex Dump (Offset | Hex bytes | ASCII text).
- Decoded tree enrichment with Vietnamese 3GPP explanations from data/explanations_5g.json.
- Mini sequence diagram generation scoped to a single network procedure.
"""

from dataclasses import asdict, dataclass, field
import html
import re
from typing import Any, Dict, List, Optional, Tuple, Union

from emu5g.dictionary.lookup import lookup, lookup_event, load_dictionary_5g


@dataclass
class Procedure:
    """Represents a grouped 3GPP network signaling procedure."""
    id: str
    name: str
    ue_id: Optional[str] = None
    status: str = "IN_PROGRESS"  # "SUCCESS", "IN_PROGRESS", "FAILED"
    start_time: float = 0.0
    end_time: float = 0.0
    events: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "ue_id": self.ue_id,
            "status": self.status,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "event_count": len(self.events),
            "events": self.events,
        }


def format_hex_dump(raw_data: Union[bytes, str, bytearray]) -> str:
    """Format raw bytes or hex string into canonical Wireshark-style hex dump.

    Format:
    0000  7e 00 41 79 00 0d 01 02  03 04 05 06 07 08 09 0a  |~.Ay............|
    0010  0b 0c 0d 0e 0f 10 11 12  13 14 15 16 17 18 19 1a  |................|
    """
    if raw_data is None:
        return ""

    if isinstance(raw_data, str):
        stripped = raw_data.strip()
        if not stripped:
            return ""
        without_sep = re.sub(r"[\s:]", "", stripped)
        # If contains non-hex characters, return safe error representation
        if not re.fullmatch(r"[0-9a-fA-F]+", without_sep):
            return f"[Invalid hex string: {html.escape(raw_data[:40])}...]"
        if len(without_sep) % 2 != 0:
            without_sep = "0" + without_sep
        try:
            data = bytes.fromhex(without_sep)
        except ValueError:
            return f"[Invalid hex string: {html.escape(raw_data[:40])}...]"
    elif isinstance(raw_data, (bytes, bytearray)):
        data = bytes(raw_data)
    else:
        return ""

    if not data:
        return ""

    lines: List[str] = []
    length = len(data)

    for offset in range(0, length, 16):
        chunk = data[offset : offset + 16]
        hex_bytes = [f"{b:02x}" for b in chunk]

        # Split into two 8-byte halves
        first_half = " ".join(hex_bytes[:8])
        second_half = " ".join(hex_bytes[8:]) if len(hex_bytes) > 8 else ""

        # Pad hex display to align ASCII column
        hex_col_padded = f"{first_half:<23}  {second_half}".ljust(48)

        # Build ASCII representation (. for non-printable characters)
        ascii_chars = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)

        line = f"{offset:04x}  {hex_col_padded}  |{ascii_chars}|"
        lines.append(line)

    return "\n".join(lines)


def find_dictionary_entry(name: str, interface: str = "", protocol: str = "") -> Optional[Dict[str, Any]]:
    """Robustly find 3GPP dictionary entry supporting exact, spaced, and normalized names."""
    if not name:
        return None

    # 1. Direct exact lookup
    try:
        return lookup(name)
    except Exception:
        pass

    # 2. Lookup via event map
    try:
        entry = lookup_event({"name": name, "interface": interface, "proto": protocol})
        if entry:
            return entry
    except Exception:
        pass

    # 3. CamelCase to spaces (e.g. RegistrationRequest -> Registration Request)
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    if spaced != name:
        try:
            return lookup(spaced)
        except Exception:
            pass

    # 4. Normalized alphanumeric match
    norm_target = re.sub(r"[^a-zA-Z0-9]", "", name).lower()
    try:
        d5 = load_dictionary_5g()
        for e in d5.all_entries():
            entry_name = e.get("ten", "")
            if re.sub(r"[^a-zA-Z0-9]", "", entry_name).lower() == norm_target:
                return e
            if norm_target in re.sub(r"[^a-zA-Z0-9]", "", entry_name).lower():
                return e
    except Exception:
        pass

    return None


def enrich_decode_tree(
    tree: Any,
    msg_name: str = "",
    interface: str = "",
    protocol: str = "",
    existing_explanation: str = "",
) -> Any:
    """Enrich decoded tree nodes with Vietnamese 3GPP explanations from dictionary."""
    dict_entry = find_dictionary_entry(msg_name, interface, protocol)

    msg_expl = ""
    if dict_entry:
        msg_expl = dict_entry.get("giai_thich", "")
    if not msg_expl and existing_explanation:
        msg_expl = existing_explanation

    ie_catalog = dict_entry.get("ie_bat_buoc", []) if dict_entry else []

    # Map IE catalog by name (lowercase)
    ie_map = {}
    if isinstance(ie_catalog, list):
        for item in ie_catalog:
            if isinstance(item, dict) and "ten_ie" in item:
                ie_map[item["ten_ie"].lower()] = item.get("y_nghia", "")
            elif isinstance(item, str):
                ie_map[item.lower()] = ""

    def _traverse(node: Any) -> Any:
        if isinstance(node, dict):
            res = {}
            for k, v in node.items():
                k_lower = str(k).lower()
                matched_expl = ie_map.get(k_lower)
                if matched_expl:
                    res[k] = {
                        "value": _traverse(v),
                        "explanation_vi": matched_expl,
                    }
                else:
                    res[k] = _traverse(v)
            return res
        elif isinstance(node, list):
            return [_traverse(x) for x in node]
        else:
            return node

    if tree is not None:
        enriched_tree = _traverse(tree)
    else:
        # Construct synthetic hierarchical tree if none provided
        enriched_tree = {
            "Protocol": protocol or "5G-NAS/RRC",
            "Interface": interface or "Uu",
            "Message": msg_name or "Unknown",
        }

    return {
        "message_name": msg_name,
        "explanation_vi": msg_expl,
        "tree": enriched_tree,
    }


class ProcedureClassifier:
    """Classifies stream of trace events into recognized 3GPP network procedures."""

    PROC_DEFINITIONS = [
        {
            "name": "Initial Registration",
            "start_msgs": {"RegistrationRequest", "Registration Request", "NGAP InitialUEMessage"},
            "end_msgs": {"RegistrationComplete", "Registration Complete", "RegistrationReject", "Registration reject"},
            "all_msgs": {
                "RegistrationRequest", "Registration Request", "NGAP InitialUEMessage",
                "AuthenticationRequest", "Authentication Request",
                "AuthenticationResponse", "Authentication Response",
                "SecurityModeCommand", "Security Mode Command",
                "SecurityModeComplete", "Security Mode Complete",
                "InitialContextSetupRequest", "InitialContextSetupResponse",
                "RegistrationAccept", "Registration Accept",
                "RegistrationComplete", "Registration Complete", "RegistrationReject", "Registration reject",
                "UECapabilityEnquiry", "UECapabilityInformation",
                "RRCReconfiguration", "RRCReconfigurationComplete",
            },
        },
        {
            "name": "Xn-based Handover",
            "start_msgs": {"MeasurementReport (A3)", "MeasurementReport", "XnAP HandoverRequest", "HandoverRequest"},
            "end_msgs": {"UEContextRelease", "XnAP UEContextRelease"},
            "all_msgs": {
                "MeasurementReport", "MeasurementReport (A3)", "XnAP HandoverRequest", "HandoverRequest",
                "XnAP HandoverRequestAcknowledge", "HandoverRequestAcknowledge",
                "RRCReconfiguration (Handover)", "RRCReconfiguration",
                "RRCReconfigurationComplete", "XnAP SNStatusTransfer", "SNStatusTransfer",
                "NGAP PathSwitchRequest", "PathSwitchRequest",
                "NGAP PathSwitchRequestAcknowledge", "PathSwitchRequestAcknowledge",
                "XnAP UEContextRelease", "UEContextRelease",
            },
        },
        {
            "name": "N2-based Handover",
            "start_msgs": {"NGAP HandoverRequired", "HandoverRequired"},
            "end_msgs": {"NGAP UEContextReleaseCommand", "UEContextReleaseCommand"},
            "all_msgs": {
                "NGAP HandoverRequired", "HandoverRequired",
                "NGAP HandoverRequest", "HandoverRequest",
                "NGAP HandoverRequestAcknowledge", "HandoverRequestAcknowledge",
                "NGAP HandoverCommand", "HandoverCommand",
                "NGAP HandoverNotify", "HandoverNotify",
                "NGAP UEContextReleaseCommand", "UEContextReleaseCommand",
            },
        },
        {
            "name": "PDU Session Establishment",
            "start_msgs": {"PduSessionEstablishmentRequest", "PDU Session Establishment Request"},
            "end_msgs": {"PduSessionEstablishmentAccept", "PDUSessionResourceSetupResponse"},
            "all_msgs": {
                "PduSessionEstablishmentRequest", "PDU Session Establishment Request",
                "PDUSessionResourceSetupRequest", "PDUSessionResourceSetupResponse",
                "PduSessionEstablishmentAccept", "PDU Session Establishment Accept",
            },
        },
        {
            "name": "Registration Update",
            "start_msgs": {"RegistrationRequest (Periodic)", "RegistrationRequest (Mobility)"},
            "end_msgs": {"RegistrationAccept", "Registration Accept"},
            "all_msgs": {
                "RegistrationRequest (Periodic)", "RegistrationRequest (Mobility)",
                "RegistrationAccept", "Registration Accept",
            },
        },
        {
            "name": "Service Request & Paging",
            "start_msgs": {"NGAP Paging", "Paging", "ServiceRequest", "Service Request"},
            "end_msgs": {"InitialContextSetupResponse", "ServiceAccept"},
            "all_msgs": {
                "NGAP Paging", "Paging", "ServiceRequest", "Service Request",
                "InitialContextSetupRequest", "InitialContextSetupResponse",
            },
        },
        {
            "name": "RRC Re-establishment",
            "start_msgs": {"RRCReestablishmentRequest", "RadioLinkFailure"},
            "end_msgs": {"RRCReestablishmentComplete"},
            "all_msgs": {
                "RadioLinkFailure", "T310_START", "T310_STOP",
                "RRCReestablishmentRequest", "RRCReestablishment", "RRCReestablishmentComplete",
            },
        },
        {
            "name": "Deregistration",
            "start_msgs": {
                "DeregistrationRequest", "Deregistration Request",
                "DeregistrationRequest (Switch off)", "Deregistration Request (Switch off)",
                "DeregistrationRequest (Normal)", "Deregistration Request (Normal)",
                "DeregistrationRequest (Network)", "Deregistration Request (Network)",
            },
            "end_msgs": {
                "DeregistrationAccept", "Deregistration Accept",
                "DeregistrationRequest (Switch off)", "Deregistration Request (Switch off)",
            },
            "all_msgs": {
                "DeregistrationRequest", "Deregistration Request",
                "DeregistrationRequest (Switch off)", "Deregistration Request (Switch off)",
                "DeregistrationRequest (Normal)", "Deregistration Request (Normal)",
                "DeregistrationRequest (Network)", "Deregistration Request (Network)",
                "DeregistrationAccept", "Deregistration Accept",
                "NGAP UEContextReleaseCommand", "UEContextReleaseCommand",
                "NGAP UEContextReleaseComplete", "UEContextReleaseComplete",
            },
        },
    ]

    def __init__(self) -> None:
        pass

    classify = lambda self, events: self.classify_events(events)

    def classify_events(self, events: List[Dict[str, Any]]) -> List[Procedure]:
        """Group a flat event list into structured 3GPP Procedure objects."""
        if not events:
            return []

        def _get_time(e: Dict[str, Any]) -> float:
            if e.get("timestamp") is not None:
                return float(e["timestamp"])
            if e.get("ts_sim_ms") is not None:
                return float(e["ts_sim_ms"])
            return 0.0

        sorted_events = sorted(events, key=lambda e: (e.get("seq", 0), _get_time(e)))

        # Group by UE if available
        ue_buckets: Dict[str, List[Dict[str, Any]]] = {}
        for ev in sorted_events:
            ue_id = self._extract_ue_id(ev)
            bucket_key = ue_id or "global"
            if bucket_key not in ue_buckets:
                ue_buckets[bucket_key] = []
            ue_buckets[bucket_key].append(ev)

        procedures: List[Procedure] = []
        proc_counter = 1

        for ue_key, ev_list in ue_buckets.items():
            current_proc: Optional[Procedure] = None
            current_def: Optional[Dict[str, Any]] = None

            for ev in ev_list:
                name = str(ev.get("name", "")).strip()

                if current_proc is not None and current_def is not None:
                    # If already inside a procedure, check if event belongs to this procedure
                    if self._is_member(name, current_def):
                        current_proc.events.append(ev)
                        current_proc.end_time = _get_time(ev)

                        # Check if this event terminates the procedure
                        if self._is_end(name, current_def):
                            current_proc.status = "SUCCESS"
                            procedures.append(current_proc)
                            current_proc = None
                            current_def = None
                        continue

                    # If not a member, check if a DIFFERENT procedure is starting
                    matching_def = self._match_start(name)
                    if matching_def is not None and matching_def["name"] != current_def["name"]:
                        current_proc.end_time = _get_time(current_proc.events[-1]) if current_proc.events else 0.0
                        procedures.append(current_proc)

                        proc_id = f"proc_{proc_counter}"
                        proc_counter += 1
                        current_proc = Procedure(
                            id=proc_id,
                            name=matching_def["name"],
                            ue_id=ue_key if ue_key != "global" else None,
                            status="IN_PROGRESS",
                            start_time=_get_time(ev),
                            end_time=_get_time(ev),
                            events=[ev],
                        )
                        current_def = matching_def
                        continue

                    # Otherwise, include general calc / state transitions
                    if ev.get("kind") in ("calc", "state"):
                        current_proc.events.append(ev)
                        continue

                # No procedure active, check if starting one
                matching_def = self._match_start(name)
                if matching_def is not None:
                    proc_id = f"proc_{proc_counter}"
                    proc_counter += 1
                    current_proc = Procedure(
                        id=proc_id,
                        name=matching_def["name"],
                        ue_id=ue_key if ue_key != "global" else None,
                        status="IN_PROGRESS",
                        start_time=_get_time(ev),
                        end_time=_get_time(ev),
                        events=[ev],
                    )
                    current_def = matching_def
                    if self._is_end(name, current_def):
                        current_proc.status = "SUCCESS"
                        procedures.append(current_proc)
                        current_proc = None
                        current_def = None

            # Trailing in-progress procedure
            if current_proc is not None:
                current_proc.end_time = _get_time(current_proc.events[-1]) if current_proc.events else 0.0
                procedures.append(current_proc)

        # Fallback if no matching defined procedure
        if not procedures and sorted_events:
            procedures.append(
                Procedure(
                    id="proc_1",
                    name="Network Signaling Session",
                    ue_id=None,
                    status="SUCCESS",
                    start_time=_get_time(sorted_events[0]),
                    end_time=_get_time(sorted_events[-1]),
                    events=sorted_events,
                )
            )

        return procedures

    def _extract_ue_id(self, ev: Dict[str, Any]) -> Optional[str]:
        if "ue_id" in ev and ev["ue_id"]:
            return str(ev["ue_id"])
        if "ue" in ev and ev["ue"]:
            return str(ev["ue"])
        if "supi" in ev and ev["supi"]:
            return str(ev["supi"])
        for field in ("src", "dst"):
            val = str(ev.get(field, ""))
            if "UE" in val:
                return val
        return None

    def _match_start(self, name: str) -> Optional[Dict[str, Any]]:
        norm = name.lower()
        for pdef in self.PROC_DEFINITIONS:
            for s in pdef["start_msgs"]:
                if s.lower() == norm:
                    return pdef
        for pdef in self.PROC_DEFINITIONS:
            for s in pdef["start_msgs"]:
                sl = s.lower()
                if sl in norm:
                    if "registration" in sl and "deregistration" not in sl and "deregistration" in norm:
                        continue
                    return pdef
        return None

    def _is_member(self, name: str, pdef: Dict[str, Any]) -> bool:
        norm = name.lower()
        for m in pdef["all_msgs"]:
            ml = m.lower()
            if ml == norm:
                return True
            if ml in norm:
                if "registration" in ml and "deregistration" not in ml and "deregistration" in norm:
                    continue
                return True
        return False

    def _is_end(self, name: str, pdef: Dict[str, Any]) -> bool:
        norm = name.lower()
        for e in pdef["end_msgs"]:
            el = e.lower()
            if el == norm:
                return True
            if el in norm:
                if "registration" in el and "deregistration" not in el and "deregistration" in norm:
                    continue
                return True
        return False
