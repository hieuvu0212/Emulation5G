"""Review 1 - phép thử mã hóa -> giải mã -> mã hóa lại cho 8 bản tin reviewer yêu cầu.

Mỗi bản tin: dựng giá trị đủ trường bắt buộc theo ASN.1/TLV của pycrate, mã hóa, giải mã lại
từ bytes, mã hóa lần hai và so sánh. Bytes được ghi ra review/r1_msgs.json để r1_pcap.py đóng gói.

Chạy:  review/.venv/Scripts/python.exe review/r1_codec_check.py
"""
import json, os, traceback
from binascii import hexlify, unhexlify
from pycrate_asn1dir import RRCNR, RRCLTE, NGAP, S1AP
from pycrate_mobile.TS24501_FGMM import FGMMRegistrationRequest
from pycrate_mobile.NAS5G import parse_NAS5G

NR = RRCNR.NR_RRC_Definitions
LTE = RRCLTE.EUTRA_RRC_Definitions
OUT = {}
def h(b): return hexlify(b).decode()


def asn1_roundtrip(name, obj, val, codec, channel):
    obj.set_val(val)
    enc = obj.to_uper() if codec == 'uper' else obj.to_aper()
    (obj.from_uper if codec == 'uper' else obj.from_aper)(enc)
    enc2 = obj.to_uper() if codec == 'uper' else obj.to_aper()
    ok = enc == enc2
    print(f"[{'OK ' if ok else 'BAD'}] {name}: {len(enc)} byte, re-encode {'==' if ok else '!='}  {h(enc)[:96]}{'...' if len(enc) > 48 else ''}")
    OUT[name] = {'hex': h(enc), 'channel': channel}
    return enc


def run(name, fn):
    try:
        fn()
    except Exception as e:
        print(f"[ERR] {name}: {type(e).__name__}: {e}")
        traceback.print_exc(limit=2)


PLMN_NAS = {'mcc': [0, 0, 1], 'mnc': [0, 1]}   # 001-01
PLMN_AP = unhexlify('00f110')                  # 001-01 dạng TBCD cho NGAP/S1AP


# ---------- 1. NR MIB ----------
def nr_mib():
    asn1_roundtrip('NR MIB', NR.BCCH_BCH_Message, {'message': ('mib', {
        'systemFrameNumber': (0b100101, 6), 'subCarrierSpacingCommon': 'scs30or120',
        'ssb-SubcarrierOffset': 6, 'dmrs-TypeA-Position': 'pos2',
        'pdcch-ConfigSIB1': {'controlResourceSetZero': 12, 'searchSpaceZero': 0},
        'cellBarred': 'notBarred', 'intraFreqReselection': 'allowed', 'spare': (0, 1)})},
        'uper', 'nr-rrc.bcch.bch')


# ---------- 2. NR SIB1 ----------
def nr_sib1():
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
                   {'message': ('c1', ('systemInformationBlockType1', sib1))}, 'uper', 'nr-rrc.bcch.dl.sch')


# ---------- 3. RRCSetupRequest ----------
def nr_setup_req():
    asn1_roundtrip('NR RRCSetupRequest', NR.UL_CCCH_Message, {'message': ('c1', ('rrcSetupRequest', {'rrcSetupRequest': {
        'ue-Identity': ('randomValue', (0x5a5a5a5a5a, 39)), 'establishmentCause': 'mo-Signalling', 'spare': (0, 1)}}))},
        'uper', 'nr-rrc.ul.ccch')


# ---------- 4. UECapabilityInformation (container lồng UE-NR-Capability) ----------
def nr_uecap():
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
            {'rat-Type': 'nr', 'ue-CapabilityRAT-Container': cap_b}]})}))}, 'uper', 'nr-rrc.ul.dcch')
    # giải mã lớp container bên trong
    NR.UL_DCCH_Message.from_uper(unhexlify(OUT['NR UECapabilityInformation']['hex']))
    inner = NR.UL_DCCH_Message.get_val()['message'][1][1]['criticalExtensions'][1]['ue-CapabilityRAT-ContainerList'][0]['ue-CapabilityRAT-Container']
    cap.from_uper(inner)
    print("      container bên trong giải mã lại: bands =", [b['bandNR'] for b in cap.get_val()['rf-Parameters']['supportedBandListNR']])


