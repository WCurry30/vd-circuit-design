"""Compare archive identities with the completed matrix, without treating redesigned arms as replicas."""
import collections, csv, json, sqlite3, sys
from pathlib import Path

base = Path('experiment_results').resolve()
out = base/'todaes'
ledger = out/'revised19/combined'
dest = out/'revised21'/sys.argv[1]
assert not dest.exists()
read = lambda p: json.loads(p.read_bytes())
def save(name, rows):
    with (dest/name).open('x',encoding='utf-8-sig',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def records(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
conn = sqlite3.connect((ledger/'replay.sqlite').as_uri()+'?mode=ro',uri=True)
conn.row_factory = sqlite3.Row
old = base/'final'
comp = base/'component_studies/component_planning_50'
original = {x['id']: x for x in read(comp/'statistics/tasks.json')}
current = read(out/'revised17/selection/design.json')['tasks']
assert set(original)==set(current) and len(current)==50
assert read(Path('revision/benchmark/synthesis_20.json'))==read(Path('revision/r14/synthesis_20.json'))
plans = {(r['model'],r['task'],r['mode']):r for r in conn.execute('select * from planning')}
matched = {}
for folder,pattern in [(comp/'raw_batches','*/results/*/*/*/record.json'),(old/'component_records','*/*/*/*/record.json')]:
    for p in sorted(folder.glob(pattern)):
        prev = read(p)
        t = prev['task']
        x,y = original[t],current[t]
        mode = {'no_rank':'first','no_exact_match':'no_exact'}.get(prev['arm'],prev['arm'])
        key = (prev['model'],t,mode)
        assert key not in matched
        row = plans[key]
        assert x['user_requirement']==y['requirement'] and x['golden_components']==y['gold']==prev['golden_components']==json.loads(row['gold']),key
        assert row['layer']==y['layer']
        matched[key] = dict(model=key[0],task=t,old_arm=prev['arm'],mode=mode,layer=row['layer'],old_seed=x['seed'],new_seed=y['seed'],
                            old_recall=prev['component_recall'],new_recall=row['recall'],old_rhr=prev['retrieval_hit_rate'],new_rhr=row['rhr'],
                            old_record=str(p.resolve().relative_to(base.parents[1])),new_record='planning')
assert len(matched)==1200 and set(matched)==set(plans)
trials = {(r['model'],r['t'],int(r['k']),r['arm']):r for r in conn.execute('select * from trials')}
mat = {r['id'] for r in records(ledger.parent/'matrix.csv') if r['original_design']!='added'}
joined = {}
for item in records(old/'trial_index.csv'):
    p = old/item['record']
    prev = read(p)
    fields = (prev['model'],prev['task_id'],int(prev['repeat']),prev['arm'])
    assert fields==(item['model'],item['task'],int(item['repeat']),item['arm'])
    new = {'analogcoder':'feedback','no_grounding':'unbound'}.get(prev['arm'],prev['arm'])
    key = (*fields[:3],new)
    row = trials[key]
    assert key not in joined and row['trial_id'] in mat
    joined[key] = dict(model=key[0],task=key[1],repeat=key[2],old_arm=prev['arm'],new_arm=new,old_passed=int(prev['passed']),
                       new_raw=row['raw'],new_effective=row['effective'],old_record=str(p.resolve().relative_to(base.parents[1])),trial_id=row['trial_id'])
assert len(joined)==1740 and {r['trial_id'] for r in joined.values()}==mat
submitted = {(r['model'],r['task'],int(r['repeat']),r['arm']):r['passed'] for r in records(Path('submission_index.csv'))}
assert len(submitted)==1740
mismatches = [r for r in joined.values() if submitted[r['model'],r['task'],r['repeat'],r['old_arm']]!=str(bool(r['old_passed']))]
print('Submission pass flag differences',len(mismatches))
assert not mismatches
assert len(set(trials)-set(joined))==1140
additional = [dict(trial_id=trials[k]['trial_id'],model=k[0],task=k[1],repeat=k[2],arm=k[3]) for k in sorted(set(trials)-set(joined))]
print('Extra arms',collections.Counter(r['arm'] for r in additional))
print('Seed changes',len({r['task'] for r in matched.values() if r['old_seed']!=r['new_seed']}))
dest.mkdir(parents=True)
save('circuit_map.csv',list(joined.values()))
save('selection_map.csv',list(matched.values()))
save('additions.csv',additional)
print('COMPLETE',len(joined),len(matched),len(additional))
