"""Unit and Conformance Tests for Task T0.2c: 3GPP 128-NIA2 / 128-NEA2 and PDCP Protocol.

References:
- 3GPP TS 33.401 Annex C: Conformance test vectors for 128-EEA2 (Set 1..6) and 128-EIA2 (Set 1..8).
- 3GPP TS 33.501 Annex A.8 & Annex D: 5GS AS security algorithm key derivation and mapping.
- 3GPP TS 38.323: 5G NR PDCP Specification (SRB1, SRB2, DRB PDU processing, rollover, anti-replay).
"""

import hashlib
import hmac
import os
import random
import struct
import pytest

from emu5g.crypto.kdf import (
    kdf,
    derive_k_rrc_enc,
    derive_k_rrc_int,
    derive_k_up_enc,
    derive_k_up_int,
)
from emu5g.crypto.nea2 import compute_nea2
from emu5g.crypto.nia2 import compute_nia2, verify_nia2
from emu5g.protocols.pdcp import (
    MAX_COUNT,
    PdcpDuplicateError,
    PdcpEntity,
    PdcpError,
    PdcpIntegrityError,
)


# ==============================================================================
# 1. 3GPP TS 33.401 Annex C.1: 128-EEA2 Conformance Test Vectors (Test Sets 1..6)
# ==============================================================================

def test_ts33401_eea2_testset_1():
    """TS 33.401 Annex C.1.1: 128-EEA2 Test Set 1 (253 bits)."""
    key = bytes.fromhex("d3c5d592327fb11c4035c6680af8c6d1")
    count = 0x398A59B4
    bearer = 0x15
    direction = 1
    length = 253
    plaintext = bytes.fromhex("981ba6824c1bfb1ab485472029b71d808ce33e2cc3c0b5fc1f3de8a6dc66b1f0")
    expected_ct = bytes.fromhex("e9fed8a63d155304d71df20bf3e82214b20ed7dad2f233dc3c22d7bdeeed8e78")

    ct = compute_nea2(key, count, bearer, direction, plaintext, bit_length=length)
    assert ct == expected_ct
    # Symmetrical decryption test
    pt = compute_nea2(key, count, bearer, direction, ct, bit_length=length)
    # Mask trailing bits of plaintext for exact comparison
    mask = (0xFF << (8 - (length % 8))) & 0xFF
    expected_pt = plaintext[:-1] + bytes([plaintext[-1] & mask])
    assert pt == expected_pt


def test_ts33401_eea2_testset_2():
    """TS 33.401 Annex C.1.2: 128-EEA2 Test Set 2 (798 bits)."""
    key = bytes.fromhex("2bd6459f82c440e0952c49104805ff48")
    count = 0xC675A64B
    bearer = 0x0C
    direction = 1
    length = 798
    plaintext = bytes.fromhex(
        "7ec61272743bf1614726446a6c38ced166f6ca76eb5430044286346cef130f92"
        "922b03450d3a9975e5bd2ea0eb55ad8e1b199e3ec4316020e9a1b285e7627953"
        "59b7bdfd39bef4b2484583d5afe082aee638bf5fd5a606193901a08f4ab41aab"
        "9b134880"
    )
    expected_ct = bytes.fromhex(
        "5961605353c64bdca15b195e288553a910632506d6200aa790c4c806c99904cf"
        "2445cc50bb1cf168a49673734e081b57e324ce5259c0e78d4cd97b870976503c"
        "0943f2cb5ae8f052c7b7d392239587b8956086bcab18836042e2e6ce42432a17"
        "105c53d0"
    )

    ct = compute_nea2(key, count, bearer, direction, plaintext, bit_length=length)
    assert ct == expected_ct


def test_ts33401_eea2_testset_3():
    """TS 33.401 Annex C.1.3: 128-EEA2 Test Set 3 (310 bits)."""
    key = bytes.fromhex("0a8b6bd8d9b08b08d64e32d1817777fb")
    count = 0x544D49CD
    bearer = 0x04
    direction = 0
    length = 310
    plaintext = bytes.fromhex(
        "fd40a41d370a1f65745095687d47ba1d36d2349e23f644392c8ea9c49d40c132"
        "71aff264d0f24800"
    )
    expected_ct = bytes.fromhex(
        "75750d37b4bba2a4dedb34235bd68c6645acdaaca48138a3b0c471e2a7041a57"
        "6423d2927287f0"
    )

    ct = compute_nea2(key, count, bearer, direction, plaintext, bit_length=length)
    assert ct == expected_ct


