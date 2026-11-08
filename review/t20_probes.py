"""Review 20 - đo T1.1 (lần 3), T1.2, T2.1, T2.2a, T2.2b, T2.2c bằng chạy thật. P117..P146.
Chạy (không chạy song song với pytest hay bộ đột biến, vì cần cổng 38412/80 và file nguồn gốc):
    $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t20_probes.py
Mật mã (Milenage, KDF, ECIES) được tính lại độc lập bằng `cryptography`/`hmac`/`hashlib`,
không gọi milenage.py, kdf.py hay suci.py của dự án.
"""
import os, sys, logging, asyncio, hashlib, hmac, subprocess, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'review')); from _fakeair import FakeAir  # Review 24: air_client bắt buộc
logging.disable(logging.CRITICAL)
import yaml, aiohttp
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from pycrate_asn1dir import RRCNR

from emu5g.common.simclock import LocalClock
from emu5g.radio import air
from emu5g.ue.idle import UeIdleController
from emu5g.ue import rrc_conn as ue_rrc
from emu5g.ue.rrc_conn import UeRrcConnController
from emu5g.gnb.rrc_conn import GnbRrcConnController
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.rrc import nr_rrc_ccch as cc
from emu5g.rrc.nr_rrc_dcch import decode_rrc_setup_complete
from emu5g.nas import fgmm
from emu5g.nas.fgmm import build_registration_request, decode_registration_request, decode_authentication_request, \
    build_authentication_response, build_authentication_failure
from emu5g.ngap.codec import encode_uplink_nas_transport
from emu5g.amf.n2 import AmfN2Server
from emu5g.gnb.n2 import GnbN2Client
from emu5g.amf.auth import AmfAuthController, format_serving_network_name
from emu5g.amf.ue_ctx import AmfUeContext
from emu5g.ausf.ue_auth import AusfServer
from emu5g.udm.ueau import UdmServer
from emu5g.udm import sidf as sidf_mod
from emu5g.udm.sidf import SubscriptionIdentifierDeconcealingFunction
from emu5g.ue.usim import Usim
from emu5g.nas import suci as suci_mod

NR = RRCNR.NR_RRC_Definitions
TSHARK = r"D:\Tools\Wireshark\tshark.exe"


# ---------------------------------------------------------------- Milenage, KDF độc lập
def aes(k, b):
    e = Cipher(algorithms.AES(k), modes.ECB()).encryptor()
    return e.update(b) + e.finalize()


def xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def rot(x, r):
    r //= 8
    return x[r:] + x[:r]


def mil(k, opc, rand, sqn=b"\0" * 6, amf=b"\0\0"):
    temp = aes(k, xor(rand, opc))
    c = lambda i: b"\0" * 15 + bytes([i])
    in1 = sqn + amf + sqn + amf
    out1 = xor(aes(k, xor(temp, xor(rot(xor(in1, opc), 64), c(0)))), opc)
    o = lambda r, i: xor(aes(k, xor(rot(xor(temp, opc), r), c(i))), opc)
    out2, out3, out4, out5 = o(0, 1), o(32, 2), o(64, 4), o(96, 8)
    return dict(mac_a=out1[:8], mac_s=out1[8:], res=out2[8:], ak=out2[:6], ck=out3, ik=out4, ak_s=out5[:6])


def kdf(key, fc, *ps):
    s = bytes([fc])
    for p in ps:
        p = p.encode() if isinstance(p, str) else p
        s += p + len(p).to_bytes(2, "big")
    return hmac.new(key, s, hashlib.sha256).digest()


# tự kiểm Milenage độc lập bằng TS 35.208 Test Set 1
_t = mil(bytes.fromhex("465b5ce8b199b49faa5f0a2ee238a6bc"), bytes.fromhex("cd63cb71954a9f4e48a5994e37a02baf"),
         bytes.fromhex("23553cbe9637a89d218ae64dae47bf35"), bytes.fromhex("ff9bb4d0b607"), bytes.fromhex("b9b9"))
assert (_t["mac_a"].hex(), _t["mac_s"].hex(), _t["res"].hex(), _t["ak"].hex(), _t["ak_s"].hex()) == \
    ("4a9ffac354dfafb3", "01cfaf9ec4e871e9", "a54211d5e3ba50bf", "aa689c648370", "451e8beca43b"), "Milenage độc lập sai"

SUB = {s["supi"]: s for s in yaml.safe_load(open("data/subscribers.yaml", encoding="utf8"))["subscribers"]}
S1 = SUB["imsi-001010000000001"]
K, OPC = bytes.fromhex(S1["k"]), bytes.fromhex(S1["opc"])
SNN = "5G:mnc001.mcc001.3gppnetwork.org"


