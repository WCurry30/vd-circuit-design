"""Server-side audit of actual exports and failure feedback. Never executes generated code."""
import csv,json,sqlite3,sys
from pathlib import Path
from collections import Counter
out=Path('experiment_results/todaes').resolve()
root=out/'revised21'
src=out/sys.argv[1]/'combined'
dest=root/sys.argv[2]
read=lambda f:json.loads(f.read_bytes())

def save(name,items):
    with (dest/(name+'.csv')).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(items[0]))
        w.writeheader()
        w.writerows(items)

cases=read(Path('revision/r14/synthesis_20.json'))['cases']
with (out/'revised12/upstream12.csv').open(encoding='utf-8-sig',newline='') as f:
    upstream=list(csv.DictReader(f))
assert len(upstream)==15 and len(cases)==20
compat=[]
for x in cases:
    assert 'Do not include, redefine or invent model/subcircuit definitions' in x['interface']
    for cell in upstream:
        assert min(int(cell[k]) for k in ['models','voltage_sources','mos_devices'])>0
        compat.append(dict(task=x['id'],topology=x['topology'],**cell,unmodified_allowed=0,conflict='local model definitions forbidden by task interface'))
con=sqlite3.connect((src/'replay.sqlite').as_uri()+'?mode=ro',uri=True)
con.row_factory=sqlite3.Row
stats=[]
for r in con.execute("select * from trials where arm in ('feedback','reuse') order by model,arm,k,t"):
    d=out/r['evidence']
    h=read(d/'history.json')
    assert len(h)==r['generation']
    chosen=read(d/'selection.json') if (d/'selection.json').is_file() else []
    assert not chosen or (r['arm']=='reuse' and set(chosen)<=set(['rc_branch','resistor_pair','parallel_rc']))
    n=Counter()
    for j,step in enumerate(h,1):
        folder=d/('attempt_'+str(j))
        if j>1:
            messages=read(d/f'generation_{j}/request.json')['messages']
            assert messages[-1]['role']=='user' and messages[-2]['role']=='assistant'
            assert messages[-2]['content']==read(d/f'generation_{j-1}/response.json')['choices'][0]['message']['content']
            assert messages[-1]['content'] and not h[j-2]['passed']
            n['circuit_feedback' if h[j-2]['deck'] else 'execution_feedback']+=1
        if (folder/'adapter_delta.json').is_file():n['adjusted_attempts']+=1
        if step['deck']:n['decks']+=1
        events=step.get('events') or []
        if events:
            assert chosen and read(folder/'equivalent.json')['same'] and read(folder/'events.json')==events
            assert len(events)==len(read(folder/'instances.json')) and all(e['expanded'] for e in events)
            n['expanded_instances']+=len(events)
            n['expanded_attempts']+=1
            if step['passed']:n['accepted_with_cell']=1
    assert n['circuit_feedback']+n['execution_feedback']==max(0,len(h)-1)
    tags=['execution_feedback','circuit_feedback','adjusted_attempts','decks','expanded_instances','expanded_attempts','accepted_with_cell']
    stats.append(dict(model=r['model'],arm=r['arm'],trial_id=r['trial_id'],n=1,selector_failed=int(not h),selected=int(bool(chosen)),generated=len(h),effective=r['effective'],expanded_trials=int(bool(n['expanded_instances'])),**{k:n[k] for k in tags},source=r['evidence']))
assert len(stats)==720
summary=[]
for m,a in sorted({(s['model'],s['arm']) for s in stats}):
    block=[s for s in stats if (s['model'],s['arm'])==(m,a)]
    assert len(block)==60
    summary.append(dict(model=m,arm=a,**{k:sum(s[k] for s in block) for k,v in block[0].items() if isinstance(v,int)}))
dest.mkdir()
save('upstream_scope',compat)
save('analog_trials',stats)
save('analog_summary',summary)
print('Checked',len(stats),'trials',len(compat),'model-contract pairs')
