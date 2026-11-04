"""Framing protocol for TCP internal links (Task T1.2/T2.1 shared foundation).

Provides 4-byte big-endian length-prefixed framing for TCP connections (PLAN §1.5).
Supports both asyncio streams and synchronous sockets with frame size limits.
"""

import asyncio
import logging
import socket
import struct
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_MAX_FRAME_LEN = 1048576  # 1 MiB


def send_framed_sync(sock: socket.socket, data: bytes) -> None:
    """Send 4-byte big-endian length prefixed frame over a synchronous socket."""
    prefix = struct.pack(">I", len(data))
    sock.sendall(prefix + data)


def recv_framed_sync(sock: socket.socket, max_len: int = DEFAULT_MAX_FRAME_LEN) -> Optional[bytes]:
    """Receive a 4-byte length prefixed frame from a synchronous socket.
    
    Returns None if EOF reached. Raises ValueError if frame exceeds max_len.
    """
    prefix = b""
    while len(prefix) < 4:
        chunk = sock.recv(4 - len(prefix))
        if not chunk:
            return None
        prefix += chunk

    frame_len = struct.unpack(">I", prefix)[0]
    if frame_len > max_len:
        logger.warning(f"Frame length {frame_len} exceeds maximum allowed {max_len}; closing")
        raise ValueError(f"Frame length {frame_len} exceeds {max_len}")

    body = bytearray()
    while len(body) < frame_len:
        chunk = sock.recv(frame_len - len(body))
        if not chunk:
            return None
        body.extend(chunk)
    return bytes(body)


def send_frame(writer: asyncio.StreamWriter, data: bytes) -> None:
    """Send 4-byte big-endian length prefixed frame over an asyncio StreamWriter."""
    prefix = struct.pack(">I", len(data))
    writer.write(prefix + data)


async def read_frame(reader: asyncio.StreamReader, max_len: int = DEFAULT_MAX_FRAME_LEN) -> Optional[bytes]:
    """Read a 4-byte length prefixed frame from an asyncio StreamReader.
    
    Returns None if EOF reached. Raises ValueError if frame exceeds max_len.
    """
    try:
        prefix = await reader.readexactly(4)
    except (asyncio.IncompleteReadError, ConnectionResetError):
        return None

    frame_len = struct.unpack(">I", prefix)[0]
    if frame_len > max_len:
        logger.warning(f"Async frame length {frame_len} exceeds maximum allowed {max_len}")
        raise ValueError(f"Frame length {frame_len} exceeds {max_len}")

    try:
        body = await reader.readexactly(frame_len)
        return body
    except (asyncio.IncompleteReadError, ConnectionResetError):
        return None


async_read_frame = read_frame