def run(coro):
    return asyncio.run(coro)


# ================================================================ T1.1
# P117: luồng RRC thật (UeIdleController.start_rrc_setup) có đi qua Air / UeRachController không
cnt = {"rach": 0, "airclient": 0}
_orig_rach, _orig_ac = air.UeRachController.__init__, air.AirClient.__init__
def _rach_init(self, *a, **k):
    cnt["rach"] += 1; _orig_rach(self, *a, **k)
def _ac_init(self, *a, **k):
    cnt["airclient"] += 1; _orig_ac(self, *a, **k)
air.UeRachController.__init__, air.AirClient.__init__ = _rach_init, _ac_init
clock = LocalClock(); clock.on_tick(0); evs = []
u = UeIdleController(ue_id="u117", clock=clock, position=(50.0, 0.0), trace_callback=evs.append)
GnbBroadcaster(cell_id="gnb1", clock=clock, broadcast_callback=u.handle_broadcast_message, q_rxlevmin_field=-60).start()
for t in range(0, 200, 10):
    clock.on_tick(t)
g = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
def tx(m):
    if m.get("msg_type") == "PRACH_MSG1":
        u.rrc_conn.handle_incoming_message(g._handle_msg1(m))
    elif m.get("msg_type") == "MSG3_RRC_SETUP_REQ":
        r = g.handle_msg3(m)
        if r: u.rrc_conn.handle_incoming_message(r)
r = u.start_rrc_setup(air_client=FakeAir(tx))
air.UeRachController.__init__, air.AirClient.__init__ = _orig_rach, _orig_ac
src = open("emu5g/ue/rrc_conn.py", encoding="utf8").read()
n_air_use = sum(1 for line in src.splitlines() if "Air" in line.replace("AirClient", "") and not line.lstrip().startswith(("from", "#", '"', "-")))
print(f"[P117] UeIdleController.start_rrc_setup -> state={r.state}; số UeRachController tạo ra: {cnt['rach']}; số AirClient tạo ra: {cnt['airclient']}; "
      f"Msg1 do UeRrcConnController tự dựng dict 'PRACH_MSG1': {'PRACH_MSG1' in src}; số dòng rrc_conn.py dùng tên Air ngoài dòng import: {n_air_use} "
      f"(đúng: luồng RRC đi qua UeRachController/AirClient của T0.2b, không có dict PRACH_MSG1 tự chế; Review 19 §5.1 mục 1)")

# P118: UE ở WAIT_RAR không có RAR: máy thứ hai thiếu ra-ResponseWindow của T0.2b
clock = LocalClock(); clock.on_tick(0); sent = []
ue = UeRrcConnController(ue_id="UE#118", clock=clock, pci=1, seed=1, air_client=FakeAir(sent.append))
ue.start_connection()
for t in range(10, 5010, 10):
    clock.on_tick(t)
print(f"[P118] Msg1 gửi ở t=0, không có RAR trong 5 s giờ ảo -> state={ue.state}, số Msg1 đã gửi={len(sent)} "
      f"(đúng: hết ra-ResponseWindow thì phát lại Msg1, tới preambleTransMax thì RA_PROBLEM; TS 38.321 §5.1.4; UeRachController T0.2b đã có)")

# P119: UE thua tranh chấp nhưng RRCSetup không có SRB1 -> UE xử lý nội dung RRC trước khi phân xử tranh chấp
clock = LocalClock(); clock.on_tick(0); sent = []
ue = UeRrcConnController(ue_id="UE#119", clock=clock, pci=1, seed=7, air_client=FakeAir(sent.append))
ue.start_connection(); ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "tc_rnti": 50, "bi": 5})
bad = {"message": ("c1", ("rrcSetup", {"rrc-TransactionIdentifier": 0, "criticalExtensions": ("rrcSetup", {
    "radioBearerConfig": {"srb-ToAddModList": [{"srb-Identity": 2}]}, "masterCellGroup": cc.encode_cell_group_config(0)})}))}
NR.DL_CCCH_Message.set_val(bad); bad_hex = NR.DL_CCCH_Message.to_uper().hex()
other_ce = cc.build_contention_resolution_ce(bytes.fromhex("aabbccddeeff")).hex()
ue.handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 50, "raw_hex": bad_hex, "mac_ce": {"raw_hex": other_ce}})
st = ue.state; n0 = len(sent)
for t in range(10, 3000, 10):
    clock.on_tick(t)
print(f"[P119] Msg4 mang CE của UE khác (thua tranh chấp) + RRCSetup thiếu SRB1 -> state ngay sau Msg4={st}; số Msg1 gửi lại trong 3 s={len(sent) - n0} "
      f"(đúng: MAC phân xử tranh chấp trước, thua thì backoff theo BI rồi gửi lại Msg1; PDU RRC của UE khác không được giao lên RRC; TS 38.321 §5.1.5)")

