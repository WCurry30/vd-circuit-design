"""Read-only table reconstruction. Run with Python 3 and NumPy, passing revised21 and a new output folder."""
import csv, json, sqlite3, sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
import numpy as np

root, dest = map(lambda s: Path(s).resolve(),sys.argv[1:3])
first_only=sys.argv[3:]==["--first-only"]
assert first_only or len(sys.argv)==3
dest.mkdir()
study=root.parent/'revised19' if first_only else root
base = study/'combined'

def load(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def save(name, records):
    records=list(records)
    with (dest/(name+'.csv')).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]))
        w.writeheader()
        w.writerows(records)

def open_db(p):
    db=sqlite3.connect((p/'combined/replay.sqlite').as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    return db

db=open_db(study)
prev=open_db(root.parent/'revised19')
q=db.execute
trials={r['trial_id']:dict(r) for r in q('select * from trials')}
old={r['trial_id']:dict(r) for r in prev.execute('select * from trials')}
changes=set() if first_only else {r['trial_id'] for r in load(base/'delta.csv')}
assert {i for i in trials if trials[i]!=old[i]}==changes and len(changes)==(0 if first_only else 169)
assert set(old)==set(trials)
for table in ['held_trials','held_delivery','human_cost','board','aux_calls']:
    assert list(map(tuple,q('select * from '+table)))==list(map(tuple,prev.execute('select * from '+table)))
    if table in ('board','held_delivery','held_trials'):
        save(table,map(dict,q('select * from '+table)))
ci=load(root/'coverage/circuit_map.csv')
extra=load(root/'coverage/additions.csv')
assert len(ci)==1740 and len(extra)==1140 and {x['trial_id'] for x in ci+extra}==set(trials)
index={r['trial_id']:r for r in ci}
links=[]
for tid,t in sorted(trials.items()):
    row=index.get(tid,{})
    if row:
        assert int(row['new_raw'])==old[tid]['raw'] and int(row['new_effective'])==old[tid]['effective']
        assert [row[k] for k in ('model','task','repeat','new_arm')]==[str(t[k]) for k in ('model','t','k','arm')]
    links.append(dict(trial_id=tid,original_method=row.get('old_arm','added'),original_record=row.get('old_record'),original_pass=row.get('old_passed'),r19_raw=old[tid]['raw'],r19_effective=old[tid]['effective'],r21_raw=t['raw'],r21_effective=t['effective'],r21_filtered=t['filtered'],reprocessed=int(tid in changes),r19_folder=old[tid]['evidence'],r21_folder=t['evidence']))
if not first_only:save('circuit_versions',links)

def key(x):return (x['model'],x['task'],x['mode'])
plans={key(r):dict(r) for r in q('select * from planning')}
prior={key(r):dict(r) for r in prev.execute('select * from planning')}
sel=load(root/'coverage/selection_map.csv')
assert len(sel)==1200 and set(plans)==set(prior)==set(map(key,sel))
for row in sel:
    k=key(row)
    a,b=prior[k],plans[k]
    for f in ('recall','rhr'):
        assert abs(a[f]-float(row.pop('new_'+f)))<1e-10
        row['r19_'+f],row['r21_'+f]=a[f],b[f]
    row['r19_valid'],row['r21_valid']=a['valid'],b['valid']
    row['reprocessed']=int(a!=b)
    if a!=b:assert not a['valid'] and b['valid']
assert sum(r['reprocessed'] for r in sel)==(0 if first_only else 175)
if not first_only:save('selection_versions',sel)

# Paired task-cluster bootstrap, maintaining each task's three repeats.
rng=np.random.default_rng(20261223)
draw=rng.integers(0,20,(10000,20))
def interval(y):
    assert len(y)==60
    v=np.array(y).reshape(20,3).mean(1)
    return np.percentile(v[draw].mean(1),[2.5,97.5])

groups=defaultdict(list)
for t in sorted(trials.values(),key=lambda t:(t['model'],t['t'],t['k'],t['arm'])):
    groups[t['model'],t['arm']].append(t)
assert len(groups)==48
main=[]
ablations=[]
ecdf=[]
feedback=[]
for (model,arm),g in groups.items():
    f=groups[model,'full']
    assert [(r['t'],r['k']) for r in g]==[(r['t'],r['k']) for r in f]
    assert sorted(Counter(r['t'] for r in g).values())==[3]*20
    sums={k:sum(r[k] for r in g) for k in ('first','raw','effective','filtered','missing','planning','generation','tokens','gen_tokens')}
    data=dict(model=model,arm=arm,n=len(g),**sums,planning_tokens=sums['tokens']-sums['gen_tokens'],mean_loss=mean(r['loss'] for r in g))
    for outcome in ('raw','effective','filtered'):
        data[outcome+'_rate']=sums[outcome]/len(g)
        data[outcome+'_lo'],data[outcome+'_hi']=interval([r[outcome] for r in g])
    main.append(data)
    for i,r in enumerate(sorted(g,key=lambda r:r['loss']),1):
        expected=min(1.,abs(r['measured']-r['target'])/abs(r['target'])) if r['measured'] is not None else 1.
        assert abs(expected-r['loss'])<1e-9
        ecdf.append(dict(model=model,arm=arm,trial_id=r['trial_id'],loss=r['loss'],cumulative=i/len(g),missing=r['missing']))
    if model=='v4' and arm in ('no_preparation','no_cleanup','no_family_prompts','unbound','first','similarity'):
        delta=[r['loss']-s['loss'] for r,s in zip(g,f)]
        lo,hi=interval(delta)
        net=Counter(r['effective']-s['effective'] for r,s in zip(g,f))
        ablations.append(dict(removal=arm,n=60,removal_only=net[1],full_only=net[-1],equal=net[0],removal_minus_full_loss=mean(delta),lo=lo,hi=hi))
    if arm=='equal_call':
        for i in range(0,60,3):
            feedback.append(dict(model=model,task=g[i]['t'],**{a+'_'+s:sum(r[s] for r in h[i:i+3]) for a,h in [('full',f),('independent',g)] for s in ('raw','effective','filtered','planning','generation','tokens')}))
save('table4',main)
save('loss_ecdf',ecdf)
save('ablations',ablations)
save('task_pairs',feedback)
plan_stats=[]
for m,layer,mode in sorted(set((r['model'],r['layer'],r['mode']) for r in plans.values())):
    block=[r for r in plans.values() if (r['model'],r['layer'],r['mode'])==(m,layer,mode)]
    assert len(block)==(30 if layer=='board' else 20)
    diffs=[plans[m,r['task'],'full']['recall']-r['recall'] for r in block]
    draws=rng.integers(0,len(block),(10000,len(block)))
    lo,hi=np.percentile(np.array(diffs)[draws].mean(1),[2.5,97.5])
    plan_stats.append(dict(model=m,layer=layer,mode=mode,n=len(block),fpr=mean(r['valid'] for r in block),rhr=mean(r['rhr'] for r in block),recall=mean(r['recall'] for r in block),complete=sum(r['complete'] for r in block),full_minus_recall=mean(diffs),lo=lo,hi=hi,full_wins=sum(d>0 for d in diffs),full_losses=sum(d<0 for d in diffs)))
save('table5',plan_stats)
save('grounding_example',(r for r in plans.values() if r['model']=='qwen36' and r['task']=='board_test_3'))
save('repair_cases',map(dict,q("""select trial_id,n,stage,passed,attempts.measured,deck,detail from trials join attempts using(trial_id) where model='v4' and k='1' and arm='full' and t in ('eda_006','eda_007','eda_202') order by t,n""")))
save('recovery',map(dict,q("""select model,count(*) n,sum(first) first,sum(effective and generation<=2) by_second,sum(effective) final,sum(effective-first) recovered,sum(raw-effective) name_only,sum(effective-filtered) additional_isomorphic from trials where arm='full' group by model""")))
save('first_failure',map(dict,q("""select model,coalesce(stage,'no_generation') first_stop,count(*) n,sum(effective) recovered,sum(1-effective) unresolved from trials left join attempts on trials.trial_id=attempts.trial_id and n=1 where arm='full' and first=0 group by 1,2""")))
save('final_failure',map(dict,q("""select model,failure,count(*) n from trials where arm='full' and not raw group by 1,2""")))
# Independently verify shared preparation, distinct responses, and seed offsets.
seeds=[]
for m,a in groups:
    if a!='full':continue
    for f,e in zip(groups[m,a],groups[m,'equal_call']):
        def calls(u):return list(q('select slot,response_id,request from trace where trial_id=? order by slot',(u['trial_id'],)))
        cf,ce=calls(f),calls(e)
        def prep(rows):return [r['response_id'] for r in rows if r['slot'].startswith('planning')]
        assert len(prep(cf))==3 and prep(cf)==prep(ce)
        if first_only and not f['generation']:
            assert not e['generation']
            continue
        assert f['generation'] and e['generation']
        rq=json.loads(cf[0]['request'])
        for j,r in enumerate(ce[:e['generation']]):
            other=json.loads(r['request'])
            assert r['response_id']!=cf[0]['response_id'] and other['messages']==rq['messages']
            if j==0:offset=other['seed']-rq['seed']
            assert other['seed']==rq['seed']+offset+j
        seeds.append(dict(model=m,task=f['t'],repeat=f['k'],offset=offset,full_id=cf[0]['response_id'],independent_id=ce[0]['response_id'],full_n=f['generation'],independent_n=e['generation'],full_pass=f['effective'],independent_pass=e['effective']))
assert len(seeds)==(320 if first_only else 360)
if not first_only:
    for m,a in groups:
        if a=='full':assert Counter(r['offset'] for r in seeds if r['model']==m)=={0:8,5:52}
save('seed_audit',seeds)
print('Verified',len(links),len(sel),len(main),len(plan_stats),Counter(r['offset'] for r in seeds))
