"""Review T0.1 - so giá trị expected trong tests/test_t0_1_crypto.py với văn bản TS 35.208 V4.0.0 (bản PDF của ETSI,
https://portal.etsi.org/new3g/TB/other/algorithms/35208-400.pdf, đã trích chữ bằng pdftotext -layout).
Chạy: review/.venv/Scripts/python.exe review/t01_vs_ts35208.py <đường_dẫn_35208.txt>
"""
import ast, os, re, sys
txt = open(sys.argv[1], encoding='utf8', errors='replace').read()
ORDER = ['K', 'RAND', 'SQN', 'AMF', 'OP', 'OPc', 'f1', 'f1s', 'f2', 'f5', 'f3', 'f4', 'f5s']
std = {}
for n in range(1, 7):
    head = r'4\.3\.1 Set 1' if n == 1 else rf'4\.3\.{n} Test Set {n}'
    sec = re.split(head, txt)[-1]
    sec = sec.split('Hexadecimal Format')[-1] if n == 1 else sec
    vals = []
    for line in sec.splitlines():
        h = re.findall(r'\b[0-9a-f]{4,8}\b', line)
        if h and not re.search(r'[01]{8}', line):
            vals.append(''.join(h))
        if len(vals) == 13: break
    std[n] = dict(zip(ORDER, vals))
src = open(os.path.join(os.path.dirname(__file__), '..', 'tests', 'test_t0_1_crypto.py'), encoding='utf8').read()
tree = ast.parse(src)
m = {'k': 'K', 'rand': 'RAND', 'sqn': 'SQN', 'amf': 'AMF', 'op': 'OP', 'exp_opc': 'OPc', 'exp_f1': 'f1', 'exp_f1star': 'f1s',
     'exp_f2': 'f2', 'exp_f3': 'f3', 'exp_f4': 'f4', 'exp_f5': 'f5', 'exp_f5star': 'f5s'}
for fn in tree.body:
    mm = isinstance(fn, ast.FunctionDef) and re.match(r'test_milenage_ts35_208_set(\d)', fn.name)
    if not mm: continue
    n = int(mm[1]); got = {}
    for st in fn.body:
        if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Name) and st.targets[0].id in m:
            v = st.value; got[m[st.targets[0].id]] = v.args[0].value if isinstance(v, ast.Call) else v.value
    diff = [k for k in ORDER if got.get(k) != std[n].get(k)]
    print(f"  test set{n}: TS 35.208 §4.3.{n} K={std[n]['K'][:8]}…  test K={got['K'][:8]}…  -> "
          + ("KHỚP 13/13" if not diff else f"KHÁC {len(diff)}/13: {diff}"))
print("  TS 35.208 §4.3.2 giống hệt §4.3.1:", std[1] == std[2])
