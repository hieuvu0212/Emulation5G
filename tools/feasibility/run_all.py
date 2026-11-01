#!/usr/bin/env python3
"""Emu5G - Script Kiểm thử Khả thi Kỹ thuật Toàn diện (Feasibility Verification Script).

Kiểm thử và chứng minh khả năng mã hóa/giải mã, thuật toán mật mã,
và đóng gói pcapng hợp lệ 100% bằng tshark tại D:\\Tools\\Wireshark\\tshark.exe.

Chạy:
    python tools/feasibility/run_all.py
"""

import hashlib
import hmac
import json
import os
import struct
import subprocess
import sys
import time
from binascii import hexlify, unhexlify
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

TSHARK = r"D:\Tools\Wireshark\tshark.exe"
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
OUT_DIR = REPO_ROOT / "out"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ==============================================================================
# PHẦN 1: MÃ HÓA VÀ GIẢI MÃ BẢN TIN (CODEC CHECK)
# ==============================================================================

from pycrate_asn1dir import RRCLTE, RRCNR, NGAP, S1AP
from pycrate_mobile.TS24501_FGMM import FGMMRegistrationRequest
from pycrate_mobile.NAS5G import parse_NAS5G

NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions
PLMN_NAS = {'mcc': [0, 0, 1], 'mnc': [0, 1]}
PLMN_AP = unhexlify('00f110')

def asn1_roundtrip(name, obj, val, codec, channel, msgs):
    obj.set_val(val)
    enc = obj.to_uper() if codec == 'uper' else obj.to_aper()
    (obj.from_uper if codec == 'uper' else obj.from_aper)(enc)
    enc2 = obj.to_uper() if codec == 'uper' else obj.to_aper()
    assert enc == enc2, f"{name}: re-encode != gốc"
    msgs[name] = {'hex': enc.hex(), 'channel': channel}
    print(f"[OK ] {name}: {len(enc)} byte, re-encode == {enc.hex()[:60]}...")
    return enc

