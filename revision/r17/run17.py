"""R17 increment. Scope is the missing development slots only, never held-out data."""
import sys, time, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'r16'))
import run16 as b
from run16 import OUT, PRO, DEV, CASES, LAST, read, save, frozen, r6_run, r8_cache, pilot_revised, r2_common, revised_catalog
ROOT=OUT/'revised17'
S=read(LAST/'slice_protocol.json')
ARMS=S['arms']
MODELS=S['models']
P=ROOT/'protocol.json'
STOP=ROOT/'STOP'

def missing():
    return [(k,t) for k,c in PRO['blocks'].items() for t in c['tasks'] if k!='2' or t not in S['tasks']]

def setup():
    assert frozen()==229 and len(missing())==50 and len(CASES)==20
    assert MODELS=={'v32':'Pro/deepseek-ai/DeepSeek-V3.2','qwen38':'Qwen/Qwen3.8-27B'}
    assert ARMS==['full','pure','feedback','equal_call'] and S['provider']==pilot_revised.PROVIDER
    for tag in MODELS:
        for k in PRO['blocks']:
            (ROOT/tag/k).mkdir(parents=True)
        for t in S['tasks']:
            assert S['seeds'][t]==PRO['blocks']['2']['seeds'][t]
            for a in ARMS:
                d=Path(tag)/'2'/t/a
                old=b.ROOT/d if (b.ROOT/d/'result.json').exists() else LAST/d
                assert read(old/'result.json')['error']!='timeout_no_response'
    save(P,dict(frozen=229,reference=PRO,previous=S,missing=missing(),arms=ARMS,models=MODELS,
        control='Use the reference offsets exactly. Separate requests. Equal cap 3, stop separately. Shared preparation billed per arm.',
        sampling='20 development tasks x 3 repeats. Restore exactly the previous 10 task slots per model. No response-based retries. Max new metered calls 1900 plus separate V4 selection study.',
        endpoints='raw/effective/filtered, loss, delivery, preparation and total consumption; cluster by task, two-sided, descriptive multiple contrasts.'))

def install(model):
    assert model in [*MODELS.values(), PRO['model']]
    r2_common.REQUEST=pilot_revised.REQUEST=pilot_revised.RETURN=model
    b.install()
    revised_catalog.ROOT=r8_cache.ROOT=ROOT
    cat=r6_run.Catalog()
    r6_run.Catalog=lambda:cat
    r2_common.encoder()
    return cat

def fetch(meter,folder,row,req,readonly):
    assert not STOP.exists() and req['extra_body']=={'enable_thinking':False}
    assert req['model']==r2_common.REQUEST and req['seed']==row['seed']
    meter.read_only=readonly
    if readonly: meter.send=None
    reply=b.original(meter,folder,row,req)
    if reply is not None:return reply
    assert not readonly and meter.send
    send=meter.send
    def retry(**kw):
        meter.send=send
        assert kw==req
        for i in range(3):
            assert not STOP.exists()
            try:return send(**kw)
            except Exception as e:
                code=getattr(e,'status_code',None); kind=type(e).__name__
                if i==2 or not (kind in ('APIConnectionError','APITimeoutError') or code in (429,502,503,504)):raise
                save(folder/f'retry_{i+1}.json',dict(error=kind,status=code,unmetered=True))
                time.sleep(10*(i+1))
    meter.send=retry

def run(tag,verify,n):
    p=read(P)
    assert p['reference']==PRO and p['previous']==S and [list(x) for x in missing()]==p['missing']
    model=MODELS[tag];install(model)
    def guard(meter,folder,row,req):
        k=meter.root.name;t=row['task'];a=row['arm'];j=row['ordinal'];gen=row['stage']=='generation'
        assert (k,t) in missing() and a in ARMS and req['model']==model
        block=PRO['blocks'][k]
        assert j<=S['limits'][a][int(gen)] and req['seed']==block['seeds'][t]+j-1+(block['control_offset'][t] if a=='equal_call' else 0)
        if gen:assert req['temperature']==0.3 and req['max_tokens']==3072
        return fetch(meter,folder,row,req,verify)
    r8_cache.restored=guard
    def work(pair):
        k,t=pair; rel=Path(tag)/k
        d=(ROOT/'replay' if verify else ROOT)/rel
        if (d/t/'meter.json').exists():return
        if STOP.exists():return
        try:
            d.mkdir(exist_ok=True,parents=True)
            cfg=deepcopy(PRO['blocks'][k]);cfg['orders'][t]=[a for a in cfg['orders'][t] if a in ARMS]
            assert set(cfg['orders'][t])==set(ARMS)
            cfg['origins'][t]=[str((ROOT/rel).relative_to(OUT))] if verify else []
            cfg['read_only']=verify
            r6_run.run_task(d,cfg,t)
            if verify:
                for pat in ('*/history.json','*/result.json','*/attempt_*/binding_gate.json','*/retrieved.json','*/candidates.json'):
                    for f in (d/t).glob(pat):assert read(f)==read(ROOT/rel/f.relative_to(d)),f
        except Exception:
            STOP.touch();raise
    with ThreadPoolExecutor(n) as pool:list(pool.map(work,missing()))
    assert not STOP.exists()
    print('COMPLETE',tag,verify)
if __name__=='__main__':
    cmd=sys.argv[1]
    if cmd=='setup':setup()
    else:
        assert cmd in ('run','verify')
        run(sys.argv[2],cmd=='verify',int(sys.argv[3]))
