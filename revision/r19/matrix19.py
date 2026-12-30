"""Map each planned slot to R17/R18 or incremental work before accepting any result."""
import sqlite3,csv,json,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve();db=sqlite3.connect((root.parent/'revised18/index.sqlite').as_uri()+'?mode=ro',uri=True)
p=json.loads((root/'resumed.json').read_text());old={(m,str(k),t,a):(s,i) for s,i,m,k,t,a in db.execute('select source,trial_id,model,k,t,arm from trials')}
models=['v4',*p['models']];arms=['full','pure','feedback','reuse','direct','spicepilot','equal_call'];ab=['similarity','first','unbound','no_preparation','no_family_prompts','no_cleanup']
slots=[(k,t) for k,t,g in p['jobs']['v32'] if g==['reuse']];assert len(slots)==len(set(slots))==60
jobs={(tag,k,t,a) for tag,j in p['jobs'].items() for k,t,g in j for a in g};assert len(old)==1300 and len(jobs)==1580 and not jobs.intersection(old)
dest=Path(sys.argv[2]);dest.mkdir()
with (dest/'matrix.csv').open('x',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['model','repeat','task','method','source','id','original_design'])
 for tag in models:
    for k,t in slots:
        for a in arms+(ab if tag=='v4' else []):
            z=(tag,k,t,a);assert (z in jobs)^(z in old)
            src,ident=old.get(z,('revised19','dev/'+'/'.join(z)))
            replaces={'full':'Full','feedback':'AnalogCoder adapted','direct':'Direct','spicepilot':'SPICEPilot'}.get(a,'')
            if tag=='v4' and a in ('equal_call','unbound','no_preparation','no_family_prompts','no_cleanup'):replaces=a
            w.writerow([*z,src,ident,replaces or 'added'])
with (dest/'selection_matrix.csv').open('x',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f);w.writerow(['model','layer','task','mode','source','input'])
 for tag in models:
    for t,layer in db.execute('select task,layer from planning where mode="full" order by task'):
        for mode in ('full','first','no_elaboration','no_exact'):
            origin='revised17' if tag=='v4' else 'revised19'
            what='new candidates' if mode=='no_elaboration' else 'first-repeat full' if layer=='electrical' else 'board full'
            w.writerow([tag,layer,t,mode,origin,what])
print(len(old),len(jobs),len(slots));db.close()

for name in ('matrix.csv','selection_matrix.csv'):
    assert (root/name).read_bytes()==(dest/name).read_bytes(),name