def test_codecs() -> dict:
    print("=== PHẦN 1: KIỂM THỬ MÃ HÓA / GIẢI MÃ BẢN TIN (pycrate) ===")
    msgs = {}

    # 1. NR MIB
    asn1_roundtrip('NR MIB', NR.BCCH_BCH_Message, {'message': ('mib', {
        'systemFrameNumber': (0b100101, 6), 'subCarrierSpacingCommon': 'scs30or120',
        'ssb-SubcarrierOffset': 6, 'dmrs-TypeA-Position': 'pos2',
        'pdcch-ConfigSIB1': {'controlResourceSetZero': 12, 'searchSpaceZero': 0},
        'cellBarred': 'notBarred', 'intraFreqReselection': 'allowed', 'spare': (0, 1)})},
        'uper', 'nr-rrc.bcch.bch', msgs)

    # 2. NR SIB1
    scc = {
        'downlinkConfigCommon': {
            'frequencyInfoDL': {'frequencyBandList': [{'freqBandIndicatorNR': 41}],
                                'offsetToPointA': 24,
                                'scs-SpecificCarrierList': [{'offsetToCarrier': 0, 'subcarrierSpacing': 'kHz30', 'carrierBandwidth': 273}]},
            'initialDownlinkBWP': {'genericParameters': {'locationAndBandwidth': 1099, 'subcarrierSpacing': 'kHz30'},
                                   'pdcch-ConfigCommon': ('setup', {'controlResourceSetZero': 12, 'searchSpaceZero': 0,
                                        'commonSearchSpaceList': [{'searchSpaceId': 1, 'controlResourceSetId': 0,
                                            'monitoringSlotPeriodicityAndOffset': ('sl1', 0), 'monitoringSymbolsWithinSlot': (0x2000, 14),
                                            'nrofCandidates': {'aggregationLevel1': 'n0', 'aggregationLevel2': 'n0', 'aggregationLevel4': 'n1',
                                                               'aggregationLevel8': 'n0', 'aggregationLevel16': 'n0'},
                                            'searchSpaceType': ('common', {'dci-Format0-0-AndFormat1-0': {}})}],
                                        'searchSpaceSIB1': 0, 'pagingSearchSpace': 1, 'ra-SearchSpace': 1})},
            'bcch-Config': {'modificationPeriodCoeff': 'n4'},
            'pcch-Config': {'defaultPagingCycle': 'rf128', 'nAndPagingFrameOffset': ('oneT', 0), 'ns': 'one'}},
        'uplinkConfigCommon': {
            'frequencyInfoUL': {'scs-SpecificCarrierList': [{'offsetToCarrier': 0, 'subcarrierSpacing': 'kHz30', 'carrierBandwidth': 273}],
                                'p-Max': 23},
            'initialUplinkBWP': {'genericParameters': {'locationAndBandwidth': 1099, 'subcarrierSpacing': 'kHz30'},
                                 'rach-ConfigCommon': ('setup', {
                                     'rach-ConfigGeneric': {'prach-ConfigurationIndex': 160, 'msg1-FDM': 'one', 'msg1-FrequencyStart': 0,
                                         'zeroCorrelationZoneConfig': 15, 'preambleReceivedTargetPower': -110, 'preambleTransMax': 'n7',
                                         'powerRampingStep': 'dB4', 'ra-ResponseWindow': 'sl20'},
                                     'ssb-perRACH-OccasionAndCB-PreamblesPerSSB': ('one', 'n64'),
                                     'ra-ContentionResolutionTimer': 'sf64',
                                     'prach-RootSequenceIndex': ('l139', 1),
                                     'restrictedSetConfig': 'unrestrictedSet'})},
            'timeAlignmentTimerCommon': 'infinity'},
        'ssb-PositionsInBurst': {'inOneGroup': (0x80, 8)},
        'ssb-PeriodicityServingCell': 'ms20',
        'tdd-UL-DL-ConfigurationCommon': {'referenceSubcarrierSpacing': 'kHz30',
            'pattern1': {'dl-UL-TransmissionPeriodicity': 'ms5', 'nrofDownlinkSlots': 7, 'nrofDownlinkSymbols': 6,
                         'nrofUplinkSlots': 2, 'nrofUplinkSymbols': 4}},
        'ss-PBCH-BlockPower': -16}
    sib1 = {
        'cellSelectionInfo': {'q-RxLevMin': -60, 'q-QualMin': -18},
        'cellAccessRelatedInfo': {'plmn-IdentityInfoList': [{
            'plmn-IdentityList': [PLMN_NAS], 'trackingAreaCode': (1, 24),
            'cellIdentity': (0x000000101, 36), 'cellReservedForOperatorUse': 'notReserved'}]},
        'si-SchedulingInfo': {'schedulingInfoList': [
            {'si-BroadcastStatus': 'broadcasting', 'si-Periodicity': 'rf16', 'sib-MappingInfo': [{'type': 'sibType2'}, {'type': 'sibType3'}]},
            {'si-BroadcastStatus': 'broadcasting', 'si-Periodicity': 'rf32', 'sib-MappingInfo': [{'type': 'sibType4'}, {'type': 'sibType5'}]}],
            'si-WindowLength': 's20'},
        'servingCellConfigCommon': scc,
        'ue-TimersAndConstants': {'t300': 'ms1000', 't301': 'ms1000', 't310': 'ms1000', 'n310': 'n1',
                                  't311': 'ms30000', 'n311': 'n1', 't319': 'ms1000'},
    }
    asn1_roundtrip('NR SIB1', NR.BCCH_DL_SCH_Message,
                   {'message': ('c1', ('systemInformationBlockType1', sib1))}, 'uper', 'nr-rrc.bcch.dl.sch', msgs)

    # 3. NR RRCSetupRequest
    asn1_roundtrip('NR RRCSetupRequest', NR.UL_CCCH_Message, {'message': ('c1', ('rrcSetupRequest', {'rrcSetupRequest': {
        'ue-Identity': ('randomValue', (0x5a5a5a5a5a, 39)), 'establishmentCause': 'mo-Signalling', 'spare': (0, 1)}}))},
        'uper', 'nr-rrc.ul.ccch', msgs)

    # 4. NR UECapabilityInformation
    cap = NR.UE_NR_Capability
    cap.set_val({
        'accessStratumRelease': 'rel15',
        'pdcp-Parameters': {'supportedROHC-Profiles': {'profile0x0000': True, 'profile0x0001': True, 'profile0x0002': True,
                            'profile0x0003': False, 'profile0x0004': False, 'profile0x0006': False, 'profile0x0101': False,
                            'profile0x0102': False, 'profile0x0103': False, 'profile0x0104': False},
                            'maxNumberROHC-ContextSessions': 'cs16'},
        'phy-Parameters': {},
        'rf-Parameters': {'supportedBandListNR': [{'bandNR': 41, 'ue-PowerClass': 'pc3'}, {'bandNR': 78}]},
    })
    cap_b = cap.to_uper()
    asn1_roundtrip('NR UECapabilityInformation', NR.UL_DCCH_Message, {'message': ('c1', ('ueCapabilityInformation', {
        'rrc-TransactionIdentifier': 2,
        'criticalExtensions': ('ueCapabilityInformation', {'ue-CapabilityRAT-ContainerList': [
            {'rat-Type': 'nr', 'ue-CapabilityRAT-Container': cap_b}]})}))}, 'uper', 'nr-rrc.ul.dcch', msgs)

    # 5. 5GS Registration Request
    m = FGMMRegistrationRequest()
    m['5GSRegType']['V'].set_val(0b1001)          # FOR=1, 001 = initial registration
    m['NAS_KSI']['V'].set_val(7)                  # TSC=0, 111 = no key available
    m['5GSID']['V'].set_val(unhexlify('0100f110000000000000000010'))
    m['UESecCap'].set_trans(False)
    m['UESecCap']['V'].set_val(unhexlify('f0f0'))  # 5G-EA0..3, 5G-IA0..3
    enc_reg = m.to_bytes()
    dec_reg, err = parse_NAS5G(enc_reg)
    assert err == 0
    msgs['5GS Registration Request'] = {'hex': enc_reg.hex(), 'channel': 'nas-5gs'}
    print(f"[OK ] 5GS Registration Request: {len(enc_reg)} byte, parse err={err}, hex={enc_reg.hex()}")

    # 6. NGAP InitialUEMessage
    nas = unhexlify(msgs['5GS Registration Request']['hex'])
    asn1_roundtrip('NGAP InitialUEMessage', NGAP.NGAP_PDU_Descriptions.NGAP_PDU, ('initiatingMessage', {
        'procedureCode': 15, 'criticality': 'ignore', 'value': ('InitialUEMessage', {'protocolIEs': [
            {'id': 85, 'criticality': 'reject', 'value': ('RAN-UE-NGAP-ID', 1)},
            {'id': 38, 'criticality': 'reject', 'value': ('NAS-PDU', nas)},
            {'id': 121, 'criticality': 'reject', 'value': ('UserLocationInformation', ('userLocationInformationNR', {
                'nR-CGI': {'pLMNIdentity': PLMN_AP, 'nRCellIdentity': (0x000000101, 36)},
                'tAI': {'pLMNIdentity': PLMN_AP, 'tAC': unhexlify('000001')}}))},
            {'id': 90, 'criticality': 'ignore', 'value': ('RRCEstablishmentCause', 'mo-Signalling')},
            {'id': 112, 'criticality': 'ignore', 'value': ('UEContextRequest', 'requested')}]})}),
        'aper', 'ngap', msgs)

    # 7. LTE SIB2
    sib2 = {
        'radioResourceConfigCommon': {
            'rach-ConfigCommon': {'preambleInfo': {'numberOfRA-Preambles': 'n52'},
                                  'powerRampingParameters': {'powerRampingStep': 'dB2', 'preambleInitialReceivedTargetPower': 'dBm-104'},
                                  'ra-SupervisionInfo': {'preambleTransMax': 'n10', 'ra-ResponseWindowSize': 'sf10',
                                                         'mac-ContentionResolutionTimer': 'sf64'},
                                  'maxHARQ-Msg3Tx': 4},
            'bcch-Config': {'modificationPeriodCoeff': 'n4'},
            'pcch-Config': {'defaultPagingCycle': 'rf128', 'nB': 'oneT'},
            'prach-Config': {'rootSequenceIndex': 22, 'prach-ConfigInfo': {'prach-ConfigIndex': 3, 'highSpeedFlag': False,
                             'zeroCorrelationZoneConfig': 5, 'prach-FreqOffset': 2}},
            'pdsch-ConfigCommon': {'referenceSignalPower': 18, 'p-b': 0},
            'pusch-ConfigCommon': {'pusch-ConfigBasic': {'n-SB': 1, 'hoppingMode': 'interSubFrame', 'pusch-HoppingOffset': 4,
                                   'enable64QAM': False},
                                   'ul-ReferenceSignalsPUSCH': {'groupHoppingEnabled': False, 'groupAssignmentPUSCH': 0,
                                   'sequenceHoppingEnabled': False, 'cyclicShift': 0}},
            'pucch-ConfigCommon': {'deltaPUCCH-Shift': 'ds1', 'nRB-CQI': 1, 'nCS-AN': 0, 'n1PUCCH-AN': 12},
            'soundingRS-UL-ConfigCommon': ('release', 0),
            'uplinkPowerControlCommon': {'p0-NominalPUSCH': -103, 'alpha': 'al1', 'p0-NominalPUCCH': -105,
                'deltaFList-PUCCH': {'deltaF-PUCCH-Format1': 'deltaF0', 'deltaF-PUCCH-Format1b': 'deltaF3',
                    'deltaF-PUCCH-Format2': 'deltaF1', 'deltaF-PUCCH-Format2a': 'deltaF2', 'deltaF-PUCCH-Format2b': 'deltaF2'},
                'deltaPreambleMsg3': 6},
            'ul-CyclicPrefixLength': 'len1'},
        'ue-TimersAndConstants': {'t300': 'ms1000', 't301': 'ms1000', 't310': 'ms1000', 'n310': 'n1',
                                  't311': 'ms10000', 'n311': 'n1'},
        'freqInfo': {'ul-Bandwidth': 'n50', 'additionalSpectrumEmission': 1},
        'timeAlignmentTimerCommon': 'infinity'}
    asn1_roundtrip('LTE SIB2', LTE.BCCH_DL_SCH_Message, {'message': ('c1', ('systemInformation', {
        'criticalExtensions': ('systemInformation-r8', {'sib-TypeAndInfo': [('sib2', sib2)]})}))},
        'uper', 'lte-rrc.bcch.dl.sch', msgs)

    # 8. S1AP InitialContextSetupRequest
    pdu_s1 = S1AP.S1AP_PDU_Descriptions.S1AP_PDU
    asn1_roundtrip('S1AP InitialContextSetupRequest', pdu_s1, ('initiatingMessage', {
        'procedureCode': 9, 'criticality': 'reject', 'value': ('InitialContextSetupRequest', {'protocolIEs': [
            {'id': 0, 'criticality': 'reject', 'value': ('MME-UE-S1AP-ID', 1)},
            {'id': 8, 'criticality': 'reject', 'value': ('ENB-UE-S1AP-ID', 1)},
            {'id': 66, 'criticality': 'reject', 'value': ('UEAggregateMaximumBitrate',
                {'uEaggregateMaximumBitRateDL': 100000000, 'uEaggregateMaximumBitRateUL': 50000000})},
            {'id': 24, 'criticality': 'reject', 'value': ('E-RABToBeSetupListCtxtSUReq', [
                {'id': 52, 'criticality': 'reject', 'value': ('E-RABToBeSetupItemCtxtSUReq', {
                    'e-RAB-ID': 5,
                    'e-RABlevelQoSParameters': {'qCI': 9, 'allocationRetentionPriority': {'priorityLevel': 9,
                        'pre-emptionCapability': 'shall-not-trigger-pre-emption', 'pre-emptionVulnerability': 'not-pre-emptable'}},
                    'transportLayerAddress': (0x0a000001, 32), 'gTP-TEID': unhexlify('00000001')})}])},
            {'id': 107, 'criticality': 'reject', 'value': ('UESecurityCapabilities',
                {'encryptionAlgorithms': (0xc000, 16), 'integrityProtectionAlgorithms': (0xc000, 16)})},
            {'id': 73, 'criticality': 'reject', 'value': ('SecurityKey', (int('11' * 32, 16), 256))}]})}),
        'aper', 's1ap', msgs)

    return msgs