# ================================================================ T1.2
# P120: RRCSetupComplete: rrc-TransactionIdentifier, selectedPLMN, registeredAMF theo GUTI
def setup_complete(tx_id, guti=None):
    clock = LocalClock(); clock.on_tick(0); sent = []; evs = []
    ue = UeRrcConnController(ue_id="UE#120", clock=clock, pci=1, seed=5, air_client=FakeAir(sent.append), trace_callback=evs.append)
    ue.fiveg_guti = guti
    ue.start_connection(); ue.handle_incoming_message({"msg_type": "RAR_MSG2", "pci": 1, "tc_rnti": 70, "bi": 0})
    setup = cc.encode_rrc_setup(tx_id=tx_id, srb_id=1, cell_group_id=0)
    ue.handle_incoming_message({"msg_type": "MSG4_RRC_SETUP", "tc_rnti": 70, "raw_hex": setup.hex(),
                                "mac_ce": {"raw_hex": cc.build_contention_resolution_ce(ue.msg3_bytes).hex()}})
    ul = [m for m in sent if m.get("msg_type") == "UL_DCCH_MESSAGE"]
    return ue, clock, evs, (decode_rrc_setup_complete(__import__("emu5g.protocols.pdcp", fromlist=["PdcpEntity"]).PdcpEntity(rb_id=1, is_srb=True, entity_side="gnb").receive(bytes.fromhex(ul[0]["pdcp_pdu"]))) if ul else None)  # Review 24: UL-DCCH chỉ còn pdcp_pdu
ue, clock, evs, d = setup_complete(3)
NR.UL_DCCH_Message.from_uper(bytes.fromhex([e for e in evs if e.get("name") == "RRCSetupComplete"][0]["raw_hex"]))
ies = NR.UL_DCCH_Message.get_val()["message"][1][1]["criticalExtensions"][1]
_, _, _, d2 = setup_complete(2, guti={"guami": {"plmn": {"mcc": "001", "mnc": "01"}, "region_id": 1, "set_id": 1, "pointer": 0}, "5g_s_tmsi": 0x0040_0000_0001})
NR.UL_DCCH_Message.from_uper(bytes.fromhex([e for e in setup_complete(2, guti={"guami": {"plmn": {"mcc": "001", "mnc": "01"}, "region_id": 1, "set_id": 1, "pointer": 0},
                                                                              "5g_s_tmsi": 0x0040_0000_0001})[2] if e.get("name") == "RRCSetupComplete"][0]["raw_hex"]))
ies2 = NR.UL_DCCH_Message.get_val()["message"][1][1]["criticalExtensions"][1]
print(f"[P120] RRCSetup tx=3 -> RRCSetupComplete tx={d and d['tx_id']}, selectedPLMN={ies.get('selectedPLMN-Identity')}, "
      f"lần đầu (không GUTI) có registeredAMF: {'registeredAMF' in ies}, có ng-5G-S-TMSI: {'ng-5G-S-TMSI-Value' in ies}; "
      f"có GUTI -> registeredAMF={ies2.get('registeredAMF')}, ng-5G-S-TMSI-Value={ies2.get('ng-5G-S-TMSI-Value')} "
      f"(đúng: tx=3, selectedPLMN=1, lần đầu không có cả hai trường; có GUTI thì có registeredAMF và ng-5G-S-TMSI-Value = ('ng-5G-S-TMSI-Part2', 9 bit) "
      f"vì RRCSetup trả lời RRCSetupRequest; TS 38.331 §5.3.3.4)")

# P121: Registration Request (bản rõ)
nas = build_registration_request(mcc="001", mnc="01", msin="0000000001", ngksi=7, follow_on_req=True)
dr = decode_registration_request(nas)
print(f"[P121] Registration Request {nas.hex()} -> type={hex(dr.get('msg_type', 0)) if isinstance(dr.get('msg_type'), int) else dr.get('msg_type')}, "
      f"ngKSI={dr.get('ngksi')}, FOR={dr.get('for_bit')}, reg_type={dr.get('reg_type')}, SUCI={ {k: dr['suci'].get(k) for k in ('scheme_id', 'hnpkid', 'routing_ind', 'msin')} }, "
      f"UE sec cap={dr.get('ue_sec_cap')} (đúng: 0x41, ngKSI 7, FOR 1, initial, scheme 0, MSIN 0000000001, có 5G-EA0/128-5G-EA2/128-5G-IA2)")

