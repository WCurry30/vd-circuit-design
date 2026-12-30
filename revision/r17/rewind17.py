"""Offline reconstruction of all answered slots up to the payment stop. No live provider calls."""
import run17,sys,shutil
from run17 import ROOT,OUT,PRO,MODELS,ARMS,read,save,missing,r8_cache,r6_run,deepcopy,revised_catalog,b
from concurrent.futures import ThreadPoolExecutor
assert (ROOT/'STOP').is_file()
source=ROOT/'qwen38';target=ROOT/sys.argv[1];target.mkdir()
shutil.copytree(b.ROOT/'scratch_db',target/'scratch_db')
factory=r6_run.Catalog
class Isolated(factory):
    def __init__(self):
        revised_catalog.ROOT=target
        super().__init__()
r6_run.Catalog=Isolated
run17.install(MODELS['qwen38']);r8_cache.ROOT=target
class EndOfRecord(BaseException):pass
seen=[];needed=[]
def replay(meter,folder,row,req):
    meter.read_only=True;meter.send=None
    old=source/folder.relative_to(target/'qwen38')
    if (old/'request.json').is_file():assert read(old/'request.json')==req
    if not (old/'response.json').exists():
        needed.append(str(old.relative_to(ROOT)));raise EndOfRecord()
    answer=b.original(meter,folder,row,req);assert answer is not None;seen.append(str(old.relative_to(ROOT)));return answer
r8_cache.restored=replay
def work(pair):
    k,t=pair;cfg=deepcopy(PRO['blocks'][k]);cfg['orders'][t]=[a for a in cfg['orders'][t] if a in ARMS]
    cfg['origins'][t]=[str((source/k).relative_to(OUT))];cfg['read_only']=True
    d=target/'qwen38'/k;d.mkdir(parents=True,exist_ok=True)
    try:r6_run.run_task(d,cfg,t)
    except EndOfRecord:assert not (source/k/t/'meter.json').is_file()
    for pat in ('*/history.json','*/result.json','*/attempt_*/binding_gate.json','*/retrieved.json','*/candidates.json'):
        for f in (source/k/t).glob(pat):assert read(f)==read(d/f.relative_to(source/k)),f
with ThreadPoolExecutor(3) as pool:list(pool.map(work,missing()))
assert sorted(seen)==sorted(str(f.parent.relative_to(ROOT)) for f in source.rglob('response.json'))
assert len(set(needed))==len(needed)
state=dict(answers=len(seen),complete=len(list(source.rglob('result.json'))),next_requests=sorted(needed))
save(target/'verified.json',state);print('REPLAYED',state)