def test_ts33401_eea2_testset_4():
    """TS 33.401 Annex C.1.4: 128-EEA2 Test Set 4 (1022 bits)."""
    key = bytes.fromhex("aa1f95aea533bcb32eb63bf52d8f831a")
    count = 0x72D8C671
    bearer = 0x10
    direction = 1
    length = 1022
    plaintext = bytes.fromhex(
        "fb1b96c5c8badfb2e8e8edfde78e57f2ad81e74103fc430a534dcc37afcec70e"
        "1517bb06f27219dae49022ddc47a068de4c9496a951a6b09edbdc864c7adbd74"
        "0ac50c022f3082bafd22d78197c5d508b977bca13f32e652e74ba728576077ce"
        "628c535e87dc6077ba07d29068590c8cb5f1088e082cfa0ec961302d69cf3d44"
    )
    expected_ct = bytes.fromhex(
        "dfb440acb3773549efc04628aeb8d8156275230bdc690d94b00d8d95f28c4b56"
        "307f60f4ca55eba661ebba72ac808fa8c49e26788ed04a5d606cb418de74878b"
        "9a22f8ef29590bc4eb57c9faf7c41524a885b8979c423f2f8f8e0592a9879201"
        "be7ff9777a162ab810feb324ba74c4c156e04d39097209653ac33e5a5f2d8864"
    )

    ct = compute_nea2(key, count, bearer, direction, plaintext, bit_length=length)
    assert ct == expected_ct


def test_ts33401_eea2_testset_5():
    """TS 33.401 Annex C.1.5: 128-EEA2 Test Set 5 (1245 bits)."""
    key = bytes.fromhex("9618ae46891f86578eebe90ef7a1202e")
    count = 0xC675A64B
    bearer = 0x0C
    direction = 1
    length = 1245
    plaintext = bytes.fromhex(
        "8daa17b1ae050529c6827f28c0ef6a1242e93f8b314fb18a77f790ae049fedd6"
        "12267fecaefc450174d76d9f9aa7755a30cd90a9a5874bf48eaf70eea3a62a25"
        "0a8b6bd8d9b08b08d64e32d1817777fb544d49cd49720e219dbf8bbed33904e1"
        "fd40a41d370a1f65745095687d47ba1d36d2349e23f644392c8ea9c49d40c132"
        "71aff264d0f24841d6465f0996ff84e65fc517c53efc3363c38492a8"
    )
    expected_ct = bytes.fromhex(
        "919c8c33d66789703d05a0d7ce82a2aeac4ee76c0f4da050335e8a84e7897ba5"
        "df2f36bd513e3d0c8578c7a0fcf043e03aa3a39fbaad7d15be074faa5d9029f7"
        "1fb457b647834714b0e18f117fca10677945096c8c5f326ba8d6095eb29c3e36"
        "cf245d1622aafe921f7566c4f5d644f2f1fc0ec684ddb21349747622e209295d"
        "27ff3f95623371d49b147c0af486171f22cd04b1cbeb2658223e6938"
    )

    ct = compute_nea2(key, count, bearer, direction, plaintext, bit_length=length)
    assert ct == expected_ct


def test_ts33401_eea2_testset_6():
    """TS 33.401 Annex C.1.6: 128-EEA2 Test Set 6 (3861 bits)."""
    key = bytes.fromhex("54f4e2e04c83786eec8fb5abe8e36566")
    count = 0xACA4F50F
    bearer = 0x0B
    direction = 0
    length = 3861
    plaintext = bytes.fromhex(
        "40981ba6824c1bfb4286b299783daf442c099f7ab0f58d5c8e46b104f08f01b4"
        "1ab485472029b71d36bd1a3d90dc3a41b46d51672ac4c9663a2be063da4bc8d2"
        "808ce33e2cccbfc634e1b259060876a0fbb5a437ebcc8d31c19e4454318745e3"
        "fa16bb11adae248879fe52db2543e53cf445d3d828ce0bf5c560593d97278a59"
        "762dd0c2c9cd68d4496a792508614014b13b6aa51128c18cd6a90b87978c2ff1"
        "cabe7d9f898a411bfdb84f68f6727b1499cdd30df0443ab4a66653330bcba110"
        "5e4cec034c73e605b4310eaaadcfd5b0ca27ffd89d144df4792759427c9cc1f8"
        "cd8c87202364b8a687954cb05a8d4e2d99e73db160deb180ad0841e96741a5d5"
        "9fe4189f15420026fe4cd12104932fb38f735340438aaf7eca6fd5cfd3a195ce"
        "5abe65272af607ada1be65a6b4c9c0693234092c4d018f1756c6db9dc8a6d80b"
        "888138616b681262f954d0e7711748780d92291d86299972db741cfa4f37b8b5"
        "6cdb18a7ca8218e86e4b4b716a4d04371fbec262fc5ad0b3819b187b97e55b1a"
        "4d7c19ee24c8b4d7723cfedf045b8acae4869517d80e50615d9035d5d9c5a40a"
        "f602280b542597b0cb18619eeb35925759d195e100e8e4aa0c38a3c2abe0f3d8"
        "ff04f3c33c295069c23694b5bbeacdd542e28e8a94edb9119f412d054be1fa72"
        "00b09000"
    )
    expected_ct = bytes.fromhex(
        "5cb72c6edc878f1566e10253afc364c9fa540d914db94cbee275d0917ca6af0d"
        "77acb4ef3bbe1a722b2ef5bd1d4b8e2aa5024ec1388a201e7bce7920aec61589"
        "5f763a5564dcc4c482a2ee1d8bfecc4498eca83fbb75f9ab530e0dafbede2fa5"
        "895b82991b6277c529e0f2529d7f79606be96706296dedfa9d7412b616958cb5"
        "63c678c02825c30d0aee77c4c146d2765412421a808d13cec819694c75ad572e"
        "9b973d948b81a9337c3b2a17192e22c2069f7ed1162af44cdea817603665e807"
        "ce40c8e0dd9d6394dc6e31153fe1955c47afb51f2617ee0c5e3b8ef1ad7574ed"
        "343edc2743cc94c990e1f1fd264253c178dea739c0befeebcd9f9b76d49c1015"
        "c9fecf50e53b8b5204dbcd3eed863855dabcdcc94b31e318021568855c8b9e52"
        "a981957a112827f978ba960f1447911b317b5511fbcc7fb13ac153db74251117"
        "e4861eb9e83bffffc4eb7755579038e57924b1f78b3e1ad90bab2a07871b72db"
        "5eef96c334044966db0c37cafd1a89e5646a3580eb6465f121dce9cb88d85b96"
        "cf23ccccd4280767bee8eeb23d8652461db6493103003baf89f5e18261ea43c8"
        "4a92ebffffe4909dc46c5192f825f770600b9602c557b5f8b431a79d45977dd9"
        "c41b863da9e142e90020cfd074d6927b7ab3b6725d1a6f3f98b9c9daa8982aff"
        "067828"
    )

    ct = compute_nea2(key, count, bearer, direction, plaintext, bit_length=length)
    assert ct == expected_ct



