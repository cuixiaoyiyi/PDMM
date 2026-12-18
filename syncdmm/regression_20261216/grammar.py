"""Replay synthetic Jimple units and the archived eleven-callback activity projection."""
import argparse
from collections import Counter, deque
import csv
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def word(text):
    return tuple('A.on'+n for n in text.split())

# Hand-written reference grammar for ordinary API 29 / target 29 launches.
# It is independent of the generated Java order decision and Jimple exporter.
REFERENCE = {
    '': 'Create', 'Create':'Start', 'Start':'RestoreInstanceState PostCreate',
    'RestoreInstanceState':'PostCreate', 'PostCreate':'Resume',
    'Resume':'PostResume', 'PostResume':'Pause', 'Pause':'Resume Stop',
    'Stop':'SaveInstanceState Restart Destroy', 'SaveInstanceState':'Restart Destroy',
    'Restart':'Start', 'restartStart':'Resume', 'Destroy':''
}

def reference(events, closed):
    prev=''
    for name in events:
        if name not in word(REFERENCE[prev]):
            return False
        prev='restartStart' if prev=='Restart' else name[4:]
    return prev=='Destroy' if closed else prev not in ('','Destroy')

def parse(p):
    """Recognize only the instructions involved in our synthetic fixtures."""
    code=[]
    with p.open(encoding='utf8') as f:
        for r in csv.DictReader(f,delimiter='\t'):
            pc=int(r['pc'])
            assert pc==len(code)
            j,e,t=r['jimple'],r['callback'],int(r['target'])
            if e!='-':
                op=('ctor' if e.endswith('.<init>') else 'event',e,None)
            elif j=='nop' or ' := @parameter' in j or re.fullmatch(r'frag_\d+ = (?:null|new fixture.F)',j):
                op=('noop',None,None)
            elif re.fullmatch(r'self_\d+ = (?:null|new fixture.\w+)',j):
                op=('self',j.split()[-1],None)
            elif j.startswith('goto '):
                op=('jump',None,t)
            elif re.fullmatch(r'if preds_\d+ == null goto nop',j):
                op=('null',None,t)
            elif re.fullmatch(r'cursor_\d+ = 0',j):
                op=('zero',None,None)
            elif re.fullmatch(r'capacity_\d+ = lengthof preds_\d+',j):
                op=('length',None,None)
            elif re.fullmatch(r'if cursor_\d+ >= capacity_\d+ goto nop',j):
                op=('bound',None,t)
            elif m:=re.fullmatch(r'(\w+) = preds_\d+\[(\d+|cursor_\d+)\]',j):
                op=('read',m[1],int(m[2]) if m[2].isdigit() else None)
            elif re.fullmatch(r'(cursor_\d+) = \1 \+ 1',j):
                op=('increment',None,None)
            elif m:=re.fullmatch(r'if (\w+) == 0 goto nop',j):
                op=('test',m[1],t)
            elif j.startswith('return '):
                op=('return',j.split()[1],None)
            else:
                raise ValueError(f'unmodelled fixture instruction {j!r}')
            code.append(op)
    for pc,(op,key,t) in enumerate(code):
        if op=='read' and t is None:
            assert code[pc-1][0]=='bound' and code[pc+1][0]=='increment'
        if op in ('bound','jump','test','null'):
            assert 0<=t<len(code)
    return tuple(code)

def execute(code,bits):
    """Concrete execution on a finite choice array. Callback bodies are atomic."""
    pc=0
    values={}
    self_value='undefined'
    cursor=None
    cap=None
    events=[]
    for _ in range(20000):
        op,k,t=code[pc]
        pc+=1
        if op=='null' and bits is None: pc=t
        elif op=='zero': cursor=0
        elif op=='length': cap=len(bits)
        elif op=='bound' and cursor>=cap: pc=t
        elif op=='read':
            slot=cursor if t is None else t
            assert slot>=0 and slot<len(bits),('array bound',pc,bits)
            values[k]=bits[slot]
        elif op=='increment': cursor+=1
        elif op=='test' and values[k]=='0': pc=t
        elif op=='jump': pc=t
        elif op=='event': events.append(k)
        elif op=='self': self_value=k
        elif op=='return': return tuple(events),('null' if k=='null' else self_value)
    raise AssertionError('loop did not exit during concrete replay')

