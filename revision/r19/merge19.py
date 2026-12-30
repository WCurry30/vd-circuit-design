"""Build a complete or explicitly partial offline ledger. Never submit requests."""
import sys,sqlite3,statistics,collections,json,math
from run19 import ROOT,OUT,PRO,CASES,limits,policy,read,save,r6_run,base,design,Path
from report17 import price,expected,compare,names,flags,check_xml,classify,write,load,frozen
from r9_audit import origin
from route19 import URL,SF,MODELS,payload

assert frozen()==229
switch=read(ROOT/'aigc55.json')
out=ROOT/sys.argv[1];out.mkdir();final=sys.argv[1]=='combined'
db=sqlite3.connect(out/'replay.sqlite',uri=True);db.row_factory=sqlite3.Row
old=OUT/'revised17/combined/replay.sqlite';db.execute('attach database ? as prev',(old.as_uri()+'?mode=ro',))
assert db.execute('pragma prev.integrity_check').fetchone()[0]=='ok'
for table in ('trials','attempts','calls','delivery','held_trials','held_summary','held_delivery','human_cost','board'):
    db.execute(f'create table {table} as select * from prev.{table}')
db.executescript('''
create table raw as select *,null as wire,'revised17' as batch from prev.response_inventory;
create unique index response on raw(response_id);
create unique index trial on trials(trial_id);
create unique index matched on trials(model,k,t,arm);
create unique index assoc on calls(trial_id,slot);
create unique index attempt on attempts(trial_id,n);
create table planning as select 'v4' as model,* from prev.planning where mode in ('full','first','no_exact','no_elaboration');
create unique index pl on planning(model,task,mode);
create table extra_v4 as select * from prev.planning where mode not in ('full','first','no_exact','no_elaboration');
create table aux_calls as select 'v4' as model,* from prev.aux_calls;
create view trace as select t.model,t.k,t.t,t.arm,c.*,r.request,r.response,r.meter,r.wire,r.batch from trials t join calls c using(trial_id) join raw r using(response_id);
create view aux_trace as select c.*,r.request,r.response,r.meter,r.wire,r.batch from aux_calls c join raw r using(response_id);
''')
def add(table,data):
    db.execute('insert into '+table+'('+','.join('"'+k+'"' for k in data)+') values('+','.join(':'+k for k in data)+')',data)
def collect(tag,folder,shared):
    q,m,y=(read(folder/(name+'.json')) for name in ('request','meter','response'))
    src=origin(folder);wire=read(src/'wire.json');a=read(src/'upstream.json');u=a['usage'];rid=a['id']
    prior=src.is_relative_to(OUT/'revised18')
    version=policy['prior_gpt55']['version'] if prior else policy['snapshot'].get(tag,MODELS[tag])
    if tag=='gpt55' and not prior:
        key=str(folder.relative_to(ROOT/'gpt55/live'))
        if key in switch['packy']:assert rid==switch['packy'][key]
        else:version=switch['expected']
    assert y['id']==rid and a['model']==m['model']==q['model']==y['model']==version
    assert q['seed']==m['seed'] and a['choices'][0]['message']['content']==y['choices'][0]['message']['content']
    ref=payload(tag,q)
    if tag=='gpt4o' and wire['model']==q['model']:ref['model']=q['model']
    assert wire==ref and u['total_tokens']==m['tokens']==m['input']+m['output'] and u['prompt_tokens']==m['input'] and u['completion_tokens']==m['output']
    fee,nocache=price(q,y,m) if URL[tag]==SF else (None,None)
    enc=lambda x:json.dumps(x,ensure_ascii=False)
    data=dict(response_id=rid,request=enc(q),response=enc(a),meter=enc(m),wire=enc(wire),batch='revised18' if prior else 'revised19')
    if shared:
        assert dict(db.execute('select * from raw where response_id=?',(rid,)).fetchone())==data
    else:add('raw',data)
    return dict(slot=folder.name,response_id=rid,path=str(folder.relative_to(OUT)),source=str(src.relative_to(OUT)),fresh=int(not shared and not prior),tokens=m['tokens'],input=m['input'],output=m['output'],cached=m['cached'],cny=fee,nocache=nocache),m,q

