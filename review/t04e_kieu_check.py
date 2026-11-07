"""Review 17 - IE có ts khác mục bản tin: khớp mục lục nhờ tên hay nhờ 'kieu'; tiêu đề ngắn bị khớp chuỗi con.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t04e_kieu_check.py
"""
import json, os, re, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
def norm(s): return re.sub(r'[^a-z0-9]', '', str(s).lower())
tocs = {f[:-5]: json.load(open(os.path.join(ROOT, 'data', 'toc', f), encoding='utf8'))['muc'] for f in os.listdir(os.path.join(ROOT, 'data', 'toc'))}
by = collections.Counter(); rows = []
n_same = n_rrc = 0
for rat in ('5g', '4g'):
    d = json.load(open(os.path.join(ROOT, 'data', f'explanations_{rat}.json'), encoding='utf8'))
    for k, e in d.items():
        if not isinstance(e, dict) or 'ie' not in e: continue
        for ie in e['ie']:
            if ie.get('ts') == e['ts']: n_same += 1; continue
            m = re.search(r'TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z_-]+)', ie.get('ts', '')) or re.search(r'(RFC\s+\d+)\s+§?([\d.]+)', ie.get('ts', ''))
            spec, sec = (m.group(1), m.group(2)) if m else (None, None)
            if spec in ('38.331', '36.331'): n_rrc += 1; continue
            t = tocs.get(spec, {}).get(sec, '')
            tn, nn, kn = norm(t), norm(ie['ten']), norm(ie.get('kieu', ''))
            how = 'ten' if (nn in tn or tn in nn) else ('kieu' if kn and (kn in tn or tn in kn) else 'KHÔNG')
            by[how] += 1
            rows.append((how, f"{rat}{k}", e['ten'][:40], ie['ten'], ie.get('kieu'), f"{spec} §{sec}", t, ie.get('presence')))
print(f"IE cùng mục bản tin: {n_same}; IE RRC: {n_rrc}; IE trỏ mục khác: {sum(by.values())} -> {dict(by)}")
print("== Khớp nhờ 'kieu' (tên IE khác tiêu đề mục):")
for r in rows:
    if r[0] == 'kieu': print('  ', r[1:])
print("== Khớp nhờ tên nhưng tiêu đề mục ngắn hơn tên IE (chuỗi con, ví dụ 'Cause' trong '5GMM cause'):")
for r in rows:
    if r[0] == 'ten' and norm(r[6]) != norm(r[3]) and norm(r[6]) in norm(r[3]): print('  ', r[1:])