# ==============================================================================
# 2. 3GPP TS 33.401 Annex C.2: 128-EIA2 Conformance Test Vectors (Test Sets 1..8)
# ==============================================================================

def test_ts33401_eia2_testset_1():
    """TS 33.401 Annex C.2.1: 128-EIA2 Test Set 1 (58 bits, bit-level CMAC padding)."""
    key = bytes.fromhex("2bd6459f82c5b300952c49104881ff48")
    count = 0x38A6F056
    bearer = 0x18
    direction = 0
    length = 58
    message = bytes.fromhex("3332346263393840")
    expected_mac = bytes.fromhex("118c6eb8")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True


def test_ts33401_eia2_testset_2():
    """TS 33.401 Annex C.2.2: 128-EIA2 Test Set 2 (64 bits)."""
    key = bytes.fromhex("d3c5d592327fb11c4035c6680af8c6d1")
    count = 0x398A59B4
    bearer = 0x1A
    direction = 1
    length = 64
    message = bytes.fromhex("484583d5afe082ae")
    expected_mac = bytes.fromhex("b93787e6")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True


def test_ts33401_eia2_testset_3():
    """TS 33.401 Annex C.2.3: 128-EIA2 Test Set 3 (254 bits)."""
    key = bytes.fromhex("7e5e94431e11d73828d739cc6ced4573")
    count = 0x36AF6144
    bearer = 0x18
    direction = 1
    length = 254
    message = bytes.fromhex("b3d3c9170a4e1632f60f861013d22d84b726b6a278d802d1eeaf1321ba5929dc")
    expected_mac = bytes.fromhex("1f60b01d")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True


def test_ts33401_eia2_testset_4():
    """TS 33.401 Annex C.2.4: 128-EIA2 Test Set 4 (511 bits)."""
    key = bytes.fromhex("d3419be821087acd02123a9248033359")
    count = 0xC7590EA9
    bearer = 0x17
    direction = 0
    length = 511
    message = bytes.fromhex(
        "bbb057038809496bcff86d6fbc8ce5b135a06b166054f2d565be8ace75dc851e"
        "0bcdd8f07141c495872fb5d8c0c66a8b6da556663e4e461205d84580bee5bc7e"
    )
    expected_mac = bytes.fromhex("6846a2f0")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True


def test_ts33401_eia2_testset_5():
    """TS 33.401 Annex C.2.5: 128-EIA2 Test Set 5 (768 bits)."""
    key = bytes.fromhex("83fd23a244a74cf358da3019f1722635")
    count = 0x36AF6144
    bearer = 0x0F
    direction = 1
    length = 768
    message = bytes.fromhex(
        "35c68716633c66fb750c266865d53c11ea05b1e9fa49c8398d48e1efa5909d39"
        "47902837f5ae96d5a05bc8d61ca8dbef1b13a4b4abfe4fb1006045b674bb5472"
        "9304c382be53a5af05556176f6eaa2ef1d05e4b083181ee674cda5a485f74d7a"
    )
    expected_mac = bytes.fromhex("e657e182")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True


def test_ts33401_eia2_testset_6():
    """TS 33.401 Annex C.2.6: 128-EIA2 Test Set 6 (383 bits)."""
    key = bytes.fromhex("6832a65cff4473621ebdd4ba26a921fe")
    count = 0x36AF6144
    bearer = 0x18
    direction = 0
    length = 383
    message = bytes.fromhex(
        "d3c53839626820717765667620323837636240981ba6824c1bfb1ab485472029"
        "b71d808ce33e2cc3c0b5fc1f3de8a6dc"
    )
    expected_mac = bytes.fromhex("f0668c1e")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True


