"""Verify archived SyncDMM runs offline using Python 3.11+ and its standard library."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "evidence"


def run(script, *args, quiet=False):
    script = Path(script).resolve()
    cmd = [sys.executable, "-B", "-X", "utf8", str(script), *args]
    result = subprocess.run(cmd, cwd=script.parent, stdout=subprocess.PIPE if quiet else None)
    if result.returncode:
        if quiet:
            sys.stderr.buffer.write(result.stdout)
        raise SystemExit(f"{script.name} failed ({result.returncode})")


def check_paths():
    # Work from the frozen units only. Never allow old result rows to fill a gap.
    frozen = DATA / "predicate_20261216"
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        work = scratch / "evidence" / frozen.name
        shutil.copytree(ROOT / "src", scratch / "src")
        shutil.copytree(frozen, work, ignore=shutil.ignore_patterns(
            "results", "sequences.json", "__pycache__"))
        for command in ["analyze.py", "replay.py", "check_sequences.py"]:
            run(work / command, quiet=True)
        run(work / "test_stream.py")
        expected = {p.name for p in (frozen / "results").iterdir() if p.is_file()}
        actual = {p.name for p in (work / "results").iterdir() if p.is_file()}
        if expected != actual or len(actual) != 9:
            raise ValueError("Unexpected RQ1 output inventory")
        for rel in [Path("results") / n for n in expected] + [Path("sequences.json")]:
            old, new = (frozen / rel).read_bytes(), (work / rel).read_bytes()
            same = json.loads(old) == json.loads(new) if rel.suffix == ".json" else old == new
            if not same:
                raise ValueError(f"Different RQ1 results for {rel}")
        totals = json.loads((work / "results/summary.json").read_bytes())["0"]
        print("Forward paths by policy", {k: totals["all"][k]["paths"]
                                           for k in ("Shared", "Independent", "Stream")})
        print("RQ1 verified nine result files and the post hoc order comparison.")


def main():
    if not __debug__ or sys.version_info < (3, 11):
        raise SystemExit("Use Python 3.11 or later with assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["generator", "paths", "orders", "binding", "cost", "adapter"])
    part = parser.parse_args().only
    if part in (None, "generator"):
        run(ROOT / "build_generator.py", "--check")
        run(ROOT / "regression_20261216/replay.py")
    if part in (None, "paths"):
        check_paths()
    if part in (None, "orders"):
        run(DATA / "rq2/verify.py")
    if part in (None, "binding"):
        run(DATA / "binding_validation_20261215/test_audit.py")
        run(DATA / "binding_validation_20261215/marker_control/replay.py")
        run(DATA / "view_control_20261216/replay.py")
    if part in (None, "cost"):
        run(DATA / "revision_20261216/verify.py")
    if part in (None, "adapter"):
        print("Earlier FlowDroid adapter", flush=True)
        run(DATA / "p4_20261216/replay.py")
        run(DATA / "p4_20261216/receipt_subset.py")
    print("Passed:", part or "all offline checks")


if __name__ == "__main__":
    main()
