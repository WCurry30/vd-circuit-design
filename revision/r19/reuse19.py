"""Inspect the last payload for every incompatible helper call, with no edits or scoring."""
from run19 import ROOT,OUT,sys,read
from r4_paired import parse
from r9_summary import write
import sqlite3,json,collections
base=ROOT/sys.argv[1];c=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
rows=[];summary=[]
for r in c.execute("select trial_id,model,evidence,generation,raw,effective from trials where arm='reuse'"):
    d=OUT/r['evidence'];n=r['generation'];info=dict(trial_id=r['trial_id'],model=r['model'],generations=n,effective=r['effective'])
    selected=read(d/'selection.json') if (d/'selection.json').is_file() else []
    status='accepted' if r['raw'] else ('cell selection failed' if n==0 else 'other failure')
    extra=0;ns=0;wrong=0
    if n and not r['raw']:
        h=read(d/'history.json')[-1];msg=h.get('feedback') or ''
        if 'Use an available helper with its exact argument count after circuit' in msg:
            status='helper signature';text=read(d/f'generation_{n}/response.json')['choices'][0]['message']['content']
            data=parse(text)
            for item in data['instances']:
                name=item['name'];args=item['args'];need=6 if name=='parallel_rc' else 7
                if name not in selected:ns=1
                if not isinstance(args,list) or len(args)!=need:wrong=1
                if isinstance(args,list) and len(args)==need+1 and str(args[0]).strip().lower()=='circuit':extra=1
            assert ns or wrong
        elif h.get('deck'):status='deck failed'
        else:status='other generation failure'
    rows.append(dict(**info,status=status,selected=json.dumps(selected),unselected_helper=ns,wrong_count=wrong,extra_circuit=extra))
for (m,status),count in collections.Counter((r['model'],r['status']) for r in rows).items():
    part=[r for r in rows if (r['model'],r['status'])==(m,status)];summary.append(dict(model=m,status=status,n=count,**{k:sum(x[k] for x in part) for k in ('unselected_helper','wrong_count','extra_circuit')}))
write(base/'reuse_interface.csv',rows);write(base/'reuse_interface_summary.csv',summary);print('COMPLETE',len(rows));c.close()
