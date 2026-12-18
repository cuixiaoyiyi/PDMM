"""Rebuild bounded support and audit the synthetic JVM corpus offline."""
import collections
import csv
import hashlib
import itertools
import json
from pathlib import Path
import re

BASE=Path(__file__).resolve().parent

def read_json(p):
    return json.loads(p.read_text(encoding='utf8'))

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def check_seals():
    source=BASE.parents[1]/'src'
    for stage in (1,2):
        for rel,expected in read_json(BASE/f'seal{stage}.json')['sha256'].items():
            name=Path(rel).name
            # The archived build scripts and external JARs are not replay inputs.
            if name in {'seal.py','inputs.py','graphs.py','evaluate.py',
                        'DMMPP.jar','Androlic_DMMPP.jar'}:
                continue
            if '/holdout_20261216/' in rel:
                path=BASE/name
            else:
                path,=source.rglob(name)
            assert digest(path)==expected,name
    support=read_json(BASE/'support/manifest.json')
    assert digest(BASE/'seal2.json')==support['seal2']

def projection(events):
    names={'onActivityCreated':'C','onStart':'S','onResume':'R',
           'onPause':'P','onStop':'T','onDestroy':'D'}
    first={'X':[],'Y':[]}
    tokens=[]
    for role,obj,cb in events:
        if role=='A':
            tokens.append({'onPause':']','onPostResume':'['}[cb])
        else:
            if obj not in first[role]: first[role].append(obj)
            ident=first[role].index(obj)+1
            tokens.append(role+str(ident)+names[cb])
    return ' '.join(tokens)

def read_units(path):
    with path.open(encoding='utf8') as f:
        units=[]
        for row in csv.DictReader(f,delimiter='\t'):
            line=row['jimple']
            target=int(row['target'])
            # Parse the invocation text itself. The separate callback column is not used.
            if 'invoke ' in line:
                m=re.search(r'invoke (\w+)\.<newholdout\.([AXY]): void ([^ (]+)\(',line)
                assert m,line
                op=('invoke',*m.groups())
            elif line=='nop': op=('nop',)
            elif line.startswith('goto'): op=('goto',target)
            elif line.startswith('return'): op=('return',line.split()[1])
            elif line.startswith('if'):
                if ' == ' in line: op=('eq',line.split()[1],line.split()[3],target)
                elif ' >= ' in line: op=('ge',line.split()[1],line.split()[3],target)
                else: raise RuntimeError(line)
            elif ':=' in line:
                op=('identity',line.split()[0],line.endswith('boolean[]'))
            else:
                dest,source=line.split(' = ')
                if source.startswith('new '): op=('alloc',dest,source.split('.')[-1])
                elif source.startswith('lengthof '): op=('length',dest,source.split()[1])
                elif '[' in source:
                    arr,index=source.rstrip(']').split('[')
                    op=('read',dest,arr,index)
                elif source.endswith(' + 1'): op=('plus',dest,source.split()[0])
                else: op=('copy',dest,source)
            units.append(op)
    return units

def replay(units,bits):
    pc=0
    env={'null':None,'1':1,'0':0}
    callbacks=[]
    allocations=0
    cursor_reads=0
    for _ in range(2000):
        ins=units[pc]
        pc+=1
        k=ins[0]
        if k=='nop': continue
        if k=='invoke':
            _,var,role,callback=ins
            typ,identity=env[var]
            assert role==typ
            if callback!='<init>': callbacks.append((typ,identity,callback))
        elif k=='goto': pc=ins[1]
        elif k=='eq':
            if env[ins[1]]==env[ins[2]]: pc=ins[3]
        elif k=='ge':
            if env[ins[1]]>=env[ins[2]]: pc=ins[3]
        elif k=='identity':
            env[ins[1]]=list(map(int,bits)) if ins[2] else list(range(8))
        elif k=='alloc':
            allocations+=1
            env[ins[1]]=(ins[2],allocations)
        elif k=='length': env[ins[1]]=len(env[ins[2]])
        elif k=='read':
            _,dest,arr,index=ins
            if arr.startswith('preds_'):
                assert env[index]==cursor_reads
                cursor_reads+=1
            assert env[index]>=0
            env[dest]=env[arr][env[index]]
        elif k=='plus': env[ins[1]]=env[ins[2]]+1
        elif k=='copy': env[ins[1]]=env[ins[2]]
        elif k=='return':
            assert env[ins[1]]==('A',1) and cursor_reads==len(bits)
            return projection(callbacks)
        else: raise RuntimeError(ins)
    raise RuntimeError('witness does not terminate')

def streams(roles,mode):
    """Vary initial membership and the choices at zero to three running visits."""
    n=len(roles)
    width=n*(2 if mode=='on' else 1)
    for initial in itertools.product((0,1),repeat=n):
        for visits in range(4):
            for controls in itertools.product((0,1),repeat=width*visits):
                bits=[1,*initial,0]
                if visits==0: bits.append(0)
                for i in range(visits):
                    bits.extend([1,*controls[i*width:(i+1)*width],int(i==visits-1)])
                bits.extend([1,0,0,1])
                yield ''.join(map(str,bits))