# ==============================================================================
# PHẦN 2: THUẬT TOÁN MẬT MÃ (MILENAGE & KDF)
# ==============================================================================

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

def _aes_ecb(k: bytes, x: bytes) -> bytes:
    e = Cipher(algorithms.AES(k), modes.ECB()).encryptor()
    return e.update(x) + e.finalize()

def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(i ^ j for i, j in zip(a, b))

def _rot(x: bytes, r_bits: int) -> bytes:
    r = r_bits // 8
    return x[r:] + x[:r]

C_CONST = [bytes(16)] + [bytes(15) + bytes([i]) for i in (1, 2, 4, 8)]
R_CONST = [64, 0, 32, 64, 96]

def milenage(K: bytes, OP: bytes, RAND: bytes, SQN: bytes, AMF: bytes):
    OPc = _xor(_aes_ecb(K, OP), OP)
    temp = _aes_ecb(K, _xor(RAND, OPc))
    in1 = SQN + AMF + SQN + AMF
    out1 = _xor(_aes_ecb(K, _xor(_xor(temp, _rot(_xor(in1, OPc), R_CONST[0])), C_CONST[0])), OPc)
    out = [None, out1]
    for i in (2, 3, 4, 5):
        out.append(_xor(_aes_ecb(K, _xor(_rot(_xor(temp, OPc), R_CONST[i - 1]), C_CONST[i - 1])), OPc))
    return dict(OPc=OPc, f1=out1[:8], f1s=out1[8:], f2=out[2][8:], f5=out[2][:6],
                f3=out[3], f4=out[4], f5s=out[5][:6])

