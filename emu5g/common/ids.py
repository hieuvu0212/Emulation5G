"""Thread-safe identifier allocator (Task T1.2/T2.1 shared foundation).

Provides monotonic and reusable integer ID allocation with boundaries (PLAN §1.5).
Used for RAN-UE-NGAP-ID (32-bit), AMF-UE-NGAP-ID (40-bit), C-RNTI (16-bit), TEID, SEID.
"""

import threading
from typing import Optional, Set


class IdAllocator:
    """Thread-safe identifier allocator within a configured range [start, max_val]."""

    def __init__(self, name: str, start: int = 1, max_val: int = 0xFFFFFFFF):
        self.name = name
        self.start = start
        self.max_val = max_val
        self._next = start
        self._allocated: Set[int] = set()
        self._lock = threading.Lock()

    def allocate(self) -> int:
        """Allocate a unique unused identifier."""
        with self._lock:
            initial_next = self._next
            while True:
                candidate = self._next
                self._next += 1
                if self._next > self.max_val:
                    self._next = self.start

                if candidate not in self._allocated:
                    self._allocated.add(candidate)
                    return candidate

                if self._next == initial_next:
                    raise RuntimeError(f"IdAllocator '{self.name}': range [{self.start}, {self.max_val}] exhausted")

    def release(self, id_val: int) -> None:
        """Release a previously allocated identifier."""
        with self._lock:
            self._allocated.discard(id_val)

    def is_allocated(self, id_val: int) -> bool:
        """Check if an identifier is currently in use."""
        with self._lock:
            return id_val in self._allocated

    def reset(self) -> None:
        """Clear all allocations and reset counter to start."""
        with self._lock:
            self._allocated.clear()
            self._next = self.start
