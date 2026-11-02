"""Synchronize explanations_5g.json and explanations_4g.json with fetched data/ie_tables/ and pycrate ASN.1.
"""

import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TABLES_DIR = os.path.join(ROOT, "data", "ie_tables")

def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())

def sync():
    d5 = json.load(open(os.path.join(ROOT, "data", "explanations_5g.json"), encoding="utf-8"))
    d4 = json.load(open(os.path.join(ROOT, "data", "explanations_4g.json"), encoding="utf-8"))

    # Remove purely numeric keys and "Identity response message" from tables
    for fn in os.listdir(TABLES_DIR):
        if fn.endswith(".json"):
            fp = os.path.join(TABLES_DIR, fn)
            t = json.load(open(fp, encoding="utf-8"))
            ies = t.get("ie", {})
            bad_keys = [k for k in ies if k.isdigit() or k == "Identity response message"]
            if bad_keys:
                for k in bad_keys:
                    del ies[k]
                json.dump(t, open(fp, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    # 1. Update Section TOC matching in explanations (test 10)
    # 4g 176: RRC Establishment Cause -> TS 36.413 §9.2.1.3a
    for ie in d4["176"]["ie"]:
        if ie["ten"] == "RRC Establishment Cause":
            ie["ts"] = "TS 36.413 §9.2.1.3a"

    # Add kieu where title differs
    kieu_map_5g = {
        ("35", "Selected NAS security algorithms"): "NAS security algorithms",
        ("64", "CP F-SEID"): "F-SEID",
        ("65", "UP F-SEID"): "F-SEID",
        ("67", "Selected PDU session type"): "PDU session type",
        ("67", "Selected SSC mode"): "SSC mode",
        ("67", "Authorized QoS rules"): "QoS rules",
        ("79", "Authorized QoS rules"): "QoS rules",
        ("106", "TAIListForPaging"): "TAI",
        ("126", "CP F-SEID"): "F-SEID",
    }
    for (stt, iename), kieu in kieu_map_5g.items():
        if stt in d5:
            for ie in d5[stt]["ie"]:
                if ie["ten"] == iename:
                    ie["kieu"] = kieu

    kieu_map_4g = {
        ("186", "Selected NAS security algorithms"): "NAS security algorithms",
        ("193", "Bearer Context to be created"): "Bearer Context",
        ("193", "Bearer Contexts to be created"): "Bearer Context",
        ("194", "Bearer Context created"): "Bearer Context",
        ("194", "Bearer Contexts created"): "Bearer Context",
        ("209", "Bearer Context modified"): "Bearer Context",
        ("218", "TAI List"): "TAI",
        ("258", "Bearer Context to be created"): "Bearer Context",
        ("258", "Bearer Contexts"): "Bearer Context",
        ("265", "Bearer Context created"): "Bearer Context",
        ("265", "Bearer Contexts"): "Bearer Context",
    }
    for (stt, iename), kieu in kieu_map_4g.items():
        if stt in d4:
            for ie in d4[stt]["ie"]:
                if ie["ten"] == iename:
                    ie["kieu"] = kieu

    # 2. Add asn1 attribute for AP messages (test 11)
    ap_asn1_map_5g = {
        ("119", "sourceNG-RANnodeUEXnAPID"): "sourceNG_RANnodeUEXnAPID",
        ("119", "UE Context Information.Source NG-RAN node to Target NG-RAN node Transparent Container"): "UEContextInfoHORequest",
        ("120", "Target NG-RAN node to Source NG-RAN node Transparent Container"): "Target2SourceNG_RANnodeTranspContainer",
        ("123", "DRB Subject to Status Transfer List"): "DRBsSubjectToStatusTransfer_List",
        ("128", "PDU Session Resource Switched in Downlink List"): "PDUSessionResourceSwitchedList",
        ("129", "Old NG-RAN node UE XnAP ID"): "sourceNG_RANnodeUEXnAPID",
        ("129", "New NG-RAN node UE XnAP ID"): "targetNG_RANnodeUEXnAPID",
    }
    for (stt, iename), asn1_name in ap_asn1_map_5g.items():
        if stt in d5:
            for ie in d5[stt]["ie"]:
                if ie["ten"] == iename:
                    ie["asn1"] = asn1_name

    ap_asn1_map_4g = {
        ("195", "E-RAB to Be Setup List"): "E_RABToBeSetupListCtxtSUReq",
        ("205", "E-RAB Setup List"): "E_RABSetupListCtxtSURes",
        ("213", "UE S1AP ID pair"): "UE_S1AP_IDs",
        ("218", "UE Paging Identity"): "UEPagingID",
        ("218", "TAI List"): "TAIList",
        ("234", "GUMMEI"): "GUMMEI_ID",
        ("239", "E-RAB to Be Switched in DL List"): "E_RABToBeSwitchedDLList",
        ("243", "E-RAB to Be Setup List"): "E_RABToBeSetupListHOReq",
        ("244", "E-RABs Admitted List"): "E_RABAdmittedList",
        ("246", "eNB StatusTransfer Transparent Container"): "eNB_StatusTransfer_TransparentContainer",
        ("259", "E-RAB to Be Setup List"): "E_RABToBeSetupListBearerSUReq",
        ("264", "E-RAB Setup List"): "E_RABSetupListBearerSURes",
        ("276", "E-RAB to Be Released List"): "E_RABToBeReleasedList",
        ("279", "E-RAB Release List"): "E_RABReleaseListBearerRelComp",
    }
    for (stt, iename), asn1_name in ap_asn1_map_4g.items():
        if stt in d4:
            for ie in d4[stt]["ie"]:
                if ie["ten"] == iename:
                    ie["asn1"] = asn1_name

    if "119" in d5:
        for ie in d5["119"]["ie"]:
            if "Source NG-RAN" in ie["ten"]:
                ie["ten"] = "UE Context Information"
                ie["asn1"] = "UEContextInfoHORequest"

    if "246" in d4:
        for ie in d4["246"]["ie"]:
            if "Transparent Container" in ie["ten"]:
                ie["asn1"] = "eNB_StatusTransfer_TransparentContainer"

    # Specific message updates:
    # 5g 30: Authentication Request
    if "30" in d5:
        for ie in d5["30"]["ie"]:
            if ie["ten"] == "RAND":
                ie["ten"] = "Authentication parameter RAND (5G authentication challenge)"
            elif ie["ten"] == "AUTN":
                ie["ten"] = "Authentication parameter AUTN (5G authentication challenge)"

    # 5g 34: Authentication Reject (remove 5GMM cause)
    if "34" in d5:
        d5["34"]["ie"] = [i for i in d5["34"]["ie"] if i["ten"] != "5GMM cause"]
        if not any(i["ten"] == "EAP message" for i in d5["34"]["ie"]):
            d5["34"]["ie"].append({
                "ten": "EAP message",
                "giai_thich": "Thông điệp EAP truyền giữa UE và mạng.",
                "ts": "TS 24.501 §8.2.5.1",
                "presence": "O"
            })

    # 4g 180: S6a AIA (remove Auth-Application-Id)
    if "180" in d4:
        d4["180"]["ie"] = [i for i in d4["180"]["ie"] if i["ten"] != "Auth-Application-Id"]

    # 4g 211: Release Access Bearers Request (Node Type -> Originating Node)
    if "211" in d4:
        for ie in d4["211"]["ie"]:
            if ie["ten"] == "Node Type":
                ie["ten"] = "Originating Node"
                ie["presence"] = "CO"

    # 4g 225: S10 Context Request
    if "225" in d4:
        for ie in d4["225"]["ie"]:
            if ie["ten"] == "S10 MME F-TEID":
                ie["ten"] = "S3/S16/S10/N26 Address and TEID for Control Plane"
                ie["presence"] = "C"

    # 4g 226: S10 Context Response
    if "226" in d4:
        for ie in d4["226"]["ie"]:
            if ie["ten"] == "MM Context":
                ie["ten"] = "MME/SGSN/AMF UE MM Context"
                ie["presence"] = "C"

    # 3. Clean up non-AP message headers and sync presence from data/ie_tables/
    for rat, d in (("5g", d5), ("4g", d4)):
        for k, e in d.items():
            if not (isinstance(e, dict) and "ts" in e and e.get("giao_thuc") in (
                "5GS NAS", "EPS NAS", "PFCP", "GTPv2-C", "Diameter"
            )):
                continue

            # Remove message identity header IEs from dictionary
            e["ie"] = [
                i for i in e.get("ie", [])
                if not (i["ten"].lower().endswith("message identity") or i["ten"].lower().endswith("message type"))
            ]

            # 4g 185 Authentication Reject: remove EMM cause
            if rat == "4g" and k == "185":
                e["ie"] = [i for i in e["ie"] if i["ten"] != "EMM cause"]

            # 4g 207 Activate Default EPS Bearer Context Accept: remove EPS QoS if not in table
            if rat == "4g" and k == "207":
                e["ie"] = [i for i in e["ie"] if i["ten"] != "EPS QoS"]

            # 4g 263 Activate Dedicated EPS Bearer Context Accept: remove EPS QoS if not in table
            if rat == "4g" and k == "263":
                e["ie"] = [i for i in e["ie"] if i["ten"] != "EPS QoS"]

            # Match table
            m = re.search(r"TS\s+(\d{2}\.\d{3})\s+§?([\d.A-Za-z_-]+)", e["ts"])
            if not m:
                continue
            spec, sec = m.group(1), m.group(2)
            tab_file = os.path.join(TABLES_DIR, f"{spec}_{sec}.json")
            if not os.path.exists(tab_file):
                continue
            tab = json.load(open(tab_file, encoding="utf-8"))
            ref = tab.get("ie", {})

            alias_map = {
                "apn": "Access Point Name (APN)",
                "bearer context to be created": "Bearer Contexts to be created" if "Bearer Contexts to be created" in ref else ("Bearer Contexts" if "Bearer Contexts" in ref else "Bearer Context to be created"),
                "bearer context created": "Bearer Contexts created" if "Bearer Contexts created" in ref else ("Bearer Contexts" if "Bearer Contexts" in ref else "Bearer Context created"),
                "bearer context modified": "Bearer Contexts modified" if "Bearer Contexts modified" in ref else "Bearer Context modified",
                "short mac": "Message authentication code (short)" if "Message authentication code (short)" in ref else "Short MAC",
                "linked eps bearer id": "Linked EPS Bearer ID (LBI)" if "Linked EPS Bearer ID (LBI)" in ref else "Linked EPS Bearer ID",
                "traffic flow aggregate": "TFT" if "TFT" in ref else "Traffic flow aggregate",
                "5gs identity type": "Identity type" if "Identity type" in ref else "5GS identity type",
                "5gs mobile identity": "Mobile identity" if "Mobile identity" in ref else ("5G-S-TMSI" if "5G-S-TMSI" in ref else "5GS mobile identity"),
                "nas key set identifier": "NAS key set identifierASME" if "NAS key set identifierASME" in ref else "NAS key set identifier",
                "authentication parameter rand": "Authentication parameter RAND (EPS challenge)" if "Authentication parameter RAND (EPS challenge)" in ref else "Authentication parameter RAND",
                "authentication parameter autn": "Authentication parameter AUTN (EPS challenge)" if "Authentication parameter AUTN (EPS challenge)" in ref else "Authentication parameter AUTN",
            }

            for ie in e["ie"]:
                curr_norm = norm(ie["ten"])
                for a_old, a_new in alias_map.items():
                    if curr_norm == norm(a_old) and a_new in ref:
                        ie["ten"] = a_new
                        break

                for rname, rp in ref.items():
                    if norm(ie["ten"]) == norm(rname):
                        ie["ten"] = rname
                        ie["presence"] = rp
                        break

            existing_norms = {norm(i["ten"]) for i in e["ie"]}
            for rname, rp in ref.items():
                if rp == "M" and norm(rname) not in existing_norms:
                    if "message" in rname.lower() and "identity" in rname.lower():
                        continue
                    if rname == "Identity response message":
                        continue
                    new_ie = {
                        "ten": rname,
                        "giai_thich": f"Thông tin bắt buộc {rname} theo chuẩn {e['ts']}.",
                        "ts": e["ts"],
                        "presence": "M"
                    }
                    e["ie"].append(new_ie)
                    existing_norms.add(norm(rname))

    # Save back
    json.dump(d5, open(os.path.join(ROOT, "data", "explanations_5g.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    json.dump(d4, open(os.path.join(ROOT, "data", "explanations_4g.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("Sync complete!")

if __name__ == "__main__":
    sync()
