"""Script to fetch and cache Table of Contents snapshots for 3GPP specifications and RFC 6733.
Saves to data/toc/<spec>.json.
"""

import json
import os
import re
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TOC_DIR = os.path.join(ROOT, "data", "toc")
os.makedirs(TOC_DIR, exist_ok=True)

SPECS_3GPP = [
    "24.301",
    "24.501",
    "29.244",
    "29.274",
    "29.272",
    "29.212",
    "29.214",
    "36.413",
    "38.413",
    "36.423",
    "38.423",
]


def fetch_3gpp_toc(spec):
    url = f"https://itecspec.com/3gpp/{spec}/s/contents"
    print(f"Fetching {spec} from {url}...")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")

    # Match <p ...>section<span ...></span>title<span ...></span>page</p>
    pattern = re.compile(
        r'<p[^>]*>([0-9A-Za-z.]+)<span[^>]*></span>(.*?)(?:<span[^>]*></span>\d+)?</p>'
    )
    matches = pattern.findall(html)
    muc = {}
    for sec, title in matches:
        clean_title = re.sub(r'<[^>]+>', '', title).strip()
        # Some titles may have page numbers at the end or HTML entities
        clean_title = re.sub(r'\s+', ' ', clean_title)
        if sec and clean_title:
            muc[sec] = clean_title

    print(f"  Parsed {len(muc)} sections for {spec}")
    out_path = os.path.join(TOC_DIR, f"{spec}.json")
    data = {
        "nguon": url,
        "muc": muc
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def fetch_rfc_6733():
    url = "https://www.rfc-editor.org/rfc/rfc6733.txt"
    print(f"Fetching RFC 6733 from {url}...")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")

    # Match TOC in RFC text: "   8.11. Auth-Session-State AVP ..... 124"
    pattern = re.compile(r'(\d+\.\d+(?:\.\d+)?)\.\s+([^\.]+?)\s*\.{4,}')
    matches = pattern.findall(txt)
    muc = {}
    for sec, title in matches:
        clean_title = re.sub(r'\s+', ' ', title).strip()
        if sec and clean_title:
            muc[sec] = clean_title

    print(f"  Parsed {len(muc)} sections for RFC 6733")
    data = {
        "nguon": url,
        "muc": muc
    }
    for fname in ("RFC 6733.json", "rfc6733.json"):
        with open(os.path.join(TOC_DIR, fname), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    for spec in SPECS_3GPP:
        fetch_3gpp_toc(spec)
    fetch_rfc_6733()
    print("Done fetching all TOCs!")
