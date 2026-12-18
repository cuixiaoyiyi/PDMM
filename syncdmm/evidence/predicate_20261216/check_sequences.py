"""Audit b=0 lifecycle orders in the frozen RQ1 cohort. Python 3.9+, stdlib only.

Run python -B check_sequences.py. Reads only exports/*.tsv.gz and writes sequences.json
beside this script. No Android, JVM, project code or precomputed result is loaded.
"""
from collections import Counter
from pathlib import Path
import gzip
import hashlib
import json
import re

HERE = Path(__file__).resolve().parent
INPUT = HERE / "exports"
POLICIES = ("Shared", "Independent", "Stream")
CODES = dict(zip(("onActivityCreated", "onStart", "onResume", "onPause",
                  "onStop", "onDestroy"), "CSRPTD"))
LIFETIME = re.compile(r"CSR(?:PR)*PT(?:SR(?:PR)*PT)*D")
ALLOC = re.compile(r"((?:nestedFrag|frag)_\d+) = (null|new .*)")
CALL = re.compile(r"invoke ((?:nestedFrag|frag|self)_\d+)\.<[^:]+: \S+ (\w+)\(")
GUARD = re.compile(r"if ((?:z|attached|nestedAttached)_\d+) == 0")
INPUT_CHECK = re.compile(r"if (?:(?:preds|p)_\d+ == null|cursor_\d+ >= capacity_\d+|"
                         r"epochIndex_\d+ >= numEpochs_\d+)")
VIEWS = ("joint", "joint_visit", "joint_host", "joint_host_visit")


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def entries(data):
    header = None
    count = 0
    for row in data.decode("utf-8").splitlines():
        tag, *args = row.split("\t")
        if tag.isdigit():
            check(header and int(tag) == len(units), row)
            units.append((int(args[0]), args[1]))
            continue
        if header:
            yield header, units
            count += 1
            header = None
        if tag == "ENTRY":
            header, units = args, []
        elif tag == "DONE":
            check(int(args[0]) == count and int(args[1]) == 0, row)
        elif tag == "ORDER":
            check(args == ["AFTER_STOP"], row)
        else:
            check(tag == "SPLICED", row)
    check(tag == "DONE", "incomplete archive")


def events(units):
    """Only direct calls on the two Fragment locals or the actual host."""
    out = {}
    for i, (_, s) in enumerate(units):
        if m := ALLOC.fullmatch(s):
            out[i] = (m[1], "." if m[2] == "null" else "+")
        elif m := CALL.search(s):
            out[i] = (m[1], m[2] if m[1].startswith("self_") else CODES.get(m[2], "?"))
    return out


def decode(units, marks, fragments):
    # Check the frozen layout before using the running skip as a phase boundary.
    check("".join(marks[i][1] for i in fragments) == ".+CSRPTD.+CSR+CSRPTDPTSD",
          "unexpected template")
    lo, = [i for i, (j, s) in enumerate(units) if s.startswith("if z_")
           and fragments[4] < i < fragments[5] and fragments[-5] < j < fragments[-4]]
    hi = units[lo][0]
    # All eligible graphs have one initial attached read. Other inputs are
    # fresh at their single test. No backward edge can return at budget zero.
    attached, = [s.split()[0] for _, s in units if s.startswith("attached_") and "preds_" in s]
    code = {}
    for i, (j, s) in enumerate(units):
        if i in marks:
            code[i] = ("event", marks[i])
        elif m := GUARD.fullmatch(s):
            if m[1] != attached:
                check(units[i-2][1].startswith(m[1] + " = preds_"), s)
            code[i] = ("attached" if m[1] == attached else "fresh", j)
        elif s.startswith(attached + " = "):
            rhs = s.split()[-1]
            if rhs.startswith("preds_"):
                check(i + 3 < len(units) and units[i+3][1] == f"if {attached} == 0", s)
            else:
                check(rhs in {"0", "1"}, s)
                code[i] = ("write", int(rhs))
        elif s == "goto":
            code[i] = ("goto", j)
        elif s.startswith("return "):
            code[i] = ("return", s)
        elif s.startswith("if "):
            # Sufficient arrays, as in the original returning-path denominator.
            check(INPUT_CHECK.fullmatch(s), s)
            while units[j][1] == "nop":
                j += 1
            check(units[j][1] == "return null", s)
        else:
            check(j == -1, s)
    return code, lo, hi


def paths(code, lo, policy):
    # At a guard, value 0 jumps and 1 falls through. Explicit writes bind
    # membership under every policy, even the per-use counterfactual.
    work = [(0, None, False, None, ())]
    while work:
        i, member, spent, visit, trace = work.pop()
        while True:
            while i not in code:
                i += 1
            op, arg = code[i]
            if op == "return":
                check(arg == "return self_1", "unexpected short input")
                yield trace, visit
                break
            if op == "event":
                trace += ((i, *arg),)
            elif op == "write":
                member = arg
            elif op == "goto":
                if arg <= i:
                    break
                i = arg
                continue
            else:
                fixed = member if op == "attached" else None
                for bit in ((fixed,) if fixed is not None else (0, 1)):
                    dst = i + 1 if bit else arg
                    zero = fixed is None and bit == 0
                    if dst <= i or (policy == "Shared" and spent and zero):
                        continue
                    bind = op == "attached" and policy != "Independent"
                    work.append((dst, bit if bind else member, spent or zero,
                                 bool(bit) if i == lo else visit, trace))
                break
            i += 1


