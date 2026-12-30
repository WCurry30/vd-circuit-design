"""Only the original two unsatisfied slots, independently of the in-flight third task."""
import os,time,sys
os.environ['EDA_API_TIMEOUT']='900'
import run17 as r
from run17 import ROOT,OUT,read,save,sys,r2_common,pilot_revised,r8_cache
from concurrent.futures import ThreadPoolExecutor
base=ROOT/'awaited';assert not (ROOT/'interrupted_local').exists() and (ROOT/'STOP').exists()
model=r.MODELS['qwen38'];r2_common.REQUEST=pilot_revised.REQUEST=pilot_revised.RETURN=model
r8_cache.ROOT=base
assert r.frozen()==229
reqs=read(ROOT/'rewindtimeout/verified.json')['next_requests'][:2]
assert all(q.endswith('generation_3') for q in reqs)
def worker(q):
    prev=ROOT/'interrupted_timeout'/q
    assert (prev/'request.json').exists() and not (prev/'response.json').exists()
    req=read(prev/'request.json');assert req['model']==model
    a=prev.parent.name;t=prev.parent.parent.name
    meter=r2_common.Ledger(base/'qwen38/3',[t],[a],True);meter.read_only=False;meter.reuse_roots=[]
    meter.log=[read(prev.parent/f'generation_{j}/meter.json') for j in (1,2)]
    assert req['seed']==r.PRO['blocks']['3']['seeds'][t]+2
    begin=time.monotonic();r2_common.Ledger.call(meter,t,a,'generation',req['messages'],req['seed'])
    save(base/q/'timing.json',dict(seconds=time.monotonic()-begin))
    assert read(base/q/'request.json')==req
    print('ANSWERED',q)
def check(meter,folder,row,req):
    assert req==read(ROOT/'interrupted_timeout'/folder.relative_to(base)/'request.json')
    return r.b.original(meter,folder,row,req)
r8_cache.restored=check
with ThreadPoolExecutor(2) as p:list(p.map(worker,reqs))
(base/'DONE').touch()
