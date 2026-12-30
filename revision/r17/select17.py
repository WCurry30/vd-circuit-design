"""R17: unchanged two-candidate Full, controlled removal before candidate generation, blinded A/B."""
from run17 import ROOT,OUT,PRO,DEV,LAST,CASES,STOP,read,save,install,fetch,sys,ThreadPoolExecutor,deepcopy,r6_run,r8_cache,r2_common,frozen
import json,re,shutil
from types import SimpleNamespace
from r3_synthesis import Timed
from openai.types.chat import ChatCompletion
D=ROOT/'selection';V=ROOT/'replay/selection'
CHOICE=OUT/'revised8/choice';BOARD='board_highpass_050'

def setup():
    assert frozen()==229
    data={x['task']:x for x in read(LAST/'contrast/archive_sources.json') if x['mode']=='full'}
    tasks={}
    for q in read(CHOICE/'protocol.json')['tasks']:
        t=q['t']; x=data[t]; is_e=q['layer']=='electrical';req=x['requirement']
        if is_e:assert t in CASES and CASES[t]['user_requirement']==req,t
        seed=PRO['blocks']['1']['seeds'][t] if is_e else x['records'][0][0]['seed']
        assert x['records'][0][0]['model']!=PRO['model']
        tasks[t]=dict(layer=q['layer'],requirement=req,seed=seed,A=q['A'],B=q['B'],choose_seed=q['seed'],gold=x['gold'],source=x['source'])
    assert len(tasks)==50 and len(set(tasks)&set(CASES))==20
    for layer in ('board','electrical'):
        ix=[r['A'] for r in tasks.values() if r['layer']==layer];assert ix.count(0)==ix.count(1)
    save(D/'design.json',dict(tasks=tasks,model=PRO['model'],cap=240,
         arms={'full':'Frozen first-repeat electrical and 30 board plans, 2 candidates each',
         'no_elaboration':'No expansion call. Remove advisory section before both candidates, rank with original requirement, same candidate seeds and clarification.',
         'first':'Full candidate index zero, even if invalid',
         'no_exact':'Freeze Full selection, disable registry and all collection.get lib_id responses, allow vector fallback with unchanged type and pin checks',
         'registry_off':'Freeze selection. Only disable the registry. Direct lib_id and structured aliases retained.',
         'chooser':'Single V4 choice from balanced A/B, no labels or scores. Unparseable choice counts as zero.'},
         metrics='Per-task means by layer. Invalid plans score zero, no queries score zero hit rate. Costs include both candidates. One board_highpass_050 demonstration under inherited R2 fixture, cap 3 extra synthesis requests if inventory compatible.'))
    print('Ready',len(tasks))

class RemoveSummary:
    def __init__(self,inner,req,seed):self.inner=inner;self.req=req;self.seed=seed
    def call(self,t,a,s,**kw):
        if kw['seed']==self.seed:
            # Local stand-in makes the unchanged scorer use the original requirement.
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.req))])
        key='\nComponent-role summary (advisory):\n'+self.req
        text=kw['messages'][-1]['content']; assert text.count(key)==1
        kw['messages'][-1]['content']=text.replace(key,'')
        return self.inner.call(t,a,s,**kw)

def guard(meter,folder,row,req):
    name=meter.root.name;t=row['task'];j=row['ordinal']
    assert req['model']==PRO['model'] and row['stage']=='planning'
    assert name in ('full','no_elaboration','chooser')
    info=tasks[t]
    if name=='chooser':assert j==1 and row['arm']=='pure' and req['seed']==info['choose_seed']
    else:assert row['arm']=='full' and req['seed']==info['seed']+j-int(name=='full')
    # Older R2 exports have no timing. Never invent a duration for a reused answer.
    if not verify and name=='full' and t==BOARD:
        for branch in ('board_bound','board_final','board_structured','board_fresh','board'):
            old=OUT/'revised2'/branch/t/'full'/folder.name
            if (old/'request.json').exists() and read(old/'request.json')==req:
                m=read(old/'meter.json');y=read(old/'response.json');assert all(m[k]==v for k,v in row.items()) and y['model']==req['model']
                row.update(m);save(folder/'meter.json',m);save(folder/'response.json',y);save(folder/'timing.json',dict(seconds=None))
                save(folder/'origin.json',dict(reused=True,path=str(old.relative_to(OUT)),why='exact highpass request'))
                return ChatCompletion.model_validate(y)
    return fetch(meter,folder,row,req,verify or (name=='full' and t in CASES))

def one(pair):
    t,name=pair
    if STOP.exists():return
    root=(V if verify else D)/name
    if (root/t/'complete.json').exists():return
    try:
        x=tasks[t];req=x['requirement'];seed=x['seed']; choice=name=='chooser';a='pure' if choice else 'full'
        d=root/t/a;d.mkdir(parents=True)
        m=Timed(root,[t],[a],True)
        m.reuse_roots=[str((D/name).relative_to(OUT))] if verify else (['revised14/patch12/main/1'] if name=='full' and t in CASES else ['revised8/choice/samples'] if choice else [])
        m.cap={'full':3,'no_elaboration':2,'chooser':1}[name]
        if not choice:
            meter=m if name=='full' else RemoveSummary(m,req,seed)
            plan,lib=r6_run.plan_full(meter,t,req,seed,d,cat)
            save(d/'plan.json',plan);save(d/'retrieved.json',lib)
            assert len(m.log)==m.cap
            if name=='full' and t in CASES:
                for f in ['candidates.json','decision.json','retrieved.json']:
                    assert read(d/f)==read(DEV/'main/1'/t/'full'/f),(t,f)
            if name=='no_elaboration':assert read(d/'candidates.json')['summary']==req
        else:
            c=read(root.parent/'full'/t/'full/candidates.json');msgs=read(CHOICE/'prompts'/f'{t}.json')
            body=dict(requirement=req,summary=c['summary'],options={k:c['candidates'][x[k]].get('plan') for k in ('A','B')})
            msgs[1]['content']=json.dumps(body,ensure_ascii=False,separators=(',',':'))
            assert not re.search(r'"(?:golden_components|score|selected|matched|recall|component_recall)"\s*:',msgs[1]['content'])
            decision=m.call(t,a,'planning',msgs,x['choose_seed'],max_tokens=16,temperature=0).choices[0].message.content.strip().upper()
            save(d/'choice.json',dict(answer=decision,index=x[decision] if decision in ('A','B') else None))
        save(root/t/'complete.json',m.log)
        if verify:
            for f in [*d.glob('*.json'),root/t/'complete.json']:assert read(f)==read(D/f.relative_to(V)),f
        print('OK',name,t)
    except Exception:
        (ROOT/'SELECT_STOP').touch();raise

if __name__=='__main__':
    cmd=sys.argv[1]
    if cmd=='setup':setup();sys.exit()
    assert cmd in ('run','verify');verify=cmd=='verify';tasks=read(D/'design.json')['tasks']
    cat=install(PRO['model']);r8_cache.restored=guard
    def safe(pair):
        if not (ROOT/'SELECT_STOP').exists():one(pair)
    with ThreadPoolExecutor(int(sys.argv[2])) as pool:
        for names in (['full','no_elaboration'],['chooser']):
            list(pool.map(safe,[(t,n) for t in tasks for n in names]))
            assert not (ROOT/'SELECT_STOP').exists() and not STOP.exists()
    print('COMPLETE',verify)
