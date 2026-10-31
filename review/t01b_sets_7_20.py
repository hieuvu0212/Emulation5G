"""Review 5 - so bảng sets_data (Test Set 7..20) trong tests/test_t0_1_crypto.py với văn bản TS 35.208 V4.0.0.
Chạy: review/.venv/Scripts/python.exe review/t01b_sets_7_20.py <35208.txt>
"""
import ast, os, re, sys
txt = open(sys.argv[1], encoding='utf8', errors='replace').read()
ORDER = ['K', 'RAND', 'SQN', 'AMF', 'OP', 'OPc', 'f1', 'f1s', 'f2', 'f5', 'f3', 'f4', 'f5s']
def std_set(n):
    body = txt.split(f'\n4.3.{n} Test Set {n}\n', 1)[1]
    vals = []
    for line in body.splitlines():
        h = re.findall(r'\b[0-9a-f]{4,8}\b', line)
        if h and not re.search(r'[01]{8}', line): vals.append(''.join(h))
        if len(vals) == 13: break
    return dict(zip(ORDER, vals))
src = open(os.path.join(os.path.dirname(__file__), '..', 'tests', 'test_t0_1_crypto.py'), encoding='utf8').read()
fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == 'test_milenage_ts35_208_sets_7_to_20')
rows = next(ast.literal_eval(st.value) for st in fn.body if isinstance(st, ast.Assign) and st.targets[0].id == 'sets_data')
print("  số bộ trong test:", len(rows), "| số thứ tự:", [r[0] for r in rows])
total = 0
for r in rows:
    got = dict(zip(ORDER, r[1:])); exp = std_set(r[0])
    diff = [k for k in ORDER if got.get(k) != exp.get(k)]; total += 13 - len(diff)
    print(f"  set {r[0]:2d}: " + ("KHỚP 13/13" if not diff else f"KHÁC {diff}  test={[got[k] for k in diff]} chuẩn={[exp.get(k) for k in diff]}"))
print(f"  tổng: {total}/{13*len(rows)} giá trị khớp văn bản chuẩn")
