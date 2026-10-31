"""Test Suite for Task T0.1: Standardized Telecom Cryptography (Milenage & KDF).

References:
- 3GPP TS 35.206: Specification of the MILENAGE Algorithm Set: Document 2 (Algorithm Specification)
- 3GPP TS 35.207: Specification of the MILENAGE Algorithm Set: Document 3 (Implementors' Test Data)
  - §4.4, §5.4, §6.4: Test Set 2 (SAGE test data)
- 3GPP TS 35.208: Specification of the MILENAGE Algorithm Set: Document 4 (Design Conformance Test Data)
  - §4.3.1: Test Set 1
  - §4.3.2: Test Set 2 (Note: TS 35.208 errata duplicates §4.3.1; distinct vector is from SAGE / TS 35.207)
  - §4.3.3: Test Set 3
  - §4.3.4: Test Set 4
  - §4.3.5: Test Set 5
  - §4.3.6: Test Set 6
  - §4.3.7 - §4.3.20: Test Sets 7 to 20
- IETF RFC 4231: Identifiers and Test Cases for HMAC-SHA-224, HMAC-SHA-256, HMAC-SHA-384, and HMAC-SHA-512
  - §4.3: Test Case 2
- 3GPP TS 33.220 Annex B: Generic Key Derivation Function (HMAC-SHA-256)
- 3GPP TS 33.501 Annex A: Key derivation hierarchy for 5G System (5GS)
  - A.2: K_AUSF derivation
  - A.4: RES* and HRES* derivation
  - A.6: K_SEAF derivation
  - A.7: K_AMF derivation
  - A.8: Algorithm key derivation (K_NASenc, K_NASint, K_RRCenc, K_RRCint)
  - A.9: K_gNB derivation
"""

from binascii import unhexlify as u
import pytest
from cryptography.hazmat.primitives import hashes, hmac

from emu5g.crypto.milenage import (
    compute_opc,
    f1,
    f1star,
    f2,
    f3,
    f4,
    f5,
    f5star,
    f2345,
    milenage_generate_vector,
)
from emu5g.crypto.kdf import (
    kdf,
    derive_k_ausf,
    derive_res_star,
    derive_k_seaf,
    derive_k_amf,
    derive_k_nas_enc,
    derive_k_nas_int,
    derive_k_gnb,
    derive_k_rrc_enc,
    derive_k_rrc_int,
)


# ==============================================================================
# 1. 3GPP TS 35.208 §4.3.1 Test Set 1
# ==============================================================================
def test_milenage_ts35_208_set1():
    """Verify MILENAGE Test Set 1 per 3GPP TS 35.208 §4.3.1."""
    k = u("465b5ce8b199b49faa5f0a2ee238a6bc")
    rand = u("23553cbe9637a89d218ae64dae47bf35")
    sqn = u("ff9bb4d0b607")
    amf = u("b9b9")
    op = u("cdc202d5123e20f62b6d676ac72cb318")

    # Standard expected values from 3GPP TS 35.208 §4.3.1
    exp_opc = "cd63cb71954a9f4e48a5994e37a02baf"
    exp_f1 = "4a9ffac354dfafb3"
    exp_f1star = "01cfaf9ec4e871e9"
    exp_f2 = "a54211d5e3ba50bf"
    exp_f5 = "aa689c648370"
    exp_f3 = "b40ba9a3c58b2a05bbf0d987b21bf8cb"
    exp_f4 = "f769bcd751044604127672711c6d3441"
    exp_f5star = "451e8beca43b"

    opc = compute_opc(k, op)
    assert opc.hex() == exp_opc, f"TS 35.208 §4.3.1 OPc mismatch: got {opc.hex()}"

    res_f1 = f1(k, opc, rand, sqn, amf)
    assert res_f1.hex() == exp_f1, f"TS 35.208 §4.3.1 f1 mismatch: got {res_f1.hex()}"

    res_f1star = f1star(k, opc, rand, sqn, amf)
    assert res_f1star.hex() == exp_f1star, f"TS 35.208 §4.3.1 f1* mismatch: got {res_f1star.hex()}"

    res_2, res_3, res_4, res_5 = f2345(k, opc, rand)
    assert res_2.hex() == exp_f2, f"TS 35.208 §4.3.1 f2 mismatch: got {res_2.hex()}"
    assert res_3.hex() == exp_f3, f"TS 35.208 §4.3.1 f3 mismatch: got {res_3.hex()}"
    assert res_4.hex() == exp_f4, f"TS 35.208 §4.3.1 f4 mismatch: got {res_4.hex()}"
    assert res_5.hex() == exp_f5, f"TS 35.208 §4.3.1 f5 mismatch: got {res_5.hex()}"

    res_f5star = f5star(k, opc, rand)
    assert res_f5star.hex() == exp_f5star, f"TS 35.208 §4.3.1 f5* mismatch: got {res_f5star.hex()}"

    # Also verify separate individual functions match
    assert f2(k, opc, rand).hex() == exp_f2
    assert f3(k, opc, rand).hex() == exp_f3
    assert f4(k, opc, rand).hex() == exp_f4
    assert f5(k, opc, rand).hex() == exp_f5

    # Full vector generator check
    vec = milenage_generate_vector(k, opc, rand, sqn, amf)
    assert vec["OPc"].hex() == exp_opc
    assert vec["f1"].hex() == exp_f1
    assert vec["f1star"].hex() == exp_f1star
    assert vec["f2"].hex() == exp_f2
    assert vec["f3"].hex() == exp_f3
    assert vec["f4"].hex() == exp_f4
    assert vec["f5"].hex() == exp_f5
    assert vec["f5star"].hex() == exp_f5star


