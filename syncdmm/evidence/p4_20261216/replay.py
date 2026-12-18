"""Replay the p4 checkpoint and binding checks using only the standard library."""
import argparse, hashlib, json, re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
def check(ok, why):
    if not ok: raise ValueError(why)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def lines(stem):
    return (HERE/(stem+".jimple")).read_text(encoding="utf-8").splitlines()
def find(code, pattern):
    matches=[(i,re.search(pattern,s)) for i,s in enumerate(code,1) if re.search(pattern,s)]
    check(len(matches)==1,"expected one match for "+pattern)
    return matches[0]

def dynamic(d):
    seq, epochs, groups, click = {}, {}, [], []
    events=d["events"]
    check(all(x["line"] < y["line"] for x,y in zip(events,events[1:])),"line order")
    for i,e in enumerate(events):
        pid=e["pid"]
        if e["event"]=="output":
            check(i>0 and events[i-1]["event"]=="F.onViewCreated" and events[i-1]["pid"]==pid,"orphan output")
            continue
        check(seq.get(pid,-1)+1==e["seq"],"missing checkpoint or PID reset")
        seq[pid]=e["seq"]
        key=(pid,e["recv"])
        if e["event"]=="F.onCreateView":
            check(key not in epochs,"overlap")
            check(i+2<len(events),"incomplete")
            f,g=events[i+1:i+3]
            check(f["event"]=="F.onViewCreated" and f["recv"]==e["recv"] and e["thread"]==f["thread"]
                  and g["event"]=="output" and e["pid"]==f["pid"]==g["pid"],"broken triple")
            check(g["line"]==f["line"]+1 and f["line"]==e["line"]+1,"nonconsecutive raw lines")
            check(f["view"].startswith("View@"),"missing view")
            epochs[key]=f["view"]
            groups.append(dict(lines=[e["line"],f["line"],g["line"]],pid=pid,receiver=e["recv"],
                               view_argument=f["view"],marker_prefix=g["marker_prefix"]))
        if e["event"]=="F.viewClick":
            click.append(dict(line=e["line"],same_view_token=e["view"]==epochs[key]))
        if e["event"]=="F.onDestroyView":
            epochs.pop(key,None)
    totals=Counter(e["event"] for e in events)
    check(len(groups)==totals["F.onViewCreated"]==totals["output"],"unpaired checkpoint")
    return dict(processes=len(seq),callback_checkpoints=sum(totals.values())-totals["output"],
                paired_triples=len(groups),marker_prefixes=sum(g["marker_prefix"] for g in groups),
                direct_return_token_comparison=None,click_proxy=click,triples=groups)

def callbacks():
    p,c=lines("onCreateView"),lines("onViewCreated")
    alloc, obj=find(p,r"(\$\w+) = new android\.widget\.Button;")
    value, src=find(p,r"(\$\w+) = staticinvoke <fbx\.p4\.T: java\.lang\.String src\(")
    store, tag=find(p,r"virtualinvoke (\$\w+)\.<android\.widget\.Button: 'void' setTag\(java\.lang\.Object\)>\((\$\w+)\);")
    ret, vr=find(p,r"return (\$\w+);")
    check(alloc < value < store < ret and tag[1]==obj[1]==vr[1] and tag[2]==src[1],"producer shape")
    arg, a=find(c,r"(\$\w+) := @parameter0: android\.view\.View;")
    read, v=find(c,r"(\$\w+) = virtualinvoke (\$\w+)\.<android\.view\.View: java\.lang\.Object getTag\(\)>\(\);")
    convert, s=find(c,r"(\$\w+) = staticinvoke <java\.lang\.String: java\.lang\.String valueOf\(java\.lang\.Object\)>\((\$\w+)\);")
    prefix, b=find(c,r'(\$\w+) = virtualinvoke (\$\w+)\..*append\(java\.lang\.String\)>\("p4 "\);')
    append, u=find(c[convert:],r"(\$\w+) = virtualinvoke (\$\w+)\..*append\(java\.lang\.String\)>\((\$\w+)\);")
    append+=convert
    finish, z=find(c[append:],r"(\$\w+) = virtualinvoke (\$\w+)\..*toString\(\)>\(\);")
    finish+=append
    output, q=find(c,r'Log: .* i\(java.lang.String,java.lang.String\)>\("FBSINK", (\$\w+)\);')
    check(arg < prefix < read < convert < append < finish < output and a[1]==v[2] and v[1]==s[2] and
          u[3]==s[1] and b[1]==u[2] and u[1]==z[2] and z[1]==q[1],"consumer shape")
    return dict(producer=dict(button=obj[1],return_local=vr[1],allocation_line=alloc,
                value_line=value,write_line=store,return_line=ret),consumer=dict(
                view_local=a[1],parameter_line=arg,read_line=read,string_line=convert,
                append_line=append,output_line=output))

