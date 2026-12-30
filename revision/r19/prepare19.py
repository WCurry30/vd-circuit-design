from route19 import *
import sys,collections
sys.path.insert(0,'revision/r17')
from run17 import OUT,PRO,S,CASES,read,save,frozen
from archive import trials,FINAL
assert frozen()==229
slots=read(OUT/'revised16/baseline_protocol.json')['slots'];plans=read(OUT/'revised17/selection/design.json')['tasks']
base={(x['k'],x['t'],x['a']):x['messages'] for x in slots}
counts=collections.Counter();compare=[]
for (tag,t,k,a),d,old,_ in trials():
    if tag not in MODELS or a not in ('direct','spicepilot'):continue
    orig=read(d/'attempt_1/prompt.json');key=(str(k),t,a);msg=base[key]
    if orig!=msg:counts[tag,a,'original messages differ']+=1
    for f in sorted(d.glob('calls/call_*/request.json')):
        req=read(f);j=int(f.parent.name.split('_')[-1]);seed=PRO['blocks'][str(k)]['seeds'][t]+j-1
        new=payload(tag,dict(messages=msg,seed=seed,temperature=.3,max_tokens=3072,extra_body={'enable_thinking':False}))
        diff=sorted(x for x in set(req)|set(new) if req.get(x)!=new.get(x))
        counts[tag,a,','.join(diff)]+=1;compare.append(dict(model=tag,arm=a,old=str(f.relative_to(FINAL)),diff=diff))
assert not any(not x['diff'] for x in compare)
print(counts)
save(ROOT/'submission_check.json',compare)
jobs={}
for tag in MODELS:
    records=[]
    for k,p in PRO['blocks'].items():
        for t in p['tasks']:
            reuse=tag in ('v32','qwen38') or (tag=='gpt55' and k=='2' and t in S['tasks'])
            g=['reuse'] if reuse else p['orders'][t]
            records.append([k,t,g]);records.extend([[k,t,[a]] for a in ('direct','spicepilot')])
    jobs[tag]=records
print({t:sum(len(x[2]) for x in g) for t,g in jobs.items()})
save(ROOT/'protocol.json',dict(jobs=jobs,models=MODELS,routes=URL,frozen=229,baseline='revised16/baseline_protocol.json',selection='revised17/selection/design.json',source='revised14/patch12/qualify/protocol.json',notes='20 x 3 x 7 per model. R17 900 primary slots and R18 40 reuse. R16 six ablations on V4 only. Preserve separate two five-arm held-out sets. Reuse first-repeat electrical plans; first and no_exact from recorded candidates. R17 chooser diagnostic on V4 only. Stop each arm at acceptance or 3 generations. Preplanning separate. Do not replace failed designs.'))
