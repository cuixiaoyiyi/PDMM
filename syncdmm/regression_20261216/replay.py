"""Offline Activity and control regression. No JVM or application required."""
import json, sys
from collections import Counter
from pathlib import Path
sys.dont_write_bytecode=True
from grammar import parse, reference, witness, execute, controls, digest

D=Path(__file__).resolve().parent
I=D/'inputs'
GEN='22b99e387cd61da9c6cdb033da6279b13bcd4931b8f1411bfff44d2fd7bff1bc'
def verify():
    if not __debug__: raise RuntimeError("Assertions must be enabled.")
    build=json.loads((D/'build.json').read_bytes())
    archive=json.loads((D/'provenance.json').read_bytes())
    # The original receipts identify the scripts used at collection time.
    # The portable wrappers have their own digests. Preserve the frozen receipts.
    release=json.loads((D/'portable.json').read_bytes())
    for name in ('build.py','replay.py','build.json','summary.json','../build_generator.py'):
        assert digest(D/name)==release[name],name
    summary=json.loads((D/'summary.json').read_bytes())
    summary['replay_sha256']=release['replay.py']
    assert digest(I/'Gen8.java')==GEN and build['dynamicPlacement'] is True
    assert len(build['binding_checks'])==9 and all(t.startswith('PASS ') for t in build['binding_checks'])
    for name,h in build['inputs'].items(): assert digest(I/name)==h,name
    graphs={}
    same=[]
    for name,h in build['artifacts'].items():
        p=D/name
        assert digest(p)==h,name
        if p.suffix=='.tsv':
            graphs[p.stem]=parse(p)
            if archive['comparison_graph_sha256'][p.name]==h: same.append(p.name)
    assert len(graphs)==18 and 'api29_t29.tsv' in same
    graphs['original']=parse(I/'original.tsv')
    assert digest(I/'original.tsv')==archive['comparison_graph_sha256']['original.tsv']
    checks=controls(graphs)
    counts=Counter()
    samples=[]
    cases=set()
    active=graphs['api29_t29']
    for line in (I/'androidx.jsonl').read_text(encoding='utf8').splitlines():
        r=json.loads(line)
        assert r['variant']=='androidx'
        cases.add(r['case'])
        e=tuple(r['events'])
        closed=e[-1]=='A.onDestroy'
        mode='closed' if closed else 'prefix'
        counts[mode]+=1
        counts['checkpoints']+=len(e)
        assert reference(e,closed)
        bits=witness(active,e,closed)
        assert bits is not None
        trace,ret=execute(active,bits)
        assert ret=='fixture.A' and (trace==e if closed else trace[:len(e)]==e)
        counts[mode+'_accepted']+=1
        if closed:
            for cut in range(len(bits)):
                assert execute(active,bits[:cut])[1]=='null'
                counts['truncated_array_null']+=1
        rejected=[]
        for n,event in enumerate(e):
            if event!='A.onSaveInstanceState': continue
            assert n>0 and e[n-1]=='A.onStop'
            swap=e[:n-1]+(event,e[n-1])+e[n+1:]
            assert not reference(swap,closed)
            assert witness(active,swap,closed) is None
            rejected.append([r['line_numbers'][n-1],r['line_numbers'][n]])
            counts['reversed_rejected']+=1
        samples.append({k:r[k] for k in ('case','pid','generation','receiver','cycle')} |
                    dict(mode=mode,bits=bits,completed=list(trace),rejected_swaps_at_original_lines=rejected))
    assert len(cases)==36 and counts['closed']==107 and counts['prefix']==37 and counts['reversed_rejected']==144
    assert len(checks)==100
    result=dict(generator=GEN,dynamicPlacement=True,activity_graph_sha256=digest(D/'graphs/api29_t29.tsv'),
        cases=len(cases),androidx=dict(counts),synthetic_accepted=sum(c['accepted'] for c in checks),
        synthetic_rejected=sum(not c['accepted'] for c in checks),
        matching_combined_graphs=len(same),revised_graphs=len(graphs)-1,
        saved_binding_checks=len(build['binding_checks']),scope="11 Activity checkpoints, HSM PERARG, all overrides, no hosted Fragment on primary projection",
        replay_sha256=digest(Path(__file__)),grammar_sha256=digest(D/'grammar.py'),
        build_sha256=digest(D/'build.json'),provenance_sha256=digest(D/'provenance.json'))
    for name,rows in [('witnesses',samples),('controls',checks)]:
        path=D/(name+'.jsonl')
        encoded=''.join(json.dumps(row,separators=(',',':'))+'\n' for row in rows).encode()
        assert path.read_bytes()==encoded,name
    assert result==summary
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    verify()