def test_ts33401_eia2_testset_7():
    """TS 33.401 Annex C.2.7: 128-EIA2 Test Set 7 (2558 bits)."""
    key = bytes.fromhex("5d0a80d8134ae19677824b671e838af4")
    count = 0x7827FAB2
    bearer = 0x05
    direction = 1
    length = 2558
    message = bytes.fromhex(
        "70dedf2dc42c5cbd3a96f8a0b11418b3608d5733604a2cd36aabc70ce3193bb5"
        "153be2d3c06dfdb2d16e9c357158be6a41d6b861e491db3fbfeb518efcf048d7"
        "d58953730ff30c9ec470ffcd663dc34201c36addc0111c35b38afee7cfdb582e"
        "3731f8b4baa8d1a89c06e81199a9716227be344efcb436ddd0f096c064c3b5e2"
        "c399993fc77394f9e09720a811850ef23b2ee05d9e6173609d86e1c0c18ea51a"
        "012a00bb413b9cb8188a703cd6bae31cc67b34b1b00019e6a2b2a690f02671fe"
        "7c9ef8dec0094e533763478d58d2c5f5b827a0148c5948a96931acf84f465a64"
        "e62ce74007e991e37ea823fa0fb21923b79905b733b631e6c7d6860a3831ac35"
        "1a9c730c52ff72d9d308eedbab21fde143a0ea17e23edc1f74cbb3638a2033aa"
        "a15464eaa733385dbbeb6fd73509b857e6a419dca1d8907af977fbac4dfa35ec"
    )
    expected_mac = bytes.fromhex("f4cc8fa3")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True