# ==============================================================================
# 2. SAGE / 3GPP TS 35.207 §4.4 / §5.4 / §6.4 Test Set 2
# ==============================================================================
def test_milenage_ts35_208_set2():
    """Verify MILENAGE Test Set 2 from SAGE / 3GPP TS 35.207 §4.4, §5.4, §6.4.

    NOTE on 3GPP source:
    In 3GPP TS 35.208 §4.3.2, the specification text mistakenly duplicated the exact
    input and output values of Test Set 1 (§4.3.1). The actual distinct Test Set 2 vector
    originated from ETSI SAGE (S3-020238) and is documented in 3GPP TS 35.207 §4.4/5.4/6.4.
    """
    k = u("0396eb317b6d1c36f19c1c84cd6ffd16")
    rand = u("c00d603103dcee52c4478119494202e8")
    sqn = u("fd8eef40df7d")
    amf = u("af17")
    op = u("ff53bade17df5d4e793073ce9d7579fa")

    # Standard expected values from 3GPP TS 35.207 §4.4, §5.4, §6.4
    exp_opc = "53c15671c60a4b731c55b4a441c0bde2"
    exp_f1 = "5df5b31807e258b0"
    exp_f1star = "a8c016e51ef4a343"
    exp_f2 = "d3a628ed988620f0"
    exp_f5 = "c47783995f72"
    exp_f3 = "58c433ff7a7082acd424220f2b67c556"
    exp_f4 = "21a8c1f929702adb3e738488b9f5c5da"
    exp_f5star = "30f1197061c1"

    opc = compute_opc(k, op)
    assert opc.hex() == exp_opc, f"TS 35.207 §4.4 OPc mismatch: got {opc.hex()}"

    res_f1 = f1(k, opc, rand, sqn, amf)
    assert res_f1.hex() == exp_f1, f"TS 35.207 §4.4 f1 mismatch: got {res_f1.hex()}"

    res_f1star = f1star(k, opc, rand, sqn, amf)
    assert res_f1star.hex() == exp_f1star, f"TS 35.207 §4.4 f1* mismatch: got {res_f1star.hex()}"

    res_2, res_3, res_4, res_5 = f2345(k, opc, rand)
    assert res_2.hex() == exp_f2, f"TS 35.207 §5.4 f2 mismatch: got {res_2.hex()}"
    assert res_3.hex() == exp_f3, f"TS 35.207 §5.4 f3 mismatch: got {res_3.hex()}"
    assert res_4.hex() == exp_f4, f"TS 35.207 §6.4 f4 mismatch: got {res_4.hex()}"
    assert res_5.hex() == exp_f5, f"TS 35.207 §5.4 f5 mismatch: got {res_5.hex()}"

    res_f5star = f5star(k, opc, rand)
    assert res_f5star.hex() == exp_f5star, f"TS 35.207 §6.4 f5* mismatch: got {res_f5star.hex()}"


