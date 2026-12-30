"""Independent evidence inventory for the component experiment, board transfer and three held populations."""
from run17 import ROOT,OUT,DEV,LAST,read,save,PRO,CASES,MODELS,S,b,sys,frozen
from select17 import D,BOARD
from report17 import price
from r9_summary import load,write
from component50 import covered
from pathlib import Path
from collections import Counter
from statistics import mean
import json,sqlite3,shutil

def bit(v):
    assert v in ('1','0','True','False');return int(v in ('1','True'))

def auxiliary(out):
    assert frozen()==229
    data=read(D/'design.json')['tasks'];calls=[];inventory={};changes=read(ROOT/'stable1/changes.json')
    for name in ('stable2','pristine','parallelcheck'):
        assert sorted(read(ROOT/name/'changes.json'),key=str)==sorted(changes,key=str)
    assert all(r['name']=='no_elaboration' and (r['file']=='retrieved.json' or (r['file']=='decision.json' and r['original']==r['repeat'])) for r in changes)
    for name in ('full','no_elaboration','chooser','board'):
        for t,x in data.items():
            if name=='board' and t!=BOARD:continue
            if name=='board':
                d=ROOT/'board/board_bound'/t/'full';replay=ROOT/'replay/board/board_bound'/t/'full'
            else:
                d=D/name/t/('pure' if name=='chooser' else 'full');replay=ROOT/'stable1'/d.relative_to(ROOT)
                assert read(d.parent/'complete.json')==read(replay.parent/'complete.json')
            slots=sorted(d.glob('*_*/request.json'))
            assert len(slots)=={'board':1,'full':3,'no_elaboration':2,'chooser':1}[name]
            if name=='chooser':
                body=json.loads(read(slots[0])['messages'][1]['content']);c=read(D/'full'/t/'full/candidates.json')
                assert body==dict(requirement=x['requirement'],summary=c['summary'],options={k:c['candidates'][x[k]].get('plan') for k in ('A','B')})
            for j,f in enumerate(slots):
                rec=read(f);y=read(f.parent/'response.json');m=read(f.parent/'meter.json');origin=read(f.parent/'origin.json')
                path=str(f.parent.relative_to(OUT));source=origin['path'] or path
                assert rec['seed']==(x['choose_seed'] if name=='chooser' else x['seed']+j+int(name=='no_elaboration'))
                assert rec['model']==PRO['model'] and m['task']==t and m['ordinal']==j+1
                if name=='no_elaboration':
                    msg=rec['messages'][-1]['content'];assert msg.startswith('Original requirement (binding):\n'+x['requirement']) and 'Component-role summary (advisory)' not in msg
                if name=='full' and t in CASES:assert origin['reused'] and source.startswith('revised14/patch12/main/1/')
                for k in ['request.json','response.json','meter.json']:
                    assert read(f.parent/k)==read(replay/f.parent.name/k)==read(OUT/source/k)
                fee,nocache=price(rec,y,m);rid=y['id'];assert rid not in inventory
                inventory[rid]=(rec,y,m)
                calls.append(dict(task=t,layer=x['layer'],mode=name,slot=f.parent.name,response_id=rid,path=path,source=source,fresh=int(not origin['reused']),tokens=m['tokens'],input=m['input'],output=m['output'],cached=m['cached'],cny=fee,nocache=nocache))
    assert len(calls)==301
    out.mkdir();write(out/'aux_calls.csv',calls)
    costs=[]
    for layer,name in dict.fromkeys((x['layer'],x['mode']) for x in calls):
        g=[x for x in calls if (x['layer'],x['mode'])==(layer,name)]
        costs.append(dict(layer=layer,mode=name,n=len(g),fresh=sum(x['fresh'] for x in g),tokens=sum(x['tokens'] for x in g),cny=round(sum(x['cny'] for x in g),8),new_cny=round(sum(x['cny'] for x in g if x['fresh']),8)))
    write(out/'aux_costs.csv',costs)
    rows=load(ROOT/'scores/planning.csv');assert len(rows)==550
    for x in rows:
        ids=json.loads(x['ids']);lib=[dict(lib_id=i) for i in ids if i];gold=data[x['task']]['gold']
        assert len(ids)==int(x['queries']) and len(lib)==int(x['hits']) and json.loads(x['gold'])==gold
        assert [bool(covered(g,lib)) for g in gold]==json.loads(x['covered'])
        assert abs(mean(json.loads(x['covered']))-float(x['recall']))<1e-12
        assert abs((len(lib)/len(ids) if ids else 0)-float(x['rhr']))<1e-12
    for t in data:
        g={r['mode']:r for r in rows if r['task']==t};a=g['full']
        for m in ('registry_off','no_exact','off_vector_checked'):
            assert (g[m]['selected'],g[m]['queries'])==(a['selected'],a['queries'])
        assert g['no_elaboration_live']['recall']==g['no_elaboration']['recall']
    for file in (ROOT/'scores').glob('*.csv'):
        # Preserve observed collection and serial re-query as separate settings.
        table=load(file)
        for r in table:
            if 'mode' in r:r['mode']={'no_elaboration':'no_elaboration_requery','no_elaboration_live':'no_elaboration'}.get(r['mode'],r['mode'])
        write(out/file.name,table)
    write(out/'lookup_drift.csv',changes)
    src=ROOT/'board';board=load(src/'board_bound.csv')[0];assert bit(board['passed']) and int(board['matched_pins'])==8 and float(board['max_delta_db'])==0
    assert load(ROOT/'replay/board/board_bound.csv')==[board]
    write(out/'board.csv',[dict(task=BOARD,**board)])
    print('Selection:',costs)
    return calls,inventory

