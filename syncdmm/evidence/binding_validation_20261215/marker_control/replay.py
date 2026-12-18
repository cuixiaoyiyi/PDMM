"""Replay the generated Jimple with in-memory callback mocks, using Python 3.10+."""
import argparse, hashlib, json, re, shutil, subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
GENERATED = HERE.parent / "generated" / "combined"
MARK = "violet"
EXPECTED = {
    "pass": "view,same,present",
    "replace": "view,different,absent",
    "clear": "view,same,absent",
    "copy": "view,different,present",
    "null_result": "null,skipped,skipped",
    "no_producer": "formal,unobserved,absent",
    "sibling": "view,different,present",
}
def check(ok, reason):
    if not ok:
        raise AssertionError(reason)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

class View:
    def __init__(self, tag=None):
        self.tag = tag

class Replay:
    """Interpret only the statement subset present on these bounded paths."""
    def __init__(self, path, script, scenario):
        self.script, self.scenario = list(map(int,script)), scenario
        self.values, self.code, self.labels = {}, {}, {}
        self.visited, self.transitions = [], []
        self.produced, self.observations, self.previous = {}, [], None
        self.current = 0
        started = False
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
            line = line.strip()
            started |= ":= @parameter" in line
            if not started or not line or line == "}":
                continue
            if line.endswith(":"):
                self.labels[line[:-1]] = len(self.code)
                continue
            check(line.endswith(";"),line)
            self.code[len(self.code)] = (lineno,line[:-1])

    def val(self, x):
        if x == "null": return None
        if x.isdigit(): return int(x)
        if x.startswith("new "): return object()
        if x.startswith("lengthof "): return len(self.val(x[9:]))
        if " + " in x:
            a,b = x.split(" + ")
            return self.val(a) + self.val(b)
        m = re.fullmatch(r"(\w+)\[(\w+)]",x)
        if m:
            arr, index = self.val(m[1]), self.val(m[2])
            check(0 <= index < len(arr), "exhaustion")
            return arr[index]
        return self.values[x]

    def invoke(self, m):
        dest, base, name, params = m.groups()
        receiver = self.val(base)
        args = [self.val(v) for v in params.split(", ")] if params else []
        check(receiver is not None, "null receiver")
        if name == "onCreateView":
            check(dest and len(args)==3, "unexpected producer")
            created = View(MARK)
            self.produced[receiver] = created
            result = None if self.scenario=="null_result" else created
            self.values[dest] = result
            self.transitions.append([self.current, name, base, dest, "null" if result is None else "tagged"])
            if result is None:
                self.observations.append("null,skipped,skipped")
        elif name == "onViewCreated":
            check(len(args)==2 and isinstance(args[0], View), "missing or invalid view argument")
            v = args[0]
            produced = self.produced.get(receiver)
            source = "formal" if produced is None else "view"
            # Controlled deviations occur at the argument boundary. Every
            # preceding Jimple assignment, including the return, was executed.
            if self.scenario=="replace": v = View()
            if self.scenario=="clear": v.tag = None
            if self.scenario=="copy": v = View(v.tag)
            if self.scenario=="sibling" and self.previous is not None: v = self.previous
            reference = "unobserved" if produced is None else "same" if v is produced else "different"
            marker = "present" if v.tag == MARK else "absent"
            self.observations.append(",".join([source,reference,marker]))
            self.transitions.append([self.current,name,base,params.split(", ")[0],reference,marker])
            self.previous = v
        else:
            check(dest is None,"unmodeled non-void invocation")
            # All other callback bodies and constructors are opaque.

    def run(self):
        pc = 0
        for _ in range(1000):
            self.current, line = self.code[pc]
            self.visited.append(self.current)
            pc += 1
            if line == "nop": continue
            match = re.fullmatch(r"(\w+) := @parameter\d+: (.+)",line)
            if match:
                local, kind = match.groups()
                self.values[local] = (self.script if kind=="boolean[]" else [None] if kind=="android.os.Bundle[]"
                                      else View() if kind=="android.view.View" else object())
                continue
            match = re.fullmatch(r"if (\w+) (==|>=) (\w+) goto (\w+)",line)
            if match:
                lhs, op, rhs, label = match.groups()
                a,b = self.val(lhs),self.val(rhs)
                take = a == b if op=="==" else a >= b
                if take: pc=self.labels[label]
                continue
            if line.startswith("goto "):
                pc=self.labels[line[5:]]
                continue
            match = re.fullmatch(r"(?:(\w+) = )?(?:virtual|special)invoke (\w+)\.<[\w.]+: [\w.]+ ([\w<>]+)\([^)]*\)>\((.*)\)",line)
            if match:
                self.invoke(match)
                continue
            if " = " in line:
                local,rhs=line.split(" = ")
                self.values[local] = self.val(rhs)
                continue
            if line.startswith("return "):
                check(self.val(line[7:]) is not None,"path ended in a null or exhausted return")
                check(self.values["cursor_2"]==len(self.script),"unused controls")
                return
            raise ValueError(line)
        raise AssertionError("incomplete Jimple replay")

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--java", metavar="JAVA", help="Re-execute independent Java source with JDK 11+")
    ap.add_argument("--record", action="store_true", help="Record generated files, requiring --java")
    args=ap.parse_args()
    check(not args.record or args.java,"recording requires --java")
    fixture = json.loads((HERE.parent/"fixture.json").read_bytes())
    observed = ["scenario,source,reference,marker"]
    results = {}
    for scenario, expected in EXPECTED.items():
        name, script = ("mixed.jimple","1010101101") if scenario=="no_producer" else (
            ("nested.jimple","1111111101") if scenario=="sibling" else ("nested.jimple","11101101"))
        path=GENERATED/name
        check(sha(path)==fixture["generated"]["combined"][name],"fixture fingerprint changed")
        r=Replay(path,script,scenario)
        r.run()
        want = ["view,same,present",expected] if scenario=="sibling" else [expected]
        check(r.observations==want,f"{scenario}: {r.observations!r} != {want!r}")
        observed.append(scenario+","+r.observations[-1])
        results[scenario]=dict(program=name,controls=script,observations=r.observations,
            executed_lines=r.visited,view_operations=r.transitions)
    text="\n".join(observed)+"\n"
    source, saved, report=HERE/"MarkerControl.java", HERE/"independent.csv", HERE/"paths.json"
    if args.java:
        executable = shutil.which(args.java)
        check(executable, "Java executable missing. Provide the full path to a JDK 11+ launcher.")
        done=subprocess.run([executable,str(source)],cwd=HERE,check=True,capture_output=True,text=True,timeout=60)
        check(done.stdout==text,"independent Java result differs")
        if args.record: saved.write_bytes(done.stdout.encode())
    check(saved.read_text(encoding="utf-8")==text,"recorded Java result differs")
    evidence = dict(java_source_sha256=sha(source),java_output_sha256=sha(saved),replay_sha256=sha(Path(__file__)),
                    programs_sha256={name:sha(GENERATED/name) for name in ("mixed.jimple","nested.jimple")},
                    cases=results)
    if args.record:
        report.write_bytes((json.dumps(evidence,indent=2,sort_keys=True)+"\n").encode())
    check(json.loads(report.read_bytes())==evidence,"saved result or execution path differs")
    print(text,end="")
    print("PASS 7/7 complete synthetic paths matched", "live and saved" if args.java else "saved", "Java controls")
if __name__=="__main__":
    main()