def process(tag,k,t,arm,d):
    prior=d.is_relative_to(OUT/'revised18');tid=f"{'slice' if prior else 'dev'}/{tag}/{k}/{t}/{arm}";h=read(d/'history.json');r=read(d/'result.json');n=len(h);ok=int(r['effective']);cfg=PRO['blocks'][k]
    assert r==r6_run.result(t,arm,h,r['error']) and n<=3 and (n==3 or r['passed'] or (not n and r['error'])) and not any(z['passed'] for z in h[:-1]),tid
    bank=d.parent/'full' if arm=='equal_call' else d
    pp=sorted(bank.glob('planning_*'));gg=sorted(d.glob('generation_*'));assert len(gg)==n and len(pp)<=limits[bank.name][0]
    if bank.name=='full':assert len(pp)==3
    if arm=='pure':assert 1<=len(pp)<=4
    total=[]
    for folder in pp+gg:
        jr=folder.parent!=d;row,m,q=collect(tag,folder,jr);j=m['ordinal'];gen=m['stage']=='generation'
        assert m['task']==t and m['arm']==folder.parent.name and m['seed']==cfg['seeds'][t]+j-1+(cfg['control_offset'][t] if arm=='equal_call' and gen else 0)
        assert folder.name==f"{m['stage']}_{j}"
        if gen:
            if arm=='equal_call':
                first=dict(read(bank/'generation_1/request.json'),seed=m['seed'])
                if tag=='gpt55' and first['model']!=q['model']:
                    assert {first['model'],q['model']}=={switch['expected'],switch['previous_version']}
                    assert payload(tag,first)==payload(tag,q)
                else:assert q==first
                assert row['response_id']!=read(bank/'generation_1/response.json')['id']
            if arm in ('feedback','reuse') and j>1:assert expected(d,j)==q['messages'][-1]['content']
            if arm in ('direct','spicepilot'):assert q['messages']==base[k,t,arm]
        row.update(trial_id=tid,stage=m['stage'],shared=int(jr),resumed=int(row['source']!=row['path']));add('calls',row);total.append(row)
    ev={};failure=r['error']
    for j,x in enumerate(h,1):
        w=d/f'attempt_{j}';ev=read(w/'score.json') if (w/'score.json').exists() else {};assert bool(ev.get('passed'))==x['passed']
        failure='' if x['passed'] else ev.get('failure_stage') or 'generation'
        add('attempts',dict(trial_id=tid,n=j,passed=int(x['passed']),stage=failure,measured=ev.get('measured'),deck=x['deck'],**flags(w,x)))
    if arm in ('full','pure'):
        gate=read(w/'binding_gate.json') if ok else {};core=int(bool(gate.get('core')));strict=int(bool(gate.get('delivery')))
        parts=read(d/'retrieved.json') if (d/'retrieved.json').exists() else {};pins=check_xml(w/'core')[0] if core else 0
        add('delivery',dict(trial_id=tid,pop='dev',model=tag,arm=arm,k=k,t=t,core=core,strict=strict,all_strict=int(bool(strict and parts and all(parts.values()))),pins=pins,issues=' | '.join(gate.get('issues',[]))))
    def sumof(key,stage=None):
        if key in ('cny','nocache') and URL[tag]!=SF:return None
        return round(sum(x[key] for x in total if not stage or x['stage']==stage),8)
    target=CASES[t]['checks'][0]['target']['value'];v=ev.get('measured');loss=1. if v is None else min(1.,abs(v-target)/abs(target))
    assert v is None or (ev['target']==target and math.isfinite(v))
    add('trials',dict(trial_id=tid,pop='dev',model=tag,k=k,t=t,arm=arm,raw=int(r['passed']),effective=ok,filtered=int(ok and not names(h)),first=int(bool(h and h[0]['passed'])),no_generation=int(n==0),target=target,measured=v,loss=loss,missing=int(v is None),generation=n,planning=len(pp),tokens=sumof('tokens'),gen_tokens=sumof('tokens','generation'),prep_cny=sumof('cny','planning'),cny=sumof('cny'),nocache=sumof('nocache'),incomplete=0,failure=failure,recovery=classify(h[0]['deck'],h[-1]['deck']) if n>1 and r['passed'] else '',evidence=str(d.relative_to(OUT))))

