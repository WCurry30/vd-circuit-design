"""Build the post-hoc interface branch from the locked R19 ledger and verified changed trajectories."""
import sys
sys.path.insert(0,'revision/r19')
import sys,sqlite3,statistics,collections,json,math
from run19 import ROOT,OUT,PRO,CASES,limits,policy,read,save,r6_run,base,design,Path
from report17 import price,expected,compare,names,flags,check_xml,classify,write,load,frozen
from r9_audit import origin
from route19 import URL,SF,MODELS,payload

assert frozen()==229
switch=read(ROOT/'aigc55.json')
OLD=ROOT
ROOT=OUT/'revised21'
out=ROOT/sys.argv[1];out.mkdir();final=sys.argv[1]=='combined'
db=sqlite3.connect(out/'replay.sqlite');db.row_factory=sqlite3.Row
old=OLD/'combined/replay.sqlite'
with sqlite3.connect(old.as_uri()+'?mode=ro',uri=True) as c:c.backup(db)
db.execute('attach database ? as prev',(old.as_uri()+'?mode=ro',))
scope=read(ROOT/'scope.json')['jobs']
def add(table,data):
    db.execute('insert into '+table+'('+','.join('"'+k+'"' for k in data)+') values('+','.join(':'+k for k in data)+')',data)
def collect(tag,folder,shared):
    q,m,y=(read(folder/(name+'.json')) for name in ('request','meter','response'))
    src=origin(folder)
    rid=y['id']
    prev=db.execute('select * from prev.raw where response_id=?',(rid,)).fetchone()
    if prev:
        assert json.loads(prev['request'])==q and json.loads(prev['meter'])==m and json.loads(prev['response'])['choices'][0]['message']['content']==y['choices'][0]['message']['content']
        row=db.execute('select * from prev.trace where response_id=? and model=? and k=? and t=? and arm=? and slot=?',(rid,tag,folder.parts[-4],folder.parts[-3],folder.parts[-2],folder.name)).fetchone()
        assert row is not None and (m['stage']=='planning' or m['arm']=='reuse')
        return dict(slot=folder.name,response_id=rid,path=str(folder.relative_to(OUT)),source=row['source'],fresh=0,**{k:row[k] for k in ('tokens','input','output','cached','cny','nocache')}),m,q
    assert src.is_relative_to(ROOT) and not shared and m['stage']=='generation'
    assert tag in scope and not tag.startswith('gpt')
    wire=read(src/'wire.json');a=read(src/'upstream.json');u=a['usage']
    version=MODELS[tag]
    assert y['id']==rid and a['model']==m['model']==q['model']==y['model']==version
    assert q['seed']==m['seed'] and a['choices'][0]['message']['content']==y['choices'][0]['message']['content']
    ref=payload(tag,q)
    assert wire==ref and u['total_tokens']==m['tokens']==m['input']+m['output'] and u['prompt_tokens']==m['input'] and u['completion_tokens']==m['output']
    fee,nocache=price(q,y,m) if URL[tag]==SF else (None,None)
    enc=lambda x:json.dumps(x,ensure_ascii=False)
    data=dict(response_id=rid,request=enc(q),response=enc(a),meter=enc(m),wire=enc(wire),batch='revised21')
    add('raw',data)
    return dict(slot=folder.name,response_id=rid,path=str(folder.relative_to(OUT)),source=str(src.relative_to(OUT)),fresh=1,tokens=m['tokens'],input=m['input'],output=m['output'],cached=m['cached'],cny=fee,nocache=nocache),m,q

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


