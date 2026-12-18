"""Compare already projected host intervals to the frozen Jimple support."""
import argparse,hashlib,json
from pathlib import Path

HERE=Path(__file__).resolve().parent
ORDER=dict(onActivityCreated='C',onStart='S',onResume='R',onPause='P',onStop='T',onDestroy='D')
HOST=dict(onPostResume='[',onPause=']')

def canonical(events,roles):
    ids={r:{} for r in 'A'+roles}
    tokens=[]
    for role,obj,method in events:
        if role not in ids: raise ValueError('role outside declared template '+str(role))
        if not isinstance(obj,(str,int)) or obj=='': raise ValueError('receiver must be a nonempty string or integer')
        idx=ids[role].setdefault(obj,len(ids[role])+1)
        if role=='A':
            if idx!=1: raise ValueError('multiple host identities in one interval')
            tokens.append(HOST[method])
        else:
            tokens.append(role+str(idx)+ORDER[method])
    return ' '.join(tokens)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def indexes(roles):
    manifest=json.loads((HERE/'support/manifest.json').read_text(encoding='utf8'))
    assert manifest['seal2']==digest(HERE/'seal2.json')
    tables={}
    for mode in ('off','on'):
        tag=roles+'_'+mode
        path=HERE/'support'/(tag+'.json')
        assert digest(path)==manifest['graphs'][tag]['index_sha256']
        assert digest(HERE/'graphs'/(tag+'.tsv'))==manifest['graphs'][tag]['graph_sha256']
        tables[mode]=json.loads(path.read_text(encoding='utf8'))
    return tables

def score(case,events,roles,tables):
    word=canonical(events,roles)
    result={'case':case,'word':word}
    for mode,table in tables.items():
        result[mode]=dict(accepted=word in table,witness=table.get(word))
    return result

def compare(src,roles):
    tables=indexes(roles)
    results=[]
    for ln,line in enumerate(src.read_text(encoding='utf-8-sig').splitlines(),1):
        if not line.strip(): continue
        rec=json.loads(line)
        try: results.append(score(rec['case'],rec['events'],roles,tables))
        except (KeyError,ValueError,TypeError) as e: raise ValueError('invalid projection on line '+str(ln)) from e
    if not results: raise ValueError('empty input')
    return dict(input_sha256=digest(src),support_sha256=digest(HERE/'support/manifest.json'),
                roles=roles,maximum_running_visits=3,intervals=len(results),
                matches={m:sum(r[m]['accepted'] for r in results) for m in ('off','on')},
                results=results)

if __name__=='__main__':
    if not __debug__: raise RuntimeError('run with assertions enabled')
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('input',type=Path)
    cli.add_argument('--roles',choices=['X','XY'],default='XY')
    cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args()
    result=compare(args.input,args.roles)
    if args.input.resolve()==args.output.resolve(): raise ValueError('refuse to overwrite input')
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8',newline='\n')
    print('roles',args.roles,'intervals',result['intervals'],'matches',result['matches'])