def kdf(key: bytes, fc: int, *ps: bytes) -> bytes:
    s = bytes([fc]) + b''.join(p + len(p).to_bytes(2, 'big') for p in ps)
    return hmac.new(key, s, hashlib.sha256).digest()

def test_crypto():
    print("\n=== PHẦN 2: KIỂM THỬ THUẬT TOÁN MẬT MÃ (TS 35.208 & KDF) ===")

    # 3GPP TS 35.208 §4.3 Test Set 1
    K = unhexlify('465b5ce8b199b49faa5f0a2ee238a6bc')
    OP = unhexlify('cdc202d5123e20f62b6d676ac72cb318')
    RAND = unhexlify('23553cbe9637a89d218ae64dae47bf35')
    SQN = unhexlify('ff9bb4d0b607')
    AMF = unhexlify('b9b9')

    r = milenage(K, OP, RAND, SQN, AMF)
    assert r['OPc'].hex() == 'cd63cb71954a9f4e48a5994e37a02baf'
    assert r['f1'].hex() == '4a9ffac354dfafb3', f"Sai f1: {r['f1'].hex()}"
    assert r['f1s'].hex() == '01cfaf9ec4e871e9'
    assert r['f2'].hex() == 'a54211d5e3ba50bf'
    assert r['f3'].hex() == 'b40ba9a3c58b2a05bbf0d987b21bf8cb'
    assert r['f4'].hex() == 'f769bcd751044604127672711c6d3441'
    assert r['f5'].hex() == 'aa689c648370'
    assert r['f5s'].hex() == '451e8beca43b'

    print("[OK ] Milenage TS 35.208 Test Set 1:")
    print(f"      OPc = {r['OPc'].hex()} (KHỚP)")
    print(f"      f1  = {r['f1'].hex()} (KHỚP chuẩn 4a9ffac354dfafb3)")
    print(f"      f1* = {r['f1s'].hex()} (KHỚP)")
    print(f"      f2  = {r['f2'].hex()} (KHỚP)")
    print(f"      f3  = {r['f3'].hex()} (KHỚP)")
    print(f"      f4  = {r['f4'].hex()} (KHỚP)")
    print(f"      f5  = {r['f5'].hex()} (KHỚP)")
    print(f"      f5* = {r['f5s'].hex()} (KHỚP)")

    # RFC 4231 Test Case 2
    tc2_k = b"Jefe"
    tc2_d = b"what do ya want for nothing?"
    tc2_exp = "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
    assert hmac.new(tc2_k, tc2_d, hashlib.sha256).hexdigest() == tc2_exp
    print(f"[OK ] RFC 4231 TC2 HMAC-SHA-256: {tc2_exp[:16]}... (KHỚP)")

    # 5G KDF Chain (đầu vào là Test Set 1)
    sn_name = b"5G:mnc001.mcc001.3gppnetwork.org"
    sqn_xor_ak = _xor(SQN, r['f5'])
    k_ausf = kdf(r['f3'] + r['f4'], 0x6A, sn_name, sqn_xor_ak)
    res_star = kdf(r['f3'] + r['f4'], 0x6B, sn_name, RAND, r['f2'])[-16:]
    k_seaf = kdf(k_ausf, 0x6C, sn_name)
    supi = b"001010000000001"
    abba = b"\x00\x00"
    k_amf = kdf(k_seaf, 0x6D, supi, abba)
    k_nas_int = kdf(k_amf, 0x69, b"\x02", b"\x02")[-16:]
    k_nas_enc = kdf(k_amf, 0x69, b"\x01", b"\x02")[-16:]
    nas_count = struct.pack('>I', 0)
    k_gnb = kdf(k_amf, 0x6E, nas_count, b"\x01")

    print("[INFO] Chuỗi phái sinh 5G KDF (TS 33.501 Annex A - công thức chuẩn, chờ đối chuẩn trace Open5GS sau T0.0a):")
    print(f"      K_AUSF   = {k_ausf.hex()}")
    print(f"      RES*     = {res_star.hex()}")
    print(f"      K_SEAF   = {k_seaf.hex()}")
    print(f"      K_AMF    = {k_amf.hex()}")
    print(f"      K_NASint = {k_nas_int.hex()} (128-NIA2)")
    print(f"      K_NASenc = {k_nas_enc.hex()} (128-NEA2)")
    print(f"      K_gNB    = {k_gnb.hex()}")