# ==============================================================================
# 3. 3GPP TS 35.208 §4.3.3 Test Set 3
# ==============================================================================
def test_milenage_ts35_208_set3():
    """Verify MILENAGE Test Set 3 per 3GPP TS 35.208 §4.3.3."""
    k = u("fec86ba6eb707ed08905757b1bb44b8f")
    rand = u("9f7c8d021accf4db213ccff0c7f71a6a")
    sqn = u("9d0277595ffc")
    amf = u("725c")
    op = u("dbc59adcb6f9a0ef735477b7fadf8374")

    # Standard expected values from 3GPP TS 35.208 §4.3.3
    exp_opc = "1006020f0a478bf6b699f15c062e42b3"
    exp_f1 = "9cabc3e99baf7281"
    exp_f1star = "95814ba2b3044324"
    exp_f2 = "8011c48c0c214ed2"
    exp_f5 = "33484dc2136b"
    exp_f3 = "5dbdbb2954e8f3cde665b046179a5098"
    exp_f4 = "59a92d3b476a0443487055cf88b2307b"
    exp_f5star = "deacdd848cc6"

    opc = compute_opc(k, op)
    assert opc.hex() == exp_opc, f"TS 35.208 §4.3.3 OPc mismatch: got {opc.hex()}"

    assert f1(k, opc, rand, sqn, amf).hex() == exp_f1
    assert f1star(k, opc, rand, sqn, amf).hex() == exp_f1star
    res_2, res_3, res_4, res_5 = f2345(k, opc, rand)
    assert res_2.hex() == exp_f2
    assert res_3.hex() == exp_f3
    assert res_4.hex() == exp_f4
    assert res_5.hex() == exp_f5
    assert f5star(k, opc, rand).hex() == exp_f5star


# ==============================================================================
# 4. 3GPP TS 35.208 §4.3.4 Test Set 4
# ==============================================================================
def test_milenage_ts35_208_set4():
    """Verify MILENAGE Test Set 4 per 3GPP TS 35.208 §4.3.4."""
    k = u("9e5944aea94b81165c82fbf9f32db751")
    rand = u("ce83dbc54ac0274a157c17f80d017bd6")
    sqn = u("0b604a81eca8")
    amf = u("9e09")
    op = u("223014c5806694c007ca1eeef57f004f")

    # Standard expected values from 3GPP TS 35.208 §4.3.4
    exp_opc = "a64a507ae1a2a98bb88eb4210135dc87"
    exp_f1 = "74a58220cba84c49"
    exp_f1star = "ac2cc74a96871837"
    exp_f2 = "f365cd683cd92e96"
    exp_f5 = "f0b9c08ad02e"
    exp_f3 = "e203edb3971574f5a94b0d61b816345d"
    exp_f4 = "0c4524adeac041c4dd830d20854fc46b"
    exp_f5star = "6085a86c6f63"

    opc = compute_opc(k, op)
    assert opc.hex() == exp_opc, f"TS 35.208 §4.3.4 OPc mismatch: got {opc.hex()}"

    assert f1(k, opc, rand, sqn, amf).hex() == exp_f1
    assert f1star(k, opc, rand, sqn, amf).hex() == exp_f1star
    res_2, res_3, res_4, res_5 = f2345(k, opc, rand)
    assert res_2.hex() == exp_f2
    assert res_3.hex() == exp_f3
    assert res_4.hex() == exp_f4
    assert res_5.hex() == exp_f5
    assert f5star(k, opc, rand).hex() == exp_f5star


# ==============================================================================
# 5. 3GPP TS 35.208 §4.3.5 Test Set 5
# ==============================================================================
def test_milenage_ts35_208_set5():
    """Verify MILENAGE Test Set 5 per 3GPP TS 35.208 §4.3.5."""
    k = u("4ab1deb05ca6ceb051fc98e77d026a84")
    rand = u("74b0cd6031a1c8339b2b6ce2b8c4a186")
    sqn = u("e880a1b580b6")
    amf = u("9f07")
    op = u("2d16c5cd1fdf6b22383584e3bef2a8d8")

    # Standard expected values from 3GPP TS 35.208 §4.3.5
    exp_opc = "dcf07cbd51855290b92a07a9891e523e"
    exp_f1 = "49e785dd12626ef2"
    exp_f1star = "9e85790336bb3fa2"
    exp_f2 = "5860fc1bce351e7e"
    exp_f5 = "31e11a609118"
    exp_f3 = "7657766b373d1c2138f307e3de9242f9"
    exp_f4 = "1c42e960d89b8fa99f2744e0708ccb53"
    exp_f5star = "fe2555e54aa9"

    opc = compute_opc(k, op)
    assert opc.hex() == exp_opc, f"TS 35.208 §4.3.5 OPc mismatch: got {opc.hex()}"

    assert f1(k, opc, rand, sqn, amf).hex() == exp_f1
    assert f1star(k, opc, rand, sqn, amf).hex() == exp_f1star
    res_2, res_3, res_4, res_5 = f2345(k, opc, rand)
    assert res_2.hex() == exp_f2
    assert res_3.hex() == exp_f3
    assert res_4.hex() == exp_f4
    assert res_5.hex() == exp_f5
    assert f5star(k, opc, rand).hex() == exp_f5star


