"""Independent replay of FBTRACE checkpoints. Python 3.10+, standard library.
Use --logs path/to/api29x_20261008 once, or replay the packaged trace projection.
The matching algorithm never selects a host based on the token under test.
"""
from __future__ import annotations
import argparse, csv, gzip, hashlib, itertools, json, re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRACE = re.compile(r"D/FBTRACE\s*\(\s*(\d+)\):\s*(\w+) (\d+) (\w+)\.(\w+) this=(\S+)((?: a\d+=\S+)*) t=(\d+)$")
STATE = dict(onCreate="a0", onCreateView="a2", onViewCreated="a1",
             onActivityCreated="a0", onViewStateRestored="a0")
F = {"F", "G", "C"}
def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(data): return hashlib.sha256(data).hexdigest()

def token(value):
    if value in ("null", None):
        return None
    check(re.fullmatch(r"[\w$]+@[a-f0-9]+", value), f"invalid recorded token {value}")
    return value.split("@")[1]

@dataclass(frozen=True)
class Event:
    case: str
    pid: int
    generation: int
    seq: int
    line: int
    cls: str
    cb: str
    slots: dict

    def who(self): return (self.cls, self.slots["this"])
    def scope(self): return (self.case, self.pid, self.generation)
    def name(self): return self.cls + "." + self.cb

def extract(root):
    meta = json.loads((root / "completion.json").read_bytes())
    ids = sorted(meta["expected_case_ids"])
    check(meta["complete"] and sorted(meta["completed_case_ids"]) == ids and
          len(ids) == len(set(ids)) == meta["expected_count"] == 36, "incomplete archived run")
    traces, provenance = [], {}
    for case in ids:
        raw = (root / (case + ".log")).read_bytes()
        receipt = json.loads((root / "cases" / (case + ".json")).read_bytes())
        check(receipt["id"] == case and str(receipt["api"]) == "29" and
              receipt["context_sha256"] == meta["context_sha256"] and
              receipt["artifacts"]["log"]["sha256"] == sha(raw), f"{case} log integrity")
        provenance[case] = sha(raw)
        for line, s in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
            if "FBTRACE" in s:
                traces.append([case, line, s])
    return dict(source="api29x_20261008", log_sha256=provenance,
                context_sha256=meta["context_sha256"], trace_lines=traces)

def parse(data):
    streams, last = defaultdict(list), {}
    for case, line, s in data["trace_lines"]:
        match = TRACE.search(s)
        check(match, f"{case}:{line} malformed trace")
        pid, cid, seq, cls, cb, who, args, thread = match.groups()
        pid, seq = int(pid), int(seq)
        check(cid == case and cls in F | {"A", "Second"} and token(who), f"{case}:{line} invalid event")
        prev, generation, prev_thread = last.get((case, pid), (-1, 0, thread))
        if prev >= 0 and seq == 0:
            generation += 1
        else:
            check(seq == prev + 1 and thread == prev_thread, f"{case}:{line} sequence gap or thread change")
        last[case, pid] = seq, generation, thread
        slots = dict(this=who, **dict(arg.split("=") for arg in args.split()))
        e = Event(case, pid, generation, seq, line, cls, cb, slots)
        streams[e.scope()].append(e)
    check({s[0] for s in streams} == set(data["log_sha256"]), "missing case in trace projection")
    return streams

def activity_epochs(stream):
    """A.onDestroy delimits epochs. Restored F.onAttach can precede the A.onCreate checkpoint."""
    start = 0
    for i, event in enumerate(stream):
        if event.name() == "A.onDestroy":
            yield stream[start:i+1]
            start = i+1
    if start < len(stream):
        yield stream[start:]

def only(events, cb):
    found = [e for e in events if e.cb == cb]
    check(len(found) == 1, f"expected one {cb} near {events[0]}")
    return found[0]

