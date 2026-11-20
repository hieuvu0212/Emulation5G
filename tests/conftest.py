import sys
from pathlib import Path

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Ensure project root is in sys.path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

# Workaround for Python Windows bug (CPython #104536):
# IocpProactor.close hangs indefinitely when sockets are closed with pending/finished overlapped I/O.
if sys.platform == "win32":
    try:
        import asyncio.windows_events
        _orig_iocp_close = asyncio.windows_events.IocpProactor.close

        def _safe_iocp_close(self):
            for k, v in list(self._cache.items()):
                fut, ov, obj, callback = v
                if fut.done() or (hasattr(obj, "fileno") and obj.fileno() == -1):
                    self._cache.pop(k, None)
            _orig_iocp_close(self)

        asyncio.windows_events.IocpProactor.close = _safe_iocp_close
    except Exception:
        pass