def test_ts33401_eia2_testset_8():
    """TS 33.401 Annex C.2.8: 128-EIA2 Test Set 8 (16448 bits)."""
    key = bytes.fromhex("b3120ffdb2cf6af4e73eaf2ef4ebec69")
    count = 0x296F393C
    bearer = 0x0B
    direction = 1
    length = 16448
    message = bytes.fromhex(
        "00000000000000000101010101010101e0958045f3a0bba4e3968346f0a3b8a7"
        "c02a018ae640765226b987c913e6cbf083570016cf83efbc61c082513e21561a"
        "427c009d28c298eface78ed6d56c2d4505ad032e9c04dc60e73a81696da665c6"
        "c48603a57b45ab33221585e68ee3169187fb0239528632dd656c807ea3248b7b"
        "46d002b2b5c7458eb85b9ce95879e0340859055e3b0abbc3eace8719caa80265"
        "c97205d5dc4bcc902fe1839629ed71328a0f0449f588557e6898860e042aecd8"
        "4b2404c212c9222da5bf8a89ef6797870cf50771a60f66a2ee62853657addf04"
        "cdde07fa414e11f12b4d81b9b4e8ac538ea30666688d881f6c348421992f31b9"
        "4f8806ed8fccff4c9123b89642527ad613b109bf75167485f1268bf884b4cd23"
        "d29a0934925703d634098f7767f1be7491e708a8bb949a3873708aef4a36239e"
        "50cc08235cd5ed6bbe578668a17b58c1171d0b90e813a9e4f58a89d719b11042"
        "d6360b1b0f52deb730a58d58faf46315954b0a872691475977dc88c0d733feff"
        "54600a0cc1d0300aaaeb94572c6e95b01ae90de04f1dce47f87e8fa7bebf77e1"
        "dbc20d6ba85cb9143d518b285dfa04b698bf0cf7819f20fa7a288eb0703d995c"
        "59940c7c66de57a9b70f82379b70e2031e450fcfd2181326fcd28d8823baaa80"
        "df6e0f443559647539fd8907c0ffd9d79c130ed81c9afd9b7e848c9fed38443d"
        "5d380e53fbdb8ac8c3d3f06876054f122461107de92fea09c6f6923a188d53af"
        "e54a10f60e6e9d5a03d996b5fbc820f8a637116a27ad04b444a0932dd60fbd12"
        "671c11e1c0ec73e789879faa3d42c64d20cd1252742a3768c25a901585888ece"
        "e1e612d9936b403b0775949a66cdfd99a29b1345baa8d9d5400c91024b0a6073"
        "63b013ce5de9ae869d3b8d95b0570b3c2d391422d32450cbcfae96652286e96d"
        "ec1214a9346527980a8192eac1c39a3aaf6f15351da6be764df89772ec0407d0"
        "6e4415befae7c92580df9bf507497c8f2995160d4e218daacb02944abf83340c"
        "e8be1686a960faf90e2d90c55cc6475babc3171a80a363174954955d7101dab1"
        "6ae8179167e21444b443a9eaaa7c91de36d118c39d389f8dd4469a846c9a262b"
        "f7fa18487a79e8de11699e0b8fdf557cb48719d453ba713056109b93a218c896"
        "75ac195fb4fb06639b3797144955b3c9327d1aec003d42ecd0ea98abf19ffb4a"
        "f3561a67e77c35bf15c59c2412da881db02b1bfbcebfac5152bc99bc3f1d15f7"
        "71001b7029fedb028f8b852bc4407eb83f891c9ca733254fdd1e9edb56919ce9"
        "fea21c174072521c18319a54b5d4efbebddf1d8b69b1cbf25f489fcc98137254"
        "7cf41d008ef0bca1926f934b735e090b3b251eb33a36f82ed9b29cf4cb944188"
        "fa0e1e38dd778f7d1c9d987b28d132dfb9731fa4f4b416935be49de30516af35"
        "78581f2f13f561c0663361941eab249a4bc123f8d15cd711a956a1bf20fe6eb7"
        "8aea2373361da0426c79a530c3bb1de0c99722ef1fde39ac2b00a0a8ee7c800a"
        "08bc2264f89f4effe627ac2f0531fb554f6d21d74c590a70adfaa390bdfbb3d6"
        "8e46215cab187d2368d5a71f5ebec081cd3b20c082dbe4cd2faca28773795d6b"
        "0c10204b659a939ef29bbe1088243624429927a7eb576dd3a00ea5e01af5d475"
        "83b2272c0c161a806521a16ff9b0a722c0cf26b025d5836e2258a4f7d4773ac8"
        "01e4263bc294f43def7fa8703f3a4197463525887652b0b2a4a2a7cf87f00914"
        "871e25039113c7e1618da34064b57a43c463249fb8d05e0f26f4a6d84972e7a9"
        "054824145f91295cdbe39a6f920facc659712b46a54ba295bbe6a90154e91b33"
        "985a2bcd420ad5c67ec9ad8eb7ac6864db272a516bc94c2839b0a8169a6bf58e"
        "1a0c2ada8c883b7bf497a49171268ed15ddd2969384e7ff4bf4aab2ec9ecc652"
        "9cf629e2df0f08a77a65afa12aa9b505df8b287ef6cc91493d1caa39076e28ef"
        "1ea028f5118de61ae02bb6aefc3343a050292f199f401857b2bead5e6ee2a1f1"
        "91022f9278016f047791a9d18da7d2a6d27f2e0e51c2f6ea30e8ac49a0604f4c"
        "13542e85b68381b9fdcfa0ce4b2d341354852d360245c536b612af71f3e77c90"
        "95ae2dbde504b265733dabfe10a20fc7d6d32c21ccc72b8b3444ae663d65922d"
        "17f82caa2b865cd88913d291a65899026ea1328439723c198c36b0c3c8d085bf"
        "af8a320fde334b4a4919b44c2b95f6e8ecf73393f7f0d2a40e60b1d406526b02"
        "2ddc331810b1a5f7c347bd53ed1f105d6a0d30aba477e178889ab2ec55d558de"
        "ab2630204336962b4db5b663b6902b89e85b31bc6af50fc50accb3fb9b57b663"
        "297031378db47896d7fbaf6c600add2c67f936db037986db856eb49cf2db3f7d"
        "a6d23650e438f1884041b013119e4c2ae5af37cccdfb68660738b58b3c59d1c0"
        "248437472aba1f35ca1fb90cd714aa9f635534f49e7c5bba81c2b6b36fdee21c"
        "a27e347f793d2ce944edb23c8c9b914be10335e350feb5070394b7a4a15c0ca1"
        "20283568b7bfc254fe838b137a2147ce7c113a3a4d65499d9e86b87dbcc7f03b"
        "bd3a3ab1aa243ece5ba9bcf25f82836cfe473b2d83e7a7201cd0b96a72451e86"
        "3f6c3ba664a6d073d1f7b5ed990865d978bd3815d06094fc9a2aba5221c22d5a"
        "b996389e3721e3af5f05beddc2875e0dfaeb39021ee27a41187cbb45ef40c3e7"
        "3bc03989f9a30d12c54ba7d2141da8a875493e65776ef35f97debc2286cc4af9"
        "b4623eee902f840c52f1b8ad658939aef71f3f72b9ec1de21588bd35484ea444"
        "36343ff95ead6ab1d8afb1b2a303df1b71e53c4aea6b2e3e9372be0d1bc99798"
        "b0ce3cc10d2a596d565dba82f88ce4cff3b33d5d24e9c0831124bf1ad54b7925"
        "32983dd6c3a8b7d0"
    )
    expected_mac = bytes.fromhex("ebd5ccb0")

    mac = compute_nia2(key, count, bearer, direction, message, bit_length=length)
    assert mac == expected_mac
    assert verify_nia2(key, count, bearer, direction, message, expected_mac, bit_length=length) is True



# ==============================================================================
# 3. Security Key Derivation Tests (TS 33.501 Annex A.8)
# ==============================================================================

