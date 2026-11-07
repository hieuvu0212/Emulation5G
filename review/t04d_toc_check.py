"""Review 17 - đối chiếu số mục bản tin và bảng IE với mục lục data/toc (do dự án chụp) và với tên bản tin.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t04d_toc_check.py
"""
import json, os, re, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
def norm(s): return re.sub(r'[^a-z0-9]', '', str(s).lower())
tocs = {f[:-5]: json.load(open(os.path.join(ROOT, 'data', 'toc', f), encoding='utf8'))['muc'] for f in os.listdir(os.path.join(ROOT, 'data', 'toc'))}
tabs = {f[:-5]: json.load(open(os.path.join(ROOT, 'data', 'ie_tables', f), encoding='utf8')) for f in os.listdir(os.path.join(ROOT, 'data', 'ie_tables'))}
ents = []
for rat in ('5g', '4g'):
    d = json.load(open(os.path.join(ROOT, 'data', f'explanations_{rat}.json'), encoding='utf8'))
    for k, e in d.items():
        if isinstance(e, dict) and 'ts' in e: ents.append((rat, k, e))
# 1. bảng IE: tiêu đề mục lục của khóa bảng
print('== Bảng IE: tiêu đề mục lục tại khóa bảng, và các bản tin trỏ tới khóa đó')
users = {}
for rat, k, e in ents:
    m = re.search(r'TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z]+)', e['ts'])
    if m: users.setdefault(f'{m.group(1)}_{m.group(2)}', []).append(f"{rat}{k} {e['ten']}")
for key in sorted(tabs):
    spec, sec = key.split('_', 1)
    print(f'  {key:18s} toc="{tocs.get(spec, {}).get(sec)}"  dùng bởi {users.get(key)}')
# 2. bản tin NAS/PFCP/GTPv2/Diameter không có bảng IE
print('== Bản tin NAS/PFCP/GTPv2/Diameter không có bảng IE (test_12 bỏ qua lặng lẽ)')
miss = [f"{rat}{k} {e['ten']} [{e['ts']}]" for rat, k, e in ents if e.get('giao_thuc') in ('5GS NAS', 'EPS NAS', 'PFCP', 'GTPv2-C', 'Diameter')
        and not any(re.search(r'TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z]+)', e['ts']) and f"{m.group(1)}_{m.group(2)}" == t for t in tabs for m in [re.search(r'TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z]+)', e['ts'])])]
print(f'  {len(miss)}:', miss)
# 3. IE M trong bảng mà từ điển không có, IE từ điển không có trong bảng
print('== IE trong bảng vs IE trong từ điển (cùng bản tin)')
for rat, k, e in ents:
    m = re.search(r'TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z]+)', e['ts'])
    if not m or f'{m.group(1)}_{m.group(2)}' not in tabs: continue
    ref = tabs[f'{m.group(1)}_{m.group(2)}']['ie']
    names = {i['ten'] for i in e['ie']}
    lack = [n for n, p in ref.items() if p == 'M' and n not in names]
    extra = [n for n in names if n not in ref]
    if lack or extra: print(f'  {rat}{k} {e["ten"]}: M trong bảng thiếu ở từ điển {lack}; IE từ điển không có trong bảng (không kiểm) {extra}')
