"""Regenerate cohort statistics from archived unit streams without loading APKs."""
from collections import Counter
from statistics import median
from pathlib import Path
import argparse
import csv
import json
import re

from stream import HERE, POLICIES, LABELS, ensure, sha, read_files, measure


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2)+"\n",encoding="utf-8",newline="\n")


def aggregate(rows):
    result = {"apps": len({r["app"] for r in rows}), "entries":len(rows),
              "static_sites":sum(r["static_sites"] for r in rows)}
    for policy in POLICIES:
        result[policy] = {field:sum(r[f"{policy}_{field}"] for r in rows) for field in LABELS}
        result[policy]["median_paths"] = median(r[f"{policy}_paths"] for r in rows)
    for key in ("paths","sites","prefix"):
        gain = [r for r in rows if r[f"Stream_{key}"]>r[f"Shared_{key}"]]
        result["Stream_gain_"+key] = {"apps":len({r["app"] for r in gain}), "entries":len(gain),
                                   "count":result["Stream"][key]-result["Shared"][key]}
    return result


def receipts(entries):
    by_app = {e.app:e.meta for e in entries}
    export = HERE/"exports"
    build = json.loads((export/"build.json").read_text(encoding="utf8"))
    ensure(build["source"]["Gen8.java"]=="22b99e387cd61da9c6cdb033da6279b13bcd4931b8f1411bfff44d2fd7bff1bc",
           "unexpected generator")
    ensure(build["source"]["ActivityOrder.java"]=="e5f9f158064727e4a76061edd37469a65b4ac7697f0730a68c075f8d894cecd6",
           "unexpected order")
    ensure(build["source"]["ExportEntries.java"]==sha((HERE.parents[1]/"src/rev8/ExportEntries.java").read_bytes()),"operator")
    records = []
    last = ""
    for label,r in sorted(by_app.items()):
        ensure(r["label"]==label and r["validation_failed"]==0 and r["exit_code"]==0, "failed export")
        ensure(r["start"]>=last, "overlapping exports")
        last = r["end"]
        expected = {"-Dpdmm.runtimeApi=29","-Dpdmm.dynamicPlacement=true",f"-Dpdmm.targetSdk={r['target_sdk']}"}
        ensure(set(r["jvm_options"]) >= expected and r["order"]=="AFTER_STOP","wrong policy")
        log = (export/(label+".diagnostics.txt")).read_bytes()
        ensure(r["log_sha256"]==sha(log),"inconsistent logs")
        records.append({**{k:r[k] for k in ("label","apk_sha256","target_sdk","order","entries","validation_failed",
                                               "start","end","rss_peak","min_available","sha256")},
                        "log_error_lines":sum(b" ERROR " in line for line in log.splitlines())})
    ensure(len(records)==20 and all(e.validation=="OK" for e in entries),"incomplete coverage")
    return records