def project(trace, visit, lo, hi):
    # Number dynamic allocations by first appearance. Repeated IDs denote
    # the same receiver, even across phases. Preserve interleaving.
    current, words = {}, []
    joint, host = [[], [], []], [[], [], []]
    for pos, name, action in trace:
        phase = 0 if pos < lo else 1 if pos < hi else 2
        if name.startswith("self_"):
            host[phase].append("H." + action)
        elif action == ".":
            current.pop(name, None)
        elif action == "+":
            words.append("")
            current[name] = len(words)
        elif name not in current:
            return "violations", None
        else:
            index = current[name]
            words[index - 1] += action
            token = str(index) + action
            joint[phase].append(token)
            host[phase].append(token)
    if not words:
        return "empty", None
    if not all(LIFETIME.fullmatch(w) for w in words):
        return "violations", None
    check(visit is not None and all(w == "CSRPTD" for w in words), words)
    def key(parts):
        return " | ".join(" ".join(part) or "-" for part in parts)
    base, detailed = key(joint), key(host)
    return "complete", (base, (base, visit), detailed, (detailed, visit))


def audit_entry(app, header, units, marks, fragments):
    component, kind, validation, _ = header
    check(kind == "ACT" and validation == "OK", header)
    code, lo, hi = decode(units, marks, fragments)
    row = {"app": app, "component": component, "window_guard_and_target": [lo, hi],
           "host_sites": {str(i): event for i, (name, event) in marks.items()
                          if name.startswith("self_")}}
    tables = {}
    for policy in POLICIES:
        counts = Counter(paths=0, empty=0, complete=0, violations=0)
        tables[policy] = {v: Counter() for v in VIEWS}
        for trace, visit in paths(code, lo, policy):
            category, signature = project(trace, visit, lo, hi)
            counts["paths"] += 1
            counts[category] += 1
            if signature is not None:
                for view, value in zip(VIEWS, signature):
                    tables[policy][view][value] += 1
        row[policy] = dict(counts)
    row["orders"] = {}
    for view in VIEWS:
        sh, ind, st = (set(tables[p][view]) for p in POLICIES)
        check(sh <= st == ind, (app, component, view, ind - st, st - ind))
        row["orders"][view] = {p: len(tables[p][view]) for p in POLICIES}
    return row, tables


def main():
    rows, inputs, all_orders = [], {}, {p: {v: set() for v in VIEWS} for p in POLICIES}
    scanned, reference = 0, None
    for f in sorted(INPUT.glob("*.tsv.gz")):
        raw = f.read_bytes()
        inputs[f.name] = hashlib.sha256(raw).hexdigest()
        for header, units in entries(gzip.decompress(raw)):
            scanned += 1
            marks = events(units)
            fragments = [i for i, (name, _) in marks.items() if not name.startswith("self_")]
            if {marks[i][1] for i in fragments} != set(".+CSRPTD"):
                continue
            row, tables = audit_entry(f.name[:-7], header, units, marks, fragments)
            rows.append(row)
            joint = {k: {p: tables[p]["joint"][k] for p in POLICIES}
                     for k in sorted(tables["Stream"]["joint"])}
            if reference is None:
                reference = joint
            check(reference == joint, "per-order multiplicities vary")
            for p in POLICIES:
                for v in VIEWS:
                    all_orders[p][v].update(tables[p][v])
    apps = Counter(r["app"] for r in rows)
    check((len(inputs), scanned, len(apps), len(rows)) == (20, 447, 5, 33), "cohort")
    check(len({(r["app"], r["component"]) for r in rows}) == len(rows), "duplicate entry")
    totals = {p: {k: sum(r[p][k] for r in rows) for k in rows[0][p]} for p in POLICIES}
    check([totals[p]["complete"] for p in POLICIES] == [33, 2442, 1056], totals)
    views = {v: {p: {"entry_order_pairs": sum(r["orders"][v][p] for r in rows),
                     "global_orders": len(all_orders[p][v]),
                     "entries_by_order_count": dict(sorted(Counter(
                         r["orders"][v][p] for r in rows).items()))}
                 for p in POLICIES} for v in VIEWS}
    report = {
        "scope": "b=0, sufficient arrays, ordinary returns, complete nonempty allocations only for order sets",
        "scanned_entries": scanned, "eligible_entries": len(rows), "eligible_by_app": dict(apps),
        "denominators": totals,
        "legend": CODES,
        "projection": {
            "joint": "Parts before, inside and after the generated running window are separated by |. "
                     "A dash is empty. Number allocations from 1 per path. Retain callback order across "
                     "all receivers and equal IDs across parts. Erase local names, sites, classes and guards.",
            "joint_visit": "Additionally record whether the running body was entered or skipped.",
            "joint_host": "Additionally merge direct nonconstructor host calls (H.method) in execution "
                          "order with joint. Do not supply absent host calls. Exclude other callback objects.",
            "joint_host_visit": "Both refinements of joint.",
            "entry_order_pairs": "Sum the distinct order counts within each (app, component).",
            "global_orders": "Size of the union with entry identity removed."
        },
        "set_check": "Shared is a subset of Stream. Stream equals Independent in every view at every entry.",
        "orders": views,
        "paths_per_joint_order_at_each_entry": reference,
        "entries": rows, "input_sha256": inputs,
    }
    (HERE / "sequences.json").write_bytes((json.dumps(report, indent=2) + "\n").encode())
    print(totals)
    for v in VIEWS:
        print(v, views[v])


if __name__ == "__main__":
    main()
