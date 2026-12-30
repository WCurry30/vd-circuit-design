"""Prospective paired V4 Flash study. Default is offline, using the old protocol's cached plans."""
import argparse,fcntl,random,os,hashlib,json,subprocess
from pathlib import Path
import os
from budget_replay import generate, EXPERTS, CAP, netlist_engine, MODEL_CONTRACT
from archive import ROOT, FINAL, OUT, CASES, read
from alignment_config import provider_blocks
from alignment_runner import save
from unified_benchmark import evaluate_candidate
from recoveries import rename

SOURCE=ROOT/'experiments'
STUDY=OUT/'equal_budget_v1'
ORIGINAL='deepseek-v4-flash'
EXPECTED='deepseek-flash'


def ordered_pairs():
    # Preserve task ordering, balance which method is run first across the matrix.
    order=[True,False]*30
    random.Random(24031).shuffle(order)
    for t in sorted(CASES):
        for r in range(1,4):
            yield t,r,(['full','equal_call'] if order.pop() else ['equal_call','full'])


def init_engine(provider):
    netlist_engine.API_KEY=provider['KEY']
    netlist_engine.BASE_URL=provider['URL']
    netlist_engine.MODEL_NAME=ORIGINAL
    netlist_engine.EXPLICIT_DISABLE_THINKING=True
    os.environ['EDA_API_MAX_RETRIES']='0'
    engine=netlist_engine.NetlistEngine()
    return engine


def run_arm(t,r,arm,manifest,provider):
    unit=FINAL/'records/units/v4'/t/str(r)
    dest=STUDY/t/str(r)/arm
    if (dest/'record.json').is_file():return
    expected_provider=read(SOURCE/'results/units/v4'/t/str(r)/'provider.json')
    if (expected_provider['requested_model']!=ORIGINAL or expected_provider['expected_response_model']!=EXPECTED or
        hashlib.sha256(provider['URL'].encode()).hexdigest()!=expected_provider['endpoint_sha256']):
        raise ValueError('changed provider contract')
    c=CASES[t];prep=read(unit/'preparation.json');plan=prep['plan']
    plan['elaborated_requirement']+='\nShared public interface:\n'+c['interface']+'\nPublic topology acceptance scope:\n'+manifest['public_topology_scope'][c['topology']]
    plan['model_contract']=MODEL_CONTRACT
    expert=EXPERTS[plan['circuit_type']]();expert.set_targets(plan['_benchmark_targets'])
    seed=manifest['seed_base']+int(t[-3:])*10+r
    prompt=read(unit/'full/calls/call_01/request.json')
    engine=init_engine(provider)
    history=[];usage=[];trials=[]
    send=engine.client.chat.completions.create
    def recorded(**request):
        n=len(history)+1
        if n>CAP or len(usage)!=len(history):raise RuntimeError('budget error')
        if (n==1 or arm=='equal_call') and request!=dict(prompt,seed=seed+n-1):raise RuntimeError('unexpected prompt')
        path=dest/'calls'/f'call_{n:02}'
        if path.exists():raise RuntimeError('partial trial requires audit before resuming')
        save(path/'request.json',request)
        try: response=send(**request)
        except Exception as err:
            save(path/'error.json',dict(type=type(err).__name__,status=getattr(err,'status_code',None)))
            raise RuntimeError('provider stopped: '+type(err).__name__) from None
        save(path/'response.json',response.model_dump(mode='json'))
        if response.model!=EXPECTED:raise RuntimeError('unexpected response model')
        if not response.usage or not response.usage.total_tokens:raise RuntimeError('missing usage')
        usage.append(response.usage.model_dump(mode='json'))
        return response
    engine.client.chat.completions.create=recorded
    while len(history)<CAP and not any(x['passed'] for x in history):
        n=len(history)+1;base=dest/f'attempt_{n}';base.mkdir(parents=True,exist_ok=True)
        try:code=generate(engine,expert,plan,unit/arm,arm,seed,history)
        except (ValueError,TypeError,AttributeError) as err:
            if len(usage)!=n:raise
            msg=(type(err).__name__+': '+str(err))[:1000]
            feedback='Previous generation did not return a usable deck: '+msg
            history.append(dict(attempt=n,deck=engine.last_response,feedback=feedback,passed=False))
            trials.append(dict(attempt=n,deck=None,evaluation=None,detail=msg,failure_stage='generation_parsing'))
        else:
            path=base/'submitted.cir';path.write_text(code)
            result=evaluate_candidate(path,c,base/'evaluation')
            save(base/'common_evaluation.json',result.as_dict())
            trials.append(dict(attempt=n,deck=str(path.relative_to(dest)),evaluation=result.as_dict()))
            history.append(dict(attempt=n,deck=code,feedback=result.detail,passed=result.passed))
        save(dest/'checkpoint.json',dict(attempts=trials,generation_usage=usage))
    passed=history[-1]['passed']
    texts=[(dest/x['deck']).read_text() if x['deck'] else None for x in trials]
    save(dest/'record.json',dict(task=t,repeat=r,arm=arm,passed=passed,selected_attempt=len(trials) if passed else None,
        generation_calls=len(usage),generation_usage=usage,planning_usage=prep['usage'],attempts=trials,
        first_rename=passed and len(texts)>1 and rename(texts[0],texts[-1]),last_rename=passed and len(texts)>1 and rename(texts[-2],texts[-1])))
    print(t,r,arm,len(usage),passed,flush=True)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--authorized-pairs',type=int,choices=(0,1,60),default=0)
    args=ap.parse_args();manifest=read(SOURCE/'formal_manifest.json')
    orders=list(ordered_pairs())
    assert len(orders)==60 and 'ngspice-36 ' in subprocess.check_output(['ngspice','-v'],text=True)
    if not args.authorized_pairs:
        print('offline only',orders[0],len(orders),'pairs');return
    os.umask(0o077)
    configs=provider_blocks(Path(os.environ.get('EDA_ENV_FILE', ROOT / '.env')))
    provider=configs[ORIGINAL] if ORIGINAL in configs else configs[EXPECTED]
    STUDY.mkdir(parents=True,exist_ok=True)
    with (STUDY/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        protocol=dict(model=ORIGINAL,expected=EXPECTED,source=manifest['version'],temperature=.3,thinking=False,ngspice=36,
                      cap=CAP,stop='first joint pass per arm',control='initial prompt plus seed offset',
                      preparation='paired submission snapshots',seed_base=manifest['seed_base'],order=[list(z) for z in orders])
        config=STUDY/'protocol.json'
        if config.exists() and read(config)!=protocol:raise ValueError('changed protocol')
        save(config,protocol)
        for t,r,arms in orders[:args.authorized_pairs]:
            for arm in arms:run_arm(t,r,arm,manifest,provider)

if __name__=='__main__':main()
