"""Score archived marker predictions with and without wrapper-invalid records."""
import csv, json
from pathlib import Path
D = Path(__file__).resolve().parent
C = ('native','hsm','hsm_tx','hsm_tx_alias','hsm_tx_alias_mand')
A = D/'wrapper_records.csv'
def require(ok,why):
    if not ok:
        raise ValueError(why)
def read(p):
    return list(csv.DictReader(p.read_text('utf-8-sig').splitlines()))
if __name__=='__main__':
    R=read(A)
    M=read(D/'marker_cases.csv')
    labels={m['case'] for m in M}
    require(len(labels)==len(M)==36 and len(R)==180 and
        {(r['case'],r['config']) for r in R}=={(l,c) for l in labels for c in C},'unpaired labels')
    require(all(r['status'] in ('ok','invalid_output') and r['inner_status']=='OK' for r in R),'status')
    bad={r['case'] for r in R if r['status']!='ok'}
    out={'excluded':sorted(bad),'invalid':sum(r['status']!='ok' for r in R)}
    for group,cases in [('all',labels),('strict',labels-bad)]:
        out[group]={'cases':len(cases)}
        for cfg in C:
            s=[(int(m['marker_present']),int(m[cfg])) for m in M if m['case'] in cases]
            tp,fp,fn=[s.count(t) for t in [(1,1),(0,1),(1,0)]]
            out[group][cfg]=dict(tp=tp,fp=fp,fn=fn,f1=round(2*tp/(2*tp+fp+fn),3))
    require(out == json.loads((D/'wrapper_subset.json').read_bytes()), 'score mismatch')
    for label, group in [('All', out['all']), ('Complete', out['strict'])]:
        print(label, group['cases'], 'cases, Full marker F1', group['hsm_tx_alias_mand']['f1'])
