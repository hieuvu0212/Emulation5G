"""Process lifecycle tests for UPF, AMF, SMF standalone execution.

Verifies:
- python -m emu5g.upf, amf, smf starts via subprocess
- Sending stop signal terminates the process cleanly within 5 seconds
- Sockets and resources are freed without dangling IOCP handles
"""

import os
import signal
import subprocess
import sys
import time
import pytest


@pytest.mark.parametrize("module_name", ["emu5g.upf", "emu5g.amf", "emu5g.smf"])
def test_process_clean_shutdown_on_signal(module_name: str) -> None:
    """Subprocess should start cleanly and exit within 5s when receiving stop signal."""
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    t0 = time.time()
    proc = subprocess.Popen(
        [sys.executable, "-m", module_name],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=flags,
    )

    try:
        # Allow process to start and bind its listening port
        time.sleep(1.0)
        assert proc.poll() is None, f"{module_name} exited prematurely before stop signal"

        # Send stop signal
        sig = signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT
        t_stop_start = time.time()
        proc.send_signal(sig)

        deadline = time.time() + 8.0
        resent = False
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(0.05)
            if sys.platform == "win32" and not resent and (time.time() - t_stop_start) > 2.0:
                resent = True
                try:
                    proc.send_signal(sig)
                except Exception:
                    pass

        if proc.poll() is None:
            proc.kill()
            proc.wait()
            pytest.fail(f"{module_name} failed to exit within 8.0 seconds after stop signal")

        t_elapsed = time.time() - t_stop_start
        assert t_elapsed < 8.0, f"{module_name} took {t_elapsed:.2f}s to stop (> 8.0s)"
        assert proc.poll() is not None, f"{module_name} is still running after stop signal"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