# P122: T3510 15 s giờ ảo
ue, clock, evs, _ = setup_complete(1)
t0 = clock.now_ms(); fired = []
orig = ue._on_t3510_expired
ue._on_t3510_expired = lambda: (fired.append(clock.now_ms()), orig())
# timer đã đăng ký trước khi thay hàm: đo bằng sự kiện timer trong trace
for t in range(t0 + 10, t0 + 15100, 10):
    clock.on_tick(t)
tev = [(e.get("name"), e.get("ts_sim_ms")) for e in evs if e.get("kind") == "timer"]
print(f"[P122] RRCSetupComplete ở t={t0}; sự kiện timer: {tev}; fgmm_state={ue.fgmm_state} (đúng: T3510 bắt đầu ở t={t0}, hết hạn ở t={t0 + 15000})")

# P123: gNB nhận UL-DCCH chỉ có raw_hex (không qua PDCP SRB1)
clock = LocalClock(); clock.on_tick(0)
g = GnbRrcConnController(cell_id="gnb1", clock=clock, pci=1)
ue = UeRrcConnController(air_client=FakeAir(), ue_id="UE#123", clock=clock, pci=1, seed=9)
ue.start_connection(); rar = g._handle_msg1({}); ue.handle_incoming_message(rar)
m4 = g.handle_msg3({"ue_id": "UE#123", "tc_rnti": ue.tc_rnti, "raw_hex": ue.msg3_bytes.hex()})
crnti = m4["tc_rnti"]
from emu5g.rrc.nr_rrc_dcch import encode_rrc_setup_complete
pdu = encode_rrc_setup_complete(tx_id=0, selected_plmn_id=1, dedicated_nas_bytes=b"\x7e\x00\x41\x79")
res = g.handle_ul_dcch({"c_rnti": crnti, "ue_id": "UE#123", "raw_hex": pdu.hex()})  # Review 25: ue_id đúng chủ để đo đúng đường raw_hex
print(f"[P123] gNB nhận UL-DCCH chỉ có raw_hex (bỏ qua PDCP SRB1, không MAC-I) -> {res and res.get('status')}; hàng đợi NAS={len(g.nas_uplink_queue)} "
      f"(đúng: SRB1 chỉ nhận PDU PDCP; khi T2.4 bật integrity, đường tắt này cho RRC không bảo vệ đi qua; TS 38.323 §5.9)")


# ================================================================ T2.1
async def p_t21():
    out = {}
    # P124: NGSetup PLMN sai, TAC đúng
    amf = AmfN2Server(); await amf.start()
    try:
        g_bad = GnbN2Client(gnb_id=7, mcc="999", mnc="99")
        ok = await g_bad.setup(); await g_bad.disconnect()
        out["P124"] = ok
        # P125: NGSetupFailure -> chờ TimeToWait rồi thử lại?
        evs = []
        g_tac = GnbN2Client(gnb_id=8, tac=b"\x00\x00\x09", trace_callback=evs.append)
        ok2 = await g_tac.setup(); await asyncio.sleep(2.5)
        out["P125"] = (ok2, [e["name"] for e in evs])
        await g_tac.disconnect()
        # P126/P127/P128: 2 gNB, cùng RAN-UE-NGAP-ID; UL NAS với RAN id lạ; trace
        ev1, ev2, dl = [], [], []
        g1 = GnbN2Client(gnb_id=1, local_ip="127.0.0.2", trace_callback=ev1.append, dl_nas_callback=lambda c, n: dl.append(n))
        g2 = GnbN2Client(gnb_id=2, local_ip="127.0.0.3", trace_callback=ev2.append)
        await g1.setup(); await g2.setup()
        nas1 = build_registration_request(mcc="001", mnc="01", msin="0000000001")
        nas2 = build_registration_request(mcc="001", mnc="01", msin="0000000002")
        r1 = await g1.send_initial_ue_message(c_rnti=0x11, nas_pdu=nas1)
        r2 = await g2.send_initial_ue_message(c_rnti=0x11, nas_pdu=nas2)
        await asyncio.sleep(0.5)
        out["P126"] = (r1, r2, len(amf.ue_contexts), dict(amf.ran_to_amf_map),
                       [(c.amf_ue_ngap_id, c.ran_ue_ngap_id, c.gnb_id, c.supi, c.security_capabilities) for c in amf.ue_contexts.values()])
        amf_id = [c.amf_ue_ngap_id for c in amf.ue_contexts.values() if c.supi and c.supi.endswith("1")][0]
        before = [c.nas_ul_count for c in amf.ue_contexts.values()]
        await g1._send_pdu(encode_uplink_nas_transport(amf_ue_ngap_id=amf_id, ran_ue_ngap_id=999, nas_pdu=b"\x7e\x00\x57",
                                                       cell_identity=1, tac=b"\x00\x00\x01", mcc="001", mnc="01"), "UplinkNASTransport")
        await asyncio.sleep(0.3)
        out["P127"] = (amf_id, before, [c.nas_ul_count for c in amf.ue_contexts.values()])
        out["P128"] = [(e["name"], e["ts_sim_ms"], e["run_id"], e["src"], e["l4"]["src"]) for e in ev1]
        # P129: AMF nhận InitialUEMessage có khởi động 5G-AKA không (có UDM/AUSF chạy)
        out["P129"] = len(dl)
        await g1.disconnect(); await g2.disconnect()
    finally:
        await amf.stop()
    return out

