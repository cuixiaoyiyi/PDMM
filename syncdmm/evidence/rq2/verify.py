"""Check the RQ2 release, rebuild bounded support and replay the observations."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent


def run(script):
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", str(EVIDENCE / script)],
        check=True, stdout=subprocess.PIPE, encoding="utf8"
    )
    return result.stdout


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    entries = (HERE / "SHA256SUMS").read_text(encoding="utf8").splitlines()
    for line in entries:
        expected, name = line.split("  ", 1)
        if hashlib.sha256((EVIDENCE / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch for {name}")
    print(f"RQ2 verified {len(entries)} file hashes")
    report = json.loads(run("holdout_20261216/audit.py"))
    print("Bounded support", report["replayed_support"])
    for label, row in report["case_rows"].items():
        rejected = report["rejected_mutants"][label]
        print(f"JVM {label}: {row['programs']} programs, off {row['off']}, "
              f"on {row['on']}, rejected controls {rejected}")
    print("Primary JVM misses", report["diagnostics"])
    print(run("device_20261216/evaluate_device.py"), end="")
    orders = run("rq2/check_joint_orders.py")
    print("Post hoc comparison of distinct joint orders")
    print("\n".join(orders.splitlines()[:5]))
    print("All RQ2 checks passed.")


if __name__ == "__main__":
    main()
