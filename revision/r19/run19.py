"""R19 incremental matrix. No changes to the R14 solver or the shared evaluator."""
import sys,shutil,time,threading,os
from receive19 import receive
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from route19 import CONFIG,ROOT,MODELS,URL,SF,payload,error,client,httpx,Path,json
sys.path.insert(0,'revision/r17')
from run17 import b, OUT, PRO, S, ARMS, read, save, r6_run, r2_common, pilot_revised, revised_catalog, r8_cache,CASES
from openai.types.chat import ChatCompletion
from baselines16 import Timed,export,_extract_code
import select17
policy=read(ROOT/'resumed.json');assert policy['routes']==URL and policy['models']==MODELS
base={(x['k'],x['t'],x['a']):x['messages'] for x in read(b.ROOT/'baseline_protocol.json')['slots']}
design=read(OUT/'revised17/selection/design.json')['tasks']
limits={**PRO['limits'],'direct':[0,3],'spicepilot':[0,3]}
r2_common.LIMITS.update({a:(0,3) for a in ('direct','spicepilot')})
lock=threading.Lock()

def init(tag,mode,catalog_root=None):
    global snapshot,live,stop,home,dest,api,cat,agent,routing
    agent=tag;live=mode=='live';home=ROOT/tag;dest=home/mode;stop=home/('STOP' if live else 'REPLAY_STOP')
    dest.mkdir(parents=True,exist_ok=True)
    snapshot=MODELS[tag]
    if tag.startswith('gpt') or tag=='qwen36':
        probe=read(ROOT/(tag+'_probe.json'))['result'];snapshot=probe['model']
        assert probe['choices'][0]['message']['content'].strip()=='OK' and probe['usage']['total_tokens']>0
        if tag=='qwen36':assert snapshot==MODELS[tag]
    if tag.startswith('gpt'):assert snapshot==policy['snapshot'][tag]
    assert not stop.exists()
    if tag=='gpt55':
        routing=switch=read(ROOT/'aigc55.json')
        assert switch['new_route']==URL['gpt4o']==policy['prior_gpt55']['route']
        assert switch['previous']==URL[tag] and snapshot==switch['previous_version']
        snapshot=switch['expected'];assert snapshot==policy['prior_gpt55']['version']
        URL[tag]=switch['new_route']
        if live:api=client('gpt4o')
    elif live:api=client(tag)
    r2_common.REQUEST=pilot_revised.REQUEST=pilot_revised.RETURN=snapshot
    b.install();revised_catalog.ROOT=catalog_root or dest;r8_cache.ROOT=home if live else dest
    from boundary19 import install as install_alias_guard
    install_alias_guard(r2_common)
    if tag=='gpt55':
        # Logical request model must be the returned snapshot, even for preserved calls.
        store=r2_common.save
        def store_request(path,data):
            if path.name=='request.json' and path.is_relative_to(dest) and str(path.parent.relative_to(dest)) in switch['packy']:
                assert data['model']==snapshot
                data['model']=switch['previous_version']
            return store(path,data)
        r2_common.save=store_request
    original=pilot_revised.Meter.__init__
    def isolated(self,root,active):
        original(self,root,False);self.live=active;self.send=None
    pilot_revised.Meter.__init__=isolated;r8_cache.restored=guard
    cat=None
    if tag not in ('v32','qwen38') or sys.argv[4]!='main':
        if not (revised_catalog.ROOT/'scratch_db').exists():shutil.copytree(b.ROOT/'scratch_db',revised_catalog.ROOT/'scratch_db')
        cat=r6_run.Catalog();r6_run.Catalog=lambda:cat;r2_common.encoder()