for k,t,arm in sorted(policy['prior_gpt55']['slots'],key=lambda z:z[2]=='equal_call'):
    process('gpt55',k,t,arm,OUT/'revised18/live'/k/t/arm)
for x in load(OUT/'revised18/combined/trials.csv'):
    row=db.execute('select * from trials where trial_id=?',(x['trial_id'],)).fetchone()
    assert all(str(row[k])==x[k] for k in ('effective','first','raw','filtered','tokens','generation','planning'))
for tag,jobs in policy['jobs'].items():
    home=ROOT/tag
    for k,t,arms in jobs:
        branch=arms[0] if arms[0] in ('direct','spicepilot') else 'main';p=home/'live'/branch/k/t
        if not (p/'meter.json').exists():
            assert not final,p
            continue
        if final or (home/'replay'/branch/k/t/'meter.json').exists():
            dest=home/'replay'/branch/k/t
            assert read(p/'meter.json')==read(dest/'meter.json')
            for pat in ('*/history.json','*/result.json','*/attempt_*/binding_gate.json','*/retrieved.json','*/candidates.json','*/*/request.json','*/*/response.json'):
                for f in p.glob(pat):assert read(f)==read(dest/f.relative_to(p)),str(f)
        for arm in sorted(arms,key=lambda a:a=='equal_call'):process(tag,k,t,arm,p/arm)
    if (home/'score/planning.csv').exists():
        for r in load(home/'score/planning.csv'):add('planning',dict(model=tag,**r))
        for t,x in design.items():
            for mode in ['full','no_elaboration']:
                p=home/'live/selection'/mode/t/'full'
                if (p/'linked.json').exists():
                    src=OUT/read(p/'linked.json')['origin'];assert read(src/'candidates.json')==read(p/'candidates.json')
                    for z in db.execute('select * from calls where trial_id=? and stage="planning"',(f'dev/{tag}/1/{t}/full',)):
                        add('aux_calls',dict(model=tag,task=t,layer=x['layer'],mode=mode,fresh=0,**{k:z[k] for k in ('slot','response_id','path','source','tokens','input','output','cached','cny','nocache')}))
                else:
                    for f in p.glob('planning_*'):
                        row,m,q=collect(tag,f,False);add('aux_calls',dict(model=tag,task=t,layer=x['layer'],mode=mode,**row))
    db.commit();print('indexed',tag)

