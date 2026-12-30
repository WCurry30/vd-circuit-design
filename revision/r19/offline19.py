import run19 as r
from concurrent.futures import ThreadPoolExecutor
from run17 import frozen
assert frozen()==229
tag,mode,n,phase=r.sys.argv[1:]; assert mode=='replay'
r.init(tag,mode)
jobs=[]
for k,t,arms in r.policy['jobs'][tag]:
    branch=arms[0] if arms[0] in ('direct','spicepilot') else 'main'
    if (r.home/'live'/branch/k/t/'meter.json').exists():jobs.append((k,t,arms))
with ThreadPoolExecutor(int(n)) as pool:list(pool.map(r.work,jobs))
assert not r.stop.exists();print('CHECKED',tag,len(jobs),sum(len(j[2]) for j in jobs))