def wire_send(req,folder):
    wire=payload(agent,req)
    if agent=='gpt4o':
        assert snapshot==read(ROOT/'gpt4o_pin.json')['result']['model'];wire['model']=snapshot
    save(folder/'wire.json',wire)
    for i in range(3):
        assert not stop.exists()
        try:
            stream=agent in ('qwen36','qwen38') or (agent=='v32' and i>0)
            if stream:
                r,a=receive(api,URL[agent]+'/chat/completions',wire,folder,i)
            else:
                r=api.post(URL[agent]+'/chat/completions',json=wire)
                a=r.json() if r.status_code==200 and 'json' in r.headers.get('content-type','') else None
        except httpx.TransportError as exc:err=dict(error=type(exc).__name__)
        else:
            if a and a.get('choices'):
                save(folder/'upstream.json',a);u=a.get('usage') or {};v=a['choices'][0]
                assert a.get('id') and a.get('model')==snapshot and v['finish_reason'] in ('stop','length') and v['message']['content'].strip(),(a.get('model'),v['finish_reason'])
                assert u['prompt_tokens']>0 and u['completion_tokens']>0 and u['total_tokens']==u['prompt_tokens']+u['completion_tokens']
                if u.get('prompt_cache_hit_tokens') is None and (u.get('prompt_tokens_details') or {}).get('cached_tokens') is None:
                    save(folder/'cache_unknown.json',dict(missing=True,accounting='No cache discount assumed'));u['prompt_cache_hit_tokens']=0
                return ChatCompletion.model_validate(a)
            err=error(r) if not stream or r.status_code!=200 else dict(status=200,error="stream interrupted")
            if not (stream and r.status_code==200) and r.status_code not in (429,500,502,503,504) or any(x in err.get('matched',()) for x in ('quota','balance','余额','额度','insufficient','permission','model_not_found')):
                save(folder/'error.json',err);raise RuntimeError(err)
        save(folder/f'retry_{i+1}.json',err)
        if i==2:raise RuntimeError(err)
        time.sleep(10*(i+1))

def guard(meter,folder,row,req):
    historical=agent=='gpt55' and str(folder.relative_to(dest)) in routing['packy']
    assert req['model']==(routing['previous_version'] if historical else snapshot) and req['extra_body']=={'enable_thinking':False} and req['seed']==row['seed']
    j=row['ordinal'];t=row['task'];a=row['arm'];gen=row['stage']=='generation';k=meter.root.name
    assert j<=limits[a][int(gen)] and not stop.exists()
    if k in ('full','no_elaboration'):
        assert not gen and a=='full' and j<=(3 if k=='full' else 2) and req['seed']==design[t]['seed']+j-int(k=='full')
    else:
        p=PRO['blocks'][k];assert req['seed']==p['seeds'][t]+j-1+(p['control_offset'][t] if a=='equal_call' else 0)
        if gen:assert req['max_tokens']==3072 and req['temperature']==.3
    meter.read_only=not live
    roots=meter.reuse_roots
    meter.reuse_roots=[path for path in roots if (OUT/path/folder.relative_to(meter.root)/"response.json").is_file()]
    hit=b.original(meter,folder,row,req)
    meter.reuse_roots=roots
    if historical:assert hit is not None and hit.id==routing['packy'][str(folder.relative_to(dest))]
    if hit is not None:return hit
    assert live and not (k=='full' and t in CASES)
    def issue(**kw):
        assert req==kw
        try:return wire_send(req,folder)
        except Exception as exc:
            stop.touch();print('STOP',folder,type(exc).__name__,str(exc)[:150] if isinstance(exc,(RuntimeError,AssertionError)) else '');raise
    meter.send=issue

def origins(root,t):
    rel=root.relative_to(dest)
    if not live:return [str((home/'live'/rel).relative_to(OUT))]
    return [str((d/rel).relative_to(OUT)) for d in sorted(home.glob('interrupted_*'),reverse=True) if (d/rel/t).exists()]

def single(root,t,k,a):
    d=root/t/a;d.mkdir(parents=True);m=Timed(root,[t],[a],True);m.reuse_roots=origins(root,t)
    h=[];seed=PRO['blocks'][k]['seeds'][t]
    for j in range(1,4):
        w=d/f'attempt_{j}';w.mkdir();ans=m.call(t,a,'generation',base[k,t,a],seed+j-1).choices[0].message.content
        try:text=_extract_code(ans,'(?:spice|sp)') if a=='direct' else export(ans,[],w)[0]
        except (ValueError,KeyError,TypeError) as exc:text=None;passed=False;msg=r2_common.redact(str(exc))[:240]
        else:
            ev=r2_common.score2(text,CASES[t],w);passed=ev['passed'];msg=r2_common.redact(ev.get('detail') or '')
        h.append(dict(attempt=j,deck=text,feedback=msg,passed=passed))
        if passed:break
    save(d/'history.json',h);save(d/'result.json',r6_run.result(t,a,h));save(root/t/'meter.json',m.log)
    print('DONE',t,a,passed)