db.executescript("""
update planning set selected=cast(nullif(selected,'') as integer),valid=cast(valid as integer),queries=cast(queries as integer),hits=cast(hits as integer),rhr=cast(rhr as real),recall=cast(recall as real),complete=cast(complete as integer);
create view sources as select trial_id,min(batch) as batch,
 case when count(distinct json_extract(meter,'$.model'))>1 then 'mixed' else min(json_extract(meter,'$.model')) end as returned_model,
 count(distinct batch) as batches, count(distinct json_extract(meter,'$.model')) as versions from trace group by trial_id;
create view gpt55_calls as select trial_id,slot,stage,shared,response_id,batch,tokens,json_extract(meter,'$.model') as snapshot,
 case json_extract(meter,'$.model') when 'gpt-5.5-2026-04-24' then 'AIGCBest' when 'gpt-5.5-2026-04-23' then 'Packy' end as provider from trace where model='gpt55';
create view gpt55_strata as select t.*,s.batch,s.returned_model,case when p.n<7 then 'partial' when p.m>1 or p.mixed>0 then 'mixed' when p.ver='gpt-5.5-2026-04-23' then 'Packy' else 'AIGCBest' end as stratum from trials t join sources s using(trial_id)
 join (select k,t,count(*) n,count(distinct returned_model) m,max(versions-1) mixed,min(returned_model) ver from trials join sources using(trial_id) where model='gpt55' group by k,t) p on t.k=p.k and t.t=p.t where t.model='gpt55';
""")
assert not list(db.execute("select * from sources s join trials t using(trial_id) where (versions<>1 and t.model<>'gpt55') or batches<>1"))
assert not list(db.execute('select * from gpt55_calls where provider is null'))
write(out/'gpt55_calls.csv',list(map(dict,db.execute('select * from gpt55_calls'))))
write(out/'gpt55_sources.csv',list(map(dict,db.execute('select stratum,batch,returned_model,arm,count(*) n,sum(effective) effective,sum(filtered) filtered,sum(tokens) tokens from gpt55_strata group by 1,2,3,4'))))
consistent=[]
for part in ['Packy','AIGCBest','both_single_source']:
    subset=[row for row in db.execute("select * from gpt55_strata where stratum in ('Packy','AIGCBest')") if part=='both_single_source' or row['stratum']==part]
    for other in sorted(set(r['arm'] for r in subset)-{'full'}):
        for metric in ('effective','filtered'):consistent.append(dict(stratum=part,**compare(subset,metric,other)))
if consistent:write(out/'gpt55_paired.csv',consistent)
summary=[];paired=[]
for tag in ['v4',*policy['models']]:
    rows=list(db.execute('select * from trials where model=?',(tag,)))
    for a in dict.fromkeys(x['arm'] for x in rows):
        g=[x for x in rows if x['arm']==a];n=len(g)
        sums={k:sum(int(x[k]) for x in g) for k in 'raw first effective filtered missing planning generation tokens gen_tokens'.split()}
        cost=None if tag.startswith('gpt') else round(sum(float(x['cny']) for x in g),8)
        summary.append(dict(model=tag,arm=a,n=n,**sums,mean_loss=statistics.mean(float(x['loss']) for x in g),cny_estimate=cost,cny_per_effective=cost/sums['effective'] if cost and sums['effective'] else None))
        if a!='full' and n==60 and sum(x['arm']=='full' for x in rows)==60:
            for metric in ('raw','effective','filtered'):paired.append(dict(model=tag,**compare(rows,metric,a)))
assert not list(db.execute('select t.trial_id from trials t join calls c using(trial_id) group by 1 having sum(c.tokens)!=t.tokens or count(*)<>t.generation+t.planning'))
assert db.execute('select count(*) from calls').fetchone()[0]==db.execute('select count(*) from trace').fetchone()[0]
for table in ['trials','calls','attempts','delivery','planning','aux_calls','held_summary','human_cost']:
    rows=list(map(dict,db.execute('select * from '+table)));write(out/(table+'.csv'),rows);print(table,len(rows))
write(out/'summary.csv',summary);write(out/'paired.csv',paired)
for t,sql in [('shipping','select model,arm,count(*) n,sum(core) core,sum(strict) strict,sum(all_strict) all_strict from delivery group by model,arm'),('repair','select model,arm,recovery,count(*) n from trials where recovery!="" group by model,arm,recovery'),('planning_summary','select model,layer,mode,count(*) n,avg(recall) recall,avg(rhr) rhr,sum(complete) complete from planning group by model,layer,mode')]:write(out/(t+'.csv'),list(map(dict,db.execute(sql))))
if final:
    assert {r['id'] for r in load(ROOT/'matrix.csv')}=={r[0] for r in db.execute('select trial_id from trials')}
    assert set(switch['packy'].values())=={r[0] for r in db.execute("select response_id from gpt55_calls where provider='Packy'")}
    assert db.execute('select count(*) from planning').fetchone()[0]==1200
    assert db.execute('select count(*) from aux_trace').fetchone()[0]==1551
assert db.execute('pragma integrity_check').fetchone()[0]=='ok';db.close();print('COMPLETE',out.name)