# ---------- 5. 5GS Registration Request (TS 24.501 §8.2.6) ----------
def fgmm_regreq():
    m = FGMMRegistrationRequest()
    m['5GSRegType']['V'].set_val(0b1001)          # FOR=1, 001 = initial registration
    m['NAS_KSI']['V'].set_val(7)                  # TSC=0, 111 = no key available
    # SUCI, null scheme: MCC 001 MNC 01, routing ind 0, MSIN 0000000001
    m['5GSID']['V'].set_val(unhexlify('0100f110000000000000000010'))
    m['UESecCap'].set_trans(False)
    m['UESecCap']['V'].set_val(unhexlify('f0f0'))  # 5G-EA0..3, 5G-IA0..3
    enc = m.to_bytes()
    dec, err = parse_NAS5G(enc)
    ok = err == 0 and dec.to_bytes() == enc
    print(f"[{'OK ' if ok else 'BAD'}] 5GS Registration Request: {len(enc)} byte, parse err={err}  {h(enc)}")
    print("     ", dec.show().replace("\n", "\n      ")[:1400])
    OUT['5GS Registration Request'] = {'hex': h(enc), 'channel': 'nas-5gs'}


# ---------- 6. NGAP InitialUEMessage (TS 38.413 §9.2.5.1) ----------
def ngap_iue():
    nas = unhexlify(OUT['5GS Registration Request']['hex'])
    asn1_roundtrip('NGAP InitialUEMessage', NGAP.NGAP_PDU_Descriptions.NGAP_PDU, ('initiatingMessage', {
        'procedureCode': 15, 'criticality': 'ignore', 'value': ('InitialUEMessage', {'protocolIEs': [
            {'id': 85, 'criticality': 'reject', 'value': ('RAN-UE-NGAP-ID', 1)},
            {'id': 38, 'criticality': 'reject', 'value': ('NAS-PDU', nas)},
            {'id': 121, 'criticality': 'reject', 'value': ('UserLocationInformation', ('userLocationInformationNR', {
                'nR-CGI': {'pLMNIdentity': PLMN_AP, 'nRCellIdentity': (0x000000101, 36)},
                'tAI': {'pLMNIdentity': PLMN_AP, 'tAC': unhexlify('000001')}}))},
            {'id': 90, 'criticality': 'ignore', 'value': ('RRCEstablishmentCause', 'mo-Signalling')},
            {'id': 112, 'criticality': 'ignore', 'value': ('UEContextRequest', 'requested')}]})}),
        'aper', 'ngap')


# ---------- 7. LTE SIB2 (TS 36.331 §6.3.1) ----------
def lte_sib2():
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
        'uper', 'lte-rrc.bcch.dl.sch')


# ---------- 8. S1AP InitialContextSetupRequest (TS 36.413 §9.1.4.1) ----------
def s1ap_icsr():
    pdu = S1AP.S1AP_PDU_Descriptions.S1AP_PDU
    asn1_roundtrip('S1AP InitialContextSetupRequest', pdu, ('initiatingMessage', {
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
        'aper', 's1ap')
    # thêm: giải mã hex S1AP InitialContextSetupRequest trong mẫu 1_ServiceRequest_MO_Call.docx §3.10
    sample = ("00 09 00 77 00 00 06 00 00 00 05 C0 0A 00 23 F1 00 08 00 03 40 1F A3 00 42 00 0A 18 05 F5 E1 00 60 02 FA F0 80 "
              "00 18 00 25 01 00 34 00 0E 05 00 09 25 0F 80 0A 14 1E 28 10 00 00 05 00 34 00 0E 06 00 05 08 0F 80 0A 14 1E 28 "
              "10 00 00 06 00 6B 00 05 1C 00 0E 00 00 00 49 00 20 5F 1C 8A 2E 9B 47 D0 3C 6E 1F 2A 8B 9C 0D 4E 5F 6A 7B 8C 9D "
              "0E 1F 2A 3B 4C 5D 6E 7F 80 91 A2 B3").replace(' ', '').lower()
    try:
        pdu.from_aper(unhexlify(sample))
        print("      mẫu docx §3.10 giải mã OK, re-encode", '==' if h(pdu.to_aper()) == sample else '!=', "gốc")
        OUT['S1AP ICSR (mẫu docx)'] = {'hex': sample, 'channel': 's1ap'}
    except Exception as e:
        print("      mẫu docx §3.10: LỖI", type(e).__name__, e)


for n, f in [('NR MIB', nr_mib), ('NR SIB1', nr_sib1), ('NR RRCSetupRequest', nr_setup_req),
             ('NR UECapabilityInformation', nr_uecap), ('5GS Registration Request', fgmm_regreq),
             ('NGAP InitialUEMessage', ngap_iue), ('LTE SIB2', lte_sib2),
             ('S1AP InitialContextSetupRequest', s1ap_icsr)]:
    run(n, f)

json.dump(OUT, open(os.path.join(os.path.dirname(__file__), 'r1_msgs.json'), 'w'), indent=1)
print(f"\n{len(OUT)} bản tin ghi ra review/r1_msgs.json")