udm = None
async def p_t21_with_core():
    udm = UdmServer(); ausf = AusfServer(udm_url="http://127.0.0.9:80")
    await udm.start(); await ausf.start()
    try:
        return await p_t21()
    finally:
        await ausf.stop(); await udm.stop()

o = run(p_t21_with_core())
print(f"[P124] gNB PLMN 999/99, TAC đúng -> NGSetup thành công: {o['P124']} (đúng: False, AMF trả NGSetupFailure cause misc unknown-PLMN-or-SNPN; TS 38.413 §8.7.1.4, hướng dẫn T2.1 mục 3)")
print(f"[P125] TAC sai -> setup()={o['P125'][0]}; bản tin gNB gửi trong 3.5 s: {o['P125'][1]} (đúng: NGSetupFailure TimeToWait v1s -> gNB chờ 1 s rồi gửi lại NGSetupRequest; TS 38.413 §8.7.1.4)")
print(f"[P126] 2 gNB, mỗi gNB 1 UE: RAN-UE-NGAP-ID {o['P126'][0]}, {o['P126'][1]}; AMF có {o['P126'][2]} ngữ cảnh; ran_to_amf_map={o['P126'][3]}; "
      f"ngữ cảnh (amf_id, ran_id, gnb_id, supi, security_capabilities)={o['P126'][4]} (đúng: khóa ánh xạ gồm gNB thật; mỗi ngữ cảnh ghi đúng gnb_id 1 và 2; "
      f"security_capabilities có 5G-EA0/EA2/IA2 như UE gửi)")
print(f"[P127] UplinkNASTransport AMF-UE-NGAP-ID={o['P127'][0]} đúng nhưng RAN-UE-NGAP-ID=999 lạ -> nas_ul_count trước {o['P127'][1]} sau {o['P127'][2]} "
      f"(đúng: không nhận, ErrorIndication cause unknown-local-UE-NGAP-ID / inconsistent-remote-UE-NGAP-ID; hướng dẫn T2.1 Bẫy bảo mật)")
print(f"[P128] trace N2 của gNB (name, ts_sim_ms, run_id, src, l4.src): {o['P128']} (đúng: ts_sim_ms theo giờ ảo, run_id của lần chạy, src dạng gNB#1; PLAN §5)")
print(f"[P129] AMF nhận InitialUEMessage (Registration Request), UDM/AUSF đang chạy -> số DownlinkNASTransport UE nhận trong 0.8 s: {o['P129']} "
      f"(đúng sau T2.2a: 1 Authentication Request; AmfN2Server không gọi AmfAuthController)")


