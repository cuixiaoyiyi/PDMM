"""Score raw app-only callback logs without guessing an order for missing events."""
import sys, json, hashlib
from collections import Counter
from pathlib import Path
from datetime import datetime
D=Path(__file__).resolve().parent
J=D.parents[1]
H=D.parent/'holdout_20261216'
sys.path.insert(0,str(H))
import compare
def read(p):return json.loads(p.read_bytes())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(ok,msg):
 if not ok:raise ValueError(msg)
def flags(result):
 return {k:int(result[k]['accepted']) for k in ('off','on')}
def counts(rs):
 return dict(n=len(rs),off=sum(r['off'] for r in rs),on=sum(r['on'] for r in rs),lost=sum(r['off']>r['on'] for r in rs))
if not __debug__: raise RuntimeError('run with assertions enabled')
frozen=read(D/'frozen.json')
for key,h in frozen['sources'].items():
 name=Path(key).name
 if name in ('Gen8.java','ActivityOrder.java'):
  path,=(J/'src').rglob(name)
 else:
  path=D/name
 check(digest(path)==h,name)
check(len(frozen['cases'])==len(set(frozen['cases']))==40,'cohort')
seal=read(H/'seal2.json')
for rel,h in seal['sha256'].items():
 name=Path(rel).name
 if name in ('inputs.py','graphs.py','evaluate.py'):continue  # Original build scripts.
 check(digest(H/name)==h,name)
joint=compare.indexes('XY')
single=compare.indexes('X')
reports=[];negative=[];secondary=[];individual=[];excluded=[];inputs=[];lines={}
for c in frozen['cases']:
 p=D/'recordings'/(c+'.json')
 r=read(p)
 check(r['api']==30 and r['target']==29 and r['case']==c and r['apk']==frozen['apk'],c)
 check(datetime.fromisoformat(r['start'])>max(datetime.fromisoformat(frozen['created']),datetime.fromisoformat(seal['local_utc'])),c+' timing')
 lines[c]=digest(p)
 if r['status']!='complete':
  excluded.append(c)
  continue
 raw=[x.split() for x in r['events']]
 check(all(len(e)==4 and e[0]==c for e in raw),c)
 check(raw[0][-1]=='begin' and raw[-1][-1]=='end' and sum(x[-1]=='applied' for x in raw)==1,c+' markers')
 check(len(set(e[2] for e in raw if e[1]=='A'))==1,c+' host')
 groups={k:set(e[2] for e in raw if e[1]==k) for k in 'AXY'}
 check(sum(map(len,groups.values()))==len(set(e[2] for e in raw)), c+' overlapping identities')
 def selected(markers):
  return [[role,tok,markers.get(m,m)] for case,role,tok,m in raw if role!='A' or m in markers]
 events=selected(dict(onPostResume='onPostResume',onPause='onPause'))
 inputs.append(dict(case=c,events=events))
 result=compare.score(c,events,'XY',joint)
 reports.append(dict(case=c,word=result['word'],**flags(result)))
 alt=selected(dict(afterResume='onPostResume',afterPause='onPause'))
 secondary.append(dict(case=c,**flags(compare.score(c,alt,'XY',joint)),same=alt==events))
 for role in ['X','Y']:
  if not groups[role]: continue
  sub=[['X' if k==role else k,t,m] for k,t,m in events if k in ['A',role]]
  individual.append(dict(case=c,role=role,**flags(compare.score(c,sub,'X',single))))
 for i,(k,t,m) in enumerate(events):
  if m!='onStart':continue
  pos=next((j for j in range(i+1,len(events)) if events[j]==[k,t,'onResume']),None)
  if pos is None:continue
  neg=events[:]
  neg[i],neg[pos]=neg[pos],neg[i]
  negative.append(dict(case=c,**flags(compare.score(c,neg,'XY',joint))))
  break
result=dict(primary=counts(reports),post_super=counts(secondary),projections_equal=sum(r['same'] for r in secondary),
            by_receiver=counts(individual),swaps=counts(negative),excluded=excluded,cohort={})
for key,sel in [('one',lambda k:'0' in k),('both',lambda k:'0' not in k),
 ('two_xy',lambda k:'0' not in k and k.endswith('XY')),('two_yx',lambda k:'0' not in k and k.endswith('YX'))]:
 result['cohort'][key]=counts([r for r in reports if sel(r['case'])])
result['misses']=[r['case'] for r in reports if not r['on']]
# This is post hoc. It is separate from all recorded primary scores.
def flip(word):
 return word.translate(str.maketrans("XY","YX"))
zero=Counter()
for row in reports:
 zero['original_only' if row['on'] and flip(row['word']) not in joint['on'] else
      'flipped_only' if not row['on'] and flip(row['word']) in joint['on'] else
      'both' if row['on'] else 'neither']+=1
result['posthoc_swapped_class_order']=dict(zero)
result['distinct_joint_words']=len({r['word'] for r in reports})
result['first_added_reverse']=sum(not r['on'] and r['word'].startswith('Y1C') for r in reports)
def verify(name,content):
 check((D/name).read_bytes()==content.encode('utf8'),name)
verify('projections.jsonl',''.join(json.dumps(r)+'\n' for r in inputs))
verify('summary.json',json.dumps(result,sort_keys=True,indent=2)+'\n')
verify('scores.json',json.dumps(dict(recordings=lines,primary=reports,post_super=secondary,swaps=negative,individual=individual),sort_keys=True,indent=2)+'\n')
for key in ('primary','by_receiver','swaps'):
 row=result[key]
 print(f"Device {key}: {row['n']} comparisons, off {row['off']}, on {row['on']}, lost {row['lost']}")
