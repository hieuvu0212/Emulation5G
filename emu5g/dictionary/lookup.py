"""Bilingual message dictionary and explanation lookup module for Emu5G.

SECURITY NOTE:
Explanation strings (giai_thich) stored in the dictionary JSON files and returned
by this module are strictly raw plain text (van ban thuan). They are intended to
be rendered in downstream interfaces such as the Web Dashboard (T0.3b).
Downstream UI consumers MUST properly HTML-escape all explanation and IE strings
before rendering in HTML/DOM to prevent Cross-Site Scripting (XSS) vulnerabilities.
All JSON parsing is performed strictly using `json.load`, never `eval`.

QUY ƯỚC DANH MỤC IE BẮT BUỘC (ie_bat_buoc):
Các IE giao thức cơ sở lặp lại trên mọi bản tin như Message Type được lược bỏ
trong danh mục ie_bat_buoc nhằm tập trung vào các trường dữ liệu nghiệp vụ
và tham số điều khiển cốt lõi của từng thủ tục báo hiệu theo chuẩn 3GPP.
"""

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA_DIR = os.path.join(ROOT_DIR, "data")
PATH_5G = os.path.join(DATA_DIR, "explanations_5g.json")
PATH_4G = os.path.join(DATA_DIR, "explanations_4g.json")
MAP_FILE = os.path.join(DATA_DIR, "event_dictionary_map.json")

_event_map: Optional[Dict[str, int]] = None


def _get_event_map() -> Dict[str, int]:
    global _event_map
    if _event_map is None:
        if os.path.exists(MAP_FILE):
            try:
                with open(MAP_FILE, "r", encoding="utf-8") as f:
                    _event_map = json.load(f)
            except Exception:
                _event_map = {}
        else:
            _event_map = {}
    return _event_map


class DictionaryError(Exception):
    """Base exception for dictionary errors."""
    pass


class SchemaValidationError(DictionaryError):
    """Raised when dictionary JSON schema validation fails."""
    pass


class MessageNotFoundError(DictionaryError, KeyError):
    """Raised when a requested message cannot be found in the dictionary."""
    pass


def _validate_entry(key: str, entry: Dict[str, Any], file_path: str) -> None:
    """Validate schema of a single dictionary entry."""
    if not isinstance(entry, dict):
        raise SchemaValidationError(f"Entry '{key}' in {file_path} must be a dictionary.")

    required_fields = ["ten", "giao_dien", "giai_thich", "ts", "ie"]
    for field in required_fields:
        if field not in entry:
            raise SchemaValidationError(
                f"Entry '{key}' in {file_path} missing required field '{field}'."
            )
        if field in ("ten", "giao_dien", "giai_thich", "ts"):
            if not isinstance(entry[field], str) or not entry[field].strip():
                raise SchemaValidationError(
                    f"Entry '{key}' field '{field}' in {file_path} must be a non-empty string."
                )

    # Check nguon for non-RRC 3GPP messages (Review 15 §5.1)
    proto = entry.get("giao_thuc", "")
    ts_msg = entry.get("ts", "")
    if proto not in ("NR RRC", "LTE RRC") and ts_msg.startswith("TS ") and "Phụ lục" not in ts_msg:
        if "nguon" not in entry or not isinstance(entry["nguon"], str):
            raise SchemaValidationError(
                f"Non-RRC 3GPP entry '{key}' missing required 'nguon' field in {file_path}."
            )
        if not entry["nguon"].startswith("https://itecspec.com/3gpp/"):
            raise SchemaValidationError(
                f"Entry '{key}' 'nguon' must be an iTecSpec URL: {entry['nguon']}"
            )

    ies = entry.get("ie")
    if not isinstance(ies, list):
        raise SchemaValidationError(
            f"Entry '{key}' field 'ie' in {file_path} must be a list."
        )

    valid_presences = {"M", "O", "C", "CO"}
    for i, ie in enumerate(ies):
        if not isinstance(ie, dict):
            raise SchemaValidationError(
                f"Entry '{key}' IE #{i} in {file_path} must be a dictionary."
            )
        for req_ie_field in ["ten", "giai_thich"]:
            if req_ie_field not in ie or not isinstance(ie[req_ie_field], str):
                raise SchemaValidationError(
                    f"Entry '{key}' IE #{i} missing or non-string '{req_ie_field}'."
                )
        if "ts" not in ie:
            raise SchemaValidationError(f"Entry '{key}' IE #{i} missing 'ts'.")

        pres = ie.get("presence")
        if pres is not None:
            if pres not in valid_presences:
                raise SchemaValidationError(
                    f"Entry '{key}' IE #{i} has invalid presence '{pres}'. Must be one of {valid_presences}."
                )
        elif not ie.get("can_kiem"):
            raise SchemaValidationError(
                f"Entry '{key}' IE #{i} ('{ie.get('ten')}') missing required 'presence' field."
            )


