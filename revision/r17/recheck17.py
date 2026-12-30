"""Offline replay audit: separate exact request identity, plans, lookup values and decisions."""
import select17 as s
from select17 import ROOT, D, PRO, read, save, install, r8_cache, sys
from r9_summary import write
from concurrent.futures import ThreadPoolExecutor
s.verify=True;s.tasks=read(D/'design.json')['tasks'];s.cat=install(PRO['model']);r8_cache.restored=s.guard
s.V=ROOT/sys.argv[1]/'selection'
changes=[]
def check(pair):
    t,name=pair
    try:s.one(pair)
    except AssertionError as err:
        if not str(err).endswith(('retrieved.json','decision.json','plan.json','candidates.json')):raise
    d=D/name/t;new=s.V/name/t
    assert read(d/'complete.json')==read(new/'complete.json')
    for f in d.glob('*/*/response.json'):
        for k in ['request','response','meter']:
            assert read(f.parent/(k+'.json'))==read(new/f.parent.relative_to(d)/(k+'.json'))
    if name=='chooser':
        assert read(d/'pure/choice.json')==read(new/'pure/choice.json');return
    old,new=d/'full',new/'full'
    x,y=[read(p/'candidates.json') for p in (old,new)]
    assert x['summary']==y['summary'] and x['candidates']==y['candidates']
    for file in ['retrieved.json','decision.json','plan.json']:
        a,b=[read(p/file) for p in (old,new)]
        if a==b:continue
        if file=='retrieved.json':
            for uid in sorted(set(a or {})|set(b or {})):
                left=(a or {}).get(uid) or {};right=(b or {}).get(uid) or {}
                if left!=right:changes.append(dict(task=t,name=name,file=file,uid=uid,original=left.get('lib_id'),repeat=right.get('lib_id')))
        else:changes.append(dict(task=t,name=name,file=file,uid='',original=x['selected'],repeat=y['selected']))
with ThreadPoolExecutor(int(sys.argv[2])) as pool:
    for names in (['full','no_elaboration'],['chooser']):list(pool.map(check,[(t,n) for t in s.tasks for n in names]))
save(s.V.parent/'changes.json',changes);print('COMPLETE',len(changes),changes[:6])
