"""Automated Dossier Runner for Story 6 Acceptance.

Executes:
- 3 full runs of pytest
- 3 fast runs of pytest with -W error::RuntimeWarning
- Validates all generated pcapng trace files via tshark
Records start/end timestamps and returncodes.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

PYTHON_EXE = sys.executable
ROOT_DIR = Path(__file__).parent.parent
TSHARK_EXE = Path(r"D:\Tools\Wireshark\tshark.exe")


def run_cmd(cmd: list) -> dict:
    t_start = datetime.now(timezone.utc)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(ROOT_DIR), capture_output=True, text=True)
    t1 = time.time()
    t_end = datetime.now(timezone.utc)
    return {
        "cmd": " ".join(cmd),
        "start_iso": t_start.isoformat(),
        "end_iso": t_end.isoformat(),
        "elapsed_sec": round(t1 - t0, 2),
        "returncode": p.returncode,
        "stdout": p.stdout.strip(),
        "stderr": p.stderr.strip(),
    }


def main():
    results = {"full_runs": [], "fast_runs": [], "tshark_runs": []}

    print("=== STARTING STORY 6 ACCEPTANCE PROTOCOL ===")

    # 1. Three Full Pytest Runs
    for i in range(1, 4):
        print(f"\n[1/{i}] Running full pytest suite (Run {i}/3)...")
        res = run_cmd([PYTHON_EXE, "-m", "pytest", "tests/", "-q"])
        last_line = res["stdout"].splitlines()[-1] if res["stdout"] else ""
        print(f"Run {i} finished in {res['elapsed_sec']}s (RC: {res['returncode']}): {last_line}")
        results["full_runs"].append(res)
        assert res["returncode"] == 0, f"Full run {i} failed: {res['stderr']}"

    # 2. Three Fast Pytest Runs (-m "not slow" -W error::RuntimeWarning)
    for i in range(1, 4):
        print(f"\n[2/{i}] Running fast pytest suite (Run {i}/3)...")
        res = run_cmd([PYTHON_EXE, "-m", "pytest", "-m", "not slow", "-W", "error::RuntimeWarning", "-q"])
        last_line = res["stdout"].splitlines()[-1] if res["stdout"] else ""
        print(f"Fast run {i} finished in {res['elapsed_sec']}s (RC: {res['returncode']}): {last_line}")
        results["fast_runs"].append(res)
        assert res["returncode"] == 0, f"Fast run {i} failed: {res['stderr']}"

    # 3. Tshark Validation on PCAP files
    pcap_files = list(ROOT_DIR.glob("**/*.pcap*"))
    pcap_files = [p for p in pcap_files if ".venv" not in str(p) and "review" not in str(p)]

    if TSHARK_EXE.exists() and pcap_files:
        print(f"\n[3] Running tshark on {len(pcap_files)} pcap files...")
        for pcap in pcap_files:
            cmd = [str(TSHARK_EXE), "-r", str(pcap)]
            t_res = run_cmd(cmd)
            malformed = [line for line in t_res["stdout"].splitlines() if "Malformed" in line]
            t_res["malformed_count"] = len(malformed)
            t_res["pcap_name"] = pcap.name
            print(f"Tshark on {pcap.name}: {len(t_res['stdout'].splitlines())} packets, {len(malformed)} malformed")
            results["tshark_runs"].append(t_res)

    out_file = ROOT_DIR / "story6_acceptance_results.json"
    out_file.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved results to {out_file}")


if __name__ == "__main__":
    main()
