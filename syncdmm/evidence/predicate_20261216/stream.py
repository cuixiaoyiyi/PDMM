"""Exact bounded control projection of the archived synthetic entry statements."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import re
import hashlib
import gzip
import json

HERE = Path(__file__).resolve().parent
POLICIES = ("Shared", "Independent", "Stream")
PARTS = ("unscored", "empty", "complete", "before_new", "after_destroy", "wrong_order", "unclosed")
LABELS = ("paths", "call_paths", "sites", "prefix", *PARTS)
NULL = "return null"
NAMES = {"onActivityCreated":"C", "onStart":"S", "onResume":"R",
         "onPause":"P", "onStop":"T", "onDestroy":"D"}
ALLOWED = {"+":"C", "C":"S", "S":"R", "R":"P", "P":"TR", "T":"DS"}


def ensure(condition, detail):
    if not condition:
        raise ValueError(detail)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_files(partial=False):
    directory = HERE/"exports"
    files = sorted(directory.glob("*.tsv.gz"))
    if not partial:
        ensure(len(files)==20, "incomplete exports")
    for f in files:
        label = f.name[:-7]
        meta = json.loads((directory/(label+".json")).read_text(encoding="utf-8"))
        raw = f.read_bytes()
        data = gzip.decompress(raw)
        ensure(meta["status"]=="ok" and sha(raw)==meta["sha256"] and sha(data)==meta["uncompressed_sha256"], label)
        units = None
        count = 0
        for row in data.decode("utf-8").splitlines():
            tag, *items = row.split("\t")
            if tag == "ORDER":
                ensure(meta["order"]==items[0], "order mismatch")
            elif tag.isdigit():
                ensure(int(tag)==len(units) and len(items)==2, "bad unit")
                units.append((int(items[0]),items[1]))
            else:
                if units is not None:
                    yield Entry(label, meta, header, units)
                    count += 1
                    units = None
                if tag == "ENTRY":
                    header, units = items, []
                elif tag == "SPLICED":
                    continue
                elif tag == "DONE":
                    ensure(count==meta["entries"]==int(items[0]), "truncated export")
                else:
                    raise ValueError(row)


class Entry:
    def __init__(self, app, meta, header, units):
        self.app, self.meta, self.units = app, meta, units
        self.component, self.kind, self.validation, self.formals = header
        self.stream = self.kind=="ACT"
        self.sites, self.code, self.bits, self.objects = {}, {}, {}, {}
        self.load, self.tests, self.orders, self.data, self.epochs = {}, Counter(), [], {}, 0
        self.branch_at = {}
        self.incomplete = sum(s==NULL for _,s in units)
        self.back = sum(0<=t<=i for i,(t,_) in enumerate(units))
        self.writes = 0
        self.returns = sum(s=="return self_1" for _,s in units)
        ensure(self.returns==1 and ("self_1 = null" in [s for _,s in units]), "missing return initializer")
        for i,(target,s) in enumerate(units):
            ensure(target < len(units), "invalid target")
            if ":= @parameter" in s or s=="nop":
                continue
            if s in {"return self_1", NULL, "goto"}:
                self.code[i] = ("stop" if s=="return self_1" else "exhausted" if s==NULL else "goto",0)
                continue
            guard = re.fullmatch(r"if (\w+) == 0",s)
            if guard:
                name = guard[1]
                ensure(name in self.load, s)
                self.tests[name] += 1
                sticky = not self.stream or name.startswith("attached_")
                if not sticky:
                    ensure(self.load[name]==i-2,"unexpected distance for single-use input")
                flag = (1 << self.bits[name]) if sticky else 0
                self.code[i] = "guard", flag
                self.branch_at[i] = name
                continue
            if s.startswith("if "):
                if re.fullmatch(r"if (?:preds_\d+|p_\d+) == null|if (?:cursor_\d+ >= capacity_\d+|epochIndex_\d+ >= numEpochs_\d+)", s):
                    j=target
                    while units[j][1]=="nop":
                        j+=1
                    ensure(units[j][1]==NULL, "unexpected capacity guard")
                    # Non-null arrays with enough capacity for both horizons.
                    continue
                match = re.fullmatch(r"if ((?:activityInput|r)_\d+) == null",s)
                ensure(match, s)
                self.code[i] = "null", self.bit_data(match[1])
                continue
            m = re.fullmatch(r"((?:z|attached|nestedAttached)_\d+) = preds_\d+\[(\d+|cursor_\d+)\]",s)
            if m:
                name = m[1]
                ensure(self.stream==m[2].startswith("cursor_") and name not in self.load, s)
                if self.stream:
                    ensure(units[i-1][1].startswith("if cursor_") and
                           units[i+1][1]==f"{m[2]} = {m[2]} + 1", "stream instrumentation")
                else:
                    ensure(int(m[2])==len(self.load), "noncontiguous fixed slots")
                self.bits[name] = len(self.bits)
                self.load[name] = i
                if name.startswith("attached_"):
                    self.code[i] = "reset", 1 << self.bits[name]
                continue
            m = re.fullmatch(r"(attached_\d+) = ([01])",s)
            if m:
                self.writes += 1
                self.code[i] = "set"+m[2], 1 << self.bits[m[1]]
                continue
            m = re.fullmatch(r"((?:nestedFrag|frag)_\d+) = (null|new .*)",s)
            if m:
                self.receiver(i, m[1], "." if m[2]=="null" else "+")
                continue
            if "invoke " in s:
                if " <init>(" not in s:
                    self.sites[i] = len(self.sites)
                    self.code[i] = "site", 1 << self.sites[i]
                    m = re.search(r"invoke ((?:nestedFrag|frag)_\d+)\.<[^:]+: \S+ (\w+)\(",s)
                    if m:
                        self.receiver(i,m[1],NAMES.get(m[2],"?"))
                    if " onCreateView(" in s and s.startswith("r_"):
                        self.code[i] = "view", self.bit_data(s.split()[0])
                continue
            m = re.fullmatch(r"((?:activityInput|activityOutput|r)_\d+) = (.+)",s)
            if m:
                name, rhs = m.groups()
                dest = self.bit_data(name)
                if rhs=="null":
                    self.code[i] = "zero", dest
                elif rhs.startswith("new "):
                    self.code[i] = "nonnull", dest
                elif rhs.startswith("p_"):
                    self.code[i] = "incoming", dest
                else:
                    ensure(rhs.startswith(("r_", "activityOutput_")),s)
                    self.code[i] = "copy", (dest,self.bit_data(rhs))
                continue
            if re.fullmatch(r"(?:fragmentOutput|cb|self)_\d+ = (?:null|new .+)",s):
                continue
            if re.fullmatch(r"(?:cursor|capacity|epochIndex|numEpochs|fragmentInput)_\d+ = .+",s):
                continue
            raise ValueError(s)
        ensure(self.tests.keys()==self.load.keys(), "unused Boolean load")
        ensure(all(x.startswith("attached_") or n==1 for x,n in self.tests.items()), "unexpected reuse")
        self.eligible = set(x for _,_,x in self.orders) == set("+.CSRPTD")
        if self.eligible:
            ensure(len(self.objects)==2 and self.objects.keys() ==
                   {name for name in self.objects if name.startswith(("frag_", "nestedFrag_"))},
                   "unexpected direct-call template")
        self.collapse()

    def receiver(self,i,name,symbol):
        index = self.objects.setdefault(name,len(self.objects))
        self.orders.append((i,index,symbol))
        self.code[i] = "receiver", (index,symbol)

    def bit_data(self,name):
        return 1 << self.data.setdefault(name,len(self.data))

    def collapse(self):
        """Fold straight lines while retaining static call-site sets."""
        self.nodes = {}
        nodes = set(i for i,(op,_) in self.code.items() if op!="site" and
                    (op!="receiver" or self.eligible))
        def next_node(pos):
            mask = 0
            while pos not in nodes:
                if pos in self.sites:
                    mask |= 1 << self.sites[pos]
                pos += 1
                ensure(pos<len(self.units),"body falls off end")
            return pos,mask
        self.start = next_node(0)
        for i in sorted(nodes):
            op, arg = self.code[i]
            target = self.units[i][0]
            options = {}
            for jump in ([] if op in {"stop","exhausted"} else [1] if op=="goto" else
                         [0,1] if op in {"guard","null"} else [0]):
                j = target if jump else i+1
                dst,sites = next_node(j)
                options[jump] = dst, int(j<=i), sites
            self.nodes[i] = op, arg, options, (1<<self.sites[i]) if i in self.sites else 0


def receiver_step(state, receiver, event):
    """Track one receiver per actual local, keeping the first lifecycle violation."""
    if state[0]=="!":
        return state
    old = state[receiver]
    if event in "+.":
        if old not in ".D":
            return "!unclosed"
    elif old==".":
        return "!before_new"
    elif old=="D":
        return "!after_destroy"
    elif event not in ALLOWED[old]:
        return "!wrong_order"
    return state[:receiver]+event+state[receiver+1:]


def category(obj, allocated):
    if not obj:
        return "unscored"
    if obj.startswith("!"):
        return obj[1:]
    if not allocated:
        return "empty"
    return "complete" if set(obj)<={".","D"} else "unclosed"


def measure(entry, policy, bound, *, bundle=True, view=True):
    """Memoized exact returning-trace counts, static site sets and bounded prefix union."""
    shared = policy=="Shared"
    independent = policy=="Independent"
    initial = ".." if entry.eligible else ""
    @lru_cache(None)
    def solve(pos, budget, known, ones, spent, data, obj, allocated):
        op, arg, edges, here = entry.nodes[pos]
        if op=="exhausted":
            raise ValueError("reachable insufficient-input exit")
        if op=="stop":
            cat = category(obj, allocated)
            return (1,0,0,0,*(int(s==cat) for s in PARTS))
        if op=="reset":
            known &= ~arg
            ones &= ~arg
        elif op in ("set0","set1"):
            known |= arg
            ones = ones | arg if op=="set1" else ones & ~arg
        elif op=="receiver":
            obj = receiver_step(obj,*arg)
            allocated |= arg[1]=="+"
        elif op in ("zero","nonnull","incoming","view","copy"):
            value = op=="nonnull" or (op=="incoming" and bundle) or (op=="view" and view)
            if op=="copy":
                arg, src = arg
                value = bool(data & src)
            data = (data | arg) if value else data & ~arg
        out = [0]*len(LABELS)
        out[3] = here
        for jump,(dst,back,sites) in edges.items():
            if back>budget:
                continue
            k,v,z = known,ones,spent
            if op=="guard":
                if known & arg:
                    if jump == bool(ones & arg):
                        continue
                else:
                    if shared and jump:
                        if spent:
                            continue
                        z = True
                    if not (independent and entry.stream):
                        k |= arg
                        if not jump:
                            v |= arg
            elif op=="null" and jump==bool(data & arg):
                continue
            sub = solve(dst,budget-back,k,v,z,data,obj,allocated)
            out[0] += sub[0]
            out[1] += sub[0] if (here|sites) else sub[1]
            out[3] |= sub[3] | sites
            if sub[0]:
                out[2] |= sub[2] | sites | here
            for j in range(4,len(LABELS)):
                out[j] += sub[j]
        return tuple(out)

    root,early = entry.start
    res = list(solve(root,bound,0,0,False,0,initial,False))
    if early:
        res[3] |= early
        if res[0]:
            res[1] = res[0]
            res[2] |= early
    ensure(sum(res[4:])==res[0] and not res[2] & ~res[3],"invalid partition")
    solve.cache_clear()
    return dict(zip(LABELS,res))
