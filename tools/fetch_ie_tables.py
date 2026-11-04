"""Script to fetch and cache IE tables from iTecSpec for NAS, PFCP, GTPv2-C, and Diameter.
Saves to data/ie_tables/<spec>_<sec>.json.
"""

import html
import json
import os
import re
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TABLES_DIR = os.path.join(ROOT, "data", "ie_tables")
os.makedirs(TABLES_DIR, exist_ok=True)

HEADERS_TO_SKIP = {
    "protocol discriminator",
    "extended protocol discriminator",
    "security header type",
    "spare half octet",
    "eps bearer identity",
    "procedure transaction identity",
}

PRESENCE_RANK = {"M": 4, "C": 3, "CO": 2, "O": 1}


def fetch_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8")
    except Exception:
        return None


def parse_nas_or_pfcp_table(html_content):
    # Find table title if any: e.g. "Table 8.2.6.1.1: REGISTRATION REQUEST message content"
    m_title = re.search(r"Table\s+(\d[\d.A-Za-z_-]*)(?:</span>)?\s*:\s*([^<\"\n\r\\]+)", html_content)
    table_name = ""
    if m_title:
        table_name = f"Table {m_title.group(1)}: {m_title.group(2).strip()}"

    tables = re.findall(r"<table[\s\S]*?</table>", html_content)
    if not tables:
        return None, None

    # Find the table that contains "Information Element" or "Information elements"
    target_table = None
    target_header = None
    target_rows = None

    for tbl in tables:
        rows = re.findall(r"<tr[\s\S]*?</tr>", tbl)
        if not rows:
            continue
        parsed_rows = []
        for r in rows:
            cells = re.findall(r"<t[dh][\s\S]*?</t[dh]>", r)
            cleaned = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in cells]
            if cleaned:
                parsed_rows.append(cleaned)
        if not parsed_rows:
            continue
        hdr = [re.sub(r"\s+", "", c.lower()) for c in parsed_rows[0]]
        if any("informationelement" in c for c in hdr) or any("information" in c for c in hdr):
            target_table = tbl
            target_header = hdr
            target_rows = parsed_rows
            break

    if target_rows is None:
        target_rows = []
        for r in re.findall(r"<tr[\s\S]*?</tr>", tables[0]):
            cells = re.findall(r"<t[dh][\s\S]*?</t[dh]>", r)
            cleaned = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in cells]
            if cleaned:
                target_rows.append(cleaned)
        if target_rows:
            target_header = [re.sub(r"\s+", "", c.lower()) for c in target_rows[0]]
        else:
            return None, None

    # Determine columns
    name_col = -1
    p_col = -1

    for idx, col in enumerate(target_header):
        if "informationelement" in col or col == "informationelements" or col == "information":
            name_col = idx
        elif col in ("presence", "p"):
            p_col = idx

    if name_col == -1 or p_col == -1:
        if len(target_rows[0]) >= 4 and "presence" in [c.lower() for c in target_rows[0]]:
            p_col = [c.lower() for c in target_rows[0]].index("presence")
            name_col = 1
        elif len(target_rows[0]) >= 2:
            name_col = 0
            p_col = 1
        else:
            return None, None

    ie_dict = {}
    for r in target_rows[1:]:
        if len(r) <= max(name_col, p_col):
            continue
        raw_name = r[name_col].strip()
        raw_p = r[p_col].strip().upper()

        if not raw_name or not raw_p:
            continue

        if raw_name in ("M", "O", "C", "CO"):
            continue

        norm_name = raw_name.lower()
        if norm_name in HEADERS_TO_SKIP:
            continue
        if norm_name.endswith("message identity") or norm_name.endswith("message type"):
            continue

        p_val = raw_p
        if p_val not in PRESENCE_RANK:
            m_p = re.match(r"^(M|CO|C|O)", p_val)
            if m_p:
                p_val = m_p.group(1)
            else:
                continue

        clean_name = re.sub(r"\s+", " ", raw_name).strip()

        if clean_name in ie_dict:
            old_p = ie_dict[clean_name]
            if PRESENCE_RANK.get(p_val, 0) > PRESENCE_RANK.get(old_p, 0):
                ie_dict[clean_name] = p_val
        else:
            ie_dict[clean_name] = p_val

    return table_name or "Message definition table", ie_dict


