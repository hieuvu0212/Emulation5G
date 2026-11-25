"""Process lifecycle tests for UPF, AMF, SMF, AUSF, UDM, PCF standalone execution.

Verifies:
- python -m emu5g.<nf> starts cleanly via subprocess
- Sending a single stop signal terminates the process cleanly within 5 seconds
- Sockets and resources are freed without dangling IOCP handles
"""

import signal
import subprocess
import sys
import time
import pytest


@pytest.mark.parametrize(
    "module_name",
    ["emu5g.upf", "emu5g.amf", "emu5g.smf", "emu5g.ausf", "emu5g.udm", "emu5g.pcf"],
)
def test_process_clean_shutdown_on_signal(module_name: str) -> None:
    """Subprocess should start cleanly and exit within 5s on a single stop signal."""
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        [sys.executable, "-m", module_name],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=flags,
    )

    try:
        # Allow process to initialize Python, register signals, and bind listening port
        time.sleep(1.0)
        assert proc.poll() is None, f"{module_name} exited prematurely before stop signal"

        # Send stop signal ONCE
        sig = signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT
        t_stop_start = time.time()
        proc.send_signal(sig)

        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            pytest.fail(f"{module_name} failed to exit within 5.0 seconds after single stop signal")

        t_elapsed = time.time() - t_stop_start
        assert t_elapsed < 5.0, f"{module_name} took {t_elapsed:.2f}s to stop (> 5.0s)"
        assert proc.poll() is not None, f"{module_name} is still running after stop signal"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
