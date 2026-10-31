"""Review 1 - chạy lại nguyên văn các đoạn mã/hex trong PLAN.md §3 để đối chiếu con số PLAN ghi.

Chạy:  review/.venv/Scripts/python.exe review/r1_plan_snippets.py
"""
from binascii import hexlify, unhexlify
from pycrate_asn1dir import RRCNR, RRCLTE, NGAP

def h(b): return hexlify(b).decode()

print("== PLAN Test 1: RRCSetupRequest (đoạn mã nguyên văn)")
m = RRCNR.NR_RRC_Definitions.UL_CCCH_Message
m.set_val({'message': ('c1', ('rrcSetupRequest', {'rrcSetupRequest': {
    'ue-Identity': ('randomValue', (0x123456789a, 39)),
    'establishmentCause': 'mo-Signalling', 'spare': (0, 1)}}))})
print("  hex =", h(m.to_uper()), "| PLAN ghi: 12468acf1346")

print("== PLAN Test 2: RRCSetup (đoạn mã nguyên văn)")
cgc = RRCNR.NR_RRC_Definitions.CellGroupConfig
cgc.set_val({'cellGroupId': 0}); per_cgc = cgc.to_uper()
m = RRCNR.NR_RRC_Definitions.DL_CCCH_Message
try:
    m.set_val({'message': ('c1', ('rrcSetup', {'rrc-TransactionIdentifier': 1,
        'criticalExtensions': ('rrcSetup', {
            'radioBearerConfig': {'srb-ToAddModList': [{'srb-Identity': 1}]},
            'masterCellGroup': per_cgc})}))})
    print("  CellGroupConfig =", h(per_cgc), "| RRCSetup hex =", h(m.to_uper()), "| PLAN ghi: 0000 / 284000100000")
except Exception as e:
    print("  LỖI:", type(e).__name__, e)

print("== PLAN Test 3/4/5/6/11: giải mã ngược các hex PLAN ghi")
cases = [
    ("RRCSetupComplete", RRCNR.NR_RRC_Definitions.UL_DCCH_Message, "1200019f8010404080c0", 'uper'),
    ("NR MIB",           RRCNR.NR_RRC_Definitions.BCCH_BCH_Message, "2a0004", 'uper'),
    ("NGSetupRequest",   NGAP.NGAP_PDU_Descriptions.NGAP_PDU,
        "00150026000003001b00090000f11050000123450052000d00000000010000f110000000080066400140", 'aper'),
    ("InitialUEMessage", NGAP.NGAP_PDU_Descriptions.NGAP_PDU,
        "000f402c00000400550002000100260007067e00410102030079000f4000f110000000001000f110000001005a400118", 'aper'),
    ("LTE MIB",          RRCLTE.EUTRA_RRC_Definitions.BCCH_BCH_Message, "68c010", 'uper'),
]
for name, obj, hx, codec in cases:
    try:
        (obj.from_uper if codec == 'uper' else obj.from_aper)(unhexlify(hx))
        re = h(obj.to_uper() if codec == 'uper' else obj.to_aper())
        print(f"  {name}: decode OK, re-encode {'==' if re == hx else '!='} gốc")
        print("   ", obj.to_asn1().replace("\n", "\n    ")[:900])
    except Exception as e:
        print(f"  {name}: LỖI {type(e).__name__}: {e}")
