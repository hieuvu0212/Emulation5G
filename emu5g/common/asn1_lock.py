"""Global re-entrant lock for all pycrate ASN.1 encoding and decoding operations.

Pycrate maintains global state in pycrate_asn1rt during UPER and APER
encoding/decoding of open types and bitstreams. A unified RLock guarantees
complete thread-safety across concurrent UEs, gNBs, and AMF instances.
"""
import threading

GLOBAL_ASN1_LOCK = threading.RLock()