def plan(root,t,name):
    d=root/t/'full';d.mkdir(parents=True);x=design[t];seed=x['seed'];req=x['requirement']
    m=Timed(root,[t],['full'],True);m.reuse_roots=origins(root,t);m.cap=3 if name=='full' else 2
    if name=='full' and t in CASES:
        m.read_only=True;m.reuse_roots.append(('revised17/'+agent+'/1') if agent in ('qwen38','v32') else 'revised19/'+agent+'/live/main/1')
    if name=='full' and t in CASES:
        ref=OUT/m.reuse_roots[-1]/t/'full'
        for f in ('retrieved.json','candidates.json','decision.json','plan.json'):
            if (ref/f).is_file():shutil.copyfile(ref/f,d/f)
        save(d/'linked.json',dict(origin=str(ref.relative_to(OUT))))
        for j in range(1,4):m.log.append(read(ref/f'planning_{j}/meter.json'))
    else:
        tool=m if name=='full' else select17.RemoveSummary(m,req,seed)
        p,lib=r6_run.plan_full(tool,t,req,seed,d,cat);save(d/'plan.json',p);save(d/'retrieved.json',lib)
    assert len(m.log)==m.cap;save(root/t/'meter.json',m.log)

def verify_group(d):
    ref=home/'live'/d.relative_to(dest)
    selection=d.relative_to(dest).parts[0]=='selection'
    for pat in ('*/history.json','*/result.json','*/attempt_*/binding_gate.json','*/retrieved.json','*/candidates.json','*/*/request.json','*/*/response.json','*/*/meter.json','meter.json'):
        for f in ref.glob(pat):
            old=read(f);new=read(d/f.relative_to(ref))
            if old==new:continue
            if not selection or f.name not in ('retrieved.json','candidates.json'):raise AssertionError(str(f))
            if f.name=='candidates.json':assert old['summary']==new['summary'] and old['candidates']==new['candidates']
    if selection:
        diff={}
        for name in ('retrieved.json','candidates.json','decision.json','plan.json'):
            a,b=(base/'full'/name for base in (ref,d))
            assert a.exists()==b.exists(),str(a)
            if not a.exists() or read(a)==read(b):continue
            if name=='retrieved.json':
                x,y=read(a) or {},read(b) or {}
                diff[name]={k:[(x.get(k) or {}).get('lib_id'),(y.get(k) or {}).get('lib_id')] for k in set(x)|set(y) if x.get(k)!=y.get(k)}
            else:diff[name]=[read(path/'full/candidates.json')['selected'] for path in (ref,d)]
        if diff:
            p=d/'lookup_drift.json'
            if not p.exists():save(p,diff)
            assert read(p)==diff

def work(job):
    if stop.exists():return
    k,t,arms=job;a=arms[0];sel=k in ('full','no_elaboration');solo=a in ('direct','spicepilot')
    root=dest/'selection'/k if sel else dest/(a if solo else 'main')/k
    root.mkdir(exist_ok=True,parents=True);d=root/t
    if (d/'meter.json').is_file():
        if not live:verify_group(d)
        return
    try:
        assert not d.exists(),str(d)
        if sel:plan(root,t,k)
        elif solo:single(root,t,k,a)
        else:
            cfg=deepcopy(PRO['blocks'][k]);cfg['orders'][t]=arms;cfg['origins'][t]=origins(root,t);cfg['read_only']=not live
            r6_run.run_task(root,cfg,t)
        if not live:verify_group(d)
    except Exception:stop.touch();raise

if __name__=='__main__':
    tag,mode,n,phase=sys.argv[1:5];assert mode in ('live','replay') and phase in ('main','selection','both')
    init(tag,mode);jobs=policy['jobs'][tag];plans=[[name,t,['full']] for name in ('full','no_elaboration') for t in design]
    with ThreadPoolExecutor(int(n)) as pool:
        if phase!='selection':
            if live and tag in ('gpt55','gpt4o','qwen36'):
                work(jobs[1]);d=dest/'direct'/jobs[1][0]/jobs[1][1]/'direct';assert read(d/'result.json')['generations']>0 and read(d/'generation_1/meter.json')['model']==(routing['previous_version'] if tag=='gpt55' else snapshot)
            if live and tag=='gpt55':
                work(next(job for job in jobs if job[0]=='2' and job[1]=='eda_206' and job[2]==['spicepilot']))
            if live and tag=='gpt4o':
                work(next(job for job in jobs if job[0]=='2' and job[1]=='eda_006' and len(job[2])==5))
            list(pool.map(work,jobs))
        if phase!='main':list(pool.map(work,plans))
    assert not stop.exists();print('COMPLETE',tag,mode,phase)
