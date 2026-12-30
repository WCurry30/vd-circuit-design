"""Local read-only audit. Only Python's standard library is needed."""
from pathlib import Path
import json,csv,collections,sqlite3,sys,statistics,math,tarfile
root=Path(sys.argv[1]).resolve();base=root/sys.argv[2];full=base.name=='combined'
def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
mat=rows(root/'matrix.csv');sel=rows(root/'selection_matrix.csv');switch=json.loads((root/'aigc55.json').read_text())
assert len(mat)==2880 and len(sel)==1200 and len({r['id'] for r in mat})==2880
assert collections.Counter(r['source'] for r in mat)=={'revised17':1260,'revised18':40,'revised19':1580}
assert sum(r['original_design']!='added' for r in mat)==1740
con=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True);con.row_factory=sqlite3.Row
q=con.execute;one=lambda s:q(s).fetchone()[0]
assert one('pragma integrity_check')=='ok'
keys={(r['model'],r['repeat'],r['task'],r['method'],r['id']) for r in mat}
actual=set(map(tuple,q('select model,cast(k as text),t,arm,trial_id from trials')))
assert actual<=keys and len(actual)==one('select count(*) from trials')
skeys={(r['model'],r['layer'],r['task'],r['mode']) for r in sel}
sactual=set(map(tuple,q('select model,layer,task,mode from planning')))
assert sactual<=skeys and len(sactual)==one('select count(*) from planning')
if full:
    assert keys==actual and skeys==sactual and one('select count(*) from aux_trace')==1551
    assert one('select count(*) from delivery')==960
    assert one('select count(*) from held_trials')==150
    assert len(rows(base/'failures.csv'))==one('select count(*) from trials where raw=0')
    assert len(rows(base/'terminal_audit.csv'))==one('select count(*) from trials where raw=0')
for table in ['trials','calls','attempts','delivery','planning','aux_calls','held_summary','human_cost']:
    data=rows(base/(table+'.csv'));assert len(data)==one('select count(*) from '+table)
    for item,row in zip(data,q('select * from '+table)):
        assert item=={k:str(row[k]) if row[k] is not None else '' for k in row.keys()},(table,list(item)[:2])
for table,view in [('calls','trace'),('aux_calls','aux_trace')]:
    assert one('select count(*) from '+table)==one('select count(*) from '+view)
    assert not one('select count(*) from '+table+' where input+output<>tokens or cached>input or cached<0')
assert not one('select count(*) from trials where generation>3 or effective>raw or filtered>effective or (generation between 1 and 2 and raw=0)')
assert not one('select count(*) from attempts join trials using(trial_id) where passed=1 and n<>generation')
assert not one('select count(*) from delivery join trials using(trial_id) where all_strict>strict or strict>core or core>effective')
assert not one('select count(*) from (select t.trial_id from trials t left join calls c using(trial_id) group by t.trial_id having count(c.slot)<>t.generation+t.planning or sum(c.tokens)<>t.tokens)')
assert not one("select count(*) from (select response_id from trace where stage='generation' and arm in ('direct','spicepilot','full','pure','feedback','reuse','equal_call') group by 1 having count(*)>1)")
assert not one('select count(*) from raw where response_id<>json_extract(response,\'$.id\')')
if full or one("select count(*) from gpt55_strata")==420:
    assert set(switch['packy'].values())=={r[0] for r in q("select response_id from gpt55_calls where provider='Packy'")}
    assert not one("select count(*) from gpt55_strata where stratum='partial'")
for r in rows(base/'summary.csv'):
    g=list(q('select * from trials where model=? and arm=?',(r['model'],r['arm'])))
    assert len(g)==int(r['n']) and (len(g)==60 or not full)
    for k in ['raw','effective','filtered','first','tokens','generation','planning']:assert sum(x[k] for x in g)==int(r[k])
    assert math.isclose(statistics.mean(x['loss'] for x in g),float(r['mean_loss']))
for r in rows(base/'paired.csv'):
    key=r['metric'];items=collections.defaultdict(int);wl=collections.Counter()
    for x in q(f'select a.t, a.{key}-b.{key} from trials a join trials b using(model,t,k) where a.arm="full" and a.model=? and b.arm=?',(r['model'],r['other'])):
        items[x[0]]+=x[1];wl[x[1]]+=1
    assert int(r['wins'])==wl[1] and int(r['losses'])==wl[-1] and len(items)==20
    dist=collections.Counter({0:1})
    for v in items.values():
        dist=collections.Counter({k+v:n for k,n in dist.items()})+collections.Counter({k-v:n for k,n in dist.items()})
    assert sum(n for k,n in dist.items() if abs(k)>=abs(sum(items.values())))/2**len(items)==float(r['task_swap_p'])
for r in q('select * from planning'):
    y=json.loads(r['covered']);assert math.isclose(float(r['recall']),sum(y)/len(y));assert int(r['hits'])<=int(r['queries'])
print('Verified',base.name,len(actual),len(sactual),one('select count(*) from raw'),'responses')
con.close()
