"""4G LTE Home Subscriber Server (HSS) Network Function (TS 23.401 / TS 29.272 / TS 29.228).

Task T7.1 & T7.2a:
- Binds to IP loopback 127.0.0.24.
- Interfaces:
  - S6a / Cx: TCP 3868 (Diameter S6a towards MME, Diameter Cx towards IMS CSCF)
- Generates EPS-AKA vector (RAND, AUTN, XRES, K_ASME) using Milenage & TS 33.401 Annex A.2.
"""

from __future__ import annotations

import asyncio
import logging
import os
import struct
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from emu5g.crypto.kdf import derive_k_asme
from emu5g.crypto.milenage import milenage_generate_vector
from emu5g.epc.diameter import (
    CMD_AUTHENTICATION_INFORMATION,
    CMD_UPDATE_LOCATION,
    DIAMETER_ERROR_USER_UNKNOWN,
    DIAMETER_SUCCESS,
    build_s6a_aia,
    build_s6a_ula,
    decode_diameter_msg,
    decode_s6a_air,
    decode_s6a_ulr,
)

logger = logging.getLogger(__name__)


class HssNode:
    """4G Home Subscriber Server (HSS)."""

    DEFAULT_IP = "127.0.0.24"

    def __init__(
        self,
        ip: str = DEFAULT_IP,
        s6a_port: int = 3868,
        hss_id: int = 1,
        trace_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        local_clock: Optional[Any] = None,
    ) -> None:
        self.ip = ip
        self.s6a_port = s6a_port
        self.hss_id = hss_id
        self.trace_callback = trace_callback
        self.local_clock = local_clock

        self._diameter_server: Optional[asyncio.Server] = None
        self.is_running: bool = False
        self.active_connections: List[asyncio.StreamWriter] = []
        self._client_tasks: set[asyncio.Task] = set()

        # Subscriber database: imsi -> {"k": bytes, "opc": bytes, "sqn": int}
        self.subscribers: Dict[str, Dict[str, Any]] = {}
        # Pre-seed default test UE (IMSI 001010000000001)
        self.register_subscriber(
            imsi="001010000000001",
            k=bytes.fromhex("00112233445566778899aabbccddeeff"),
            opc=bytes.fromhex("000102030405060708090a0b0c0d0e0f"),
            sqn=32,
        )

    def register_subscriber(
        self,
        imsi: str,
        k: bytes,
        opc: bytes,
        sqn: int = 32,
    ) -> None:
        """Register or update a subscriber profile in HSS database."""
        self.subscribers[imsi] = {
            "k": k,
            "opc": opc,
            "sqn": sqn,
        }
        logger.debug(f"HSS registered subscriber IMSI={imsi}, SQN={sqn}")

    def generate_auth_vector(
        self,
        imsi: str,
        plmn_id: bytes = b"\x00\xf1\x10",
        rand: Optional[bytes] = None,
    ) -> Tuple[bytes, bytes, bytes, bytes]:
        """Generate EPS-AKA authentication vector (RAND, AUTN, XRES, K_ASME).

        Formula:
            (RAND, AUTN, XRES, CK, IK) = Milenage(K, OPc, SQN, AMF=0x8000)
            SQN_xor_AK = AUTN[0:6]
            K_ASME = KDF(CK || IK, FC=0x10, P0=PLMN_ID, P1=SQN_xor_AK)

        Returns:
            (rand, autn, xres, k_asme)
        """
        if imsi not in self.subscribers:
            raise KeyError(f"Subscriber {imsi} unknown in HSS")

        sub = self.subscribers[imsi]
        k = sub["k"]
        opc = sub["opc"]
        sqn = sub["sqn"]
        sqn_bytes = sqn.to_bytes(6, "big") if isinstance(sqn, int) else sqn

        if rand is None:
            rand = os.urandom(16)

        # Milenage generate vector
        vec = milenage_generate_vector(
            k=k,
            opc=opc,
            rand=rand,
            sqn=sqn_bytes,
            amf=b"\x80\x00",
        )
        xres = vec["f2"]
        ck = vec["f3"]
        ik = vec["f4"]
        autn = vec["autn"]
        sqn_xor_ak = vec["sqn_xor_ak"]

        k_asme = derive_k_asme(ck, ik, plmn_id, sqn_xor_ak)

        # Increment SQN for next authentication
        sub["sqn"] += 32

        return rand, autn, xres, k_asme

    def handle_diameter_message(self, raw: bytes) -> bytes:
        """Handle incoming Diameter S6a message and return response bytes."""
        msg = decode_diameter_msg(raw)
        cmd_code = msg.get("command_code")

        if cmd_code == CMD_UPDATE_LOCATION:
            ulr_info = decode_s6a_ulr(raw)
            imsi = ulr_info.get("imsi")
            hbid = ulr_info.get("hop_by_hop_id", 1)
            eeid = ulr_info.get("end_to_end_id", 1)
            sess = ulr_info.get("session_id")

            if not imsi or imsi not in self.subscribers:
                logger.warning(f"HSS: ULR for unknown subscriber {imsi}")
                return build_s6a_ula(
                    result_code=DIAMETER_ERROR_USER_UNKNOWN,
                    hbid=hbid,
                    eeid=eeid,
                    session_id=sess,
                )

            logger.info(f"HSS: Update Location successful for IMSI {imsi}")
            return build_s6a_ula(
                result_code=DIAMETER_SUCCESS,
                hbid=hbid,
                eeid=eeid,
                session_id=sess,
            )

        air_info = decode_s6a_air(raw)
        imsi = air_info.get("imsi")
        plmn_id = air_info.get("plmn_id") or b"\x00\xf1\x10"
        hbid = air_info.get("hop_by_hop_id", 1)
        eeid = air_info.get("end_to_end_id", 1)

        if not imsi or imsi not in self.subscribers:
            logger.warning(f"HSS: subscriber unknown or missing IMSI: {imsi}")
            return build_s6a_aia(
                imsi=imsi or "unknown",
                rand=b"\x00" * 16,
                autn=b"\x00" * 16,
                xres=b"\x00" * 8,
                kasme=b"\x00" * 32,
                result_code=DIAMETER_ERROR_USER_UNKNOWN,
                hbid=hbid,
                eeid=eeid,
            )

        rand, autn, xres, kasme = self.generate_auth_vector(imsi=imsi, plmn_id=plmn_id)
        return build_s6a_aia(
            imsi=imsi,
            rand=rand,
            autn=autn,
            xres=xres,
            kasme=kasme,
            result_code=DIAMETER_SUCCESS,
            hbid=hbid,
            eeid=eeid,
        )

    async def start(self) -> None:
        """Start listening on HSS Diameter interface."""
        if self.is_running:
            return

        self._diameter_server = await asyncio.start_server(
            self._handle_diameter_conn, host=self.ip, port=self.s6a_port
        )
        if self.s6a_port == 0 and self._diameter_server.sockets:
            self.s6a_port = self._diameter_server.sockets[0].getsockname()[1]
        self.is_running = True
        logger.info(f"HSS#{self.hss_id} started on {self.ip}:{self.s6a_port}")

    async def stop(self) -> None:
        """Gracefully stop HSS server."""
        self.is_running = False

        for t in list(self._client_tasks):
            if not t.done():
                t.cancel()
        if self._client_tasks:
            await asyncio.gather(*self._client_tasks, return_exceptions=True)
            self._client_tasks.clear()

        for w in list(self.active_connections):
            try:
                w.close()
                await asyncio.wait_for(w.wait_closed(), timeout=0.2)
            except asyncio.TimeoutError:
                logger.warning(f"HSS#{self.hss_id}: active connection wait_closed timed out")
            except Exception as e:
                logger.warning(f"HSS#{self.hss_id}: active connection close error: {e}")
        self.active_connections.clear()

        if self._diameter_server:
            self._diameter_server.close()
            try:
                await asyncio.wait_for(self._diameter_server.wait_closed(), timeout=0.5)
            except asyncio.TimeoutError:
                logger.warning(f"HSS#{self.hss_id}: diameter server wait_closed timed out")
            except Exception as e:
                logger.warning(f"HSS#{self.hss_id}: diameter server wait_closed error: {e}")
            self._diameter_server = None
        await asyncio.sleep(0.05)

        logger.info(f"HSS#{self.hss_id} stopped")

    async def _handle_diameter_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        cur_task = asyncio.current_task()
        if cur_task:
            self._client_tasks.add(cur_task)
        self.active_connections.append(writer)
        try:
            while self.is_running:
                # Read 4-byte Diameter header to determine length
                hdr_bytes = await reader.read(4)
                if not hdr_bytes or len(hdr_bytes) < 4:
                    break
                # Length is 3 bytes big-endian after version
                msg_len = int.from_bytes(hdr_bytes[1:4], "big")
                rest_len = msg_len - 4
                rest_bytes = await reader.readexactly(rest_len)
                full_pkt = hdr_bytes + rest_bytes

                resp_bytes = self.handle_diameter_message(full_pkt)

                if self.trace_callback:
                    ts = self.local_clock.now_ms() if self.local_clock else int(time.time() * 1000)
                    self.trace_callback({
                        "proto": "diameter",
                        "src": "mme",
                        "dst": f"hss{self.hss_id}",
                        "raw_hex": full_pkt.hex(),
                        "ts_sim_ms": ts,
                        "name": "Update-Location-Request" if (len(full_pkt) >= 8 and int.from_bytes(full_pkt[5:8], "big") == CMD_UPDATE_LOCATION) else "AIR",
                    })
                    self.trace_callback({
                        "proto": "diameter",
                        "src": f"hss{self.hss_id}",
                        "dst": "mme",
                        "raw_hex": resp_bytes.hex(),
                        "ts_sim_ms": ts,
                        "name": "Update-Location-Answer" if (len(full_pkt) >= 8 and int.from_bytes(full_pkt[5:8], "big") == CMD_UPDATE_LOCATION) else "AIA",
                    })

                writer.write(resp_bytes)
                await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        except Exception as e:
            logger.debug(f"HSS conn error: {e}")
        finally:
            if cur_task:
                self._client_tasks.discard(cur_task)
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.2)
            except Exception:
                pass
            if writer in self.active_connections:
                self.active_connections.remove(writer)