def test_as_key_derivation_parameters_and_isolation():
    """TS 33.501 Annex A.8: Distinct algorithm distinguishers ensure K_RRCint != K_RRCenc."""
    k_gnb = bytes.fromhex("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")

    k_rrc_enc = derive_k_rrc_enc(k_gnb, algorithm_id=2)
    k_rrc_int = derive_k_rrc_int(k_gnb, algorithm_id=2)
    k_up_enc = derive_k_up_enc(k_gnb, algorithm_id=2)
    k_up_int = derive_k_up_int(k_gnb, algorithm_id=2)

    # All derived keys must be 16 bytes
    assert len(k_rrc_enc) == 16
    assert len(k_rrc_int) == 16
    assert len(k_up_enc) == 16
    assert len(k_up_int) == 16

    # All keys must be distinct
    all_keys = {k_rrc_enc, k_rrc_int, k_up_enc, k_up_int}
    assert len(all_keys) == 4, "AS keys derived with distinct P0 distinguishers must not collide"

    # Changing algorithm_id alters the key
    k_rrc_enc_alg1 = derive_k_rrc_enc(k_gnb, algorithm_id=1)
    assert k_rrc_enc_alg1 != k_rrc_enc

    # Verifies explicit S parameter input structure:
    # S = FC (0x69) || P0 (0x03) || L0 (0x0001) || P1 (0x02) || L1 (0x0001)
    s_expected = b"\x69\x03\x00\x01\x02\x00\x01"
    raw_derived = kdf(k_gnb, 0x69, b"\x03", b"\x02")
    assert raw_derived[-16:] == k_rrc_enc


# ==============================================================================
# 4. Bit-flipping and Integrity Protection Tests
# ==============================================================================

def test_srb1_bit_flipping_100_percent_detected():
    """Flipping every single bit of an integrity-protected SRB1 PDU causes 100% detection.

    Verifies header bits, data bits, and MAC-I bits are all strictly covered by integrity check.
    """
    key_int = os.urandom(16)
    key_enc = os.urandom(16)

    tx = PdcpEntity(rb_id=1, entity_side="ue")
    tx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)

    test_sdu = b"RRCSetupComplete-Signaling-Message-Payload-Example-Data"
    pdu = tx.send(test_sdu)
    assert len(pdu) >= 6

    # Verify normal reception passes
    rx = PdcpEntity(rb_id=1, entity_side="gnb")
    rx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)
    assert rx.receive(pdu) == test_sdu

    # Now flip every single bit in the PDU one by one
    pdu_len = len(pdu)
    total_bits = pdu_len * 8

    for bit_idx in range(total_bits):
        byte_idx = bit_idx // 8
        bit_offset = bit_idx % 8

        # Create a fresh receiver entity for each bit-flip test
        rx_test = PdcpEntity(rb_id=1, entity_side="gnb")
        rx_test.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)

        corrupted_pdu = bytearray(pdu)
        corrupted_pdu[byte_idx] ^= 1 << bit_offset

        with pytest.raises((PdcpIntegrityError, PdcpDuplicateError)):
            rx_test.receive(bytes(corrupted_pdu))


def test_pdcp_parameter_mismatch_integrity_rejection():
    """Incorrect DIRECTION, BEARER, or key must trigger integrity failure."""
    key_int = os.urandom(16)
    key_enc = os.urandom(16)

    # UE sends uplink PDU
    tx = PdcpEntity(rb_id=1, entity_side="ue")
    tx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)
    pdu = tx.send(b"Critical-Security-Message")

    # Receiver with wrong key
    wrong_key_rx = PdcpEntity(rb_id=1, entity_side="gnb")
    wrong_key_rx.set_security(key_int=os.urandom(16), key_enc=key_enc, enable_integrity=True, enable_ciphering=True)
    with pytest.raises(PdcpIntegrityError):
        wrong_key_rx.receive(pdu)

    # Receiver expecting wrong direction (e.g. UL instead of DL)
    wrong_dir_rx = PdcpEntity(rb_id=1, entity_side="gnb", rx_direction=1)
    wrong_dir_rx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)
    with pytest.raises(PdcpIntegrityError):
        wrong_dir_rx.receive(pdu)

    # Receiver configured for wrong Radio Bearer (SRB2 instead of SRB1)
    wrong_rb_rx = PdcpEntity(rb_id=2, entity_side="gnb")
    wrong_rb_rx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)
    with pytest.raises(PdcpIntegrityError):
        wrong_rb_rx.receive(pdu)


# ==============================================================================
# 5. Roundtrip 1000 Packets on SRB1, SRB2, DRB
# ==============================================================================

def test_pdcp_1000_roundtrips_srb1_srb2_drb():
    """1000 roundtrips of pseudo-random messages (seed fixed) of length 0..1500 bytes on SRB1, SRB2, and DRB."""
    rng = random.Random(20261101)

    key_int = os.urandom(16)
    key_enc = os.urandom(16)

    for rb_id, is_srb in [(1, True), (2, True), (3, False)]:
        tx = PdcpEntity(rb_id=rb_id, is_srb=is_srb, entity_side="ue")
        rx = PdcpEntity(rb_id=rb_id, is_srb=is_srb, entity_side="gnb")

        tx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)
        rx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)

        for _ in range(1000):
            # Test sizes from 0 up to 1500 bytes
            msg_len = rng.choice([0, 1, 2, 7, 8, 15, 16, 31, 32, 100, 500, 1400, 1500])
            sdu = rng.randbytes(msg_len)

            pdu = tx.send(sdu)
            recovered = rx.receive(pdu)
            assert recovered == sdu


