"""Repair only empty candidate pools. Never query a model or change an already selected pair."""
from patch import ROOT, OLD, OUT, runner, read, save, adapt_pair, sqlite3, shutil, sys
from score19 import VectorCatalog, NoDirectLookup, covered
from r9_summary import write
import json, statistics

base=ROOT/sys.argv[1]
base.mkdir()
runner.b.install()
runner.revised_catalog.ROOT=base
shutil.copytree(runner.b.ROOT/'scratch_db',base/'scratch_db')
cat=runner.r6_run.Catalog()
off=VectorCatalog()
off.original.enable_exact_match=False
off.original.collection=NoDirectLookup(off.original.collection)
assert cat.original.enable_exact_match
conn=sqlite3.connect((OLD/'combined/replay.sqlite').as_uri()+'?mode=ro',uri=True)
conn.row_factory=sqlite3.Row
plans={(r['model'],r['task'],r['mode']):dict(r) for r in conn.execute('select * from planning')}
changed=[]
for (m,t,mode),r in plans.items():
    if r['valid'] or mode not in ('full','no_elaboration'):continue
    x=runner.design[t]
    source=OLD/m/'live/selection'/mode/t/'full'
    q=read(source/'candidates.json')
    assert q['selected'] is None and r['selected'] is None
    dest=base/m/mode/t
    dest.mkdir(parents=True)
    save(dest/'candidates.json',q)
    for i in (2,3):
        slot='planning_'+str(i-int(mode=='no_elaboration'))
        path,rid=conn.execute('select path,response_id from aux_trace where model=? and task=? and mode=? and slot=?',(m,t,mode,slot)).fetchone()
        a=read(OUT/path/'response.json');assert a['id']==rid
        sub=dest/f'planning_{i}';sub.mkdir()
        save(sub/'response.json',a)
    best,lib=adapt_pair(dest,x['requirement'],cat)
    if not best:continue
    pool=read(dest/'fallback.json')
    for variant in (['full','first','no_exact'] if mode=='full' else [mode]):
        entry=plans[m,t,variant]
        assert not entry['valid']
        idx=0 if variant=='first' else pool['selected']
        plan=next((z['plan'] for z in pool['candidates'] if z['index']==idx),None)
        if not plan:continue
        if variant=='no_exact':parts=off.parts(plan)
        elif idx==pool['selected']:parts=lib
        else:parts=cat.parts(plan)
        save(dest/(variant+'.json'),parts)
        hits=[v for v in parts.values() if v]
        ids=[v['lib_id'] if v else None for v in parts.values()]
        ok=[bool(covered(g,hits)) for g in x['gold']]
        entry.update(selected=idx,valid=1,queries=len(parts),hits=len(hits),rhr=len(hits)/len(parts),recall=statistics.mean(ok),complete=int(len(parts)==len(hits)),covered=json.dumps(ok),ids=json.dumps(ids))
        changed.append(entry)
conn.close()
write(base/'planning.csv',list(plans.values()))
write(base/'changed.csv',changed)
from collections import Counter
print('COMPLETE',len(changed),Counter((r['model'],r['mode']) for r in changed))
