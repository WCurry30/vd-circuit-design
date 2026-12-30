"""Count truncations and paired terminal outcomes for the R2.3 evidence note."""
import csv,sqlite3,json,sys
from pathlib import Path
base=Path(__file__).resolve().parent
if not (base/'combined').is_dir():base=base.parents[1]/'experiment_results/todaes/revised17'
db=sqlite3.connect((base/'combined/replay.sqlite').as_uri()+'?mode=ro',uri=True);db.row_factory=sqlite3.Row
stats=[]
for model in ('v4','v32','qwen38'):
 for arm in ('full','pure','feedback','equal_call'):
  g=list(db.execute('select * from trials where model=? and arm=?',(model,arm)));assert len(g)==60
  details=list(db.execute('select trial_id,stage,slot,meter from trace join trials using(trial_id) where model=? and arm=?',(model,arm)))
  row=dict(model=model,arm=arm)
  for stage in ('planning','generation'):
   step=[x for x in details if x['stage']==stage];cuts=[x for x in step if json.loads(x['meter'])['finish']=='length'];ids={x['trial_id'] for x in cuts}
   for label,num in [('calls',len(step)),('truncated',len(cuts)),('affected',len(ids)),('failed_affected',sum(t['trial_id'] in ids and not t['effective'] for t in g))]:row[stage+'_'+label]=num
  row['failed']=sum(1-t['effective'] for t in g);stats.append(row)
print([x for x in stats if x['arm']=='full'])
if '--stage' in sys.argv:
 with (base/'combined/truncation.csv').open('x',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(stats[0]));w.writeheader();w.writerows(stats)