# ==============================================================================
# 6. 3GPP TS 35.208 §4.3.6 Test Set 6
# ==============================================================================
def test_milenage_ts35_208_set6():
    """Verify MILENAGE Test Set 6 per 3GPP TS 35.208 §4.3.6."""
    k = u("6c38a116ac280c454f59332ee35c8c4f")
    rand = u("ee6466bc96202c5a557abbeff8babf63")
    sqn = u("414b98222181")
    amf = u("4464")
    op = u("1ba00a1a7c6700ac8c3ff3e96ad08725")

    # Standard expected values from 3GPP TS 35.208 §4.3.6
    exp_opc = "3803ef5363b947c6aaa225e58fae3934"
    exp_f1 = "078adfb488241a57"
    exp_f1star = "80246b8d0186bcf1"
    exp_f2 = "16c8233f05a0ac28"
    exp_f5 = "45b0f69ab06c"
    exp_f3 = "3f8c7587fe8e4b233af676aede30ba3b"
    exp_f4 = "a7466cc1e6b2a1337d49d3b66e95d7b4"
    exp_f5star = "1f53cd2b1113"

    opc = compute_opc(k, op)
    assert opc.hex() == exp_opc, f"TS 35.208 §4.3.6 OPc mismatch: got {opc.hex()}"

    assert f1(k, opc, rand, sqn, amf).hex() == exp_f1
    assert f1star(k, opc, rand, sqn, amf).hex() == exp_f1star
    res_2, res_3, res_4, res_5 = f2345(k, opc, rand)
    assert res_2.hex() == exp_f2
    assert res_3.hex() == exp_f3
    assert res_4.hex() == exp_f4
    assert res_5.hex() == exp_f5
    assert f5star(k, opc, rand).hex() == exp_f5star