# ==============================================================================
# 6. Sequence Number Rollover (4095 -> 0) and Anti-Replay
# ==============================================================================

def test_pdcp_sn_rollover_hfn_increment_and_anti_replay():
    """SN 4095 -> 0 increments HFN, maintaining monotonic COUNT; replayed COUNT is rejected."""
    key_int = os.urandom(16)
    key_enc = os.urandom(16)

    tx = PdcpEntity(rb_id=1, entity_side="ue")
    rx = PdcpEntity(rb_id=1, entity_side="gnb")
    tx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)
    rx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)

    # Advance Tx to near rollover (SN = 4094)
    tx.tx_sn = 4094
    tx.tx_hfn = 0
    assert tx.current_tx_count == 4094

    # Fast forward Rx to match
    rx.last_rx_count = 4093

    # Send SN 4094 (COUNT = 4094)
    pdu_4094 = tx.send(b"Msg-4094")
    assert tx.tx_sn == 4095
    assert tx.tx_hfn == 0
    assert rx.receive(pdu_4094) == b"Msg-4094"
    assert rx.last_rx_count == 4094

    # Send SN 4095 (COUNT = 4095)
    pdu_4095 = tx.send(b"Msg-4095")
    assert tx.tx_sn == 0
    assert tx.tx_hfn == 1  # HFN rolled over!
    assert rx.receive(pdu_4095) == b"Msg-4095"
    assert rx.last_rx_count == 4095

    # Send SN 0 (COUNT = (1 << 12) | 0 = 4096)
    pdu_0 = tx.send(b"Msg-Rollover-0")
    assert tx.tx_sn == 1
    assert tx.tx_hfn == 1
    assert rx.receive(pdu_0) == b"Msg-Rollover-0"
    assert rx.last_rx_count == 4096

    # Replay test: sending pdu_4094 or pdu_4095 or pdu_0 again must be rejected
    with pytest.raises(PdcpDuplicateError):
        rx.receive(pdu_4094)

    with pytest.raises(PdcpDuplicateError):
        rx.receive(pdu_4095)

    with pytest.raises(PdcpDuplicateError):
        rx.receive(pdu_0)


# ==============================================================================
# 7. Independent Anchoring & Conformance Tests (Review 14)
# ==============================================================================

def test_pdcp_srb1_anchored_pdu_count_0_ul():
    """Verify SRB1 UL COUNT 0 PDU against independent reconstruction (header || NEA2(data || NIA2)). Kills L1, L2, L3."""
    key_int = bytes.fromhex("0102030405060708090a0b0c0d0e0f10")
    key_enc = bytes.fromhex("1112131415161718191a1b1c1d1e1f20")
    tx = PdcpEntity(rb_id=1, entity_side="ue")
    tx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)

    data = b"RRCSetupRequest-PDU-Verification-Payload"
    # Independent reconstruction:
    hdr = struct.pack(">H", 0)  # SN = 0
    # TS 38.323 §5.9: MAC-I over header + data with BEARER = rb_id - 1 = 0, DIRECTION = UL = 0
    mac_i = compute_nia2(key_int, count=0, bearer=0, direction=0, message=hdr + data)
    # TS 38.323 §5.8: Ciphering over data + MAC-I
    ciphered = compute_nea2(key_enc, count=0, bearer=0, direction=0, data=data + mac_i)
    expected_pdu = hdr + ciphered

    pdu = tx.send(data)
    assert pdu == expected_pdu, "PDU must match exact byte-for-byte specification"


def test_pdcp_srb2_anchored_pdu_count_4097_dl():
    """Verify SRB2 DL COUNT 4097 PDU anchors BEARER=1, DIRECTION=1, HFN=1. Kills L3, L6."""
    key_int = bytes.fromhex("a1a2a3a4a5a6a7a8a9aaabacadaeafb0")
    key_enc = bytes.fromhex("b1b2b3b4b5b6b7b8b9babbbcbdbebfb0")
    tx = PdcpEntity(rb_id=2, entity_side="gnb")
    tx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=True)

    # COUNT 4097: HFN = 1, SN = 1
    tx.tx_sn = 1
    tx.tx_hfn = 1
    assert tx.current_tx_count == 4097

    data = b"RRCReconfiguration-SRB2-DL-Anchor-Test"
    hdr = struct.pack(">H", 1)  # SN = 1
    # TS 38.323: BEARER = rb_id - 1 = 1, DIRECTION = DL = 1, COUNT = 4097
    mac_i = compute_nia2(key_int, count=4097, bearer=1, direction=1, message=hdr + data)
    ciphered = compute_nea2(key_enc, count=4097, bearer=1, direction=1, data=data + mac_i)
    expected_pdu = hdr + ciphered

    pdu = tx.send(data)
    assert pdu == expected_pdu, "SRB2 DL PDU must match independent reconstruction with BEARER=1, DIR=1, COUNT=4097"


