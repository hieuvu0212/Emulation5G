"""Review 16 - kiểm khóa mới `ie` (có `presence` và đường dẫn lồng) của mọi bản tin NR RRC / LTE RRC, độc lập với test của dự án.
- Tìm kiểu ASN.1 của bản tin (cả chuỗi nonCriticalExtension), rồi đi theo đường dẫn `a.b.c`; `x(KieuASN1)` = OCTET STRING CONTAINING.
- presence đúng: thành phần lá không OPTIONAL/DEFAULT trong kiểu cha -> M, có -> O.
- Không bỏ qua bản tin nào (test_7 của dự án bỏ STT 233).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t04b_rrc_ie_paths.py
"""
import json, os, re
from pycrate_asn1dir import RRCNR, RRCLTE
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions


def is_seq(t):
    return hasattr(t, '_cont') and hasattr(t, '_root_mand')


def nce_chain(mod, t, depth=0):
    """t và mọi kiểu nonCriticalExtension nối sau nó."""
    out = [t]
    if depth > 12 or not is_seq(t):
        return out
    n = t._cont['nonCriticalExtension'] if 'nonCriticalExtension' in t._cont.keys() else None
    if n is not None:
        tr = getattr(n, '_tr', None)
        nxt = tr if tr is not None and is_seq(tr) else (n if is_seq(n) else None)
        if nxt is not None:
            out += nce_chain(mod, nxt, depth + 1)
    return out


ALIAS = {'MasterInformationBlock': ['MIB', 'MasterInformationBlock'],
         'SIB1': ['SIB1', 'SystemInformationBlockType1'], 'Paging': ['Paging']}


def roots_for(mod, name):
    roots = []
    for tok in re.findall(r'[A-Za-z][A-Za-z0-9-]+', name):
        names = ALIAS.get(tok, [tok])
        m = re.fullmatch(r'SIB(\d+)', tok)
        if m and mod is LTE:
            names = ['SystemInformationBlockType' + m.group(1)]
        for nm in names:
            base = nm.replace('-', '_')
            for cand in (base, base + '_IEs', base + '_r8_IEs'):
                t = getattr(mod, cand, None)
                if t is not None and is_seq(t):
                    roots += nce_chain(mod, t)
    return roots


def child_type(mod, comp, hint):
    if hint:
        return getattr(mod, hint.replace('-', '_'), None)
    tr = getattr(comp, '_tr', None)
    if tr is not None and is_seq(tr):
        return tr
    if is_seq(comp):
        return comp
    cc = getattr(comp, '_const_cont', None)
    if cc is not None and is_seq(cc):
        return cc
    return None


def resolve(mod, roots, path):
    """-> ('M'|'O', kiểu cha) hoặc (None, lý do)."""
    segs = path.split('.')
    parents = roots
    for i, seg in enumerate(segs):
        m = re.fullmatch(r'([A-Za-z0-9-]+)(?:\(([A-Za-z0-9-]+)\))?', seg)
        if not m:
            return None, f"đoạn '{seg}' không hợp lệ"
        nm, hint = m.group(1), m.group(2)
        hit = [p for p in parents if nm in p._cont.keys()]
        if not hit:
            return None, f"'{nm}' không có trong {[p._name for p in parents][:4]}"
        p = hit[0]
        if i == len(segs) - 1:
            return ('M' if nm in p._root_mand else 'O'), p._name
        ct = child_type(mod, p._cont[nm], hint)
        if ct is None:
            return None, f"không đi tiếp được vào '{nm}'"
        parents = nce_chain(mod, ct)
    return None, 'rỗng'


tot = {'ok': 0, 'sai': [], 'khong_co': [], 'khong_kieu': []}
for f, proto, mod in (('5g', 'NR RRC', NR), ('4g', 'LTE RRC', LTE)):
    d = json.load(open(os.path.join(ROOT, 'data', f'explanations_{f}.json'), encoding='utf8'))
    for k, e in d.items():
        if e.get('giao_thuc') != proto:
            continue
        roots = roots_for(mod, e['ten'])
        if not roots:
            tot['khong_kieu'].append(f"{f} {k} {e['ten']}: {[(i['ten'], i['presence']) for i in e['ie']]}")
            continue
        for ie in e['ie']:
            exp, info = resolve(mod, roots, ie['ten'])
            if exp is None:
                tot['khong_co'].append(f"{f} {k} {e['ten']}: {ie['ten']} -> {info}")
            elif exp != ie.get('presence'):
                tot['sai'].append(f"{f} {k} {e['ten']}: {ie['ten']} ghi {ie.get('presence')}, ASN.1 {exp} (trong {info})")
            else:
                tot['ok'] += 1
print(f"IE RRC khớp presence: {tot['ok']}; sai presence: {len(tot['sai'])}; không tìm thấy: {len(tot['khong_co'])}; "
      f"không map được kiểu bản tin: {len(tot['khong_kieu'])}")
for key in ('sai', 'khong_co', 'khong_kieu'):
    for x in tot[key]:
        print(f"   [{key}]", x)
