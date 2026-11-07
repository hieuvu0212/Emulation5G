"""Review 18 - đo phần mới của T0.6/T0.7/T0.3b. P104..P108.
Chạy: $env:PYTHONIOENCODING='utf-8'; review/.venv/Scripts/python.exe review/t18_probes.py
"""
import os, sys, logging, inspect
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); os.chdir(ROOT)
logging.disable(logging.CRITICAL)
import yaml
from emu5g.common.simclock import LocalClock
from emu5g.gnb.broadcast import GnbBroadcaster
from emu5g.ue.idle import UeIdleController
from emu5g.rrc import nr_broadcast as nb
from emu5g.dictionary.lookup import lookup

base = yaml.safe_load(open('radio_config.yaml', encoding='utf8'))['cells']


def si_of(cfg_override):
    clock = LocalClock(); clock.on_tick(0); evs = []
    cfg = dict(base['gnb1']); cfg.update(cfg_override)
    try:
        b = GnbBroadcaster(cell_id="gnb1", clock=clock, cell_cfg=cfg, broadcast_callback=evs.append)
        b.start(); clock.on_tick(10)
    except Exception as e:
        return f"{type(e).__name__}: {str(e)[:80]}"
    out = []
    for e in evs:
        if e['name'] == 'SystemInformation':
            v = nb.decode_system_information(bytes.fromhex(e['raw_hex']))
            for it in v['message'][1][1]['criticalExtensions'][1]['sib-TypeAndInfo']:
                if it[0] == 'sib3':
                    out = [(n['physCellId'], n.get('q-OffsetCell')) for n in it[1]['intraFreqNeighCellList']]
    return out if out else f"không có SIB3 (số sự kiện {len(evs)}, tên {sorted({e['name'] for e in evs})})"


# P104: q-OffsetCell từ config có giá trị không thuộc ENUMERATED
for q in (4, 7, -7, 30):
    print(f"[P104] neighbors gnb2 q_offset_db={q} -> SIB3 {si_of({'neighbors': [{'cell': 'gnb2', 'q_offset_db': q}]})}")
print("       (đúng: 4 -> dB4; 7, -7 không có trong ENUMERATED q-OffsetRange (..dB6, dB8..; ..dB-8, dB-6..) và 30 ngoài miền -> ValueError khi đọc config, TS 38.331 Q-OffsetRange)")

# P105: lân cận tên lạ trong config
print(f"[P105] neighbors cell='gnbX' (không có trong config) -> SIB3 {si_of({'neighbors': [{'cell': 'gnbX', 'q_offset_db': 0}]})} "
      f"(đúng: ValueError, không tự gán pci 2)")

# P106: p_max_dbm ngoài miền -30..33
for pm in (26, 40):
    print(f"[P106] p_max_dbm={pm} -> {si_of({'p_max_dbm': pm}) if pm == 40 else 'xem P84'} (đúng với 40: ValueError khi đọc config, P-Max INTEGER -30..33)")

# P107: cửa sổ chọn cell: số lần đổi trạng thái/camp trong cửa sổ
clock = LocalClock(); clock.on_tick(0); st = []
u = UeIdleController(ue_id="u107", clock=clock, position=(700.0, 0.0), trace_callback=lambda e: st.append(e) if e.get('kind') == 'state' else None)
mib = nb.encode_mib(nb.build_default_mib()).hex()
for cell, pci in (("gnb1", 1), ("gnb2", 2)):
    u.handle_broadcast_message({"source_id": cell, "pci": pci, "channel": "nr-rrc.bcch.bch", "name": "x", "raw_hex": mib})
    u.handle_broadcast_message({"source_id": cell, "pci": pci, "channel": "nr-rrc.bcch.dl.sch", "name": "x",
                                "raw_hex": nb.encode_sib1(nb.build_default_sib1(q_rxlevmin=-65, q_qualmin=-43)).hex()})
print(f"[P107] cửa sổ 160 ms, gnb1 rồi gnb2 (mạnh hơn) -> sự kiện state: {[(e['ts_sim_ms'], e.get('name'), e.get('state'), e.get('cell_id')) for e in st]} "
      f"(đúng: camp một lần, vào gnb2, sau khi cửa sổ đóng; không camp gnb1 rồi đổi)")

# P108: giải thích tiếng Việt cho tên sự kiện thật
res = {}
for n in ('NR MIB', 'NR SIB1', 'SystemInformation', 'RRCSetupRequest', 'Registration request'):
    try:
        res[n] = lookup(n)['stt']
    except Exception as e:
        res[n] = type(e).__name__
print(f"[P108] web add_event gọi lookup(name): {res} (đúng: mỗi bản tin có mục từ điển; panel 'Giải thích tiếng Việt', TASKS T0.3b)")