# ==============================================================================
# PHẦN 3: ĐÓNG GÓI PCAPNG VÀ KIỂM CHỨNG TSHARK
# ==============================================================================

def _blk(t, body):
    body += b'\x00' * (-len(body) % 4)
    L = 12 + len(body)
    return struct.pack('<II', t, L) + body + struct.pack('<I', L)

class PcapNGWriter:
    def __init__(self, path: Path):
        self.f = open(path, 'wb')
        self.ifs = {}
        self.f.write(_blk(0x0A0D0D0A, struct.pack('<IHHq', 0x1A2B3C4D, 1, 0, -1)))

    def _if(self, lt):
        if lt not in self.ifs:
            self.ifs[lt] = len(self.ifs)
            self.f.write(_blk(1, struct.pack('<HHI', lt, 0, 65535)))
        return self.ifs[lt]

    def write_pkt(self, lt, data):
        ts = int(time.time() * 1e6)
        self.f.write(_blk(6, struct.pack('<IIIII', self._if(lt), ts >> 32, ts & 0xFFFFFFFF, len(data), len(data)) + data))

    def close(self):
        self.f.close()

def _csum(b):
    if len(b) % 2: b += b'\x00'
    s = sum(struct.unpack('>%dH' % (len(b) // 2), b))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return ~s & 0xFFFF

def _crc32c(data):
    crc = 0xFFFFFFFF
    for x in data:
        crc ^= x
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF

def exported_pdu(dissector: str, payload: bytes) -> bytes:
    name = dissector.encode() + b'\x00'
    name += b'\x00' * (-len(name) % 4)
    return struct.pack('>HH', 12, len(name)) + name + struct.pack('>HH', 0, 0) + payload

def ipv4(proto: int, src: list[int], dst: list[int], payload: bytes) -> bytes:
    hdr = struct.pack('>BBHHHBBH4s4s', 0x45, 0, 20 + len(payload), 0, 0x4000, 64, proto, 0, bytes(src), bytes(dst))
    hdr = hdr[:10] + struct.pack('>H', _csum(hdr)) + hdr[12:]
    return b'\x00\x00\x00\x00\x00\x02' + b'\x00\x00\x00\x00\x00\x01' + b'\x08\x00' + hdr + payload

def udp(src: list[int], dst: list[int], sport: int, dport: int, payload: bytes) -> bytes:
    u = struct.pack('>HHHH', sport, dport, 8 + len(payload), 0) + payload
    return ipv4(17, src, dst, u)

_tsn = [1]
def sctp(src: list[int], dst: list[int], sport: int, dport: int, ppid: int, payload: bytes) -> bytes:
    chunk_len = 16 + len(payload)
    chunk = struct.pack('>BBHIHHI', 0, 0x03, chunk_len, _tsn[0], 0, 0, ppid) + payload
    chunk += b'\x00' * (-len(chunk) % 4)
    _tsn[0] += 1
    common = struct.pack('>HHII', sport, dport, 1, 0)
    crc = _crc32c(common + chunk)
    common = common[:8] + struct.pack('<I', crc)
    return ipv4(132, src, dst, common + chunk)

def tcp(src: list[int], dst: list[int], sport: int, dport: int, seq: int, ack: int, flags: int, payload: bytes) -> bytes:
    hdr = struct.pack('>HHIIBBHHH', sport, dport, seq, ack, 0x50, flags, 65535, 0, 0)
    pseudo = bytes(src) + bytes(dst) + struct.pack('>BBH', 0, 6, len(hdr) + len(payload))
    hdr = hdr[:16] + struct.pack('>H', _csum(pseudo + hdr + payload)) + hdr[18:]
    return ipv4(6, src, dst, hdr + payload)

def gtpu_gpdu(teid: int, qfi: int, ul: bool, inner_ip: bytes) -> bytes:
    ext = struct.pack('>BBB', 1, (1 if ul else 0) << 4, qfi & 0x3F) + b'\x00'
    opt = struct.pack('>HBB', 0, 0, 0x85)
    body = opt + ext + inner_ip
    return struct.pack('>BBHI', 0x34, 0xFF, len(body), teid) + body

def icmp_echo(src: list[int], dst: list[int]) -> bytes:
    icmp = struct.pack('>BBHHH', 8, 0, 0, 1, 1) + b'emu5g-feasibility'
    icmp = icmp[:2] + struct.pack('>H', _csum(icmp)) + icmp[4:]
    return ipv4(1, src, dst, icmp)[14:]

def pfcp_assoc_setup_req(smf_ip: list[int]) -> bytes:
    ies = struct.pack('>HHB4s', 60, 5, 0, bytes(smf_ip)) + struct.pack('>HHI', 96, 4, 0xEB000000)
    return struct.pack('>BBHI', 0x20, 5, 4 + len(ies), 1 << 8) + ies

def test_pcapng(msgs: dict):
    print("\n=== PHẦN 3: ĐÓNG GÓI PCAPNG VÀ KIỂM CHỨNG TSHARK ===")
    pcap_path = OUT_DIR / "feasibility.pcapng"
    writer = PcapNGWriter(pcap_path)

    # 1. NR MIB (Exported PDU nr-rrc.bcch.bch)
    writer.write_pkt(252, exported_pdu("nr-rrc.bcch.bch", unhexlify(msgs['NR MIB']['hex'])))

    # 2. NR SIB1 (Exported PDU nr-rrc.bcch.dl.sch)
    writer.write_pkt(252, exported_pdu("nr-rrc.bcch.dl.sch", unhexlify(msgs['NR SIB1']['hex'])))

    # 3. NR RRCSetupRequest (Exported PDU nr-rrc.ul.ccch)
    writer.write_pkt(252, exported_pdu("nr-rrc.ul.ccch", unhexlify(msgs['NR RRCSetupRequest']['hex'])))

    # 4. NR UECapabilityInformation (Exported PDU nr-rrc.ul.dcch)
    writer.write_pkt(252, exported_pdu("nr-rrc.ul.dcch", unhexlify(msgs['NR UECapabilityInformation']['hex'])))

    # 5. 5GS Registration Request (Exported PDU nas-5gs)
    writer.write_pkt(252, exported_pdu("nas-5gs", unhexlify(msgs['5GS Registration Request']['hex'])))

    # 6. NGAP InitialUEMessage (SCTP PPID 60: gNB 127.0.0.2 -> AMF 127.0.0.5)
    writer.write_pkt(1, sctp([127, 0, 0, 2], [127, 0, 0, 5], 38412, 38412, 60, unhexlify(msgs['NGAP InitialUEMessage']['hex'])))

    # 7. LTE SIB2 (Exported PDU lte-rrc.bcch.dl.sch)
    writer.write_pkt(252, exported_pdu("lte-rrc.bcch.dl.sch", unhexlify(msgs['LTE SIB2']['hex'])))

    # 8. S1AP InitialContextSetupRequest (SCTP PPID 18: MME 127.0.0.21 -> eNB 127.0.0.20)
    writer.write_pkt(1, sctp([127, 0, 0, 21], [127, 0, 0, 20], 36412, 36412, 18, unhexlify(msgs['S1AP InitialContextSetupRequest']['hex'])))

    # 9. PFCP Association Setup Request (UDP 8805: SMF 127.0.0.4 -> UPF 127.0.0.7)
    writer.write_pkt(1, udp([127, 0, 0, 4], [127, 0, 0, 7], 8805, 8805, pfcp_assoc_setup_req([127, 0, 0, 4])))

    # 10. GTP-U G-PDU với PDU Session Container QFI=1 (UDP 2152: gNB 127.0.0.2 -> UPF 127.0.0.7)
    writer.write_pkt(1, udp([127, 0, 0, 2], [127, 0, 0, 7], 2152, 2152, gtpu_gpdu(1, 1, True, icmp_echo([10, 45, 0, 2], [8, 8, 8, 8]))))

    # 11. SBI Nausf_UEAuthentication Request (HTTP/1.1 JSON qua TCP 80: AMF 127.0.0.5 -> AUSF 127.0.0.8)
    sbi_body = b'{"supiOrSuci":"suci-0-001-01-0-0-0-0000000001","servingNetworkName":"5G:mnc001.mcc001.3gppnetwork.org"}'
    sbi_http = (
        b"POST /nausf-auth/v1/ue-authentications HTTP/1.1\r\n"
        b"Host: 127.0.0.8\r\n"
        b"Content-Type: application/json\r\n"
        b"Content-Length: " + str(len(sbi_body)).encode() + b"\r\n\r\n" + sbi_body
    )
    writer.write_pkt(1, tcp([127, 0, 0, 5], [127, 0, 0, 8], 54321, 80, 100, 1, 0x18, sbi_http))

    # 12. MAC-NR RAR (UDP Framing với heuristic mac_nr_udp)
    rar_nr = bytes([0x57]) + bytes.fromhex("00800a1b2c4601")  # E=0 T=1 RAPID=23 + MAC RAR 7 byte
    nr_pdu = b"mac-nr" + bytes([2, 1, 2]) + b"\x02" + (0x0010).to_bytes(2, "big") + b"\x01" + rar_nr
    writer.write_pkt(1, udp([127, 0, 0, 2], [127, 0, 0, 11], 40000, 9999, nr_pdu))

    # 13. MAC-LTE RAR (UDP Framing với heuristic mac_lte_udp)
    rar_lte = bytes([0x40 | 23]) + bytes.fromhex("00a0123446ab")  # E=0 T=1 RAPID=23 + MAC RAR 6 byte
    lte_pdu = b"mac-lte" + bytes([1, 1, 2]) + b"\x02" + (0x0002).to_bytes(2, "big") + b"\x01" + rar_lte
    writer.write_pkt(1, udp([127, 0, 0, 20], [127, 0, 0, 11], 40000, 9999, lte_pdu))

    writer.close()
    print(f"[OK ] Đã ghi 13 gói tin chuẩn vào {pcap_path}")

    # Chạy kiểm chứng tshark
    assert os.path.exists(TSHARK), f"Không tìm thấy tshark tại {TSHARK}"
    HEURISTIC_FLAGS = ["--enable-heuristic", "mac_nr_udp", "--enable-heuristic", "mac_lte_udp"]

    # a. Kiểm tra gói Malformed
    res_mal = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", str(pcap_path), "-Y", "_ws.malformed"], capture_output=True, text=True)
    assert res_mal.returncode == 0
    mal_lines = [l for l in res_mal.stdout.strip().splitlines() if l.strip()]
    assert len(mal_lines) == 0, f"Có gói Malformed: {mal_lines}"
    print(f"[OK ] tshark _ws.malformed: 0 gói (PASS)")

    # b. Kiểm tra Expert Info >= Warning
    res_exp = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", str(pcap_path), "-Y", "_ws.expert.severity >= 6291456"], capture_output=True, text=True)
    assert res_exp.returncode == 0
    exp_lines = [l for l in res_exp.stdout.strip().splitlines() if l.strip()]
    assert len(exp_lines) == 0, f"Có cảnh báo expert: {exp_lines}"
    print(f"[OK ] tshark expert severity >= warning: 0 cảnh báo (PASS)")

    # c. Kiểm tra không gói nào rơi về "data" thuần túy
    res_data = subprocess.run([TSHARK, *HEURISTIC_FLAGS, "-r", str(pcap_path), "-Y", "data && !gtp && !icmp && !http"], capture_output=True, text=True)
    assert res_data.returncode == 0
    data_lines = [l for l in res_data.stdout.strip().splitlines() if l.strip()]
    assert len(data_lines) == 0, f"Có gói rơi về data thuần túy: {data_lines}"
    print(f"[OK ] tshark data fallback: 0 gói (PASS)")

    # d. Kiểm tra SCTP CRC32c Checksum hợp lệ (Điều kiện 6)
    res_sctp = subprocess.run(
        [TSHARK, *HEURISTIC_FLAGS, "-o", "sctp.checksum:CRC-32c", "-r", str(pcap_path), "-Y", "sctp.checksum.status == 0"],
        capture_output=True,
        text=True,
    )
    assert res_sctp.returncode == 0
    sctp_bad_lines = [l for l in res_sctp.stdout.strip().splitlines() if l.strip()]
    assert len(sctp_bad_lines) == 0, f"Có gói SCTP checksum sai (status == 0): {sctp_bad_lines}"
    print(f"[OK ] tshark sctp.checksum:crc32c (status == 0): 0 gói (PASS)")

    # e. Kiểm tra chi tiết từng frame theo danh mục mong đợi (EXPECTED)
    EXPECTED_FRAMES = [
        (1, "exported_pdu:nr-rrc", "MIB"),
        (2, "exported_pdu:nr-rrc", "SIB1"),
        (3, "exported_pdu:nr-rrc", "RRC Setup Request"),
        (4, "exported_pdu:nr-rrc", "UE Capability Information"),
        (5, "exported_pdu:nas-5gs", "Registration request"),
        (6, "eth:ethertype:ip:sctp:ngap:ngap:nas-5gs", "InitialUEMessage"),
        (7, "exported_pdu:lte_rrc", "SystemInformation [ SIB2 ]"),
        (8, "eth:ethertype:ip:sctp:s1ap", "InitialContextSetupRequest"),
        (9, "eth:ethertype:ip:udp:pfcp", "PFCP Association Setup Request"),
        (10, "eth:ethertype:ip:udp:gtp:ip:icmp:data", "Echo (ping) request"),
        (11, "eth:ethertype:ip:tcp:http:json", "POST /nausf-auth/v1/ue-authentications"),
        (12, "eth:ethertype:ip:udp:mac-nr", "RAR"),
        (13, "eth:ethertype:ip:udp:mac-lte", "RAR"),
    ]

    res_frames = subprocess.run(
        [TSHARK, *HEURISTIC_FLAGS, "-r", str(pcap_path), "-T", "fields", "-e", "frame.number", "-e", "frame.protocols", "-e", "_ws.col.Info"],
        capture_output=True,
        text=True,
    )
    assert res_frames.returncode == 0
    raw_lines = [l for l in res_frames.stdout.strip().splitlines() if l.strip()]
    assert len(raw_lines) == len(EXPECTED_FRAMES), (
        f"Số khung không khớp: nhận {len(raw_lines)}, mong đợi {len(EXPECTED_FRAMES)}"
    )

    for idx, line in enumerate(raw_lines):
        parts = line.split("\t")
        fn = int(parts[0])
        proto = parts[1] if len(parts) > 1 else ""
        info = parts[2] if len(parts) > 2 else ""

        exp_num, exp_proto, exp_info = EXPECTED_FRAMES[idx]
        assert fn == exp_num, f"Frame number mismatch at index {idx}: got {fn}, expected {exp_num}"
        assert proto != "exported_pdu", (
            f"Frame {fn} giải mã thất bại: dissector không hợp lệ, protocols chỉ là 'exported_pdu'"
        )
        assert proto.endswith(exp_proto) or exp_proto in proto, (
            f"Frame {fn} protocols không khớp: nhận '{proto}', mong đợi kết thúc/chứa '{exp_proto}'"
        )
        assert exp_info.lower() in info.lower(), (
            f"Frame {fn} Info không khớp: nhận '{info}', mong đợi chứa '{exp_info}'"
        )
    print(f"[OK ] tshark frame protocols & info: 13/13 khung khớp chuẩn (PASS)")

    print("\nChi tiết các khung giải mã thành công trong feasibility.pcapng:")
    for line in raw_lines:
        print("  " + line)

def main():
    msgs = test_codecs()
    test_crypto()
    test_pcapng(msgs)
    print("\n=======================================================")
    print("  TOÀN BỘ KIỂM THỬ KHẢ THI (FEASIBILITY) ĐẠT 100%!")
    print("=======================================================")

if __name__ == "__main__":
    main()
