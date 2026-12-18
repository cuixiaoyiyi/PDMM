"""Explicit forward execution with array positions and exact unit witnesses."""
from collections import Counter
import csv
import json
from pathlib import Path
import re

from stream import HERE, POLICIES, ensure, measure, read_files

CODES = {k:v for k,v in zip(("onActivityCreated","onStart","onResume","onPause","onStop","onDestroy"),"CSRPTD")}
PATTERN = re.compile(r"CSR(?:PR)*PT(?:SR(?:PR)*PT)*D")


def operations(entry):
    # Statement-by-statement decoding, independent of the dynamic program's bit masks.
    rows = []
    for i,(target,s) in enumerate(entry.units):
        if s=="goto":
            op="goto",target
        elif s.startswith("return "):
            op="end",s.split()[1]
        elif s.startswith("if "):
            cond = s.split()
            op=("guard" if cond[3]=="0" else "null" if cond[3]=="null" else "capacity",
                (cond[1], target))
        elif " = preds_" in s:
            x,y=s.split(" = ")
            op="read",(x,y[y.index("[")+1:-1])
        elif s.startswith("attached_"):
            x,y=s.split(" = ")
            op="update",(x,int(y))
        elif s.startswith(("activityInput_","activityOutput_","r_")) and "invoke " not in s:
            op="assign",s.split(" = ")
        elif "invoke " in s and " <init>(" not in s:
            match = re.search(r"invoke ((?:nestedFrag|frag)_\d+)\.<.*?: \S+ (\w+)\(",s)
            event=(match[1], CODES.get(match[2],"?")) if match and entry.eligible else None
            out=s.split(" = ")[0] if " = " in s and " onCreateView(" in s else None
            op="call",(event,out)
        elif entry.eligible and s.startswith(("frag_","nestedFrag_")):
            op="receiver",(s.split()[0], "." if s.endswith("null") else "+")
        else:
            op="linear",None
        rows.append(op)
    return rows


def run(entry, policy, bound, capacity=None, empty_epochs=False):
    """Array values bind at a read, except in the per-use counterfactual."""
    work = [(0,0,{},(),0,(),(),0)]
    ops = operations(entry)
    while work:
        i, cursor, env, bits, sites, trace, history, back = work.pop()
        while True:
            op, x = ops[i]
            nxt = i+1
            if op=="end":
                yield ("incomplete" if x=="null" else "return",sites,bits,trace,history)
                break
            if op=="goto":
                nxt=x
            elif op=="null":
                name,target=x
                if not env.get(name,1):
                    nxt=target
            elif op=="capacity":
                name,target=x
                if (name.startswith("cursor_") and capacity is not None and cursor>=capacity) or (
                        empty_epochs and name.startswith("epochIndex_")):
                    nxt=target
            elif op=="assign":
                dest,rhs=x
                env[dest]=0 if rhs=="null" else env.get(rhs,1)
            elif op=="call":
                marker,dest=x
                sites |= 1 << entry.sites[i]
                if dest:
                    env[dest]=1
                if marker:
                    history+=((i,*marker),)
            elif op=="receiver":
                history+=((i,*x),)
            elif op=="update":
                name,value=x
                env[name]=value
            elif op=="read":
                name,index=x
                idx = cursor if index.startswith("cursor_") else int(index)
                cursor+=int(index.startswith("cursor_"))
                if idx<len(bits):
                    env[name]=bits[idx]
                elif policy=="Independent" and entry.stream and name.startswith("attached_"):
                    env[name]=None
                    bits+=("?",)
                else:
                    if policy!="Shared" or 0 not in bits:
                        work.append((nxt,cursor,{**env,name:0},bits+(0,),sites,trace,history,back))
                    env[name]=1
                    bits+=(1,)
            elif op=="guard":
                name,target=x
                val=env[name]
                if val is None:
                    ensure(target>i,"unexpected backward membership test")
                    work.append((target,cursor,env.copy(),bits,sites,trace+((i,0),),history,back))
                    val=1
                trace+=((i,val),)
                if val==0:
                    nxt=target
            if nxt<=i:
                back+=1
                if back>bound:
                    yield "cut",sites,bits,trace,history
                    break
            i=nxt


