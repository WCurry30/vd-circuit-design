"""Inspect saved declarations without reclassifying delivery, and classify observed termination reasons."""
import csv,json,sqlite3,sys,re,collections
from pathlib import Path
out=Path('experiment_results/todaes').resolve();root=out/'revised19';base=root/sys.argv[1]
c=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
read=lambda f:json.loads(f.read_text())
def write(name,rows):
 if not rows:return
 with (base/(name+'.csv')).open('x',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
items=[];rows=[];endings=[];summary=[];inventory=[]
for x in c.execute('select t.*,d.core,d.strict,d.all_strict,d.issues from trials t left join delivery d using(trial_id)'):
    d=out/x['evidence'];info={k:x[k] for k in ('trial_id','model','arm','t','k')};res=read(d/'result.json') if (d/'result.json').exists() else {}
    if x['raw']==0:
        endings.append(dict(**info,generation=x['generation'],stage=x['failure'],error=res.get('error') or '',no_generation=x['no_generation']))
    if x['arm'] not in ('full','pure'):continue
    parts=read(d/'retrieved.json') if (d/'retrieved.json').exists() else {};parts=parts or {}
    plan=read(d/'plan.json') if (d/'plan.json').exists() else {};plan=plan or {}
    bind=read(d/'bindings.json') if (d/'bindings.json').exists() else []
    queries={v['uid']:v['search_query'] for v in plan.get('components',[])}
    categories=set();miss=[];used=[]
    for key,v in parts.items():
        if v:continue
        q=queries.get(key,'');cat='connector' if re.search(r'connector|terminal|jack|header',q,re.I) else 'supply' if re.search(r'power|voltage source|supply|ground|gnd',q,re.I) else 'other'
        refs=[str(y['spice_reference']) for y in bind if y['physical_uid']==key and y.get('spice_reference')]
        miss.append(key);categories.add(cat);used.extend(refs)
        items.append(dict(**info,uid=key,query=q,kind=cat,spice_ref='|'.join(refs),source=x['evidence']))
    assert x['all_strict']==int(bool(x['strict'] and parts and not miss)),x['trial_id']
    rows.append(dict(**info,effective=x['effective'],core=x['core'],strict=x['strict'],all_strict=x['all_strict'],declared=len(parts),missing=len(miss),missing_ref_count=len(used),gap=' + '.join(sorted(categories)) or ('none' if parts else 'no inventory'),issues=x['issues']))
for model,arm in sorted(set((r['model'],r['arm']) for r in rows)):
 g=[r for r in rows if (r['model'],r['arm'])==(model,arm)]
 for label,part in [('all',g),('strict_drop',[r for r in g if r['strict'] and not r['all_strict']])]:
    for gap,n in collections.Counter(r['gap'] for r in part).items():summary.append(dict(model=model,arm=arm,scope=label,denominator=len(part),gap=gap,n=n,has_spice_ref=sum(1 for r in part if r['gap']==gap and r['missing_ref_count'])))
write('declaration_trials',rows);write('declaration_gaps',items);write('declaration_summary',summary);write('failures',endings)
for x in c.execute("select batch,json_extract(meter,'$.model') snapshot,count(*) n,sum(json_extract(meter,'$.input')) input,sum(json_extract(meter,'$.output')) output,sum(json_extract(meter,'$.cached')) cached from raw group by 1,2"):
 inventory.append(dict(x))
write('unique_usage',inventory)
print('CHECKED',len(rows),len(items),len(endings));c.close()
if not (base/'reuse_interface.csv').exists():
    import subprocess
    subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('reuse19.py')),sys.argv[1]],check=True)
