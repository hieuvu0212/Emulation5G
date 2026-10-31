#!/usr/bin/env python3
"""Script kiểm thử phá (Mutation Test 2) cho coverage_lint.py.

Đổi một dòng COVERAGE sang dissector không hợp lệ 'lte_rrc.ul.dcch'.
Kỳ vọng: coverage_lint.py bắt buộc phải phát hiện lỗi và exit code == 1.
"""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COVERAGE_SRC = REPO_ROOT / "COVERAGE.md"
MUTATED_FILE = REPO_ROOT / "tools" / "coverage_mutated.md"

def main():
    content = COVERAGE_SRC.read_text(encoding="utf-8")
    
    # Đổi dissector hợp lệ 'lte-rrc.ul.dcch' thành 'lte_rrc.ul.dcch'
    assert "`lte-rrc.ul.dcch`" in content, "Không tìm thấy `lte-rrc.ul.dcch` trong COVERAGE.md"
    mutated_content = content.replace("`lte-rrc.ul.dcch`", "`lte_rrc.ul.dcch`", 1)
    
    MUTATED_FILE.write_text(mutated_content, encoding="utf-8")
    
    try:
        cmd = [sys.executable, str(REPO_ROOT / "tools" / "coverage_lint.py"), str(MUTATED_FILE)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        
        print("Exit code của coverage_lint trên file đột biến:", proc.returncode)
        print("Stdout:\n" + proc.stdout)
        if proc.stderr:
            print("Stderr:\n" + proc.stderr)
            
        assert proc.returncode == 1, f"Kỳ vọng exit code == 1 nhưng nhận được {proc.returncode}"
        assert "lte_rrc.ul.dcch" in proc.stdout, "Lỗi không chỉ ra dissector lte_rrc.ul.dcch"
        print("[PASS] Phép thử phá 2 thành công: coverage_lint.py đã exit 1 và chỉ rõ tên dissector sai!")
    finally:
        if MUTATED_FILE.exists():
            MUTATED_FILE.unlink()

if __name__ == "__main__":
    main()