def inspect(history, lo, hi):
    # A valid projected trace may include several allocations on one local.
    # Inspect each allocation's own callback sequence, using no guard labels.
    groups=[]
    current={}
    for pos,local,action in history:
        if action==".":
            current.pop(local,None)
        elif action=="+":
            groups.append([])
            current[local]=groups[-1]
        elif local not in current:
            return "invalid",()
        else:
            current[local].append((pos,action))
    if not groups:
        return "empty",()
    if not all(PATTERN.fullmatch("".join(v for _,v in g)) for g in groups):
        return "invalid",()
    placements=[]
    for g in groups:
        if len(g)==6:
            first,last = lo<g[0][0]<hi,lo<g[-1][0]<hi
            placements.append(("spanning","late","early","inside")[int(first)+2*int(last)])
    return "complete",tuple(placements)


def bounds(e):
    # The ordinary running skip encloses both the removal and nested lifetime.
    c=[i for i,(j,s) in enumerate(e.units) if s.startswith("if z_") and
       i<e.orders[5][0] and j>e.orders[-5][0]]
    i=max(c)
    j=e.units[i][0]
    ensure(e.orders[4][0]<i<e.orders[5][0] and e.orders[-5][0]<j<e.orders[-4][0],"bad running bounds")
    return i,j


def main():
    report=Counter()
    patterns={}
    outcomes=[]
    exemplars={}
    for e in read_files():
        if e.stream:
            result,=list(run(e,"Stream",0,capacity=0))
            ensure(result[0]=="incomplete" and result[1]==0,"zero-capacity result")
            report["zero_capacity_exits"]+=1
        if not e.stream and e.incomplete:
            ensure(any(k=="incomplete" for k,*_ in run(e,"Stream",0,empty_epochs=True)),"epoch shortage")
            report["non_activity_empty_epoch_checks"]+=1
        window=bounds(e) if e.eligible else (0,0)
        for policy in POLICIES:
            for bound in (0,1):
                if (policy=="Independent" and (not e.eligible or bound)) or (
                        policy=="Stream" and bound and not e.eligible):
                    continue
                n=calls=sites=prefix=0
                counts=Counter()
                places=set()
                for status,hits,bits,trace,history in run(e,policy,bound):
                    ensure(status!="incomplete","unexpected short input")
                    prefix |= hits
                    if status!="return":
                        continue
                    n+=1
                    sites |= hits
                    calls+=int(bool(hits))
                    if e.eligible:
                        category,found=inspect(history,*window)
                        counts[category]+=1
                        if not bound:
                            places.update(found)
                            for key in found or (category,):
                                label=policy+"_"+key
                                if label not in exemplars:
                                    exemplars[label]={"app":e.app,"component":e.component,"policy":policy,
                                        "inputs":bits,"unit_value":trace,"unit_local_event":history,
                                        "window_skip_unit_and_target":window,"placements":found}
                expected=measure(e,policy,bound)
                ensure((n,calls,sites,prefix)==tuple(expected[k] for k in ("paths","call_paths","sites","prefix")),
                       (e.app,e.component,policy,bound,n,expected["paths"]))
                if e.eligible:
                    ensure(counts["complete"]==expected["complete"] and counts["empty"]==expected["empty"],
                           (e.app,e.component,policy,counts))
                    if not bound:
                        ensure(patterns.setdefault(policy,sorted(places))==sorted(places),"different patterns")
                        outcomes.append(dict(app=e.app,component=e.component,policy=policy,
                                             placements=" ".join(sorted(places)),paths=n,
                                             complete=counts["complete"],empty=counts["empty"],
                                             violations=counts["invalid"]))
                report[policy+f"_entries_b{bound}"]+=1
                report[policy+f"_paths_b{bound}"]+=n
    folder=HERE/"results"
    folder.mkdir(exist_ok=True)
    with (folder/"placements.csv").open("w",encoding="utf-8",newline="") as f:
        out=csv.DictWriter(f,list(outcomes[0]),lineterminator="\n")
        out.writeheader()
        out.writerows(outcomes)
    for name,value in (("replay",{"cross_checks":report,"placements":patterns}),("witnesses",exemplars)):
        (folder/(name+".json")).write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(report,patterns)


if __name__=="__main__":
    main()