# ================================================================ T2.2a / T2.2b
async def p_aka():
    out = {}
    udm = UdmServer(); ausf = AusfServer(udm_url="http://127.0.0.9:80")
    await udm.start(); await ausf.start()
    try:
        rand = bytes.fromhex("23553cbe9637a89d218ae64dae47bf35"); udm.injected_rand = rand
        async with aiohttp.ClientSession() as s:
            async with s.post("http://127.0.0.9:80/nudm-ueau/v1/imsi-001010000000001/security-information/generate-auth-data",
                              json={"servingNetworkName": SNN, "ausfInstanceId": "x"}) as r:
                av = (await r.json())["authenticationVector"]
        autn = bytes.fromhex(av["autn"]); m = mil(K, OPC, rand)
        sqn = xor(autn[:6], m["ak"]); m = mil(K, OPC, rand, sqn, autn[6:8])
        xres = kdf(m["ck"] + m["ik"], 0x6B, SNN, rand, m["res"])[16:]
        kausf = kdf(m["ck"] + m["ik"], 0x6A, SNN, autn[:6])
        out["P130"] = (autn[6:8].hex(), m["mac_a"] == autn[8:], av["xresStar"] == xres.hex(), av["kausf"] == kausf.hex(), sqn.hex())
        # AUSF
        async with aiohttp.ClientSession() as s:
            async with s.post("http://127.0.0.8:80/nausf-auth/v1/ue-authentications", json={"supiOrSuci": "imsi-001010000000001", "servingNetworkName": SNN}) as r:
                st = r.status; loc = r.headers.get("Location"); ctxj = await r.json()
            a = ctxj["5gAuthData"]; autn = bytes.fromhex(a["autn"]); m = mil(K, OPC, rand)
            sqn = xor(autn[:6], m["ak"]); m = mil(K, OPC, rand, sqn, autn[6:8])
            res_star = kdf(m["ck"] + m["ik"], 0x6B, SNN, rand, m["res"])[16:]
            hx = hashlib.sha256(rand + res_star).digest()[16:]
            kseaf = kdf(kdf(m["ck"] + m["ik"], 0x6A, SNN, autn[:6]), 0x6C, SNN)
            async with s.put("http://127.0.0.8:80" + ctxj["_links"]["5g-aka"]["href"], json={"resStar": res_star.hex()}) as r:
                cj = await r.json()
            async with s.put("http://127.0.0.8:80" + ctxj["_links"]["5g-aka"]["href"], json={"resStar": res_star.hex()}) as r:
                again = r.status
        out["P131"] = (st, loc, a["hxresStar"] == hx.hex(), cj.get("authResult"), cj.get("kseaf") == kseaf.hex(), again)
        udm.injected_rand = None

        # P132/P133: USIM
        usim = Usim(supi="imsi-001010000000001", k=K, opc=OPC, sqn_ms=5)
        rr = os.urandom(16); mm = mil(K, OPC, rr, (6).to_bytes(6, "big"), b"\x00\x00")
        out["P132"] = usim.authenticate(rr, xor((6).to_bytes(6, "big"), mm["ak"]) + b"\x00\x00" + mm["mac_a"], SNN)["status"]
        usim = Usim(supi="imsi-001010000000001", k=K, opc=OPC, sqn_ms=0x20)
        big = (1 << 47).to_bytes(6, "big"); mm = mil(K, OPC, rr, big, b"\x80\x00")
        out["P133"] = usim.authenticate(rr, xor(big, mm["ak"]) + b"\x80\x00" + mm["mac_a"], SNN)["status"]

        # P134: AMF nhận RES* sai
        clock = LocalClock(); clock.on_tick(0); sent = []
        amfa = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:80")
        ctx = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1, supi="imsi-001010000000001")
        await amfa.initiate_aka(ctx, sent.append)
        ok = await amfa.handle_authentication_response(ctx, build_authentication_response(b"\x11" * 16))
        out["P134"] = (ok, [x[2] if len(x) > 2 else None for x in sent], len(sent))

        # P135: T3560 hết hạn; 2 UE dùng chung một bộ điều khiển AMF
        clock = LocalClock(); clock.on_tick(0); sent = []; fired = []
        amfa = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:80")
        orig = amfa._on_t3560_expired
        amfa._on_t3560_expired = lambda: (fired.append(clock.now_ms()), orig())
        c1 = AmfUeContext(amf_ue_ngap_id=1, ran_ue_ngap_id=1, supi="imsi-001010000000001")
        c2 = AmfUeContext(amf_ue_ngap_id=2, ran_ue_ngap_id=2, supi="imsi-001010000000002")
        await amfa.initiate_aka(c1, sent.append)
        clock.on_tick(1000)
        await amfa.initiate_aka(c2, sent.append)
        for t in range(1010, 30000, 10):
            clock.on_tick(t)
        out["P135"] = (fired, len(sent))

        # P136: Synch failure lặp: UE luôn báo SQN_MS = 0 với AUTS hợp lệ
        clock = LocalClock(); clock.on_tick(0); sent = []
        amfa = AmfAuthController(clock=clock, ausf_url="http://127.0.0.8:80")
        ctx = AmfUeContext(amf_ue_ngap_id=3, ran_ue_ngap_id=3, supi="imsi-001010000000002")
        await amfa.initiate_aka(ctx, sent.append)
        actions = []
        for _ in range(5):
            req = decode_authentication_request(sent[-1]); rnd = req["rand"]
            ms = mil(K, OPC, rnd, b"\0" * 6, b"\0\0")
            auts = xor(b"\0" * 6, ms["ak_s"]) + ms["mac_s"]
            r = await amfa.handle_authentication_failure(ctx, build_authentication_failure(cause=21, auts=auts), sent.append)
            actions.append(r.get("action"))
        out["P136"] = actions

        # P137: AMF với SUCI Profile A (không override)
        nas = build_registration_request(mcc="001", mnc="01", msin="0000000001", suci_protection="profileA", hnpk_id=1)
        d = decode_registration_request(nas)
        ctx = AmfUeContext(amf_ue_ngap_id=4, ran_ue_ngap_id=4, suci=d["suci"], supi=d["suci"].get("supi"))
        sent = []
        amfa = AmfAuthController(clock=LocalClock(), ausf_url="http://127.0.0.8:80")
        amfa.clock.on_tick(0)
        try:
            ok = await amfa.initiate_aka(ctx, sent.append)
        except Exception as e:
            ok = f"{type(e).__name__}: {e}"
        out["P137"] = (d["suci"].get("scheme_id"), repr(d["suci"].get("raw_hex"))[:20], ok, len(sent))
        # P138: AUTS hỏng 1 bit -> UDM; và UDM có trả SQN mới?
        bad_auts = bytearray(auts); bad_auts[10] ^= 1
        async with aiohttp.ClientSession() as s:
            async with s.post("http://127.0.0.8:80/nausf-auth/v1/ue-authentications", json={"supiOrSuci": "imsi-001010000000002", "servingNetworkName": SNN,
                              "resynchronizationInfo": {"rand": rnd.hex(), "auts": bytes(bad_auts).hex()}}) as r:
                out["P138"] = r.status
    finally:
        await ausf.stop(); await udm.stop()
    return out