for tag,jobs in scope.items():
    home=ROOT/tag
    if final:
        assert not (home/'STOP').exists() and not (home/'REPLAY_STOP').exists()
    for k,t,arms in jobs:
        p=home/'live/main'/k/t
        dest=home/'replay/main'/k/t
        if not (dest/'meter.json').exists():
            assert not final,(tag,k,t)
            continue
        assert read(p/'meter.json')==read(dest/'meter.json')
        for pat in ('*/history.json','*/result.json','*/attempt_*/binding_gate.json','*/attempt_*/adapter_delta.json','*/fallback.json','*/plan.json','*/retrieved.json','*/candidates.json','*/*/request.json','*/*/response.json'):
            for f in p.glob(pat):assert read(f)==read(dest/f.relative_to(p)),str(f)
        for arm in sorted(arms,key=lambda a:a=='equal_call'):
            tid=f'dev/{tag}/{k}/{t}/{arm}'
            assert db.execute('select count(*) from trials where trial_id=?',(tid,)).fetchone()[0]==1
            for table in ('calls','delivery','attempts','trials'):
                db.execute('delete from '+table+' where trial_id=?',(tid,))
            process(tag,k,t,arm,p/arm)
    db.commit();print('indexed',tag)
# Preserve inactive response IDs in R19 only. The raw table here contains unique active IDs.
db.execute('delete from raw where response_id not in (select response_id from calls union select response_id from aux_calls)')
updates=load(ROOT/'selection/changed.csv')
for r in updates:
    fields=(r['model'],r['task'],r['mode'])
    assert db.execute('delete from planning where model=? and task=? and mode=? and valid=0',fields).rowcount==1
    add('planning',r)
db.execute("update planning set selected=cast(nullif(selected,'') as integer),valid=cast(valid as integer),queries=cast(queries as integer),hits=cast(hits as integer),rhr=cast(rhr as real),recall=cast(recall as real),complete=cast(complete as integer)")
if final:
    for row in db.execute("select * from planning where mode='full' and layer='electrical'"):
        key=f"dev/{row['model']}/1/{row['task']}/full"
        rec=db.execute("select evidence,generation from trials where model=? and t=? and k='1' and arm='full'",(row['model'],row['task'])).fetchone()
        if not rec['evidence'].startswith('revised21/'):continue
        trial=OUT/rec['evidence']
        assert read(trial/'fallback.json')['selected']==row['selected']
        assert [v['lib_id'] if v else None for v in read(trial/'retrieved.json').values()]==json.loads(row['ids']),key
    assert not list(db.execute("select * from sources s join trials t using(trial_id) where versions<>1 and t.model<>'gpt55'"))
    assert not list(db.execute('select * from held_trials except select * from prev.held_trials'))
    assert not list(db.execute('select * from prev.held_trials except select * from held_trials'))
    assert not list(db.execute("select * from trials where evidence not like 'revised21/%' except select * from prev.trials"))
delta=list(map(dict,db.execute("""select a.trial_id,a.model,a.arm,a.k,a.t,b.effective old_effective,a.effective new_effective,b.generation old_n,a.generation new_n,b.tokens old_tokens,a.tokens new_tokens,b.filtered old_filtered,a.filtered new_filtered, b.evidence original,a.evidence updated from trials a join prev.trials b using(trial_id) where a.evidence like 'revised21/%'""")))
if delta:write(out/'delta.csv',delta)
if final:assert len(delta)==sum(len(arms) for jobs in scope.values() for k,t,arms in jobs)
print('Changed trials',len(delta))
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
    assert {r['id'] for r in load(OLD/'matrix.csv')}=={r[0] for r in db.execute('select trial_id from trials')}
    assert set(switch['packy'].values())=={r[0] for r in db.execute("select response_id from gpt55_calls where provider='Packy'")}
    assert db.execute('select count(*) from planning').fetchone()[0]==1200
    assert db.execute('select count(*) from aux_trace').fetchone()[0]==1551
assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
db.commit()
db.close()
with sqlite3.connect((out/'replay.sqlite').as_uri()+'?mode=ro',uri=True) as check:
    assert check.execute('select count(*) from raw where response_id not in (select response_id from calls union select response_id from aux_calls)').fetchone()[0]==0
    assert check.execute('select sum(valid) from planning').fetchone()[0]==sum(int(r['valid']) for r in load(out/'planning.csv'))
print('COMPLETE',out.name)
