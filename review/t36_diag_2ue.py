"""Review 36 - chẩn đoán test_2 T2.6 treo: chạy kịch bản 2 UE nhiều lần, lần treo in trạng thái và trace theo UE.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t36_diag_2ue.py [số lần, mặc định 40] [--load K]
--load K: chạy K tiến trình con quay CPU suốt lúc đo (giả lập máy bận khi chạy cả bộ test); tự dừng khi xong.
Bind cổng 38412/80: không chạy song song với pytest.
"""
import asyncio, os, sys, time, logging, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.basicConfig(level=logging.WARNING, format="%(name)s %(levelname)s %(message)s")
from emu5g.scenarios.registration import run_registration_scenario
import emu5g.ue.rrc_conn as UER
import emu5g.amf.n2 as AN2

N = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith('--') else 40
LOAD = int(sys.argv[sys.argv.index('--load') + 1]) if '--load' in sys.argv else 0


def _spin():
    while True:
        pass
TWO = [{"ue_id": "1", "entity_id": "ue_1", "supi": "imsi-001010000000001"},
       {"ue_id": "2", "entity_id": "ue_2", "supi": "imsi-001010000000002"}]

ues, amfs = [], []
o_ue = UER.UeRrcConnController.__init__
def g_ue(self, *a, **k):
    o_ue(self, *a, **k); ues.append(self)
UER.UeRrcConnController.__init__ = g_ue
o_amf = AN2.AmfN2Server.__init__
def g_amf(self, *a, **k):
    o_amf(self, *a, **k); amfs.append(self)
AN2.AmfN2Server.__init__ = g_amf


async def main():
    durs, hangs = [], 0
    for i in range(N):
        ues.clear(); amfs.clear(); evs = []
        t0 = time.perf_counter()
        try:
            r = await run_registration_scenario(ue_configs=TWO, timeout_s=15.0, trace_callback=evs.append)
            st = r["status"]
        except asyncio.TimeoutError:
            st = "TIMEOUT"
        dt = time.perf_counter() - t0
        durs.append(dt)
        if st != "SUCCESS" or dt > 3.0:
            hangs += st != "SUCCESS"
            print(f"--- lần {i + 1}: {st} {dt:.2f} s")
            for u in ues:
                print(f"    {u.ue_id}: rrc={u.state} c_rnti={u.c_rnti} fgmm={u.fgmm_state} "
                      f"nas_sec={getattr(u.nas, 'nas_security_active', None)} as_sec={getattr(u, 'as_security_active', None)}")
            for a in amfs:
                for c in a.ue_contexts.values():
                    print(f"    AMF ctx {c.amf_ue_ngap_id}: supi={c.supi} ran={c.ran_ue_ngap_id} state={c.state} ics_resp={c.ics_response_received}")
            per = collections.defaultdict(list)
            for e in evs:
                if e.get("kind") != "msg":
                    continue
                key = str(e.get("src")) + ">" + str(e.get("dst"))
                per[key].append(e["name"])
            for k, v in per.items():
                print(f"    {k}: {v}")
    durs.sort()
    print(f"Tổng: {N} lần, treo {hangs}, trung vị {durs[len(durs) // 2]:.2f} s, max {durs[-1]:.2f} s")

if __name__ == '__main__':
    import multiprocessing as mp
    procs = [mp.Process(target=_spin, daemon=True) for _ in range(LOAD)]
    for pr in procs:
        pr.start()
    try:
        asyncio.run(main())
    finally:
        for pr in procs:
            pr.terminate()
        for pr in procs:
            pr.join()