o = run(p_aka())
print(f"[P130] UDM (RAND Test Set 1, SNN {SNN}): AMF trong AUTN={o['P130'][0]}, MAC-A khớp tính độc lập={o['P130'][1]}, xresStar khớp={o['P130'][2]}, "
      f"kausf khớp={o['P130'][3]}, SQN={o['P130'][4]} (đúng: 8000, True, True, True; TS 33.501 Annex A.2, A.4)")
print(f"[P131] AUSF POST -> {o['P131'][0]}, Location={o['P131'][1]}; hxresStar khớp={o['P131'][2]}; PUT -> {o['P131'][3]}, kseaf khớp={o['P131'][4]}; "
      f"PUT lần 2 cùng ngữ cảnh -> HTTP {o['P131'][5]} (đúng: 201, có Location, True, AUTHENTICATION_SUCCESS, True; xác nhận lần 2 không được trả lại K_SEAF)")
print(f"[P132] USIM nhận AUTN MAC đúng nhưng AMF=0x0000 (bit tách = 0) -> {o['P132']} "
      f"(đúng: không chấp nhận; TS 33.501 §6.1.3.2 bước 6: ME kiểm bit tách AMF; sai thì Authentication Failure cause #26 non-5G authentication unacceptable, TS 24.501 §5.4.1.3.7)")
print(f"[P133] USIM SQN_MS=0x20, mạng gửi SQN=2^47 (nhảy 1.4e14) -> {o['P133']} "
      f"(đúng: SYNCH_FAILURE khi SEQ - SEQ_MS > Δ, TS 33.102 Annex C.2.2; hướng dẫn T2.2b: 'không so <= thô', Δ ví dụ 2^28)")
print(f"[P134] AMF nhận RES* sai -> handle_authentication_response={o['P134'][0]}; số NAS AMF gửi xuống UE (gồm Authentication Request)={o['P134'][2]} "
      f"(đúng: có thêm Authentication Reject (0x58), hướng dẫn T2.2a 'Ca biên'; REVIEW_REQUEST §2 ghi 'AMF gửi Authentication Reject')")
print(f"[P135] UE1 Authentication Request ở t=0, UE2 ở t=1000; T3560 hết hạn ở: {o['P135'][0]}; tổng số NAS gửi trong 30 s: {o['P135'][1]} "
      f"(đúng: hết hạn ở 6000 và 7000, mỗi lần gửi lại Authentication Request, tối đa 4 lần mỗi UE; TS 24.501 §5.4.1.3.7 c)")
print(f"[P136] UE báo Synch failure 5 lần liên tiếp (AUTS hợp lệ, SQN_MS=0) -> hành động AMF: {o['P136']} "
      f"(đúng: giới hạn số lần đồng bộ lại liên tiếp (ví dụ 2) rồi Authentication Reject; hướng dẫn T2.2b Bẫy bảo mật)")
print(f"[P137] Registration Request SUCI Profile A -> AMF ctx.suci scheme_id={o['P137'][0]}, raw_hex={o['P137'][1]}; initiate_aka không override -> {o['P137'][2]}, "
      f"số NAS gửi={o['P137'][3]} (đúng: True, 1; AMF chuyển SUCI Profile A cho AUSF/UDM, không gõ 'suci-0-001-01-0-0-0-')")
print(f"[P138] AUTS hỏng 1 bit -> AUSF trả HTTP {o['P138']} (đúng: 403 từ UDM, AUSF chuyển lại)")

