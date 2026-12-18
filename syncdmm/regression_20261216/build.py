"""Rebuild the synthetic fixtures with JDK 8 and compare them with the archived run."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from build_generator import build_args, check_sources, compile_sources, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    build_args(parser, "regression")
    args = parser.parse_args()
    if not args.jdk:
        parser.error("supply --jdk with the JDK 8 installation directory")

    sources = check_sources()
    archived = json.loads((HERE / "build.json").read_bytes())
    selected = []
    for name, expected in archived["inputs"].items():
        path = sources.get(name, HERE / "inputs" / name)
        if digest(path) != expected:
            raise ValueError(f"Regression input mismatch: {name}")
        if path.suffix == ".java":
            selected.append(path)
    java, cp, out = compile_sources(args, selected, ["DMMPP.jar", "Androlic_DMMPP.jar"])

    def run(fixture, directory, mode):
        cmd = [java, "-Xmx384m", "-Duser.language=en", "-Dpdmm.dynamicPlacement=true",
               "-cp", cp, "rev8." + fixture, out / directory, mode]
        result = subprocess.run(cmd, cwd=out, stdout=subprocess.PIPE, check=True, timeout=60)
        return result.stdout.decode("utf-8").splitlines()

    run("ScheduleFixture", "graphs", "revised")
    checks = run("BindingFixture", "jimple", "combined")
    if checks != archived["binding_checks"] or len(checks) != 9:
        raise ValueError(f"Binding checks differ from the archived run: {checks}")

    files = {path.relative_to(out).as_posix(): path
             for folder in ("graphs", "jimple") for path in (out / folder).iterdir()}
    if files.keys() != archived["artifacts"].keys():
        raise ValueError("Unexpected set of generated graphs or Jimple files")
    for name, path in files.items():
        reference = HERE / name
        if digest(reference) != archived["artifacts"][name]:
            raise ValueError(f"Archived file changed: {name}")
        # ScheduleFixture uses println, so compare LF and CRLF as the same line break.
        if path.read_bytes().replace(b"\r\n", b"\n") != reference.read_bytes().replace(b"\r\n", b"\n"):
            raise ValueError(f"Generated output differs: {name}")
    print(*checks, sep="\n")
    print("Matched 18 schedule graphs, four Jimple bodies and nine binding checks.")


if __name__ == "__main__":
    main()