def projection(out):
    held=[];trials=[];groups=[]
    for name in ['same_first','same_posthoc','transfer_first']:
        initial=name=='same_first';src=OUT/('revised13/results' if initial else 'revised14/combined')
        def get(file):return [x for x in load(src/(file+'.csv')) if initial or x['population']==name]
        trial=get('trials');delivery={(r['task'] if 'task' in r else r['t'],r['arm']):r for r in get('delivery')}
        assert len(trial)==50 and len(delivery)==20
        for a in PRO['limits']:
            use=[r for r in trial if r['arm']==a];assert len({r['task'] for r in use})==10
            for row in use:
                t=row['task'];d=delivery.get((t,a));key=dict(pop=name,model='v4',arm=a,t=t)
                trials.append(dict(**key,first=bit(row['first']),raw=bit(row['passed']),effective=bit(row['effective']),filtered=bit(row['filtered']),planning=int(row['prep']),generation=int(row['generations']),tokens=int(row['tokens']),cny=float(row['cny']),source=str((src/'trials.csv').relative_to(OUT))))
                if d:
                    groups.append(dict(**key,core=bit(d['core']),strict=bit(d['strict']),all_strict=bit(d['strict'])*bit(d['complete']),source=str((src/'delivery.csv').relative_to(OUT))))
            g=[r for r in trials if (r['pop'],r['arm'])==(name,a)]
            vals={k:round(sum(x[k] for x in g),8) for k in ['first','raw','effective','filtered','planning','generation','tokens','cny']}
            held.append(dict(pop=name,arm=a,n=10,**vals,per_success=round(vals['cny']/vals['effective'],8) if vals['effective'] else ''))
    for fname,data in [('held_trials',trials),('held_delivery',groups),('held_summary',held)]:write(out/(fname+'.csv'),data)
    effort=load(OUT/'revised14/diagnostics/human_cost.csv');assert sum(int(x['new_topology']) for x in effort)==5
    assert all(not x[k] for x in effort for k in ['human_build_hours','human_review_hours','human_debug_hours'])
    write(out/'human_cost.csv',effort)

if __name__=='__main__':
    path=ROOT/sys.argv[1];auxiliary(path);projection(path)
