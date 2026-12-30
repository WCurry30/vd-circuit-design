"""No regeneration. Apply the same parsers to explain failure before simulation."""
from run19 import ROOT,OUT,b,read,sys,r2_common
from run17 import frozen
from r4_paired import parse,CELLS
import r3_paired,collections,sqlite3,json,re
from r9_summary import write
assert frozen()==229;b.install();base=ROOT/sys.argv[1]
c=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
rows=[];summary=[]
for x in c.execute("select * from trials where arm in ('reuse','full','pure','equal_call') and not generation"):
    d=OUT/x['evidence'];err=read(d/'result.json').get('error');why=err;extra=''
    if x['arm']=='reuse' and err=='cell_selection_failed':
        msg=read(d/'planning_1/response.json')['choices'][0]['message']['content']
        try:names=parse(msg)['cells']
        except (TypeError,ValueError,KeyError):why='invalid cell selection format'
        else:
            if not isinstance(names,list) or not all(isinstance(k,str) for k in names):why='invalid cell name list'
            elif not set(names)<=set(CELLS):
                why='unknown function';extra=json.dumps(names,ensure_ascii=False)
                if all(re.match(r'^[a-z]+\d+$',k,re.I) for k in names):why='reference-like names only'
            elif len(set(names))!=len(names):why='duplicate selections'
            else:raise AssertionError(d)
    if x['arm'] in ('full','equal_call'):
        d=d.parent/'full';plans=read(d/'candidates.json');outcomes=[]
        for i,plan in enumerate(plans['candidates']):
            if 'plan' in plan:outcomes.append('valid');continue
            ans=read(d/f'planning_{i+2}/response.json')['choices'][0]
            text=ans['message']['content'];planner=r3_paired.CircuitPlannerFinal.__new__(r3_paired.CircuitPlannerFinal)
            clean=planner._clean_and_repair_json(text.strip())
            try:data=r3_paired.parse(clean)
            except (TypeError,ValueError,KeyError):category='unparseable'
            else:
                try:r3_paired.normalize_plan(data)
                except (TypeError,ValueError,KeyError) as e:category='schema: '+str(e)[:75]
                else:category='invalid BOM'
            if ans['finish_reason']=='length':category='output cap'
            outcomes.append(category)
        extra=json.dumps(outcomes,ensure_ascii=False);why='no valid plan' if 'valid' not in outcomes else 'no selected plan'
    rows.append(dict(trial_id=x['trial_id'],model=x['model'],arm=x['arm'],original=err,reason=why,detail=extra))
for (model,arm,reason),n in collections.Counter((r['model'],r['arm'],r['reason']) for r in rows).items():summary.append(dict(model=model,arm=arm,reason=reason,n=n))
write(base/'no_generation.csv',rows);write(base/'no_generation_summary.csv',summary)
write(base/'truncation.csv',list(map(dict,c.execute("select model,arm,stage,count(*) links,sum(json_extract(meter,'$.finish')='length') capped from trace group by 1,2,3"))))
print('CHECKED',len(rows));c.close()
