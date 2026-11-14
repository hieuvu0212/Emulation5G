"""Thread-safe IPv4 Address Pool for SMF (Task T3.2a per TS 29.502 / TS 23.501).

Manages UE IPv4 allocation within 10.45.0.0/16.
Default first address allocated to UE is 10.45.0.2 (10.45.0.1 reserved for UPF/gateway).
"""

import ipaddress
import threading
from typing import Optional, Set


class IpPool:
    """Thread-safe IPv4 address pool for PDU Session IP allocation."""

    def __init__(
        self,
        cidr: str = "10.45.0.0/16",
        start_ip: str = "10.45.0.2",
        gateway_ip: str = "10.45.0.1",
        max_allocatable: Optional[int] = None,
        network: Optional[str] = None,
    ) -> None:
        actual_cidr = network or cidr
        self.network = ipaddress.IPv4Network(actual_cidr, strict=False)
        self.start_ip = ipaddress.IPv4Address(start_ip)
        self.gateway_ip = ipaddress.IPv4Address(gateway_ip)
        self.max_allocatable = max_allocatable

        self._lock = threading.RLock()
        self._allocated: Set[ipaddress.IPv4Address] = set()
        # Reserve gateway and network/broadcast
        self._allocated.add(self.network.network_address)
        self._allocated.add(self.network.broadcast_address)
        self._allocated.add(self.gateway_ip)

        self._next_ip = self.start_ip

    def allocate(self, supi: Optional[str] = None) -> str:
        """Allocate a unique unused IPv4 address as a string.

        Raises:
            RuntimeError: If IP pool is exhausted.
        """
        with self._lock:
            if self.max_allocatable is not None and len(self.get_active_allocations()) >= self.max_allocatable:
                raise RuntimeError(f"IP pool '{self.network}' exhausted (limit {self.max_allocatable})")

            current = self._next_ip
            initial = current

            while True:
                candidate = current
                # Advance for next time
                candidate_int = int(current) + 1
                if candidate_int >= int(self.network.broadcast_address):
                    current = self.start_ip
                else:
                    current = ipaddress.IPv4Address(candidate_int)

                if candidate not in self._allocated:
                    self._allocated.add(candidate)
                    self._next_ip = current
                    return str(candidate)

                if current == initial:
                    raise RuntimeError(f"IP pool '{self.network}' exhausted: no available IPv4 addresses")

    def release(self, ip_str: str) -> bool:
        """Release a previously allocated IPv4 address."""
        try:
            addr = ipaddress.IPv4Address(ip_str)
        except ValueError:
            return False

        with self._lock:
            if addr in (self.gateway_ip, self.network.network_address, self.network.broadcast_address):
                return False
            if addr in self._allocated:
                self._allocated.discard(addr)
                return True
            return False

    def is_allocated(self, ip_str: str) -> bool:
        """Check if an IPv4 address is currently allocated."""
        try:
            addr = ipaddress.IPv4Address(ip_str)
        except ValueError:
            return False
        with self._lock:
            return addr in self._allocated

    def get_active_allocations(self) -> Set[str]:
        """Return all active UE IPv4 address strings."""
        reserved = {self.gateway_ip, self.network.network_address, self.network.broadcast_address}
        with self._lock:
            return {str(ip) for ip in self._allocated if ip not in reserved}

    def reset(self) -> None:
        """Reset pool to initial state."""
        with self._lock:
            self._allocated.clear()
            self._allocated.add(self.network.network_address)
            self._allocated.add(self.network.broadcast_address)
            self._allocated.add(self.gateway_ip)
            self._next_ip = self.start_ip