def compare(a, sa, b, sb):
    check(a.scope() == b.scope(), "cross-process comparison")
    x, y = a.slots.get(sa), b.slots.get(sb)
    if x is None or y is None:
        return "missing"
    if x == "null" or y == "null":
        return "both_null" if x == y else "one_null"
    return "equal" if token(x) == token(y) else "unequal"

def audit(streams):
    rows, counts = [], Counter()
    for stream in streams.values():
        prior, prior_frags = None, {}
        for index, epoch in enumerate(activity_epochs(stream), 1):
            counts["host_epochs"] += 1
            a = [e for e in epoch if e.cls == "A"]
            host = only(a, "onCreate")
            check(len({e.who() for e in a}) == 1, "ambiguous host epoch")
            def pair(rule, x, sx, y, sy):
                r = compare(x, sx, y, sy)
                rows.append(dict(rule=rule, relation=r, case=x.case, pid=x.pid,
                    generation=x.generation, host_epoch=index,
                    lhs_line=x.line, lhs=x.name()+"."+sx, lhs_receiver=x.slots["this"],
                    lhs_value=x.slots.get(sx), rhs_line=y.line, rhs=y.name()+"."+sy,
                    rhs_receiver=y.slots["this"], rhs_value=y.slots.get(sy)))

            if prior:
                prev = [e for e in prior if e.cb == "onSaveInstanceState"]
                if prev and prior[-1].cb == "onDestroy" and host.who() != prior[0].who():
                    pair("A.last_save_to_next_creation", prev[-1], "a0", host, "a0")
                else:
                    counts["ineligible_A_transition"] += 1
            saves = [e for e in a if e.cb == "onSaveInstanceState"]
            for e in saves:
                pair("A.create_vs_save", host, "a0", e, "a0")
            for x,y in zip(saves, saves[1:]):
                pair("A.successive_saves", x, "a0", y, "a0")
            for e in a:
                if e.cb in {"onRestoreInstanceState", "onPostCreate"}:
                    pair("A.create_to_"+e.cb, host, "a0", e, "a0")
            clicks = [e for e in a if e.cb == "onClick"]
            for e in clicks[1:]:
                pair("A.first_vs_later_click", clicks[0], "a0", e, "a0")

            # The archived benchmark records one attach and one creation per
            # fragment receiver and host epoch. Reject ambiguous repetitions.
            groups = defaultdict(list)
            for e in epoch:
                if e.cls in F:
                    groups[e.who()].append(e)
            counts["fragment_receivers"] += len(groups)
            by_class = defaultdict(list)
            for group in groups.values():
                create = only(group,"onCreate")
                by_class[create.cls].append(group)
                for cb in ("onAttach", "onAttachContext"):
                    attach = only(group, cb)
                    pair("Host."+cb, attach, "a0", host, "this")
                    if prior:
                        pair("Host."+cb+"_vs_previous", attach, "a0", only(prior,"onCreate"), "this")
                ctx = only(group,"onAttachContext")
                after = stream[ctx.seq+1] if ctx.seq + 1 < len(stream) else None
                if after and after.name() == "A.onAttachFragment" and after in epoch:
                    pair("Host.notification_to_fragment", ctx, "this", after, "a0")
                else:
                    counts["no_adjacent_A_notification"] += 1
                pair("F.creation_vs_host", create, "a0", host, "a0")
                for e in group:
                    if e.cb == "onSaveInstanceState":
                        pair("F.create_vs_save", create, "a0", e, "a0")

                view, opened, state = None, False, []
                nview, previous_view = 0, None
                for e in group:
                    if e.cb == "onCreateView":
                        check(not opened, "overlapping view lifetimes")
                        opened, view = True, None
                        counts["view_epochs"] += 1
                        nview += 1
                        state = [create]
                    if e.cb in STATE and e.cb != "onCreate":
                        check(opened and e.cb not in {x.cb for x in state}, "ambiguous view state")
                        for earlier in state:
                            rule = ("F.first_view_input_pairs" if nview == 1 else
                                    "F.create_vs_later_view" if earlier.cb == "onCreate" else
                                    "F.later_view_internal_pairs")
                            pair(rule, earlier, STATE[earlier.cb], e, STATE[e.cb])
                        state.append(e)
                    if e.cb == "onViewCreated":
                        if previous_view:
                            pair("View.recreated",previous_view,"a0",e,"a0")
                        view, previous_view = e, e
                    if e.cb == "viewClick":
                        check(view is not None, "click without live view")
                        pair("View.created_to_click_proxy", view, "a0", e, "a0")
                        if clicks:
                            pair("View.created_vs_A_click", view, "a0", min(clicks,key=lambda c:abs(c.seq-e.seq)), "a0")
                    if e.cb == "onDestroyView":
                        view, opened = None, False
                if not any(e.cb == "onCreateView" for e in group):
                    counts["no_view_epoch"] += 1

            for cls, peers in by_class.items():
                for x,y in itertools.combinations(peers, 2):
                    # Require overlap between observed lifecycle intervals.
                    if x[-1].seq < y[0].seq or y[-1].seq < x[0].seq:
                        continue
                    pair("F.same_class_peers",only(x,"onCreate"),"a0",only(y,"onCreate"),"a0")
                    xv, yv = [[e for e in g if e.cb == "onViewCreated"] for g in (x,y)]
                    if len(xv)==len(yv)==1:
                        xend, yend = [next((e.seq for e in g if e.cb=="onDestroyView"), g[-1].seq) for g in (x,y)]
                        if max(xv[0].seq,yv[0].seq) <= min(xend,yend):
                            pair("View.same_class_peers",xv[0],"a0",yv[0],"a0")
                prev_peers = prior_frags.get(cls, [])
                previous_saves = [[e for e in g if e.cb == "onSaveInstanceState"] for g in prev_peers]
                if any(previous_saves):
                    if len(prev_peers) == len(peers) == 1:
                        pair("F.unique_class_transition_proxy",previous_saves[0][-1],"a0",only(peers[0],"onCreate"),"a0")
                    else:
                        counts["ambiguous_F_transitions_by_class"] += 1
            prior, prior_frags = a, by_class
    return rows, dict(counts)

