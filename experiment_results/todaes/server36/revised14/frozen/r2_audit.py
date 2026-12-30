"""Join request and usage, confirm stopping rules, and isolate CE sizing in separate runs."""
from datetime import datetime,timedelta,timezone
from collections import Counter
from r2_common import R2,R1,REQUEST,CASES,TASKS,LIMITS,read,table,save,score2,json,re
from recoveries import rename
from ce_design_calculator import size_ce
from paired_stats import rows


def billing():
    prices=read(R2/'pricing.json')['model_prices']
    rates={(p['coordinateDesc'].split()[-1].startswith('2点'),p['componentCode']):float(p['realTimePriceCnyUnit'])/1000 for p in prices}
    calls=[]
    for req in sorted(R2.glob('**/request.json')):
        f=req.parent;request=read(req);response=read(f/'response.json');meter=read(f/'meter.json');u=response['usage']
        assert request['model']==response['model']==meter['model']==REQUEST and request['seed']==meter['seed']
        assert response['choices'][0]['finish_reason']=='stop' and request['extra_body']=={'enable_thinking':False}
        assert meter['tokens']==u['total_tokens']==meter['input']+meter['output'] and meter['output']==u['completion_tokens']
        h=datetime.fromtimestamp(meter['created'],tz=timezone(timedelta(hours=8))).hour;peak=2<=h<8
        i,o,c=meter['input'],meter['output'],meter['cached']
        assert i==u['prompt_tokens'] and c==u['prompt_cache_hit_tokens'] and i-c==u['prompt_cache_miss_tokens']
        a,b,d=[rates[peak,k] for k in ('input-tokens','output-tokens','cached-input-tokens')]
        path=f.relative_to(R2);calls.append(dict(batch=path.parts[0],path=str(path),**meter,estimate=round((i-c)*a+o*b+c*d,8),uncached=round(i*a+o*b,8)))
    table(R2/'calls.csv',calls)
    budgets=[]
    for name in sorted({r['batch'] for r in calls}):
        a=[x for x in calls if x['batch']==name]
        budgets.append(dict(batch=name,calls=len(a),tokens=sum(x['tokens'] for x in a),cny=round(sum(x['estimate'] for x in a),8)))
    table(R2/'batches.csv',budgets);return [x for x in calls if x['batch']=='paired']


