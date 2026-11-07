"""Review 15 - kiểm tự động IE bắt buộc của mọi bản tin NR RRC / LTE RRC trong từ điển, dựa trên ASN.1 của pycrate.
Một IE được coi là bắt buộc khi nó là thành phần không OPTIONAL/DEFAULT của SEQUENCE bản tin hoặc của *-IEs tương ứng.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t04_rrc_presence.py
"""
import json, os, re
from pycrate_asn1dir import RRCNR, RRCLTE
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions

def types_for(mod, name):
    found = []
    for tok in re.findall(r'[A-Za-z][A-Za-z0-9-]+', name):
        base = tok.replace('-', '_')
        for cand in (base, base + '_IEs', base + '_r8_IEs', base + '_v8a0_IEs'):
            t = getattr(mod, cand, None)
            if t is not None and hasattr(t, '_cont') and hasattr(t, '_root_mand'):
                found.append((cand, t))
    return found

def check(rat, d, mod, proto):
    res = {"ok": 0, "optional": [], "absent": [], "no_type": []}
    for k, e in d.items():
        if e.get('giao_thuc') != proto:
            continue
        ts = types_for(mod, e['ten'])
        if not ts:
            res["no_type"].append(f"{k} {e['ten']}"); continue
        allf, mand = set(), set()
        for _, t in ts:
            allf |= set(t._cont.keys()); mand |= set(t._root_mand)
            # trường bắt buộc rrc-TransactionIdentifier nằm ở bản tin ngoài, các trường khác ở *-IEs
        for ie in e['ie_bat_buoc']:
            n = ie['ten']
            if n in mand: res["ok"] += 1
            elif n in allf: res["optional"].append(f"{rat} {k} {e['ten']}: {n}")
            else: res["absent"].append(f"{rat} {k} {e['ten']}: {n}  (tìm trong {[c for c, _ in ts]})")
    return res

d5 = json.load(open(os.path.join(ROOT, 'data', 'explanations_5g.json'), encoding='utf8'))
d4 = json.load(open(os.path.join(ROOT, 'data', 'explanations_4g.json'), encoding='utf8'))
for rat, d, mod, proto in (("5g", d5, NR, "NR RRC"), ("4g", d4, LTE, "LTE RRC")):
    r = check(rat, d, mod, proto)
    print(f"== {proto}: IE bắt buộc đúng {r['ok']}, ghi bắt buộc nhưng là OPTIONAL {len(r['optional'])}, "
          f"không có trong ASN.1 bản tin {len(r['absent'])}, không tìm được kiểu ASN.1 {len(r['no_type'])}")
    for x in r['optional']: print("   OPTIONAL:", x)
    for x in r['absent']: print("   KHÔNG CÓ:", x)
    for x in r['no_type']: print("   (bỏ qua, không map được kiểu):", x)
