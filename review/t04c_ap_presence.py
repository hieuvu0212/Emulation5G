"""Review 16 - kiểm `presence` của IE cấp cao trong bản tin NGAP / S1AP / XnAP / X2AP theo ASN.1 pycrate (thuộc tính PRESENCE của tập *IEs).
Khớp tên IE với tên id-* sau khi bỏ dấu cách, gạch, viết thường. IE không khớp được tên id nào thì in ra để reviewer xem tay.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t04c_ap_presence.py
"""
import json, os, re
from pycrate_asn1dir import NGAP, S1AP, XnAP, X2AP
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PROTO = {
    'NGAP': (NGAP.NGAP_PDU_Contents, NGAP.NGAP_Constants),
    'S1AP': (S1AP.S1AP_PDU_Contents, S1AP.S1AP_Constants),
    'XnAP': (XnAP.XnAP_PDU_Contents, XnAP.XnAP_Constants),
    'X2AP': (X2AP.X2AP_PDU_Contents, X2AP.X2AP_Constants),
}
PMAP = {'mandatory': 'M', 'optional': 'O', 'conditional': 'C'}


def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())


def id_names(const):
    out = {}
    for a in dir(const):
        if a.startswith('id_'):
            v = getattr(const, a)
            val = getattr(v, '_val', None)
            tr = getattr(v, '_typeref', None)
            # chỉ lấy ProtocolIE-ID; ProcedureCode dùng chung dải số nên bỏ
            if isinstance(val, int) and tr is not None and 'ProtocolIE-ID' in str(tr.called):
                out[val] = a[3:]
    return out


def ie_set(contents, name):
    for tok in re.findall(r'[A-Za-z][A-Za-z0-9]+', name):
        for cand in (tok + 'IEs', tok + '_IEs'):
            s = getattr(contents, cand, None)
            if s is not None and getattr(s, '_val', None) is not None:
                return cand, s._val.root
    return None, None


res = {'ok': 0, 'sai': [], 'khong_khop': [], 'khong_kieu': []}
for f in ('5g', '4g'):
    d = json.load(open(os.path.join(ROOT, 'data', f'explanations_{f}.json'), encoding='utf8'))
    for k, e in d.items():
        p = e.get('giao_thuc')
        if p not in PROTO:
            continue
        contents, const = PROTO[p]
        ids = id_names(const)
        sname, root = ie_set(contents, e['ten'])
        if root is None:
            res['khong_kieu'].append(f"{f} {k} {e['ten']}")
            continue
        table = {}
        for r in root:
            nm = ids.get(r['id'], str(r['id']))
            table[norm(nm)] = (nm, PMAP.get(r['presence'], r['presence']))
        for ie in e['ie']:
            hit = table.get(norm(ie['ten']))
            if hit is None:
                res['khong_khop'].append(f"{f} {k} {e['ten']} [{sname}]: '{ie['ten']}' ({ie['presence']}) không phải IE cấp cao; IE cấp cao: {sorted(v[0] for v in table.values())}")
            elif hit[1] != ie['presence']:
                res['sai'].append(f"{f} {k} {e['ten']}: '{ie['ten']}' ghi {ie['presence']}, ASN.1 id-{hit[0]} {hit[1]}")
            else:
                res['ok'] += 1
print(f"IE AP khớp presence: {res['ok']}; sai presence: {len(res['sai'])}; không khớp tên IE cấp cao: {len(res['khong_khop'])}; không map được bản tin: {len(res['khong_kieu'])}")
for key in ('sai', 'khong_khop', 'khong_kieu'):
    for x in res[key]:
        print(f"   [{key}]", x)