def paired(ledger):
    path=R2/'paired';pairs=read(path/'records.json');assert len(pairs)==len(set((r['task'],r['arm']) for r in pairs))==16
    assert len(ledger)==len(read(path/'meter.json'))<=84
    old={(x['task'],x['arm']):x for x in rows('revised1/pilot_trials.csv') if x['phase']=='parse_live'}
    detail=[];allsteps=[]
    for x in pairs:
        t,a=x['task'],x['arm'];folder=path/t/a;history=read(folder/'history.json')
        assert x==read(folder/'result.json') and not any(i['passed'] for i in history[:-1]) and bool(history and history[-1]['passed'])==x['passed']
        assert all(x[k]==(x['passed'] and len(history)>1 and rename(history[j]['deck'],history[-1]['deck'])) for k,j in [('first_rename',0),('last_rename',-2)])
        calls=[v for v in ledger if (v['task'],v['arm'])==(t,a)];planning=[v for v in calls if v['stage']=='planning'];generation=[v for v in calls if v['stage']=='generation']
        assert len(generation)==len(history)<=3 and len(planning)<=LIMITS[a][0]
        assert all(r['seed']==read(path/'protocol.json')['seeds'][t]+r['ordinal']-1 for r in generation)
        if a=='full':assert len(planning)==4
        events=[];selected=read(folder/'selection.json') if (folder/'selection.json').exists() else []
        for i,item in enumerate(history,1):
            d=folder/f'attempt_{i}';ev=read(d/'score.json') if (d/'score.json').exists() else {}
            norm=read(d/'normalization.json') if (d/'normalization.json').exists() else {}
            if ev:assert ev['passed']==item['passed']
            events.extend(item.get('events',[]));same=i>1 and bool(item['deck']) and item['deck']==history[i-2]['deck']
            allsteps.append(dict(task=t,arm=a,attempt=i,passed=item['passed'],measured=ev.get('measured'),same_as_last=same,aliases=json.dumps(norm.get('renamed')),notes=json.dumps(norm.get('wiring')),feedback=item['feedback'][:640],path=str(d.relative_to(R2))))
        detail.append(dict(**x,prior=old[t,a]['passed'],first_pass=bool(history and history[0]['passed']),calls=len(calls),planning=len(planning),selected=' '.join(selected),events=json.dumps(events),plan_tokens=sum(z['tokens'] for z in planning),gen_tokens=sum(z['tokens'] for z in generation),tokens=sum(z['tokens'] for z in calls),plan_cny=round(sum(z['estimate'] for z in planning),8),gen_cny=round(sum(z['estimate'] for z in generation),8),estimate=round(sum(z['estimate'] for z in calls),8)))
    table(R2/'trials.csv',detail);table(R2/'attempts.csv',allsteps)
    summary=[];stages=[]
    for arm in LIMITS:
        items=[r for r in detail if r['arm']==arm];sub=[r for r in ledger if r['arm']==arm];n=len(items);passed=sum(r['effective'] for r in items)
        assert n==4
        values={k:round(sum(x[k] for x in sub),8) for k in ['input','output','cached','tokens','estimate','uncached']}
        summary.append(dict(arm=arm,n=n,passed=sum(x['passed'] for x in items),effective=passed,first_pass=sum(x['first_pass'] for x in items),calls=len(sub),**values,cny_per_task=round(values['estimate']/n,8),cny_per_pass=round(values['estimate']/passed,8) if passed else None,uncached_per_pass=round(values['uncached']/passed,8) if passed else None,tokens_per_pass=values['tokens']/passed if passed else None))
        categories={'planning':lambda z:z['stage']=='planning','generation':lambda z:z['stage']=='generation','first':lambda z:z['stage']=='generation' and z['ordinal']==1,'repair':lambda z:z['stage']=='generation' and z['ordinal']>1}
        if arm=='full':categories.update(summary=lambda z:z['stage']=='planning' and z['ordinal']==1,candidates=lambda z:z['stage']=='planning' and z['ordinal']>1)
        for label,predicate in categories.items():
            s=[v for v in sub if predicate(v)];stages.append(dict(arm=arm,section=label,calls=len(s),tokens=sum(z['tokens'] for z in s),estimate=round(sum(z['estimate'] for z in s),8)))
    table(R2/'stages.csv',stages);table(R2/'summary.csv',summary)


def size():
    t='eda_007';src=R2/'paired'/t/'full';raw=read(src/'history.json')[0]['deck'];work=R2/'ce_offline';work.mkdir()
    # Fix only the net alias, leaving all component values intact in the first contrast.
    named=re.sub(r'(?m)^(VCC|R1|R3) 1 ',r'\1 VCC ',raw);assert named.count(' VCC ')==3
    assert 'R3 VCC Q1C 4.7K' in named and 'RLOAD OUT 0 10K' in named
    calc=size_ce(supply_v=12,gain_magnitude=10,load_ohms=1e4,collector_current_a=12/(2*4700))
    save(work/'assumptions.json',calc);res=calc['resistors_ohms'];adjusted=named
    for ref,key in [('R1','bias_upper'),('R2','bias_lower'),('R4','emitter')]:
        adjusted,n=re.subn(r'(?m)^('+ref+r' \S+ \S+ )\S+$',lambda m:m[1]+format(res[key],'.8g'),adjusted);assert n==1
    data=[]
    for tag,text in [('raw',raw),('node_only',named),('node_and_sizing',adjusted)]:
        path=work/tag;ev=score2(text,CASES[t],path);joint=read(path/'evaluation/joint_evaluation.json')
        data.append(dict(case=tag,structure=all(joint['structure'].values()),measured=ev['measured'],passed=ev['passed'],device_values=' | '.join(x for x in text.splitlines() if x.startswith('R')),path=str(path.relative_to(R2))))
    table(R2/'ce_sizing.csv',data);print(data)

if __name__=='__main__':paired(billing());size()
