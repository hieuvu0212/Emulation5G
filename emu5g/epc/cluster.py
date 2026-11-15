"""4G LTE EPC Node Cluster Lifecycle Manager (Task T7.1).

Manages concurrent execution and graceful teardown of the 7 core 4G LTE entities:
- eNB (127.0.0.20)
- MME (127.0.0.21)
- SGW (127.0.0.22)
- PGW (127.0.0.23)
- HSS (127.0.0.24)
- PCRF (127.0.0.25)
- P-CSCF (127.0.0.26)
"""

import asyncio
import logging
from typing import Any, Dict, Optional

from emu5g.epc.enb import EnbNode
from emu5g.epc.hss import HssNode
from emu5g.epc.mme import MmeNode
from emu5g.epc.pcscf import PcscfNode
from emu5g.epc.pcrf import PcrfNode
from emu5g.epc.pgw import PgwNode
from emu5g.epc.sgw import SgwNode

logger = logging.getLogger(__name__)


class EpcCluster:
    """Manages the full 4G LTE node cluster."""

    def __init__(
        self,
        enb_kwargs: Optional[Dict[str, Any]] = None,
        mme_kwargs: Optional[Dict[str, Any]] = None,
        sgw_kwargs: Optional[Dict[str, Any]] = None,
        pgw_kwargs: Optional[Dict[str, Any]] = None,
        hss_kwargs: Optional[Dict[str, Any]] = None,
        pcrf_kwargs: Optional[Dict[str, Any]] = None,
        pcscf_kwargs: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.enb = EnbNode(**(enb_kwargs or {}))
        self.mme = MmeNode(**(mme_kwargs or {}))
        self.sgw = SgwNode(**(sgw_kwargs or {}))
        self.pgw = PgwNode(**(pgw_kwargs or {}))
        self.hss = HssNode(**(hss_kwargs or {}))
        self.pcrf = PcrfNode(**(pcrf_kwargs or {}))
        self.pcscf = PcscfNode(**(pcscf_kwargs or {}))

        self.nodes: Dict[str, Any] = {
            "enb": self.enb,
            "mme": self.mme,
            "sgw": self.sgw,
            "pgw": self.pgw,
            "hss": self.hss,
            "pcrf": self.pcrf,
            "pcscf": self.pcscf,
        }
        self.is_running: bool = False

    async def start(self) -> None:
        """Start all 7 EPC nodes concurrently."""
        if self.is_running:
            return

        logger.info("Starting 4G LTE EPC cluster...")
        # Start in parallel
        await asyncio.gather(
            self.enb.start(),
            self.mme.start(),
            self.sgw.start(),
            self.pgw.start(),
            self.hss.start(),
            self.pcrf.start(),
            self.pcscf.start(),
        )
        self.is_running = True
        logger.info("4G LTE EPC cluster started successfully")

    async def stop(self) -> None:
        """Stop all 7 EPC nodes concurrently."""
        self.is_running = False
        logger.info("Stopping 4G LTE EPC cluster...")
        await asyncio.gather(
            self.enb.stop(),
            self.mme.stop(),
            self.sgw.stop(),
            self.pgw.stop(),
            self.hss.stop(),
            self.pcrf.stop(),
            self.pcscf.stop(),
            return_exceptions=True,
        )
        logger.info("4G LTE EPC cluster stopped")

    async def __aenter__(self) -> "EpcCluster":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.stop()