class ProtocolDictionary:
    """In-memory dictionary with dual indexing by STT and message name."""

    def __init__(self, file_path: str, rat: str):
        self.file_path = file_path
        self.rat = rat
        self._raw_data: Dict[str, Dict[str, Any]] = {}
        self._by_stt: Dict[int, Dict[str, Any]] = {}
        self._by_name: Dict[str, Dict[str, Any]] = {}
        self._load_and_index()

    def _load_and_index(self) -> None:
        if not os.path.exists(self.file_path):
            raise FileNotFoundError(f"Dictionary file not found: {self.file_path}")

        with open(self.file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            raise SchemaValidationError(f"Top-level structure in {self.file_path} must be a dict.")

        for k, entry in data.items():
            _validate_entry(k, entry, self.file_path)
            self._raw_data[k] = entry

            # Index by STT
            stt = entry.get("stt")
            if stt is not None:
                try:
                    stt_int = int(stt)
                    self._by_stt[stt_int] = entry
                except (ValueError, TypeError):
                    pass
            elif k.isdigit():
                self._by_stt[int(k)] = entry

            # Index by message name
            name = entry["ten"]
            self._by_name[name] = entry
            self._by_name[name.strip()] = entry
            # Also index by simplified name if parenthesized (e.g. MIB, SIB1)
            m = re.search(r"\(([^)]+)\)", name)
            if m:
                short_name = m.group(1).strip()
                if short_name not in self._by_name:
                    self._by_name[short_name] = entry

    def lookup(self, key: Union[int, str]) -> Dict[str, Any]:
        """Look up message by STT (int or digit str) or by message name."""
        if isinstance(key, int):
            if key in self._by_stt:
                return self._by_stt[key]
            raise MessageNotFoundError(
                f"Message with STT {key} not found in {self.rat.upper()} dictionary."
            )

        key_str = str(key).strip()
        if key_str.isdigit():
            stt_int = int(key_str)
            if stt_int in self._by_stt:
                return self._by_stt[stt_int]

        if key_str in self._by_name:
            return self._by_name[key_str]

        # Check event dictionary map if string key
        event_map = _get_event_map()
        if key_str in event_map:
            mapped_stt = event_map[key_str]
            if mapped_stt in self._by_stt:
                return self._by_stt[mapped_stt]

        # Case-insensitive / partial fallback
        key_lower = key_str.lower()
        for name, entry in self._by_name.items():
            if name.lower() == key_lower:
                return entry

        raise MessageNotFoundError(
            f"Message '{key}' not found in {self.rat.upper()} dictionary."
        )

    def all_entries(self) -> List[Dict[str, Any]]:
        """Return list of unique entries ordered by STT."""
        return sorted(self._by_stt.values(), key=lambda e: e.get("stt", 0))

    def __len__(self) -> int:
        return len(self._by_stt)


_dict_5g: Optional[ProtocolDictionary] = None
_dict_4g: Optional[ProtocolDictionary] = None


def load_dictionary_5g(path: Optional[str] = None) -> ProtocolDictionary:
    """Load or return cached 5G dictionary."""
    global _dict_5g
    target_path = path or PATH_5G
    if _dict_5g is None or path is not None:
        _dict_5g = ProtocolDictionary(target_path, rat="5g")
    return _dict_5g


def load_dictionary_4g(path: Optional[str] = None) -> ProtocolDictionary:
    """Load or return cached 4G dictionary."""
    global _dict_4g
    target_path = path or PATH_4G
    if _dict_4g is None or path is not None:
        _dict_4g = ProtocolDictionary(target_path, rat="4g")
    return _dict_4g


def lookup_5g(key: Union[int, str]) -> Dict[str, Any]:
    """Look up a message in the 5G dictionary by STT or name."""
    d = load_dictionary_5g()
    return d.lookup(key)


def lookup_4g(key: Union[int, str]) -> Dict[str, Any]:
    """Look up a message in the 4G dictionary by STT or name."""
    d = load_dictionary_4g()
    return d.lookup(key)


def lookup(key: Union[int, str], rat: Optional[str] = None) -> Dict[str, Any]:
    """Look up a message across 5G and/or 4G dictionaries.

    Args:
        key: Message STT (int or numeric str) or message name (str).
        rat: Optional filter ('5g' or '4g'). If None, tries 5G then 4G.

    Returns:
        Dictionary entry.

    Raises:
        MessageNotFoundError: If not found in the selected dictionary.
    """
    rat_norm = rat.lower().strip() if rat else None
    if rat_norm == "5g":
        return lookup_5g(key)
    elif rat_norm == "4g":
        return lookup_4g(key)
    elif rat_norm is None:
        try:
            return lookup_5g(key)
        except MessageNotFoundError:
            try:
                return lookup_4g(key)
            except MessageNotFoundError:
                raise MessageNotFoundError(
                    f"Message '{key}' not found in either 5G or 4G dictionary."
                )
    else:
        raise ValueError(f"Unknown rat: '{rat}'. Supported values: '5g', '4g'.")


def lookup_event(ev: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Look up dictionary explanation for a TraceEvent based on name or channel/proto.

    Uses data/event_dictionary_map.json. If not found, logs DEBUG and returns None.
    """
    if not isinstance(ev, dict):
        return None
    name = ev.get("name", "")
    event_map = _get_event_map()
    if name in event_map:
        try:
            return lookup(event_map[name])
        except Exception:
            pass
    try:
        return lookup(name)
    except Exception:
        pass
    channel = ev.get("channel")
    if channel and channel in event_map:
        try:
            return lookup(event_map[channel])
        except Exception:
            pass
    logger.debug(f"Chưa có mục từ điển cho sự kiện: {name} (channel={channel}, proto={ev.get('proto')})")
    return None