# ==============================================================================
# 7. 3GPP TS 35.208 §4.3.7 - §4.3.20 Test Sets 7 to 20 (T01-4)
# ==============================================================================
def test_milenage_ts35_208_sets_7_to_20():
    """Verify MILENAGE Test Sets 7 to 20 from 3GPP TS 35.208 §4.3.7 - §4.3.20."""
    sets_data = [

        # Set 7 (§4.3.7)

        (7, "2d609d4db0ac5bf0d2c0de267014de0d", "194aa756013896b74b4a2a3b0af4539e", "6bf69438c2e4", "5f67", "460a48385427aa39264aac8efc9e73e8", "c35a0ab0bcbfc9252caff15f24efbde0",

         "bd07d3003b9e5cc3", "bcb6c2fcad152250", "8c25a16cd918a1df", "7e6455f34cf3", "4cd0846020f8fa0731dd47cbdc6be411", "88ab80a415f15c73711254a1d388f696", "dc6dd01e8f15"),

        # Set 8 (§4.3.8)

        (8, "a530a7fe428fad1082c45eddfce13884", "3a4c2b3245c50eb5c71d08639395764d", "f63f5d768784", "b90e", "511c6c4e83e38c89b1c5d8dde62426fa", "27953e49bc8af6dcc6e730eb80286be3",

         "53761fbd679b0bad", "21adfd334a10e7ce", "a63241e1ffc3e5ab", "88196c47986f", "10f05bab75a99a5fbb98a9c287679c3b", "f9ec0865eb32f22369cade40c59c3a44", "c987a3d23115"),

        # Set 9 (§4.3.9)

        (9, "d9151cf04896e25830bf2e08267b8360", "f761e5e93d603feb730e27556cb8a2ca", "47ee0199820a", "9113", "75fc2233a44294ee8e6de25c4353d26b", "c4c93effe8a08138c203d4c27ce4e3d9",

         "66cc4be44862af1f", "7a4b8d7a8753f246", "4a90b2171ac83a76", "82a0f5287a71", "71236b7129f9b22ab77ea7a54c96da22", "90527ebaa5588968db41727325a04d9e", "527dbf41f35f"),

        # Set 10 (§4.3.10)

        (10, "a0e2971b6822e8d354a18cc235624ecb", "08eff828b13fdb562722c65c7f30a9b2", "db5c066481e0", "716b", "323792faca21fb4d5d6f13c145a9d2c1", "82a26f22bba9e9488f949a10d98e9cc4",

         "9485fe24621cb9f6", "bce325ce03e2e9b9", "4bc2212d8624910a", "a2f858aa9e5d", "08cef6d004ec61471a3c3cda048137fa", "ed0318ca5deb9206272f6e8fa64ba411", "74e76fbbec38"),

        # Set 11 (§4.3.11)

        (11, "0da6f7ba86d5eac8a19cf563ac58642d", "679ac4dbacd7d233ff9d6806f4149ce3", "6e2331d692ad", "224a", "4b9a26fa459e3acbff36f4015de3bdc1", "0db1071f8767562ca43a0a64c41e8d08",

         "2831d7ae9088e492", "9b2e16951135d523", "6fc30fee6d123523", "4c539a26e1fa", "69b1cae7c7429d975e245cacb05a517c", "74f24e8c26df58e1b38d7dcd4f1b7fbd", "07861e126928"),

        # Set 12 (§4.3.12)

        (12, "77b45843c88e58c10d202684515ed430", "4c47eb3076dc55fe5106cb2034b8cd78", "fe1a8731005d", "ad25", "bf3286c7a51409ce95724d503bfe6e70", "d483afae562409a326b5bb0b20c4d762",

         "08332d7e9f484570", "ed41b734489d5207", "aefa357beac2a87a", "30ff25cdadf6", "908c43f0569cb8f74bc971e706c36c5f", "c251df0d888dd9329bcf46655b226e40", "e84ed0d4677e"),

        # Set 13 (§4.3.13)

        (13, "729b17729270dd87ccdf1bfe29b4e9bb", "311c4c929744d675b720f3b7e9b1cbd0", "c85c4cf65916", "5bb2", "d04c9c35bd2262fa810d2924d036fd13", "228c2f2f06ac3268a9e616ee16db4ba1",

         "ff794fe2f827ebf8", "24fe4dc61e874b52", "98dbbd099b3b408d", "5380d158cfe3", "44c0f23c5493cfd241e48f197e1d1012", "0c9fb81613884c2535dd0eabf3b440d8", "87ac3b559fb6"),

        # Set 14 (§4.3.14)

        (14, "d32dd23e89dc662354ca12eb79dd32fa", "cf7d0ab1d94306950bf12018fbd46887", "484107e56a43", "b5e6", "fe75905b9da47d356236d0314e09c32e", "d22a4b4180a5325708a5ff70d9f67ec7",

         "cf19d62b6a809866", "5d269537e45e2ce6", "af4a411e1139f2c2", "217af49272ad", "5af86b80edb70df5292cc1121cbad50c", "7f4d6ae7440e18789a8b75ad3f42f03a", "900e101c677e"),

        # Set 15 (§4.3.15)

        (15, "af7c65e1927221de591187a2c5987a53", "1f0f8578464fd59b64bed2d09436b57a", "3d627b01418d", "84f6", "0c7acb8d95b7d4a31c5aca6d26345a88", "a4cf5c8155c08a7eff418e5443b98e55",

         "c37cae7805642032", "68cd09a452d8db7c", "7bffa5c2f41fbc05", "837fd7b74419", "3f8c3f3ccf7625bf77fc94bcfd22fd26", "abcbae8fd46115e9961a55d0da5f2078", "56e97a6090b1"),

        # Set 16 (§4.3.16)

        (16, "5bd7ecd3d3127a41d12539bed4e7cf71", "59b75f14251c75031d0bcbac1c2c04c7", "a298ae8929dc", "d056", "f967f76038b920a9cd25e10c08b49924", "76089d3c0ff3efdc6e36721d4fceb747",

         "c3f25cd94309107e", "b0c8ba343665afcc", "7e3f44c7591f6f45", "5be11495525d", "d42b2d615e49a03ac275a5aef97af892", "0b3f8d024fe6bfafaa982b8f82e319c2", "4d6a34a1e4eb"),

        # Set 17 (§4.3.17)

        (17, "6cd1c6ceb1e01e14f1b82316a90b7f3d", "f69b78f300a0568bce9f0cb93c4be4c9", "b4fce5feb059", "e4bb", "078bfca9564659ecd8851e84e6c59b48", "a219dc37f1dc7d66738b5843c799f206",

         "69a90869c268cb7b", "2e0fdcf9fd1cfa6a", "70f6bdb9ad21525f", "1c408a858b3e", "6edaf99e5bd9f85d5f36d91c1272fb4b", "d61c853c280dd9c46f297baec386de17", "aa4ae52daa30"),

        # Set 18 (§4.3.18)

        (18, "b73a90cbcf3afb622dba83c58a8415df", "b120f1c1a0102a2f507dd543de68281f", "f1e8a523a36d", "471b", "b672047e003bb952dca6cb8af0e5b779", "df0c67868fa25f748b7044c6e7c245b8",

         "ebd70341bcd415b0", "12359f5d82220c14", "479dd25c20792d63", "aefdaa5ddd99", "66195dbed0313274c5ca7766615fa25e", "66bec707eb2afc476d7408a8f2927b36", "12ec2b87fbb1"),

        # Set 19 (§4.3.19)

        (19, "5122250214c33e723a5dd523fc145fc0", "81e92b6c0ee0e12ebceba8d92a99dfa5", "16f3b3f70fc2", "c3ab", "c9e8763286b5b9ffbdf56e1297d0887b", "981d464c7c52eb6e5036234984ad0bcf",

         "2a5c23d15ee351d5", "62dae3853f3af9d2", "28d7b0f2a2ec3de5", "ada15aeb7bb8", "5349fbe098649f948f5d2e973a81c00f", "9744871ad32bf9bbd1dd5ce54e3e2e5a", "d461bc15475d"),

        # Set 20 (§4.3.20)

        (20, "90dca4eda45b53cf0f12d7c9c3bc6a89", "9fddc72092c6ad036b6e464789315b78", "20f813bd4141", "61df", "3ffcfe5b7b1111589920d3528e84e655", "cb9cccc4b9258e6dca4760379fb82581",

         "09db94eab4f8149e", "a29468aa9775b527", "a95100e2760952cd", "83cfd54db913", "b5f2da03883b69f96bf52e029ed9ac45", "b4721368bc16ea67875c5598688bb0ef", "4f2039392ddc"),

    ]
    for n, k_h, rand_h, sqn_h, amf_h, op_h, opc_h, f1_h, f1s_h, f2_h, f5_h, f3_h, f4_h, f5s_h in sets_data:
        k = u(k_h)
        rand = u(rand_h)
        sqn = u(sqn_h)
        amf = u(amf_h)
        op = u(op_h)

        opc = compute_opc(k, op)
        assert opc.hex() == opc_h, f"Set {n} OPc mismatch"
        assert f1(k, opc, rand, sqn, amf).hex() == f1_h, f"Set {n} f1 mismatch"
        assert f1star(k, opc, rand, sqn, amf).hex() == f1s_h, f"Set {n} f1* mismatch"
        res, ck, ik, ak = f2345(k, opc, rand)
        assert res.hex() == f2_h, f"Set {n} f2 mismatch"
        assert ak.hex() == f5_h, f"Set {n} f5 mismatch"
        assert ck.hex() == f3_h, f"Set {n} f3 mismatch"
        assert ik.hex() == f4_h, f"Set {n} f4 mismatch"
        assert f5star(k, opc, rand).hex() == f5s_h, f"Set {n} f5* mismatch"