def binding(name):
    code=lines(name)
    i,p=find(code,r"(\$\w+) = virtualinvoke (\$\w+)\.<fbx\.p4\.F: android.view.View onCreateView\(.*\)>\((.*)\);")
    j,c=find(code,r"virtualinvoke (\$\w+)\.<fbx\.p4\.F: 'void' onViewCreated\(.*\)>\(([^,]+), ([^)]+)\);")
    check(i<j and not any(t.strip() for t in code[i:j-1]),"intervening assignment or control")
    check(p[2]==c[1] and c[2] in (p[1],"null"),"unknown handoff")
    return dict(program=name+".jimple",producer_line=i,consumer_line=j,receiver=p[2],
                result_local=p[1],argument_zero=c[2],same_receiver=True,
                direct_handoff=p[1]==c[2],input_bundles=[p[3].split(", ")[-1],c[3]])

def replay():
    d=json.loads((HERE/"archive.json").read_bytes())
    for file,digest in d["fixture_sources"].items():
        check(sha(HERE/file)==digest,"fixture hash mismatch "+file)
    raw=dynamic(d)
    check(raw["paired_triples"]==raw["marker_prefixes"]==10,"marker count")
    result={"apk_sha256":d["apk_sha256"],"dynamic":raw,"callbacks":callbacks(),"entry":{}}
    for cfg,record in d["runs"].items():
        check(record["apk_sha256"]==d["apk_sha256"] and record["status"]=="OK"
              and record["reported_count"]==record["saved_output_bytes"]==0,"historical record")
        entry=binding("native_block" if cfg=="native" else cfg)
        check(entry["direct_handoff"]==("alias=1" in record["options"]),"unexpected alias selection")
        result["entry"][cfg]=entry
    models=d["manual_xml_sha256_setTag_getTag"]
    ids=d["manual_method_ids"]
    check(set(ids)==set(models),"incomplete method inventory")
    methods=[m for entries in ids.values() for m in entries]
    check(all(isinstance(x,str) for x in methods),"missing summary method id")
    stubs={k:all(any("Stub!" in x for x in m) and any("athrow" in x for x in m)
                   for m in value) and len(value)==2 for k,value in d["stubs"].items()}
    check("SummaryMetaData.xml" in models and len(models)==348,"unexpected summary inventory")
    msgs={tuple(x["wrapper_messages"]) for x in d["runs"].values()}
    check(len(msgs)==1,"different model logs")
    result["library"]=dict(stub_only_for_both_accessors=stubs,manual_class_files=len(models)-1,
        view_xml_present="android.view.View.xml" in models,
        manual_method_ids=len(methods),matching_method_ids=[m for m in methods if "getTag" in m or "setTag" in m],
        setter_literal_count=sum(f[1] for f in models.values()),getter_literal_count=sum(f[2] for f in models.values()),
        summary_configuration_in_bytecode=any("summariesManual" in s for s in d["wrapper_configuration"]),
        override_in_command=any(x["tw_property_supplied"] for x in d["runs"].values()),
        each_historical_log=list(next(iter(msgs))),
        runs_with_accessor_names=sum(x["tag_method_names_logged"] for x in d["runs"].values()),
        per_method_hit_or_miss=None)
    result["historical_full_failure_location"]=None
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record",action="store_true")
    args=p.parse_args()
    r=replay()
    out=HERE/"result.json"
    if args.record: out.write_bytes((json.dumps(r,indent=2,sort_keys=True)+"\n").encode())
    check(r==json.loads(out.read_bytes()),"record changed")
    print("PASS",r["dynamic"]["paired_triples"],"p4 triples,",r["dynamic"]["marker_prefixes"],"markers")
    for k,v in r["entry"].items(): print(k,v["result_local"],"->",v["argument_zero"])
    print("getTag / setTag literal counts in archived manual XML",r["library"]["getter_literal_count"],
          r["library"]["setter_literal_count"])
    print("Historical Full failure location remains undetermined.")