@lru_cache(maxsize=None)
def witness(code, events, closed=True):
    """Reachability over instruction index, matched events and live Boolean values.
    Original constant-index predicate reads must agree on repeat visits.
    Cursor reads consume fresh bits. Recording the shortest input for equivalent
    states is sufficient, since every finite path admits a long enough array.
    """
    queue=deque([(0,0,(),'',False)])
    seen=set()
    while queue:
        pc,i,vals,bits,made=queue.popleft()
        state=(pc,i,vals,made)
        if state in seen: continue
        seen.add(state)
        op,k,t=code[pc]; pc+=1
        v=dict(vals)
        if op=='read':
            idx=None if t is None else '#'+str(t)
            for bit in ((v[idx],) if idx in v else ('0','1')):
                new=dict(v); new[k]=bit
                if idx: new[idx]=bit
                queue.append((pc,i,tuple(sorted(new.items())),bits+bit if idx is None else bits,made))
            continue
        if op=='test':
            if v[k]=='0': pc=t
            if k.startswith('z_'): del v[k]
        elif op=='jump': pc=t
        elif op=='ctor' and k=='A.<init>':
            if made: continue
            made=True
        elif op=='event':
            if i<len(events):
                if events[i]!=k: continue
                i+=1
            elif closed: continue
        elif op=='return':
            if not made or i!=len(events) or k=='null': continue
            if not bits:
                width=1+max(int(x[1:]) for x in v if x.startswith('#'))
                bits=''.join(v.get('#'+str(n),'0') for n in range(width))
            actual,ret=execute(code,bits)
            assert ret=='fixture.A' and (actual==events if closed else actual[:len(events)]==events)
            return bits
        queue.append((pc,i,tuple(sorted(v.items())),bits,made))
    return None

def controls(graphs):
    checks=[]
    intro=word('Create Start PostCreate Resume PostResume')
    tail=word('Destroy')
    tests={'P':word('SaveInstanceState Pause Stop'),'S':word('Pause SaveInstanceState Stop'),
           'A':word('Pause Stop SaveInstanceState'),'N':word('Pause Stop')}
    # P=before pause, S=before stop, A=after stop, N=no save.
    matrix={'api29_t29':'A','api29_t28':'A','api29_t27':'S','api29_t11':'S','api29_t10':'P',
            'api27_t29':'S','api28_t28':'A','api29_t0':'PSA','api0_t27':'PS','api0_t29':'PSA',
            'api27_t0':'PS','api0_t0':'PSA','api10_t29':'P','missing':'PSA'}
    def check(key,label,events,expected):
        b=witness(graphs[key],events)
        assert (b is not None)==expected, (key,label,events,b)
        checks.append(dict(graph=key,test=label,events=events,expected=expected,accepted=b is not None,input=b))
    for key,policy in matrix.items():
        for option,suffix in tests.items():
            check(key,option,intro+suffix+tail,option in policy+'N')
        check(key,'double_save',intro+word('Pause SaveInstanceState Stop SaveInstanceState Destroy'),False)
    for key in ('api29_t29','api29_t27','api29_t10','missing'):
        check(key,'restart_without_restore',intro+word('Pause Stop Restart Start Resume PostResume Pause Stop Destroy'),True)
        check(key,'transient_pause',intro+word('Pause Resume PostResume Pause Stop Destroy'),True)
        check(key,'misplaced_postcreate',intro+word('Pause Stop Restart Start PostCreate Resume PostResume Pause Stop Destroy'),False)
        check(key,'post_stop_resume',intro+word('Pause Stop Resume PostResume Pause Stop Destroy'),False)
        check(key,'mixed_sdk_orders',intro+word('Pause Stop SaveInstanceState Restart Start Resume PostResume Pause SaveInstanceState Stop Destroy'),False)
    fi=tuple('A.onCreate F.onCreate A.onStart F.onStart A.onPostCreate A.onResume F.onResume A.onPostResume F.onPause A.onPause'.split())
    fs=tuple('F.onStop A.onStop'.split())
    fv=tuple('F.onSaveInstanceState A.onSaveInstanceState'.split())
    fd=tuple('F.onDestroyView F.onDestroy F.onDetach A.onDestroy'.split())
    for key in ('api29_t29_host','api29_t27_host'):
        check(key,'host_attached_after',fi+fs+fv+fd,key=='api29_t29_host')
        check(key,'host_attached_before',fi+fv+fs+fd,key=='api29_t27_host')
        check(key,'host_attached_no_save',fi+fs+fd,True)
        check(key,'host_detached',intro+word('Pause Stop Destroy'),True)
        check(key,'spurious_fragment_stop',intro+word('Pause')+fs+tail,False)
    assert execute(graphs['original'],'0')[1]=='undefined'
    for key in ('api29_t29','service','fragment'):
        assert execute(graphs[key],'0')==((),'null')
    assert execute(graphs['api29_t29'],None)==((),'null')
    assert execute(graphs['api29_t29'],'')==((),'null')
    return checks

