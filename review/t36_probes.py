"""Review 36 - đo đợt T2.5a, T2.5b, T2.6 (P209..P222).
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t36_probes.py [--live] [--runs N]
Không có --live: chỉ probe đơn vị, không mở cổng.
--live: chạy kịch bản thật (bind 127.0.0.5:38412, 127.0.0.8:80, 127.0.0.9:80): không chạy song song với pytest.
"""
import asyncio, os, socket, sys, time, logging, statistics
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.dirname(__file__)); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
from emu5g.common.simclock import LocalClock
from emu5g.rrc.nr_rrc_dcch import (encode_rrc_ue_capability_enquiry, decode_rrc_ue_capability_enquiry,
                                   decode_rrc_ue_capability_information)
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.ue.usim import Usim
from emu5g.amf.registration import AmfRegistrationController
from emu5g.amf.ue_ctx import AmfUeContext
import dataclasses
from _fakeair import FakeAir

LIVE = '--live' in sys.argv
RUNS = int(sys.argv[sys.argv.index('--runs') + 1]) if '--runs' in sys.argv else 30

# ---------------------------------------------------------------- đơn vị
# P212: AMF nhận Registration Complete khi chưa gửi Accept (T3550 không chạy)
fields = {f.name for f in dataclasses.fields(AmfUeContext)}
kw = {k: v for k, v in dict(amf_ue_ngap_id=1, ran_ue_ngap_id=1).items() if k in fields}
try:
    ctx = AmfUeContext(**kw)
except TypeError:
    ctx = AmfUeContext.__new__(AmfUeContext); ctx.__dict__.update(state="5GMM-DEREGISTERED", t3550_handle=None, amf_ue_ngap_id=1)
ctx.state = "5GMM-COMMON-PROCEDURE-INITIATED"
AmfRegistrationController(clock=LocalClock()).handle_registration_complete(ctx)
print(f"[P212] Complete khi chưa gửi Accept (t3550_handle=None) -> state {ctx.state} "
      "(đúng: bỏ qua, giữ trạng thái; TS 24.501 §5.5.1.2.4 Complete chỉ trả lời Accept có GUTI mới)")

# P214: Enquiry chỉ hỏi RAT nr -> UE trả mấy container?
dec = decode_rrc_ue_capability_enquiry(encode_rrc_ue_capability_enquiry(tx_id=1, rat_types=["nr"]))
evs = []
ue = UeRrcConnController(ue_id="ue_p214", clock=LocalClock(), usim=Usim(supi="imsi-001010000000001", subscribers_path="data/subscribers.yaml"),
                         trace_callback=evs.append, air_client=FakeAir())
ue._handle_ue_capability_enquiry(dec)
info = [e for e in evs if e.get("name") == "UECapabilityInformation"]
rats = [c.get("rat-Type") for c in decode_rrc_ue_capability_information(bytes.fromhex(info[0]["raw_hex"])).get("containers", [])] if info else None
print(f"[P214] Enquiry rat_types={dec.get('rat_types')} -> UE trả container {rats} "
      "(đúng: chỉ ['nr']; TS 38.331 §5.6.1.3 UE gửi container cho từng RAT được hỏi)")

# P215: UE chạy ở thư mục khác -> đường dẫn năng lực tương đối
cwd = os.getcwd(); os.chdir(os.path.join(ROOT, 'review'))
try:
    ue._handle_ue_capability_enquiry(dec); r = "trả lời được"
except Exception as e:
    r = f"{type(e).__name__}: {e}"
os.chdir(cwd)
print(f"[P215] cwd=review/, enquiry -> {r} (ghi nhận: capability_config_path tương đối theo cwd)")

if not LIVE:
    sys.exit(0)

# ---------------------------------------------------------------- chạy thật
from emu5g.scenarios.registration import run_registration_scenario
import emu5g.amf.registration as REG
import emu5g.ue.rrc_conn as UER

TWO = [{"ue_id": "1", "entity_id": "ue_1", "supi": "imsi-001010000000001"},
       {"ue_id": "2", "entity_id": "ue_2", "supi": "imsi-001010000000002"}]


def names(evs, src=None):
    return [e["name"] for e in evs if e.get("kind") == "msg" and (src is None or str(e.get("src", "")).startswith(src))]


async def scen(**kw):
    evs = []
    t0 = time.perf_counter()
    try:
        r = await run_registration_scenario(trace_callback=evs.append, **kw)
        st = r["status"]
    except asyncio.TimeoutError:
        r, st = None, "TIMEOUT"
    return st, time.perf_counter() - t0, evs, r