# ==============================================================================
# 8. Negative Test: Mutating 1 bit of K must alter f1
# ==============================================================================
def test_milenage_negative_key_mutation():
    """Negative test: Mutating 1 bit in K must produce f1 != standard f1."""
    k = u("465b5ce8b199b49faa5f0a2ee238a6bc")
    rand = u("23553cbe9637a89d218ae64dae47bf35")
    sqn = u("ff9bb4d0b607")
    amf = u("b9b9")
    op = u("cdc202d5123e20f62b6d676ac72cb318")

    exp_f1 = "4a9ffac354dfafb3"
    opc = compute_opc(k, op)
    f1_orig = f1(k, opc, rand, sqn, amf)
    assert f1_orig.hex() == exp_f1, "Original f1 must match standard"

    # Mutate exactly 1 bit of K (least significant bit of first byte)
    k_mutated = bytes([k[0] ^ 0x01]) + k[1:]
    assert k_mutated != k

    # Compute f1 with mutated key
    f1_mutated = f1(k_mutated, opc, rand, sqn, amf)

    # Must be strictly different
    assert f1_mutated.hex() != exp_f1, (
        f"Security flaw: 1-bit mutation in K resulted in identical f1! ({f1_mutated.hex()})"
    )
    assert f1_mutated != f1_orig