def summary(rows, counts, streams, data):
    totals = {}
    for rule in sorted({r["rule"] for r in rows}):
        sub = [r for r in rows if r["rule"]==rule]
        values = Counter(r["relation"] for r in sub)
        totals[rule] = dict(pairs=len(sub), cases=len({r["case"] for r in sub}),
            nonnull=values["equal"] + values["unequal"],
            **{k:values[k] for k in ("equal","unequal","both_null","one_null","missing")})
    return dict(source=data["source"], log_sha256=data["log_sha256"],
                cases=len(data["log_sha256"]), process_streams=len(streams), events=len(data["trace_lines"]),
                excluded_Second_checkpoints=sum(e.cls=="Second" for s in streams.values() for e in s),
                **counts, rules=totals, direct_return_to_view=None,
                direct_return_reason="onCreateView records inputs only",
                interpretation="Correlated token pairs. identityHashCode can collide. No cross-process identity inference.",
                unit="Individual callback-slot comparisons. A transition is indexed by the destination epoch.")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--logs", type=Path)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.logs:
        data = extract(args.logs)
        blob = json.dumps(data,separators=(",",":")).encode()
        (args.out / "trace_lines.json.gz").write_bytes(gzip.compress(blob,mtime=0))
    else:
        data = json.loads(gzip.decompress((HERE / "trace_lines.json.gz").read_bytes()))
    streams = parse(data)
    rows, counts = audit(streams)
    report = summary(rows, counts, streams, data)
    with (args.out/"pairs.csv").open("w",encoding="utf-8",newline="") as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    report["pairs_sha256"] = sha((args.out/"pairs.csv").read_bytes())
    (args.out/"summary.json").write_bytes((json.dumps(report,indent=2,sort_keys=True)+"\n").encode())
    print(json.dumps({k:v for k,v in report.items() if k != "log_sha256"},indent=2))
if __name__ == "__main__":
    main()
