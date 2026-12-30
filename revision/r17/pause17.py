"""No-network checkpoint. Validate the preassigned slots and price all returned R17 answers."""
from report17 import ROOT,OUT,PRO,S,MODELS,ARMS,price,read,save,trial,write,load,trials,delivery,compare,attempts,frozen
from run17 import missing
from pathlib import Path
import json, sqlite3,tarfile,re,sys
from collections import Counter
assert frozen()==229 and (ROOT/'STOP').exists()
folder=ROOT/sys.argv[1];folder.mkdir()
recipient=sqlite3.connect(folder/'checkpoint.sqlite');recipient.execute('create table replies(path text primary key, response_id text unique, model text, tokens integer, cny real, request text,response text,meter text)')
for tag in ['v4','v32']:
    for k,block in PRO['blocks'].items():
        for t in block['tasks']:
            for a in ARMS:trial('dev',tag,k,t,a)
assert len(trials)==480
summary=[];contrasts=[]
for tag in ['v4','v32']:
    data=[t for t in trials if t['model']==tag]
    for a in ARMS:
        g=[t for t in data if t['arm']==a];assert len(g)==60
        totals={k:round(sum(r[k] for r in g),8) for k in ['first','raw','effective','filtered','planning','generation','tokens','prep_cny','cny']}
        summary.append(dict(model=tag,arm=a,n=len(g),**totals,per_success=round(totals['cny']/totals['effective'],8)))
        if a!='full':contrasts.append(dict(model=tag,**compare(data,'effective',a)))
for key,table in [('summary',summary),('paired',contrasts),('trials',trials),('delivery',delivery),('attempts',attempts)]:write(folder/(key+'.csv'),table)
responses=[];events=[];absent=[];completed=[];snap={}
for tag in MODELS:
    root=ROOT/tag
    for f in sorted(root.rglob('request.json')):
        d=f.parent;path=str(d.relative_to(OUT));q=read(f);k,t,a,slot=d.relative_to(root).parts
        cfg=PRO['blocks'][k];stage,j=slot.split('_');j=int(j)
        assert (k,t) in missing() and a in ARMS and q['model']==MODELS[tag] and q['seed']==cfg['seeds'][t]+j-1+(cfg['control_offset'][t] if a=='equal_call' and stage=='generation' else 0)
        for fail in [*d.glob('retry*.json'),*d.glob('transport.json')]:
            e=read(fail)
            if e['error']=='AssertionError':continue
            events.append(dict(event=str(fail.relative_to(OUT)),error=e['error'],status=e.get('status'),restored=int((d/'response.json').exists())))
        if not (d/'response.json').exists():
            absent.append(path);continue
        y=read(d/'response.json');m=read(d/'meter.json');bill,_=price(q,y,m)
        assert y['id'] and m['stage']==stage and m['ordinal']==j and m['task']==t and m['arm']==a
        recipient.execute('insert into replies values(?,?,?,?,?,?,?,?)',(path,y['id'],q['model'],m['tokens'],bill,*[json.dumps(x,ensure_ascii=False) for x in (q,y,m)]))
        responses.append(dict(path=path,response_id=y['id'],model=tag,tokens=m['tokens'],cny=bill))
    for k,t in missing():
        for a in ARMS:
            d=root/k/t/a
            if not (d/'result.json').exists():continue
            rec=read(d/'result.json');h=read(d/'history.json');assert len(h)<=3 and not any(x['passed'] for x in h[:-1]) and bool(h and h[-1]['passed'])==bool(rec['passed'])
            completed.append(dict(model=tag,k=k,t=t,arm=a,raw=int(rec['passed']),effective=int(rec['effective']),evidence=str(d.relative_to(OUT))))
    calls=[r for r in responses if r['model']==tag];hit=[r for r in completed if r['model']==tag]
    snap[tag]=dict(trials=len(hit),remaining=200-len(hit),answers=len(calls),cost=round(sum(x['cny'] for x in calls),8),by_arm=dict(Counter(x['arm'] for x in hit)))
recipient.commit();assert recipient.execute('pragma integrity_check').fetchone()==('ok',);recipient.close()
for name,table in [('responses',responses),('completed',completed),('events',events)]:write(folder/(name+'.csv'),table)
snap.update(selection_and_board=round(sum(float(t['new_cny']) for t in load(ROOT/'aux/aux_costs.csv')),8),missing_response_paths=absent,unmetered_events=len(events),suspended='402',gpt_unmetered=3)
snap['metered_cny']=round(snap['selection_and_board']+sum(snap[x]['cost'] for x in MODELS),8)
save(folder/'checkpoint.json',snap);print(snap)
items=[f for f in folder.iterdir() if f.is_file()]+[ROOT/'protocol.json',ROOT/'STOP']
for key in ('v32','qwen38','aux','selection','board'):
    items.extend(f for f in (ROOT/key).rglob('*') if f.is_file() and 'sandbox' not in f.parts and f.suffix in {'.csv','.json','.xml','.cir','.kicad_sch','.dat'})
items.append(ROOT/'rewind/verified.json');items.extend(ROOT.glob('*probe.json'));items.append(ROOT/'transport_parity.json')
for d in ('stable1','stable2','pristine','parallelcheck'):items.append(ROOT/d/'changes.json')
assert len(items)==len(set(items))
with tarfile.open(folder/'checkpoint.tar.gz','x:gz',compresslevel=4) as arc:
    for f in items:
        assert not f.is_symlink() and not re.search(rb'\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}',f.read_bytes())
        arc.add(f,arcname=str(f.relative_to(ROOT)),recursive=False)
    for f in Path(__file__).parent.glob('*.py'):arc.add(f,arcname='scripts/'+f.name,recursive=False)
print('CHECKPOINT',len(items))
