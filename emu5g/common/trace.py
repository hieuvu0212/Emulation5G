"""TraceEvent standard schema helpers conforming to PLAN §5 and Review 17."""

from typing import Any, Dict, Optional
import uuid


def format_node_name(name: Optional[str]) -> Optional[str]:
    """Normalize node names to PLAN §5 format (e.g. 'gNB#1', 'UE#1')."""
    if name is None:
        return None
    s = str(name).strip()
    if s == "Broadcast":
        return "Broadcast"
    if s.startswith("gNB#") or s.startswith("UE#") or s.startswith("eNB#"):
        return s
    s_lower = s.lower()
    if s_lower.startswith("gnb"):
        suffix = s[3:]
        return f"gNB#{suffix}"
    if s_lower.startswith("enb"):
        suffix = s[3:]
        return f"eNB#{suffix}"
    if s_lower.startswith("ue"):
        suffix = s[2:]
        return f"UE#{suffix}"
    return s


def make_trace_event(
    run_id: str,
    ts_sim_ms: int,
    src: str,
    dst: str,
    kind: str,
    name: str,
    proto: str = "nr-rrc",
    iface: str = "Uu",
    channel: Optional[str] = None,
    raw_hex: Optional[str] = None,
    plain_hex: Optional[str] = None,
    ue: Optional[str] = None,
    l4: Optional[Dict[str, Any]] = None,
    schema_version: int = 1,
    **extra: Any,
) -> Dict[str, Any]:
    """Create a standardized TraceEvent dictionary containing all PLAN §5 keys.
    
    Required PLAN §5 keys:
        run_id, ts_sim_ms, src, dst, ue, iface, proto, channel, name, raw_hex,
        plain_hex, kind, l4, schema_version.
    """
    norm_src = format_node_name(src) or "gNB#1"
    norm_dst = format_node_name(dst) if dst != "Broadcast" else "Broadcast"
    norm_ue = format_node_name(ue) if ue else (norm_src if norm_src.startswith("UE#") else (norm_dst if norm_dst.startswith("UE#") else None))

    if kind in ("calc", "state"):
        final_channel = None
        final_raw_hex = ""
    else:
        final_channel = channel
        final_raw_hex = raw_hex or ""

    ev: Dict[str, Any] = {
        "run_id": run_id,
        "ts_sim_ms": int(ts_sim_ms),
        "src": norm_src,
        "dst": norm_dst,
        "ue": norm_ue,
        "iface": iface,
        "proto": proto,
        "channel": final_channel,
        "name": name,
        "raw_hex": final_raw_hex,
        "plain_hex": plain_hex,
        "kind": kind,
        "l4": l4,
        "schema_version": schema_version,
    }
    ev.update(extra)
    return ev