async def main():
    # P209: UECapabilityInformation không được hỏi, gửi sau khi đăng ký xong
    holder = {}
    orig_init = UER.UeRrcConnController.__init__
    def grab(self, *a, **k):
        orig_init(self, *a, **k); holder['ue'] = self
    UER.UeRrcConnController.__init__ = grab
    # P209b: gửi UECapabilityInformation không được hỏi ngay sau Registration Complete, trong lúc mạng còn sống
    import emu5g.ue.nas as UNAS
    orig_acc = UNAS.UeNas.handle_dl_nas
    sent = {'n': 0}
    def acc_then_unsolicited(self, raw):
        out = orig_acc(self, raw)
        if self.state == "5GMM-REGISTERED" and sent['n'] == 0:
            sent['n'] = 1
            u = holder.get('ue')
            if u is not None:
                u._handle_ue_capability_enquiry({"tx_id": 3, "rat_types": ["nr"]})
        return out
    UER.UeRrcConnController.__init__ = grab
    UNAS.UeNas.handle_dl_nas = acc_then_unsolicited
    st, dt, evs, r = await scen(timeout_s=6.0)
    UNAS.UeNas.handle_dl_nas = orig_acc
    UER.UeRrcConnController.__init__ = orig_init
    print(f"[P209b] {st}; UECapabilityInformation (UE)={names(evs, 'UE').count('UECapabilityInformation')}, "
          f"RRCReconfiguration (gNB)={names(evs, 'gNB').count('RRCReconfiguration')}, "
          f"UERadioCapabilityInfoIndication={names(evs).count('UERadioCapabilityInfoIndication')} "
          "(đúng: gNB bỏ Information không có Enquiry đang chờ, chỉ 1 RRCReconfiguration; TS 38.331 §5.6.1)")

    # P210: SRB2 có được dùng không
    UER.UeRrcConnController.__init__ = grab
    st, dt, evs, r = await scen(timeout_s=6.0)
    UER.UeRrcConnController.__init__ = orig_init
    u = holder['ue']; g = r["gnb_ue_context"] if r else {}
    s2u = getattr(u, 'srb2_pdcp', None); s2g = g.get('srb2_pdcp') if g else None
    print(f"[P210] {st}; UE SRB2 tx COUNT={s2u.current_tx_count if s2u else None}, gNB SRB2 rx last={s2g.last_rx_count if s2g else None}, "
          f"UE SRB1 tx COUNT={u.srb1_pdcp.current_tx_count if u.srb1_pdcp else None} "
          "(đúng: Registration Complete đi SRB2 sau khi lập SRB2; TS 38.331 §6.2.2 ULInformationTransfer: SRB2 hoặc SRB1 chỉ khi chưa lập SRB2)")

    # P211: UE mất Accept -> AMF có gửi lại khi T3550 hết hạn không (T3550 rút còn 300 ms)
    orig_reg_init = REG.AmfRegistrationController.__init__
    def short(self, *a, **k):
        orig_reg_init(self, *a, **k); self.t3550_ms = 300
    REG.AmfRegistrationController.__init__ = short
    orig_reconf = UER.UeRrcConnController._handle_rrc_reconfiguration
    def lose_nas(self, decoded):
        d = dict(decoded); d["dedicated_nas_list"] = []
        return orig_reconf(self, d)
    UER.UeRrcConnController._handle_rrc_reconfiguration = lose_nas
    st, dt, evs, r = await scen(timeout_s=4.0)
    UER.UeRrcConnController._handle_rrc_reconfiguration = orig_reconf
    REG.AmfRegistrationController.__init__ = orig_reg_init
    amf_names = names(evs, 'AMF')
    print(f"[P211] {st} sau {dt:.1f} s; AMF gửi: Registration accept={amf_names.count('Registration accept')}, "
          f"DownlinkNASTransport={amf_names.count('DownlinkNASTransport')} "
          "(đúng: T3550 hết hạn thì gửi lại Accept, tối đa 4 lần; TS 24.501 §5.5.1.2.8 mục a)")

    # P213: AUSF nhận kết nối nhưng không trả lời -> AMF mất bao lâu?
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.8", 80)); srv.listen(8)
    held = []
    async def acceptor():
        loop = asyncio.get_running_loop(); srv.setblocking(False)
        while True:
            try:
                c, _ = await loop.sock_accept(srv); held.append(c)
            except Exception:
                return
    task = asyncio.create_task(acceptor())
    clock = LocalClock()
    st, dt, evs, r = await scen(clock=clock, start_ausf=False, timeout_s=15.0)
    task.cancel(); [c.close() for c in held]; srv.close()
    print(f"[P213] AUSF treo: {st} cause={r.get('reject_cause') if r else None} sau {dt:.1f} s giờ thật, "
          f"giờ ảo lúc xong {clock.now_ms()} ms (ghi nhận: timeout aiohttp ClientTimeout(total=5.0) là giờ thật; "
          "hướng dẫn §0.6 đòi giờ ảo)")

    # P219: 2 UE cùng preamble (tranh chấp thật như mạng thật chọn ngẫu nhiên)
    orig_start = UER.UeRrcConnController.start_connection
    def same_pre(self, *a, **k):
        k["preamble_index"] = 20
        return orig_start(self, *a, **k)
    UER.UeRrcConnController.start_connection = same_pre
    res = []
    for i in range(10):
        st, dt, evs, r = await scen(ue_configs=TWO, timeout_s=15.0)
        res.append((st, round(dt, 2)))
    UER.UeRrcConnController.start_connection = orig_start
    print(f"[P219] 2 UE cùng preamble 20, 10 lần: {sum(s == 'SUCCESS' for s, _ in res)}/10 SUCCESS, thời gian {[d for _, d in res]} "
          "(đúng: 10/10, UE thua tranh chấp thử lại theo T1.1)")

    # P220: 2 UE khác preamble (như kịch bản), RUNS lần: phân bố thời gian, lần hỏng
    res = []; fails = []
    for i in range(RUNS):
        st, dt, evs, r = await scen(ue_configs=TWO, timeout_s=15.0)
        res.append(dt)
        if st != "SUCCESS":
            fails.append((i, st, round(dt, 2), [n for n in names(evs) if n in ("Authentication request", "Authentication response", "Security mode command", "Security mode complete")][-6:]))
    slow = [round(d, 2) for d in res if d > 5.0]
    print(f"[P220] 2 UE, {RUNS} lần: trung vị {statistics.median(res):.2f} s, max {max(res):.2f} s, >5 s: {slow}, hỏng: {fails} "
          "(đúng: mọi lần < 5 s, 0 hỏng; test_2 ban đầu đặt timeout 5 s)")

    # P222: luồng N2 bị chen ngang giữa lúc gửi SMC và lúc bật mã hóa DL (giả lập máy tải nặng bằng sleep 0.1 s)
    import emu5g.gnb.rrc_conn as GRC
    o_enc, o_send = GRC.encode_rrc_security_mode_command, GRC.GnbRrcConnController._send_over_air
    flag = {'smc': False}
    def enc(*a, **k):
        flag['smc'] = True
        return o_enc(*a, **k)
    def send(self, msg):
        out = o_send(self, msg)
        if flag['smc']:
            flag['smc'] = False
            time.sleep(0.1)
        return out
    GRC.encode_rrc_security_mode_command, GRC.GnbRrcConnController._send_over_air = enc, send
    logging.disable(logging.NOTSET); cap = []
    class H(logging.Handler):
        def emit(self, rec):
            if "integrity" in rec.getMessage():
                cap.append(rec.getMessage())
    h = H(); logging.getLogger("emu5g.ue.rrc_conn").addHandler(h); logging.getLogger("emu5g.ue.rrc_conn").setLevel(logging.WARNING)
    st, dt, evs, r = await scen(timeout_s=6.0)
    logging.getLogger("emu5g.ue.rrc_conn").removeHandler(h); logging.disable(logging.CRITICAL)
    GRC.encode_rrc_security_mode_command, GRC.GnbRrcConnController._send_over_air = o_enc, o_send
    print(f"[P222] gNB chậm 0.1 s giữa gửi SMC và bật mã hóa DL: {st} sau {dt:.1f} s; UE log: {cap[:2]} "
          "(đúng: SUCCESS; mã hóa DL phải bật trước khi bản tin rời gNB, hoặc Enquiry phải chờ)")

    # P221: pcapng toàn trình: gói nas-5gs đứng riêng ngoài NGAP
    import subprocess, tempfile
    p = os.path.join(tempfile.mkdtemp(), "p221.pcapng")
    st, dt, evs, r = await scen(pcapng_output_path=p, timeout_s=6.0)
    TS = r"D:\Tools\Wireshark\tshark.exe"
    out = subprocess.run([TS, "-r", p, "-T", "fields", "-e", "frame.number", "-e", "frame.protocols", "-e", "_ws.col.Info"],
                         capture_output=True, text=True, encoding="utf8").stdout
    print(f"[P221] {st}; {len(out.splitlines())} khung")
    acc = subprocess.run([TS, "-r", p, "-Y", "nas-5gs.mm.message_type == 0x42", "-V"], capture_output=True, text=True, encoding="utf8").stdout
    keep = [l.strip() for l in acc.splitlines() if any(k in l for k in ("GPRS Timer 3", "Unit:", "Timer value", "Type of identity", "5G-TMSI", "5GS registration result", "Tracking area code", "Slice/service type"))]
    print(f"[P221] Registration Accept bản rõ trong pcapng (tshark -V): {keep[:14]}")
    mal = subprocess.run([TS, "-r", p, "-Y", "_ws.malformed || _ws.expert.severity >= warning || data"], capture_output=True, text=True, encoding="utf8").stdout
    print(f"[P221] malformed/expert>=warning/data: {len(mal.splitlines())} khung")


asyncio.run(main())