# ==============================================================================
# 9. HMAC Primitive Validation (RFC 4231 Test Case 2)
# ==============================================================================
def test_hmac_primitive_rfc4231():
    """Verify underlying HMAC-SHA-256 primitive with RFC 4231 Test Case 2."""
    key_tc2 = b"Jefe"
    data_tc2 = b"what do ya want for nothing?"
    exp_tc2 = "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"

    h = hmac.HMAC(key_tc2, hashes.SHA256())
    h.update(data_tc2)
    assert h.finalize().hex() == exp_tc2, "RFC 4231 TC2 failed"


# ==============================================================================
# 10. KDF Layer a: S-String Framing Test
# ==============================================================================
def test_kdf_s_string_framing():
    """Layer a (T01-1): Verify KDF input string S framing against literal hex."""
    # Key: 32 bytes of 0x0b
    key = b"\x0b" * 32
    # Formula (TS 33.220 Annex B.2):
    # S = FC || P0 || L0 || ...
    # For FC = 0x6C, P0 = b"AB" (2 bytes) -> L0 = 0x0002
    # S MUST literally be 5 bytes: 6c 41 42 00 02
    s_literal = bytes.fromhex("6c41420002")

    h = hmac.HMAC(key, hashes.SHA256())
    h.update(s_literal)
    expected_hmac = h.finalize()

    # Call kdf() and assert exact equality
    actual_kdf = kdf(key, 0x6C, b"AB")
    assert actual_kdf == expected_hmac, (
        f"KDF S-string framing error: got {actual_kdf.hex()}, expected {expected_hmac.hex()}"
    )