# ================================================================ T2.2c
v = __import__("json").load(open("tests/data/suci_profile_a.json", encoding="utf8"))
hp = X25519PrivateKey.from_private_bytes(bytes.fromhex(v["home_network_private_key_hex"]))
ep = X25519PrivateKey.from_private_bytes(bytes.fromhex(v["ephemeral_private_key_hex"]))
epub = ep.public_key().public_bytes_raw(); hpub = hp.public_key().public_bytes_raw()
z = ep.exchange(X25519PublicKey.from_public_bytes(hpub))
kd = b"".join(hashlib.sha256(z + i.to_bytes(4, "big") + epub).digest() for i in (1, 2))
ek, icb, mk = kd[:16], kd[16:32], kd[32:64]
ct = Cipher(algorithms.AES(ek), modes.CTR(icb)).encryptor().update(bytes.fromhex(v["scheme_input_bcd_hex"]))
tag = hmac.new(mk, ct, hashlib.sha256).digest()[:8]
indep = epub + ct + tag
chk = dict(pub=hpub.hex() == v["home_network_public_key_hex"], eph=epub.hex() == v["ephemeral_public_key_hex"], z=z.hex() == v["shared_secret_z_hex"],
           ek=ek.hex() == v["enc_key_hex"], icb=icb.hex() == v["icb_hex"], mk=mk.hex() == v["mac_key_hex"], out=indep.hex() == v["scheme_output_hex"])
proj, _ = suci_mod.encrypt_suci_profile_a(v["msin"], hpub, ephemeral_priv_override=bytes.fromhex(v["ephemeral_private_key_hex"]))
s = SubscriptionIdentifierDeconcealingFunction(keys_dir="data/hn_keys")
print(f"[P139] vector C.4.3.1 tính lại độc lập (X25519, X9.63-KDF, AES-CTR, HMAC): {chk}; scheme output dự án == vector: {proj.hex() == v['scheme_output_hex']}; "
      f"SIDF giải -> {s.deconceal(bytes.fromhex(v['scheme_output_hex']), 1, '274', '012')} (đúng: mọi mục True, imsi-274012001002086)")

# P140: SIDF kiểm tag trước khi giải mã
calls = []
_orig_cipher = sidf_mod.Cipher
sidf_mod.Cipher = lambda *a, **k: (calls.append(1), _orig_cipher(*a, **k))[1]
bad = bytearray(bytes.fromhex(v["scheme_output_hex"])); bad[-1] ^= 1
try:
    s.deconceal(bytes(bad), 1, "274", "012"); r1 = "nhận"
except ValueError as e:
    r1 = f"ValueError ({e})"
n_bad = len(calls)
bad2 = bytearray(bytes.fromhex(v["scheme_output_hex"])); bad2[33] ^= 1
try:
    s.deconceal(bytes(bad2), 1, "274", "012"); r2 = "nhận"
except ValueError as e:
    r2 = "ValueError"
s.deconceal(bytes.fromhex(v["scheme_output_hex"]), 1, "274", "012")
sidf_mod.Cipher = _orig_cipher
print(f"[P140] tag sai 1 bit -> {r1}; ciphertext sai 1 bit -> {r2}; số lần SIDF tạo AES khi tag sai: {n_bad}, sau đó với SUCI đúng: {len(calls) - n_bad} "
      f"(đúng: từ chối cả hai, 0 lần AES khi tag sai, 1 lần khi đúng; TS 33.501 C.3.3)")

# P141: 100 SUCI ngẫu nhiên
outs, okn = set(), 0
for i in range(100):
    so, _ = suci_mod.encrypt_suci_profile_a("0000000001", hpub)
    outs.add(so)
    okn += s.deconceal(so, 1, "001", "01") == "imsi-001010000000001"
print(f"[P141] 100 lần SUCI Profile A cho MSIN 0000000001 -> SIDF giải đúng {okn}/100, số scheme output khác nhau {len(outs)} (đúng: 100/100, 100)")

# P142: OPc trong subscribers.yaml có phải OPc của Test Set 1 không
op_ts1 = bytes.fromhex("cdc202d5123e20f62b6d676ac72cb318")
opc_ts1 = aes(K, op_ts1); opc_ts1 = xor(opc_ts1, op_ts1)
print(f"[P142] subscribers.yaml opc={S1['opc']}; TS 35.208 Test Set 1: OP=cdc202d5..., OPc={opc_ts1.hex()} "
      f"(đúng: trường opc phải bằng OPc của Test Set 1 (cd63cb71...), không phải OP; hướng dẫn §0 mục 9 'chỉ dùng khóa thử của TS 35.208 Test Set 1')")
