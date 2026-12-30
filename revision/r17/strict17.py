"""Offline attribution from the two complete 60-pair backbones at the payment checkpoint."""
import csv,tarfile,json,sys
from pathlib import Path
from collections import Counter
from contextlib import ExitStack
base=Path(sys.argv[1]);pause=base/'revised17/billing_stop'
def rows(name):
    with (pause/name).open(encoding='utf-8-sig') as stream:return list(csv.DictReader(stream))
trials={x['trial_id']:x for x in rows('trials.csv')};items=[]
with ExitStack() as ctx:
    ar={r:ctx.enter_context(tarfile.open(base/f'revised{r}'/(f'r{r}_archive.tar.gz' if r!=17 else 'billing_stop/checkpoint.tar.gz'))) for r in (16,17)}
    for x in rows('delivery.csv'):
        if x['strict']==x['all_strict']:continue
        e=Path(trials[x['trial_id']]['evidence']);rev=17 if e.parts[0]=='revised17' else 16;path=Path(*e.parts[1:]) if rev==17 else e
        def load(key):return json.load(ar[rev].extractfile(str(path/(key+'.json'))))
        retrieved=load('retrieved');plan=load('plan');binds=load('bindings');assert retrieved and x['strict']=='1'
        for uid,found in retrieved.items():
            if found:continue
            parts=[c for c in plan['components'] if c['uid']==uid];query=parts[0]['search_query'] if parts else ''
            refs=[b['spice_reference'] for b in binds if b['physical_uid']==uid and b['spice_reference']]
            items.append(dict(trial_id=x['trial_id'],model=x['model'],arm=x['arm'],uid=uid,query=query,spice_ref='|'.join(refs),source=str(e)))
print(Counter((x['model'],x['arm']) for x in items))
for x in items:print(x['trial_id'],x['uid'],x['query'],x['spice_ref'])
with (pause/'strict_gaps.csv').open('x',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(items[0]));w.writeheader();w.writerows(items)
