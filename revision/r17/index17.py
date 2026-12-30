"""Join immutable evidence after report17 and terminals17. No calls or evaluator edits."""
import csv, json, sqlite3, shutil, os, subprocess, sys
from collections import Counter
from pathlib import Path
root=Path(__file__).resolve().parents[2]/'experiment_results/todaes/revised17'
base=root/'combined'; aux=root/'aux'
def read(f):return json.loads(f.read_text())
def rows(f):
    with f.open(encoding='utf-8-sig') as stream:return list(csv.DictReader(stream))
def write(name,items):
    with (base/(name+'.csv')).open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(items[0]));writer.writeheader();writer.writerows(items)
def insert(name,data):
    assert name.isidentifier() and all(k.isidentifier() for k in data[0])
    cols=','.join('"'+k+'"' for k in data[0]);args=','.join('?' for k in data[0])
    db.execute(f'create table "{name}"({cols})')
    db.executemany(f'insert into "{name}" values({args})',[tuple(x.values()) for x in data])
trial=rows(base/'trials.csv'); attempts=rows(base/'attempts.csv'); reference=read(root/'protocol.json')['reference']
assert len(trial)==1260 and len({r['trial_id'] for r in trial})==1260
diagnostics=[]; sensitivity=[]; bytask=[]
for tag in ('v4','v32','qwen38'):
    full=[r for r in trial if r['model']==tag and r['arm']=='full'];assert len(full)==60
    byid={r['trial_id']:r for r in full};initial=[r for r in attempts if r['trial_id'] in byid and r['n']=='1']
    initial.extend(dict(trial_id=r['trial_id'],stage=r['failure'] or 'no_generation',passed='0') for r in full if r['generation']=='0')
    assert len(initial)==len({r['trial_id'] for r in initial})==60
    recovered=[r for r in initial if not int(r['passed']) and int(byid[r['trial_id']]['effective'])]
    for phase,group,key in [('initial',initial,'stage'),('recovered_from',recovered,'stage'),('terminal',full,'failure')]:
        for label,n in Counter(r[key] or 'passed' for r in group).items():
            diagnostics.append(dict(model=tag,stage=phase,outcome=label,n=n))
    for t in sorted({r['t'] for r in full}):
        g=[r for r in trial if r['model']==tag and r['t']==t]
        bytask.append(dict(model=tag,task=t,first=sum(int(r['first']) for r in full if r['t']==t),**{a:sum(int(r['effective']) for r in g if r['arm']==a) for a in ['full','pure','feedback','equal_call']},failures='|'.join(r['failure'] for r in full if r['t']==t and r['failure'])))
    for off in sorted({p['control_offset'][t] for p in reference['blocks'].values() for t in p['tasks']}):
        group=[x for x in trial if x['model']==tag and x['arm'] in ('full','equal_call') and reference['blocks'][x['k']]['control_offset'][x['t']]==off]
        for arm in ['full','equal_call']:
            g=[x for x in group if x['arm']==arm];sensitivity.append(dict(model=tag,offset=off,arm=arm,n=len(g),**{k:sum(int(x[k]) for x in g) for k in ('first','effective','filtered')}))
write('model_diagnostics',diagnostics);write('task_comparison',bytask);write('offsets',sensitivity)
gaps=[];byid={r['trial_id']:r for r in trial}
for row in rows(base/'delivery.csv'):
    if row['arm'] not in ['full','pure'] or row['strict']==row['all_strict']:continue
    src=byid[row['trial_id']]['evidence'];d=root.parent/src
    plan=read(d/'plan.json');bindings=read(d/'bindings.json');inventory=read(d/'retrieved.json') or {}
    for uid in [k for k,v in inventory.items() if not v] or ['']:
        query=next((x.get('search_query','') for x in plan['components'] if x.get('uid')==uid),'') if plan else ''
        refs=[v['spice_reference'] for v in bindings if v['physical_uid']==uid and v['spice_reference']]
        gaps.append(dict(trial_id=row['trial_id'],model=row['model'],arm=row['arm'],uid=uid,query=query,spice_ref='|'.join(refs),source=src))
assert [g for g in gaps if g['model']!='qwen38']==rows(root/'billing_stop/strict_gaps.csv')
write('strict_gaps',gaps)
subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('length17.py')),'--stage'],check=True)
orig=base/'replay.sqlite';tmp=root/'index17.tmp';assert not tmp.exists();shutil.copyfile(orig,tmp)
db=sqlite3.connect(tmp);data=rows(aux/'aux_calls.csv');records=[]; shared=[]
for r in data:
    slot=root.parent/r['path'];q,y,m=[read(slot/(s+'.json')) for s in ('request','response','meter')]
    assert y['id']==r['response_id']; previous=db.execute('select request,response,meter from raw where response_id=?',(y['id'],)).fetchone()
    if previous:
        assert list(map(json.loads,previous))==[q,y,m] and r['fresh']=='0';shared.append(y['id'])
    records.append((y['id'],*[json.dumps(v,ensure_ascii=False) for v in (q,y,m)]))
assert len(shared)==60 and len(data)==301
for f in [*sorted(aux.glob('*.csv')),*[base/(s+'.csv') for s in ('shipping','strict_gaps','case_steps','transport','terminal_audit','terminal_summary','breakdown','model_diagnostics','task_comparison','offsets','truncation')]]:
    table=rows(f)
    if f.stem=='aux_calls':
        for x in table:
            for k in ('fresh','input','output','tokens','cached'):x[k]=int(x[k])
            for k in ('cny','nocache'):x[k]=float(x[k])
    insert(f.stem,table)
db.execute('create table aux_raw(response_id text primary key,request text,response text,meter text)');db.executemany('insert into aux_raw values(?,?,?,?)',records)
db.executescript('''create unique index aux_unit on aux_calls(task,mode,slot);
create view aux_trace as select c.*,r.request,r.response,r.meter from aux_calls c join aux_raw r using(response_id);
create view response_inventory as select * from raw union all select * from aux_raw where response_id not in (select response_id from raw);
create unique index plan_unit on planning(task,mode);
create unique index held_unit on held_trials(pop,t,arm);''')
info=read(base/'audit.json');new=[r for r in data if int(r['fresh'])];n=db.execute('select count(*) from response_inventory').fetchone()[0]
assert n==info['unique']+241 and len(new)==240
extra=sum(float(r['cny']) for r in new);total=dict(circuits=info['trials'],reused_trials=860,held_rows=150,selection_tasks=50,unique_responses=n,reused_responses=n-len(new)-info['new'],new_circuit_responses=info['new'],new_aux_responses=len(new),new_total=info['new']+len(new),new_circuit_cny=info['new_cny'],new_aux_cny=round(extra,8),new_total_cny=round(info['new_cny']+extra,8),unmetered_r17=sum(t['event'].startswith('revised17/') for t in rows(base/'transport.csv')),unmetered_cumulative=info['unmetered'],unmetered_gpt_probes=3)
checkpoint=read(root/'billing_stop/checkpoint.json')
total.update(after_recharge_cny=round(total['new_total_cny']-checkpoint['metered_cny'],8),after_recharge_responses=total['new_total']-checkpoint['v32']['answers']-checkpoint['qwen38']['answers']-len(new))
assert total['after_recharge_responses']>0
db.commit();assert db.execute('pragma integrity_check').fetchone()==('ok',);db.close();os.replace(tmp,orig)
with (base/'total.json').open('x') as f:json.dump(total,f,indent=2)
print(total)