def compare_cohorts(entries, records, old):
    archived = (old/"entries.csv").read_bytes()
    ensure(sha(archived)=="d738acaf1f8f98f1eafc4f77d1f8ad2b7502a5236f9818096d7e90022427a3a5","unexpected old rows")
    previous = {(r["apk"],r["component"],r["kind"]):r for r in csv.DictReader(archived.decode("utf8").splitlines())
                if r["back_edge_budget"]=="0"}
    ensure(previous.keys()=={(e.app,e.component,e.kind) for e in entries},"entry cohort mismatch")
    raw = (old/"apks.json").read_bytes()
    ensure(sha(raw)=="5c4c884e00dbe842d149aa8932471e13875e2f428e4364d8f0580957c83355bc", "cohort fingerprint")
    inputs = json.loads(raw)
    ensure(inputs=={r["label"]:r["apk_sha256"] for r in records},"APK mismatch")
    return previous


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path,default=HERE/"results")
    cli.add_argument("--compare",type=Path,default=HERE/"reference",help="Previous cohort fingerprints and zero-budget baseline")
    args = cli.parse_args()
    entries = list(read_files())
    ensure(len(entries)==447,"entry count")
    logs = receipts(entries)
    previous = compare_cohorts(entries,logs,args.compare) if args.compare else None
    results = {"entries":len(entries),"validated":sum(e.validation=="OK" for e in entries),
               "guard_entries":sum(bool(e.load) for e in entries),
               "sdk_apps":Counter(r["target_sdk"] for r in logs),
               "log_error_lines":sum(r["log_error_lines"] for r in logs),
               "min_available_MiB":min(r["min_available"] for r in logs)//2**20,
               "max_sampled_rss_MiB":max(r["rss_peak"] for r in logs)//2**20,
               "incomplete_exits":sum(e.incomplete for e in entries),
               "entries_with_incomplete_exit":sum(bool(e.incomplete) for e in entries),
               "slots_reused":sum(n>1 for e in entries for n in e.tests.values()),
               "attachment_writes":sum(e.writes for e in entries)}
    rows, app_rows, sites, missed = [], [], [], []
    for bound in (0,1):
        selected = []
        sensitivity = Counter()
        for e in entries:
            row = dict(app=e.app,component=e.component,kind=e.kind,bound=bound,static_sites=len(e.sites),
                       formals=e.formals,tests=sum(e.tests.values()),loads=len(e.load),reuse=sum(n>1 for n in e.tests.values()),
                       membership_writes=e.writes,six_calls=int(e.eligible))
            stats = {}
            for p in POLICIES:
                m = measure(e,p,bound)
                stats[p]=m
                for k,v in m.items():
                    row[p+"_"+k] = v.bit_count() if k in {"sites","prefix"} else v
                check_null = any(op=="null" for op, arg in e.code.values())
                if check_null:
                    alt=measure(e,p,bound,bundle=False,view=False)
                    sensitivity["entries_with_data_guard"]+=int(p=="Stream")
                    sensitivity[p+"_changed_entries"]+=int(m!=alt)
                    for k in ("paths","call_paths","sites","prefix"):
                        diff=alt[k].bit_count()-m[k].bit_count() if k in ("sites","prefix") else alt[k]-m[k]
                        sensitivity[p+"_delta_"+k]+=diff
            for low,high in (("Shared","Stream"),("Stream","Independent")):
                l,h = stats[low],stats[high]
                ensure(l["paths"]<=h["paths"] and l["call_paths"]<=h["call_paths"] and
                       l["sites"] & ~h["sites"] == l["prefix"] & ~h["prefix"] == 0,"noncontained sets")
            if previous and not bound and not e.stream:
                old = previous[e.app,e.component,e.kind]
                for policy,head in (("Shared","selector"),("Stream","indexed")):
                    ensure(row[policy+"_paths"]==int(old[head+"_traces"]) and
                           row[policy+"_sites"]==int(old[head+"_sites_covered"]), "non-Activity mismatch")
            for pos,b in e.sites.items():
                flag = 1 << b
                if stats["Shared"]["sites"]&flag:
                    continue
                target = re.search(r"invoke .*?<([^:]+): \S+ (\w+)\(",e.units[pos][1])
                item = dict(app=e.app,component=e.component,kind=e.kind,bound=bound,unit=pos,
                            owner=target[1] if target else "unknown",method=target[2] if target else "unknown",
                            shared_prefix=int(bool(stats["Shared"]["prefix"]&flag)),
                            stream_prefix=int(bool(stats["Stream"]["prefix"]&flag)))
                if stats["Stream"]["sites"]&flag:
                    sites.append(item)
                else:
                    missed.append(item)
            selected.append(row)
        rows.extend(selected)
        for app in sorted({e.app for e in entries}):
            local = [r for r in selected if r["app"]==app]
            app_rows.append({"app":app,"bound":bound,"entries":len(local),
                             **{p+"_"+k:sum(r[p+"_"+k] for r in local) for p in POLICIES for k in LABELS}})
        gain = [r for r in sites if r["bound"]==bound]
        results[str(bound)] = {
            "all":aggregate(selected),
            "by_kind":{k:aggregate([r for r in selected if r["kind"]==k]) for k in sorted({e.kind for e in entries})},
            "reuse":aggregate([r for r in selected if r["reuse"]]),
            "eligible":aggregate([r for r in selected if r["six_calls"]]),
            "gained_already_on_shared_prefix":sum(r["shared_prefix"] for r in gain),
            "gained_by_kind":Counter(r["kind"] for r in gain),
            "missed_by_Stream":Counter(r["method"] for r in missed if r["bound"]==bound),
            "null_data_sensitivity":sensitivity,
        }
    args.out.mkdir(exist_ok=True,parents=True)
    for name,data in (("collection",logs),("entries",rows),("applications",app_rows),
                      ("gain_sites",sites),("missed_sites",missed)):
        write_csv(args.out/(name+".csv"),data)
    write_json(args.out/"summary.json",results)
    print("Validated",len(entries),"entries on", len(logs),"APKs")
    for budget in ("0","1"):
        r=results[budget]
        print(budget,r["all"],r["gained_by_kind"],r["gained_already_on_shared_prefix"],
              r["missed_by_Stream"],r["null_data_sensitivity"])


if __name__=="__main__":
    main()
