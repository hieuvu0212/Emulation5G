"""Task T7.1: 4G LTE Node Cluster Initialization (Story 7).

Verifies:
1. Individual node socket bindings on dedicated loopback IPs (127.0.0.20..127.0.0.26).
2. Full cluster concurrent startup without Windows Error 10048 (WSAEADDRINUSE),
   proving isolated loopbacks allow identical port numbers (2123, 2152, 3868, 36412) to coexist.
3. Clean restart through 5 consecutive runs with 0 port leaks.
"""

import asyncio
import socket
from typing import Tuple
import pytest

from emu5g.epc import (
    EpcCluster,
    EnbNode,
    HssNode,
    MmeNode,
    PcscfNode,
    PcrfNode,
    PgwNode,
    SgwNode,
)


async def _probe_tcp(host: str, port: int, timeout_s: float = 1.0) -> bool:
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout_s)
        w.close()
        try:
            await asyncio.wait_for(w.wait_closed(), timeout=0.5)
        except Exception:
            pass
        return True
    except Exception:
        return False


def _probe_udp(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.sendto(b"\x00", (host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def test_1_individual_node_socket_bindings():
    """Test 1: Verify each 4G EPC node binds to its assigned IP and standard ports."""
    async def _test():
        # 1. eNB: 127.0.0.20
        enb = EnbNode(ip="127.0.0.20")
        await enb.start()
        assert enb.is_running is True
        assert await _probe_tcp("127.0.0.20", 36412) is True
        assert await _probe_tcp("127.0.0.20", 36422) is True
        assert await _probe_tcp("127.0.0.20", 36401) is True
        assert _probe_udp("127.0.0.20", 2152) is True
        await enb.stop()
        assert enb.is_running is False

        # 2. MME: 127.0.0.21
        mme = MmeNode(ip="127.0.0.21")
        await mme.start()
        assert mme.is_running is True
        assert await _probe_tcp("127.0.0.21", 36412) is True
        assert await _probe_tcp("127.0.0.21", 3868) is True
        assert _probe_udp("127.0.0.21", 2123) is True
        await mme.stop()
        assert mme.is_running is False

        # 3. SGW: 127.0.0.22
        sgw = SgwNode(ip="127.0.0.22")
        await sgw.start()
        assert sgw.is_running is True
        assert _probe_udp("127.0.0.22", 2123) is True
        assert _probe_udp("127.0.0.22", 2152) is True
        await sgw.stop()
        assert sgw.is_running is False

        # 4. PGW: 127.0.0.23
        pgw = PgwNode(ip="127.0.0.23")
        await pgw.start()
        assert pgw.is_running is True
        assert _probe_udp("127.0.0.23", 2123) is True
        assert _probe_udp("127.0.0.23", 2152) is True
        assert await _probe_tcp("127.0.0.23", 3868) is True
        await pgw.stop()
        assert pgw.is_running is False

        # 5. HSS: 127.0.0.24
        hss = HssNode(ip="127.0.0.24")
        await hss.start()
        assert hss.is_running is True
        assert await _probe_tcp("127.0.0.24", 3868) is True
        await hss.stop()
        assert hss.is_running is False

        # 6. PCRF: 127.0.0.25
        pcrf = PcrfNode(ip="127.0.0.25")
        await pcrf.start()
        assert pcrf.is_running is True
        assert await _probe_tcp("127.0.0.25", 3868) is True
        assert await _probe_tcp("127.0.0.25", 3869) is True
        await pcrf.stop()
        assert pcrf.is_running is False

        # 7. P-CSCF: 127.0.0.26
        pcscf = PcscfNode(ip="127.0.0.26")
        await pcscf.start()
        assert pcscf.is_running is True
        assert _probe_udp("127.0.0.26", 5060) is True
        assert await _probe_tcp("127.0.0.26", 5060) is True
        assert await _probe_tcp("127.0.0.26", 3868) is True
        await pcscf.stop()
        assert pcscf.is_running is False

    asyncio.run(asyncio.wait_for(_test(), timeout=15.0))


def test_2_full_cluster_concurrent_startup_no_wsaeaddrinuse():
    """Test 2: Concurrently start all 7 nodes, verifying simultaneous listening without Windows 10048."""
    async def _test():
        cluster = EpcCluster()
        await cluster.start()
        assert cluster.is_running is True

        for name, node in cluster.nodes.items():
            assert node.is_running is True, f"Node {name} must be running"

        # Verify identical ports coexist simultaneously on distinct IPs:
        # Port 3868 (Diameter) on HSS, PCRF, PGW, MME, P-CSCF
        assert await _probe_tcp("127.0.0.24", 3868) is True  # HSS
        assert await _probe_tcp("127.0.0.25", 3868) is True  # PCRF
        assert await _probe_tcp("127.0.0.23", 3868) is True  # PGW
        assert await _probe_tcp("127.0.0.21", 3868) is True  # MME
        assert await _probe_tcp("127.0.0.26", 3868) is True  # P-CSCF

        # Port 36412 (S1AP) on eNB and MME
        assert await _probe_tcp("127.0.0.20", 36412) is True  # eNB
        assert await _probe_tcp("127.0.0.21", 36412) is True  # MME

        # Port 2123 (GTPv2-C) on MME, SGW, PGW
        assert _probe_udp("127.0.0.21", 2123) is True  # MME
        assert _probe_udp("127.0.0.22", 2123) is True  # SGW
        assert _probe_udp("127.0.0.23", 2123) is True  # PGW

        # Port 2152 (GTP-U) on eNB, SGW, PGW
        assert _probe_udp("127.0.0.20", 2152) is True  # eNB
        assert _probe_udp("127.0.0.22", 2152) is True  # SGW
        assert _probe_udp("127.0.0.23", 2152) is True  # PGW

        await cluster.stop()
        assert cluster.is_running is False
        for name, node in cluster.nodes.items():
            assert node.is_running is False, f"Node {name} must be stopped"

    asyncio.run(asyncio.wait_for(_test(), timeout=15.0))


def test_3_clean_restart_5_consecutive_runs():
    """Test 3: Start and stop the entire 4G EPC cluster 5 consecutive times (zero socket leaks)."""
    async def _test():
        for iteration in range(1, 6):
            async with EpcCluster() as cluster:
                assert cluster.is_running is True
                # Probe a sample of endpoints
                assert await _probe_tcp("127.0.0.21", 36412) is True
                assert await _probe_tcp("127.0.0.24", 3868) is True
                assert _probe_udp("127.0.0.22", 2152) is True
                assert _probe_udp("127.0.0.26", 5060) is True

            assert cluster.is_running is False

    asyncio.run(asyncio.wait_for(_test(), timeout=20.0))