def parse_diameter_abnf(html_content):
    text = html.unescape(re.sub(r"<[^>]+>", " ", html_content))

    idx = text.find("::=")
    if idx == -1:
        return None, None

    prefix = text[max(0, idx - 80) : idx]
    m_cmd = re.search(r"<\s*([A-Za-z0-9_-]+)\s*>", prefix)
    cmd_name = m_cmd.group(1) if m_cmd else "Diameter Command"

    body = text[idx : idx + 3000]
    avp_pattern = re.compile(r"(\*?[\{\[\<])\s*([A-Za-z0-9_-]+)\s*([\}\]\>])")
    matches = avp_pattern.findall(body)

    ie_dict = {}
    for opener, avp, closer in matches:
        if avp in ("Diameter", "Header", "AVP", "Proxy-Info", "Route-Record"):
            continue
        if "{" in opener or "<" in opener:
            p_val = "M"
        else:
            p_val = "O"

        if avp not in ie_dict or (p_val == "M" and ie_dict[avp] != "M"):
            ie_dict[avp] = p_val

    table_name = f"<{cmd_name}> ABNF Definition"
    return table_name, ie_dict


def get_candidate_urls(spec, sec, proto):
    urls = []
    if proto in ("5GS NAS", "EPS NAS"):
        if spec == "24.501" and sec == "8.2.27":
            urls.append("https://itecspec.com/3gpp/24.501/s/8.6.27.1")
        parts = sec.split(".")
        if len(parts) == 3:
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}.1")
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}")
        elif len(parts) == 4:
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}")
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}.1")
            base = ".".join(parts[:3])
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{base}")
        else:
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}")
    elif proto == "PFCP":
        parts = sec.split(".")
        if len(parts) == 3:
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}.1")
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}")
        elif len(parts) == 4:
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}.1")
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}")
        else:
            urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}")
    else:
        urls.append(f"https://itecspec.com/3gpp/{spec}/s/{sec}")
    return urls


def main():
    ents = []
    for rat in ("5g", "4g"):
        path = os.path.join(ROOT, "data", f"explanations_{rat}.json")
        d = json.load(open(path, encoding="utf-8"))
        for k, e in d.items():
            if isinstance(e, dict) and "ts" in e and e.get("giao_thuc") in (
                "5GS NAS",
                "EPS NAS",
                "PFCP",
                "GTPv2-C",
                "Diameter",
            ):
                ents.append((rat, k, e))

    print(f"Total non-AP messages to process: {len(ents)}")

    spec_sec_map = {}
    for rat, k, e in ents:
        m = re.search(r"TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z_-]+)", e["ts"])
        if m:
            spec, sec = m.group(1), m.group(2)
            spec_sec_map.setdefault((spec, sec), []).append(e)

    print(f"Unique (spec, sec) keys: {len(spec_sec_map)}")

    success_count = 0
    for (spec, sec), messages in sorted(spec_sec_map.items()):
        proto = messages[0].get("giao_thuc")
        primary_key = f"{spec}_{sec}"
        out_file = os.path.join(TABLES_DIR, f"{primary_key}.json")

        urls_to_try = get_candidate_urls(spec, sec, proto)

        table_data = None
        actual_url = ""
        for url in urls_to_try:
            content = fetch_url(url)
            if not content:
                continue

            if proto == "Diameter":
                tname, ies = parse_diameter_abnf(content)
            else:
                tname, ies = parse_nas_or_pfcp_table(content)

            if ies is not None:
                table_data = {"nguon": url, "bang": tname, "ie": ies}
                actual_url = url
                break

        if table_data is not None:
            # Save for primary key
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(table_data, f, indent=2, ensure_ascii=False)
            success_count += 1
            print(f"  [OK] {primary_key} ({proto}): {len(table_data['ie'])} IEs from {actual_url}")

            # Also create alias for .1 or base
            parts = sec.split(".")
            if len(parts) == 3:
                dot1_file = os.path.join(TABLES_DIR, f"{spec}_{sec}.1.json")
                with open(dot1_file, "w", encoding="utf-8") as f:
                    json.dump(table_data, f, indent=2, ensure_ascii=False)
            elif len(parts) == 4 and parts[3] == "1":
                base_sec = ".".join(parts[:3])
                alias_file = os.path.join(TABLES_DIR, f"{spec}_{base_sec}.json")
                with open(alias_file, "w", encoding="utf-8") as f:
                    json.dump(table_data, f, indent=2, ensure_ascii=False)
        else:
            print(f"  [FAIL] Could not fetch table for {primary_key} ({proto}) from {urls_to_try}")

        time.sleep(0.05)

    print(f"\nDone! Successfully saved tables for {success_count}/{len(spec_sec_map)} keys.")


if __name__ == "__main__":
    main()