def check_index(tag,units,table,graph):
    # Resolve equal-length ties in enumeration order, as in the original index.
    rebuilt={}
    count=0
    for bits in streams(*tag.split('_')):
        count+=1
        word=replay(units,bits)
        if word not in rebuilt or len(bits)<len(rebuilt[word]):
            rebuilt[word]=bits
    assert count==graph['inputs'] and rebuilt==table,tag

def mutants(events):
    stream=[tuple(e) for e in events]
    # Generate independently using callback names and the earliest fragment.
    yield [(r,o,'onPause' if cb=='onPostResume' else 'onPostResume') if r=='A' else (r,o,cb)
           for r,o,cb in stream]
    first=next(((r,o) for r,o,cb in stream if r!='A'),None)
    if first is None: return
    flip={'onStart':'onResume','onResume':'onStart'}
    yield [(r,o,flip.get(cb,cb)) if (r,o)==first else (r,o,cb) for r,o,cb in stream]
    yield stream+[(*first,'onPause')]
    yield [(r,o,cb) for r,o,cb in stream if not ((r,o)==first and cb=='onActivityCreated')]
    yield [(r,'fresh',cb) if (r,o)==first and cb=='onDestroy' else (r,o,cb) for r,o,cb in stream]

def audit():
    check_seals()
    summary=read_json(BASE/'results/summary.json')
    assert summary['seal2_sha256']==digest(BASE/'seal2.json')
    assert summary['index_sha256']==digest(BASE/'support/manifest.json')
    result={'verification':'Separate parser and witness interpreter. No Android or Java dependencies.',
            'replayed_support':{},'case_rows':{},'rejected_mutants':{},'diagnostics':{}}
    indexes={}
    for tag,graph in read_json(BASE/'support/manifest.json')['graphs'].items():
        p=BASE/'graphs'/(tag+'.tsv')
        q=BASE/'support'/(tag+'.json')
        assert digest(p)==graph['graph_sha256'] and digest(q)==graph['index_sha256']
        units=read_units(p)
        table=read_json(q)
        indexes[tag]=table
        assert graph['unique_words']==len(table)
        check_index(tag,units,table,graph)
        result['replayed_support'][tag]=len(table)
    for label,result_row in summary['cohorts'].items():
        source,roles=label.split('_')
        path=BASE/'results'/(label+'.jsonl')
        assert digest(path)==result_row['verdicts_sha256']
        corpus={r['case']:r for line in (BASE/(source+'.jsonl')).read_text(encoding='utf8').splitlines()
                if (r:=json.loads(line)) and (roles=='XY' or 'Y' not in r['initial']+r['commands'])}
        seen=set()
        words=set()
        matched={'off':set(),'on':set()}
        n=collections.Counter()
        for line in path.read_text(encoding='utf8').splitlines():
            row=json.loads(line)
            case=row['case']
            assert case not in seen
            seen.add(case)
            rec=corpus[case]
            word=projection(rec['events'])
            assert row['word']==word
            assert all(row[k]==rec[k] for k in ('initial','commands'))
            words.add(word)
            active=collections.Counter()
            overlap=False
            for role,obj,cb in rec['events']:
                if cb=='onActivityCreated':
                    active[role]+=1
                    overlap |= active[role]>1
                elif cb=='onDestroy':
                    active[role]-=1
            assert not any(active.values()) and overlap==row['same_role_overlap']
            for bad in mutants(rec['events']):
                invalid=projection(bad)
                assert all(invalid not in indexes[roles+'_'+mode] for mode in ('off','on'))
                n['invalid']+=1
            for m in ('off','on'):
                expected=indexes[roles+'_'+m].get(word)
                assert row[m]['accepted']==(expected is not None)
                assert row[m]['witness']==expected
                n[m]+=int(expected is not None)
                if expected is not None:
                    matched[m].add(word)
            n['added']+=int(row['on']['accepted'] and not row['off']['accepted'])
            n['lost']+=int(row['off']['accepted'] and not row['on']['accepted'])
            if label=='fifo_XY' and not row['on']['accepted']:
                init=rec['initial']
                if init in ('XX','YX'): key='initial_'+init
                elif row['same_role_overlap']: key='other_with_same_role_overlap'
                else: key='other_without_same_role_overlap'
                result['diagnostics'][key]=result['diagnostics'].get(key,0)+1
        assert seen==set(corpus) and len(seen)==result_row['programs']
        assert all(n[m]==result_row[m]['matches'] for m in ('off','on'))
        assert len(words)==result_row['unique_words']
        assert all(len(matched[m])==result_row[m]['distinct_matches'] for m in matched)
        assert all(n[k]==result_row[k] for k in ('added','lost'))
        assert len(matched['on']-matched['off'])==result_row['added_distinct']
        assert not result_row['admitted_mutants']
        assert n['invalid']==result_row['negative_controls']
        result['rejected_mutants'][label]=n['invalid']
        result['case_rows'][label]={'programs':len(seen),'off':n['off'],'on':n['on']}
    return result

if __name__=='__main__':
    if not __debug__: raise RuntimeError('run with assertions enabled')
    print(json.dumps(audit(),indent=2))