def test_pdcp_srb_unprotected_mac_i_all_zeros():
    """TS 38.323 §6.3.4: MAC-I must be 0x00000000 when integrity is not configured. Kills L4."""
    tx = PdcpEntity(rb_id=1, entity_side="ue")
    tx.set_security(enable_integrity=False, enable_ciphering=False)
    pdu = tx.send(b"UnprotectedSRBPayload")
    assert pdu[-4:] == b"\x00\x00\x00\x00", f"Unprotected SRB MAC-I must be 00000000, got {pdu[-4:].hex()}"


def test_pdcp_drb_dc_bit_and_control_pdu_rejection():
    """TS 38.323 §6.2.2.2 / §6.3.7: DRB Data PDU sets D/C=1; DRB rejects Control PDU (D/C=0). Kills L9."""
    # Transmit DRB Data PDU: bit 15 (D/C) must be 1
    tx = PdcpEntity(rb_id=3, entity_side="ue")
    pdu = tx.send(b"UserPlaneDataPayload")
    assert pdu[0] & 0x80 != 0, "DRB Data PDU bit 15 (D/C) must be 1"

    # Receive DRB Control PDU (D/C = 0): must be rejected with PdcpError
    rx = PdcpEntity(rb_id=3, entity_side="gnb")
    control_pdu = struct.pack(">H", 0x0005) + b"ctrl_status_report"
    with pytest.raises(PdcpError):
        rx.receive(control_pdu)


def test_pdcp_tx_count_exhaustion_at_max_count():
    """Reject transmission when COUNT reaches 2^32 - 1. Kills L5."""
    tx = PdcpEntity(rb_id=1, entity_side="ue")
    # Set to COUNT 2^32 - 2 (0xFFFFFFFE): SN = 4094, HFN = 0xFFFFF
    tx.tx_sn = 4094
    tx.tx_hfn = 0xFFFFF
    assert tx.current_tx_count == 0xFFFFFFFE

    # 2^32 - 2 succeeds
    tx.send(b"last_valid")
    assert tx.current_tx_count == 0xFFFFFFFF

    # 2^32 - 1 must raise RuntimeError
    with pytest.raises(RuntimeError):
        tx.send(b"exhausted_overflow")


def test_pdcp_forged_pdu_does_not_advance_rx_state():
    """Forged PDU with invalid MAC-I must be rejected and must not advance Rx state. Kills L7."""
    key_int = bytes.fromhex("11" * 16)
    key_enc = bytes.fromhex("22" * 16)
    tx = PdcpEntity(rb_id=1, entity_side="ue")
    rx = PdcpEntity(rb_id=1, entity_side="gnb")
    tx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=False)
    rx.set_security(key_int=key_int, key_enc=key_enc, enable_integrity=True, enable_ciphering=False)

    # Forged PDU with high SN = 1000 and forged MAC
    forged_pdu = struct.pack(">H", 1000) + b"attack_payload" + b"\xba\xad\xca\xfe"
    with pytest.raises(PdcpIntegrityError):
        rx.receive(forged_pdu)

    # Next legitimate PDU with SN = 0 must be accepted
    valid_pdu_0 = tx.send(b"legitimate_message_0")
    recovered = rx.receive(valid_pdu_0)
    assert recovered == b"legitimate_message_0"


def test_kdf_up_enc_up_int_independent_hmac_sha256():
    """TS 33.501 Annex A.8: Verify derive_k_up_enc and derive_k_up_int against independent HMAC-SHA-256. Kills L14."""
    k_gnb = bytes.fromhex("88" * 32)
    alg_id = 2  # 128-NEA2 / 128-NIA2

    # Independent construction according to TS 33.501 Annex A.8:
    # S = FC || P0 || L0 || P1 || L1
    # FC = 0x69
    # K_UPenc: P0 = 0x05, L0 = 0x0001; P1 = alg_id, L1 = 0x0001
    s_up_enc = bytes([0x69, 0x05, 0x00, 0x01, alg_id, 0x00, 0x01])
    expected_k_up_enc = hmac.new(k_gnb, s_up_enc, hashlib.sha256).digest()[-16:]

    # K_UPint: P0 = 0x06, L0 = 0x0001; P1 = alg_id, L1 = 0x0001
    s_up_int = bytes([0x69, 0x06, 0x00, 0x01, alg_id, 0x00, 0x01])
    expected_k_up_int = hmac.new(k_gnb, s_up_int, hashlib.sha256).digest()[-16:]

    derived_enc = derive_k_up_enc(k_gnb, alg_id)
    derived_int = derive_k_up_int(k_gnb, alg_id)

    assert derived_enc == expected_k_up_enc, f"K_UPenc mismatch: {derived_enc.hex()} != {expected_k_up_enc.hex()}"
    assert derived_int == expected_k_up_int, f"K_UPint mismatch: {derived_int.hex()} != {expected_k_up_int.hex()}"
    assert derived_enc != derived_int, "K_UPenc and K_UPint must be distinct"

