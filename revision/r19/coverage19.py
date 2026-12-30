"""Count each model, repeat, task, arm exactly once. Include completed arms in suspended groups."""
from pathlib import Path
from collections import Counter
import json,time
from route19 import ROOT
p=json.loads((ROOT/'resumed.json').read_text())
trials=selection=responses=0
for tag,jobs in p['jobs'].items():
 home=ROOT/tag; done=set(); sel=set(); ids=set(); checkpointed=0; done_plans=0
 for d in [home/'live',*home.glob('interrupted_*')]:
    for f in d.glob('*/*/*/*/result.json'):done.add(f.parts[-4:-1])
    for f in d.glob('selection/*/*/full/*/response.json'):sel.add(f.parts[-5:-1])
    if d.name=='live':
        checkpointed=sum(len(g) for k,t,g in jobs if (d/(g[0] if g[0] in ('direct','spicepilot') else 'main')/k/t/'meter.json').exists())
        done_plans=len(list(d.glob('selection/*/*/meter.json')))
 total=sum(len(g) for k,t,g in jobs);trials+=total-len(done);selection+=190-len(sel)
 print(tag,'STOP' if (home/'STOP').exists() else 'ok','results',420-total+len(done),'of 420','grouped',420-total+checkpointed,'selection calls',len(sel),'of 190','plans',done_plans,'score',int((home/'score/planning.csv').exists()))
print('Remaining',trials,'trials',selection,'selection requests')
