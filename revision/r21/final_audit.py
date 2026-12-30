"""Cross-version checks and R1.4 disjoint attribution. No live model or simulation calls."""
from pathlib import Path
from collections import Counter
import csv,sys,sqlite3,math
root=Path(sys.argv[1]).resolve()
old=root.parent/'revised19'
output=Path(sys.argv[2]);output.mkdir()

def rows(p):
    with (root/(p+'.csv')).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def save(file,records):
    records=list(records)
    with (output/(file+'.csv')).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)

c=sqlite3.connect((root/'combined/replay.sqlite').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
q=c.execute
q('attach database ? as old',((old/'combined/replay.sqlite').as_uri()+'?mode=ro',))
assert not list(q('select * from raw where batch<>"revised21" except select * from old.raw'))
assert not list(q('select response_id from raw except select response_id from trace except select response_id from aux_trace'))
assert not list(q('select response_id from trace where batch="revised21" and (stage<>"generation" or model not in ("v32","qwen36","qwen38"))'))
assert not list(q('select response_id from aux_trace where batch="revised21"'))
assert not list(q('select * from aux_calls except select * from old.aux_calls'))
inc=rows('combined/increment');errors=rows('analog/transport');total=sum(int(r['attempts']) for r in inc)
assert len((root/'requests.log').read_text().splitlines())==total<=404
assert len(errors)+q('select count(*) from raw where batch="revised21"').fetchone()[0]==total
for r in errors:
    assert q('select response_id from trace where trial_id=? and slot=?',(r['trial_id'],r['slot'])).fetchone()[0]==r['later_response']
assert sum(int(r['n']) for r in rows('combined/unique_usage'))==q('select count(*) from raw').fetchone()[0]
for r in rows('analog/analog_trials'):
    check=q('select generation,effective,evidence from trials where trial_id=?',(r['trial_id'],)).fetchone()
    assert tuple(check)==(int(r['generated']),int(r['effective']),r['source'])
for f in rows('paper_data/table5'):
    g=q('select count(*),avg(valid),avg(recall),avg(rhr) from planning where model=? and layer=? and mode=?',(f['model'],f['layer'],f['mode'])).fetchone()
    assert all(math.isclose(x,float(f[y])) for x,y in zip(g,['n','fpr','recall','rhr']))
for f in rows('paper_data/table4'):
    g=q('select count(*),sum(raw),sum(effective),sum(filtered),avg(loss),sum(tokens) from trials where model=? and arm=?',(f['model'],f['arm'])).fetchone()
    assert all(math.isclose(x,float(f[y])) for x,y in zip(g,['n','raw','effective','filtered','mean_loss','tokens']))
summary=[]
for r in q('select * from trials where raw and not first order by model,arm,t,k'):
    category='rename_only' if not r['effective'] else 'isomorphic_interface' if not r['filtered'] else r['recovery']
    summary.append(dict(trial_id=r['trial_id'],model=r['model'],method=r['arm'],attempt=r['generation'],first_to_last=r['recovery'],category=category,effective=r['effective'],filtered=r['filtered']))
save('recovery_attribution',summary)
save('full_recovery', [dict(model=m,**{k:sum(s['category']==k and s['model']==m and s['method']=='full' for s in summary) for k in sorted(set(s['category'] for s in summary if s['method']=='full'))}) for m in sorted(set(s['model'] for s in summary))])
save('exclusions',map(dict,q('select trial_id,arm,model,n,stage,passed,raw,effective,filtered,attempts.measured,deck from trials join attempts using(trial_id) where raw and not filtered order by trial_id,n')))
save('all_models',map(dict,q('select arm,count(*) n,sum(first) first,sum(raw) raw,sum(effective) effective,sum(filtered) filtered,sum(planning) planning,sum(generation) generation,sum(tokens) tokens,sum(core) core,sum(strict) strict,sum(all_strict) all_strict from trials left join delivery using(trial_id,arm,model,t,k,pop) group by arm having count(*)=360 order by arm')))
save('response_sources',map(dict,q('select batch,count(*) n from raw group by batch')))
print('Verified',total,'attempts',len(errors),'exceptions',sum(float(x['estimated_cny']) for x in inc),'CNY',sum(int(x['tokens']) for x in inc),'tokens')