# ==============================================================================
# 11. KDF Layer b & c: Constant Table & Frozen Hierarchy Values
# ==============================================================================
def test_kdf_constants_and_hierarchy():
    """Layer b & c (T01-1): Verify 3GPP TS 33.501 constants and frozen values."""
    # Input material from Test Set 1
    k = u("465b5ce8b199b49faa5f0a2ee238a6bc")
    op = u("cdc202d5123e20f62b6d676ac72cb318")
    rand = u("23553cbe9637a89d218ae64dae47bf35")
    sqn = u("ff9bb4d0b607")
    amf = u("b9b9")
    opc = compute_opc(k, op)
    vec = milenage_generate_vector(k, opc, rand, sqn, amf)

    ck = vec["f3"]
    ik = vec["f4"]
    sqn_xor_ak = vec["sqn_xor_ak"]
    res = vec["f2"]

    snn = b"5G:mnc001.mcc001.3gppnetwork.org"
    supi = "001010000000001"

    # --- Layer b: Bảng hằng số chuẩn TS 33.501 (viết tay trong test, không import từ code) ---
    # A.2: K_AUSF, FC=0x6A, P0=SNN, P1=SQN^AK, slice [0:32] (256 bits)
    assert derive_k_ausf(ck, ik, snn, sqn_xor_ak) == kdf(ck + ik, 0x6A, snn, sqn_xor_ak)

    # A.4: RES*, FC=0x6B, P0=SNN, P1=RAND, P2=RES, least significant 128 bits: slice [-16:]
    assert derive_res_star(ck, ik, snn, rand, res) == kdf(ck + ik, 0x6B, snn, rand, res)[-16:]

    # A.6: K_SEAF, FC=0x6C, P0=SNN, slice [0:32]
    k_ausf_val = derive_k_ausf(ck, ik, snn, sqn_xor_ak)
    assert derive_k_seaf(k_ausf_val, snn) == kdf(k_ausf_val, 0x6C, snn)

    # A.7: K_AMF, FC=0x6D, P0=SUPI, P1=ABBA (default 0x0000), slice [0:32]
    k_seaf_val = derive_k_seaf(k_ausf_val, snn)
    assert derive_k_amf(k_seaf_val, supi) == kdf(k_seaf_val, 0x6D, supi, b"\x00\x00")

    # A.8: K_NASenc, FC=0x69, P0=0x01 (N-NAS-enc-alg), P1=alg_id (2: 128-NEA2), slice [-16:]
    k_amf_val = derive_k_amf(k_seaf_val, supi)
    assert derive_k_nas_enc(k_amf_val, algorithm_id=2) == kdf(k_amf_val, 0x69, b"\x01", b"\x02")[-16:]

    # A.8: K_NASint, FC=0x69, P0=0x02 (N-NAS-int-alg), P1=alg_id (2: 128-NIA2), slice [-16:]
    assert derive_k_nas_int(k_amf_val, algorithm_id=2) == kdf(k_amf_val, 0x69, b"\x02", b"\x02")[-16:]

    # A.9: K_gNB, FC=0x6E, P0=COUNT (4 bytes big-endian), P1=0x01 (3GPP access), slice [0:32]
    # Kiểm tra gọi không truyền access_type (bắt đột biến default parameter B3)
    assert derive_k_gnb(k_amf_val, count=0) == kdf(k_amf_val, 0x6E, (0).to_bytes(4, "big"), b"\x01")
    # Kiểm tra gọi truyền tường minh
    assert derive_k_gnb(k_amf_val, count=5, access_type=1) == kdf(k_amf_val, 0x6E, (5).to_bytes(4, "big"), b"\x01")

    # A.8: K_RRCenc, FC=0x69, P0=0x03 (N-RRC-enc-alg), P1=alg_id, slice [-16:]
    k_gnb_val = derive_k_gnb(k_amf_val, count=0)
    assert derive_k_rrc_enc(k_gnb_val, algorithm_id=2) == kdf(k_gnb_val, 0x69, b"\x03", b"\x02")[-16:]

    # A.8: K_RRCint, FC=0x69, P0=0x04 (N-RRC-int-alg), P1=alg_id, slice [-16:]
    assert derive_k_rrc_int(k_gnb_val, algorithm_id=2) == kdf(k_gnb_val, 0x69, b"\x04", b"\x02")[-16:]

    # --- Layer c: Giá trị đóng băng đối chuẩn chéo giữa 2 cài đặt độc lập (Antigravity & Reviewer),
    # sẽ thay bằng trace Open5GS sau Task T0.0d ---
    k_ausf = derive_k_ausf(ck, ik, snn, sqn_xor_ak)
    res_star = derive_res_star(ck, ik, snn, rand, res)
    k_seaf = derive_k_seaf(k_ausf, snn)
    k_amf = derive_k_amf(k_seaf, supi)
    k_nas_enc = derive_k_nas_enc(k_amf, algorithm_id=2)
    k_nas_int = derive_k_nas_int(k_amf, algorithm_id=2)
    k_gnb = derive_k_gnb(k_amf, count=0)
    k_rrc_enc = derive_k_rrc_enc(k_gnb, algorithm_id=2)
    k_rrc_int = derive_k_rrc_int(k_gnb, algorithm_id=2)

    assert k_ausf.hex() == "474698caf02cc715db2ec0726510cfee6caa5bb1a649cb01224f2e23af94de1b"
    assert res_star.hex() == "f236a7417272bfb2d66d4d670733b527"
    assert k_seaf.hex() == "8dff166c02edd5b177950d50cdd3fe93756cc53951856a95cb5ee9aabd35e220"
    assert k_amf.hex() == "daae216bc3dc9c6e0db9e56d2b744ea247d67eed51fdf2411847d056ec45a666"
    assert k_nas_enc.hex() == "d4c73a6303aa6b0cae734c0518134f1e"
    assert k_nas_int.hex() == "06c661bdcb505f1690bea90685d939f5"
    assert k_gnb.hex() == "d5b4598dcce4a0ce1232001e8ebe0d4d312226c08928239324639f0865d7ea9d"
    assert k_rrc_enc.hex() == "c7df585bf94f3694550ed576725a467a"
    assert k_rrc_int.hex() == "43c17df1218d23fd1f20b4c3566ab509"


# ==============================================================================
# 12. SUPI Normalization Test for K_AMF (T01-2)
# ==============================================================================
def test_derive_k_amf_supi_normalization():
    """Verify TS 33.501 Annex A.7 SUPI normalization ('imsi-...' prefix stripping)."""
    k_seaf = bytes(range(32))
    # String inputs
    k1 = derive_k_amf(k_seaf, "001010000000001")
    k2 = derive_k_amf(k_seaf, "imsi-001010000000001")
    assert k1 == k2, "K_AMF must match whether 'imsi-' prefix is present or not (str)"

    # Bytes inputs
    k3 = derive_k_amf(k_seaf, b"001010000000001")
    k4 = derive_k_amf(k_seaf, b"imsi-001010000000001")
    assert k3 == k4, "K_AMF must match whether 'imsi-' prefix is present or not (bytes)"

    # Equality across str and bytes
    assert k1 == k3
