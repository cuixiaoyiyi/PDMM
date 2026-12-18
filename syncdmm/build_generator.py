"""Check the December sources, compile with JDK 8 and optionally export one APK."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = HERE / "src"
REGRESSION = HERE / "regression_20261216"
BUILD = ROOT / "build/syncdmm"
JARS = ROOT / "dependencies/jars"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_sources():
    manifest = (SRC / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    sources = {}
    for line in manifest:
        expected, name = line.split("  ", 1)
        path = SRC / name
        if digest(path) != expected:
            raise ValueError(f"Source digest mismatch: {name}")
        sources[path.name] = path
    if len(sources) != 6 or set(sources.values()) != set(SRC.rglob("*.java")):
        raise ValueError("Expected exactly the six recorded Java sources")
    for name in ("Gen8.java", "ActivityOrder.java", "Kinds.java", "FragmentHosts.java"):
        if sources[name].read_bytes() != (REGRESSION / "inputs" / name).read_bytes():
            raise ValueError(f"Regression source differs: {name}")
    print("Verified six Java sources and four matching regression copies.", flush=True)
    return sources


def build_args(parser, folder):
    parser.add_argument("--jdk", type=Path, help="JDK 8 home")
    parser.add_argument("--jars", type=Path, default=JARS, help="Directory containing the pinned JARs")
    parser.add_argument("--out", type=Path, default=BUILD / folder, help="New or empty output directory")


def compile_sources(args, sources, jar_names):
    """Compile only the selected sources into an isolated class path."""
    hashes = {row["name"]: row["sha256"] for row in
              json.loads((ROOT / "dependencies/manifest.json").read_bytes())["files"]}
    jars = [args.jars.resolve() / name for name in jar_names]
    for path in jars:
        if digest(path) != hashes[path.name]:
            raise ValueError(f"Unexpected dependency: {path.name}")
    tools = args.jdk.resolve() / "bin"
    suffix = ".exe" if os.name == "nt" else ""
    javac, java = (tools / (cmd + suffix) for cmd in ("javac", "java"))
    version = subprocess.run([javac, "-version"], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, check=True).stdout
    if b"javac 1.8." not in version or not java.is_file():
        raise ValueError("Supply a JDK 8 installation with --jdk")
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise ValueError("Choose an empty directory with --out")
    classes = out / "classes"
    classes.mkdir(parents=True)
    cp = os.pathsep.join(map(str, jars))
    subprocess.run([javac, "-J-Duser.language=en", "-encoding", "UTF-8", "-cp", cp, "-d", classes, *sources],
                   check=True, cwd=out)
    print(f"Compiled into {classes}", flush=True)
    return java, str(classes) + os.pathsep + cp, out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    build_args(parser, "generator")
    parser.add_argument("--check", action="store_true", help="Verify sources only, without Java")
    parser.add_argument("--apk", type=Path)
    parser.add_argument("--platforms", type=Path, help="Android SDK platforms directory")
    parser.add_argument("--target-sdk", type=int, help="APK targetSdkVersion")
    args = parser.parse_args()
    export = any(x is not None for x in (args.apk, args.platforms, args.target_sdk))
    if args.check and export:
        parser.error("--check only verifies sources")
    if not args.check and not args.jdk:
        parser.error("supply --jdk or use --check")
    if export and not (args.apk and args.apk.is_file() and args.platforms and
                       args.platforms.is_dir() and args.target_sdk and args.target_sdk > 0):
        parser.error("provide --apk FILE, --platforms DIR and a positive --target-sdk together")
    sources = check_sources()
    if args.check:
        return
    java, cp, out = compile_sources(args, sources.values(), ["DMMPP.jar"])
    if export:
        subprocess.run([java, "-Xmx6g", "-Duser.language=en", "-Duser.country=US",
                        "-Dpdmm.dynamicPlacement=true", "-Dpdmm.runtimeApi=29",
                        f"-Dpdmm.targetSdk={args.target_sdk}", "-cp", cp, "rev8.ExportEntries",
                        args.platforms.resolve(), args.apk.resolve()], cwd=out, check=True)
        units = out / "units.tsv"
        # Match the collector's UTF-8/LF representation before compression.
        data = units.read_text(encoding="utf-8")
        rows = data.splitlines()
        order = ("AFTER_STOP" if args.target_sdk >= 28 else
                 "BEFORE_STOP" if args.target_sdk >= 11 else "BEFORE_PAUSE")
        count = sum(row.startswith("ENTRY\t") for row in rows)
        if (not rows or rows[0] != f"ORDER\t{order}" or
                rows[-1] != f"DONE\t{count}\t0"):
            raise ValueError(f"Export incomplete or validation failed. Inspect {units}")
        units.write_bytes(data.encode("utf-8"))
        print(f"{count} validated entries in {units}")


if __name__ == "__main__":
    main()
