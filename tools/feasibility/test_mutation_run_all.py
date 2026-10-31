#!/usr/bin/env python3
"""Emu5G - Mutation Test 1: Kiểm thử Phép thử Phá trên run_all.py.

Đổi exported_pdu("nr-rrc.bcch.bch" thành exported_pdu("lte_rrc.bcch.bch"
trong một bản sao của run_all.py và kiểm tra:
1. Script phải exit khác 0 (FAILED).
2. Phải chỉ ra chính xác Frame 1 giải mã thất bại.
"""

import os
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
ORIG_FILE = HERE / "run_all.py"
MUT_FILE = HERE / "run_all_mutated.py"

def main():
    content = ORIG_FILE.read_text(encoding="utf-8")
    mutated_content = content.replace(
        'exported_pdu("nr-rrc.bcch.bch", unhexlify(msgs[\'NR MIB\'][\'hex\']))',
        'exported_pdu("lte_rrc.bcch.bch", unhexlify(msgs[\'NR MIB\'][\'hex\']))'
    )
    MUT_FILE.write_text(mutated_content, encoding="utf-8")

    try:
        proc = subprocess.run([sys.executable, str(MUT_FILE)], capture_output=True, text=True, encoding="utf-8")
        print("Exit code của mutated script:", proc.returncode)
        print("Stdout:\n" + proc.stdout)
        print("Stderr:\n" + proc.stderr)

        assert proc.returncode != 0, f"LỖI: Script vẫn trả về exit 0 (báo xanh giả)!"
        assert "Frame 1" in proc.stderr or "Frame 1" in proc.stdout, (
            "LỖI: Script không chỉ ra chính xác Frame 1 bị lỗi!"
        )
        print("[PASS] Phép thử phá thành công: Script đã exit khác 0 và chỉ rõ Frame 1 thất bại!")
    finally:
        if MUT_FILE.exists():
            MUT_FILE.unlink()

if __name__ == "__main__":
    main()
